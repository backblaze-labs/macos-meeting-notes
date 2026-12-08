"""Main-thread native tray, recording controls, and typed runtime events."""

from __future__ import annotations

import logging
import webbrowser
from pathlib import Path
from typing import Any

from meeting_memory.service.configuration_surface import ConfigurationSurfaceCoordinator
from meeting_memory.service.readiness import checking_readiness_report
from meeting_memory.service.screenshots import ScreenshotStore
from meeting_memory.types.capabilities import ReadinessReport
from meeting_memory.types.events import (
    MeetingDetected,
    NotifyEvent,
    ReadinessChecked,
    RecordingTitleNeeded,
    SidebarHideRequested,
    TranscriptReady,
)
from meeting_memory.ui import load_rumps, menu
from meeting_memory.ui.audio_modes import AudioModeMenu
from meeting_memory.ui.configuration_surface import ConfigurationSurfaceUI
from meeting_memory.ui.controller import TrayController
from meeting_memory.ui.icons import tray_icon_path
from meeting_memory.ui.local_models import LocalModelsUI
from meeting_memory.ui.local_shutdown import LocalShutdown
from meeting_memory.ui.macos import (
    allow_foreground_notifications,
    configure_background_app_identity,
    configure_modern_notifications,
    keep_timer_running_during_menu_tracking,
)
from meeting_memory.ui.notification_actions import dispatch_notification
from meeting_memory.ui.notifications import (
    meeting_detected_notification,
    notify_event_kwargs,
    send_notification,
)
from meeting_memory.ui.recording_health import RecordingHealthMonitor
from meeting_memory.ui.runtime_events import runtime_notification
from meeting_memory.ui.screenshot_actions import ScreenshotActions
from meeting_memory.ui.screenshot_hotkey import GlobalHotkey
from meeting_memory.ui.setup_readiness import readiness_check_for, readiness_notification_body
from meeting_memory.ui.sidebar_tray_wiring import SidebarWiring
from meeting_memory.ui.sidebar_view_model import (
    DebuggingActions,
    SidebarViewModel,
    build_view_model,
    recording_view_for,
)
from meeting_memory.ui.speaker_knowledge import SpeakerKnowledgeUI
from meeting_memory.ui.speaker_review_flow import SpeakerReviewFlow
from meeting_memory.ui.status_menu import (
    StatusMenuItems,
    cancel_active_recording,
    rebuild_status_menu,
    sidebar_toggle_label,
)
from meeting_memory.ui.submenus import configuration_surface_actions
from meeting_memory.ui.title_prompt import ask_recording_title
from meeting_memory.ui.transcription_actions import confirm_transcription_retry

LOGGER = logging.getLogger(__name__)


class RumpsTrayApp:
    def __init__(
        self,
        controller: TrayController,
        *,
        readiness_report: ReadinessReport | None = None,
        rumps_module=None,
        configuration_surface: ConfigurationSurfaceCoordinator | None = None,
        sidebar_panel_factory: Any = None,
        screenshot_store: ScreenshotStore | None = None,
        speaker_knowledge=None,
        local_model_preparation=None,
        shutdown_callback=lambda: None,
    ) -> None:
        self.rumps = rumps_module or load_rumps()
        self.controller = controller
        self.shutdown = LocalShutdown(
            self.rumps.quit_application,
            lambda: self.local_models.coordinator.shutdown(),
            shutdown_callback,
            native=rumps_module is None,
        )
        self.readiness_report = readiness_report
        self.readiness_check = readiness_check_for(controller)
        if rumps_module is None:
            configure_background_app_identity(LOGGER)
            allow_foreground_notifications(LOGGER)
            configure_modern_notifications(self.handle_notification, LOGGER)
        register = getattr(self.rumps, "notifications", None)
        if callable(register):
            register(self.handle_notification)
        self.app = self.rumps.App(
            "Meeting Memory",
            title=self._tray_title(),
            icon=tray_icon_path(),
            template=True,
            quit_button=None,
        )
        self.timer = self.rumps.Timer(self.drain_events, 1)
        self.screenshots = ScreenshotActions(controller, screenshot_store)
        self.people_base = SpeakerKnowledgeUI(controller, self.rumps, service=speaker_knowledge)
        self.speaker_review = SpeakerReviewFlow(
            controller, self.rumps, self.refresh_sidebar, after_review=self.people_base.after_review
        )
        self.screenshot_hotkey = None if rumps_module else GlobalHotkey(self.take_screenshot)
        self.sidebar = SidebarWiring(
            rumps_module,
            on_toggle_recording=self.toggle_recording,
            on_screenshot=self.take_screenshot,
            on_hide_sidebar=lambda: self.sidebar.hide(),
            on_quit=self.shutdown.quit,
            panel_factory=sidebar_panel_factory,
        )
        self.view_model: SidebarViewModel | None = None
        self.menu_items: StatusMenuItems | None = None
        self.open_url = webbrowser.open  # swapped out by tests
        self.recording_health = RecordingHealthMonitor(controller.recorder, controller.event_queue)
        self.audio_mode_menu = AudioModeMenu(self.rumps, controller, on_change=self.refresh_sidebar)
        if configuration_surface is None:
            configuration_surface = ConfigurationSurfaceCoordinator(
                controller.event_queue.put, prompt_settings=controller.settings
            )
        self.configuration_ui = ConfigurationSurfaceUI(
            configuration_surface,
            self.rumps,
            rebuild_menu=self.refresh_sidebar,
        )
        self.local_models = LocalModelsUI(
            controller.event_queue.put,
            self.rumps,
            coordinator=local_model_preparation,
            provider=getattr(controller.settings, "transcription_provider", "local"),
            on_change=self.refresh_sidebar,
        )
        self.refresh_sidebar()

    def run(self) -> None:
        if self.screenshot_hotkey is not None:
            self.screenshot_hotkey.install()
        self.timer.start()
        self.people_base.startup()
        keep_timer_running_during_menu_tracking(self.timer, LOGGER)
        self.shutdown.run(self.app.run)

    def refresh_sidebar(self, _sender=None) -> None:
        self.view_model = build_view_model(
            self.controller,
            readiness_report=self.readiness_report,
            audio_mode_menu=self.audio_mode_menu,
            configuration_actions=configuration_surface_actions(
                self.configuration_ui,
                known_speakers=self.people_base.open,
                local_models=self.local_models.open,
                transcription_progress=self.local_models.progress_label,
            ),
            debugging_actions=DebuggingActions(
                review_speakers=self.open_speaker_review,
                generate_notes=self.controller.generate_notes,
                process_recovered_recording=self.controller.process_recovered_recording,
                scan_legacy_recoveries=self.controller.scan_legacy_recoveries,
                sync_to_b2=self.controller.sync_to_b2,
                retry_failed_processing=self.retry_transcriptions,
                run_diagnostics=self.run_diagnostics,
                send_test_notification=self.send_test_notification,
                speaker_review_in_progress=self.speaker_review.is_preparing,
            ),
        )
        self.sidebar.rebuild(self.view_model)
        self.menu_items = rebuild_status_menu(
            self.app.menu,
            self.rumps,
            self.view_model,
            sidebar_visible=self.sidebar.is_visible,
            on_toggle_recording=self.toggle_recording,
            on_toggle_sidebar=self.sidebar.toggle_panel,
            on_cancel_recording=lambda: cancel_active_recording(self),
            on_quit=self.shutdown.quit,
            sidebar_rows=(*self.sidebar.preference_rows(on_change=self.refresh_sidebar),),
        )

    def toggle_recording(self, _sender=None) -> None:
        if self.controller.recorder.is_recording:
            self.controller.stop_recording()
        else:
            self.controller.start_recording()
        self.refresh_sidebar()

    def retry_transcriptions(self):
        if confirm_transcription_retry(self.controller.settings):
            self.controller.retry_failed_processing()

    def take_screenshot(self, _sender=None) -> None:
        self.screenshots.take()

    def open_speaker_review(self, meeting_path: Path) -> None:
        self.speaker_review.open(meeting_path)

    def run_diagnostics(self, _sender=None) -> None:
        if self.readiness_check.start() is not None:
            self.readiness_report = checking_readiness_report()
            self.refresh_sidebar()

    def send_test_notification(self, _sender=None) -> None:
        self._send_notification("Meeting Memory test", "", "Notifications are working.")

    def drain_events(self, _timer=None) -> None:
        self.recording_health.poll()
        for event in self.controller.drain_events():
            self.handle_event(event)
        self.sidebar.tick(self.controller)
        self._sync_live_titles()

    def _tray_title(self) -> str | None:
        return menu.tray_title(
            is_recording=self.controller.recorder.is_recording,
            duration_seconds=self.controller.recording_duration_seconds(),
            audio_warning=bool(getattr(self.controller.recorder, "recording_warning", None)),
        )

    def _sync_live_titles(self) -> None:
        title = self._tray_title()
        if self.app.title != title:
            self.app.title = title
        items = self.menu_items
        if items is None:
            return
        label = sidebar_toggle_label(self.sidebar.is_visible)
        if items.sidebar_toggle.title != label:
            items.sidebar_toggle.title = label
        recording_label = recording_view_for(self.controller).label
        if items.recording.title != recording_label:
            items.recording.title = recording_label

    def handle_event(self, event: object) -> None:
        if self.local_models.handle_event(event) or self.local_models.handle_runtime_event(event):
            return
        if self.people_base.handle_event(event):
            return
        if self.configuration_ui.handle_event(event):
            return
        if self.speaker_review.handle_event(event):
            return
        self.screenshots.handle_event(event)
        if isinstance(event, SidebarHideRequested):
            self.sidebar.hide()
            return
        if isinstance(event, ReadinessChecked) and self.readiness_check.acknowledge(
            event.operation_id
        ):
            self.readiness_report = event.report
            self._send_notification(
                "Meeting Memory setup", "", readiness_notification_body(event.report)
            )
            self.refresh_sidebar()
            return
        if isinstance(event, TranscriptReady):
            self.speaker_review.prepare(event.meeting)
            self.refresh_sidebar()
            return
        runtime_event = runtime_notification(event)
        if runtime_event is not None:
            if runtime_event.show_notification:
                self.notify_event(runtime_event)
            self.refresh_sidebar()
            return
        if isinstance(event, NotifyEvent):
            if event.show_notification:
                self.notify_event(event)
            self.refresh_sidebar()
        elif isinstance(event, RecordingTitleNeeded):
            self.prompt_for_recording_title(event)
        elif isinstance(event, MeetingDetected):
            self.controller.remember_meeting(event)
            self.sidebar.reveal()
            self.notify_meeting_detected(event)

    def prompt_for_recording_title(self, event: RecordingTitleNeeded) -> None:
        title = ask_recording_title(self.rumps, default_title=event.meta.calendar_title)
        meta = event.meta.with_title(title) if title is not None else event.meta
        self.controller.process_recording(event.audio_path, meta, recovery=event.recovery)

    def notify_event(self, event: NotifyEvent) -> None:
        self._send_notification(event.title, "", event.body, **notify_event_kwargs(event))

    def notify_meeting_detected(self, event: MeetingDetected) -> None:
        title, message, kwargs = meeting_detected_notification(event)
        self._send_notification(title, "", message, **kwargs)

    def handle_notification(self, data) -> None:
        dispatch_notification(self, data)

    def _send_notification(self, title: str, subtitle: str, message: str, **kwargs) -> None:
        send_notification(self.rumps, title, subtitle, message, LOGGER, **kwargs)
