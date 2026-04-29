import threading
import time
import logging
from typing import Optional, Dict, Any
from dataclasses import dataclass

import config
from services.face_service import FaceService, FaceAnalysisResult
from services.focus_service import FocusService, FocusEvaluationResult
from services.timer_service import TimerService, TimerState
from views.main_view import MainView
from views.notification_view import NotificationView, NotificationType
from controllers.event_queue import EventQueue, UITask, UITaskFactory
from core.events import (
    EventType, FaceDetectedEvent, FaceLostEvent,
    FocusUpdateEvent, FatigueUpdateEvent, FlowStateEvent,
    TimerTickEvent, TimerStateChangedEvent, WorkFinishedEvent,
    BreakFinishedEvent, ExtensionEvent, ForceBreakEvent,
    CameraErrorEvent, CameraRecoveredEvent
)
from core.exceptions import (
    CameraError, CameraInitializationError,
    CameraDisconnectedError
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class MainController:
    UI_UPDATE_INTERVAL_MS = 50
    CAMERA_THREAD_SLEEP_MS = int(1000 / config.FPS)
    
    def __init__(self,
                 face_service: FaceService,
                 focus_service: FocusService,
                 timer_service: TimerService,
                 main_view: MainView,
                 notification_view: NotificationView):
        
        self._face_service = face_service
        self._focus_service = focus_service
        self._timer_service = timer_service
        self._main_view = main_view
        self._notification_view = notification_view
        
        self._event_queue = EventQueue(maxsize=200)
        self._ui_update_task: Optional[str] = None
        
        self._camera_thread: Optional[threading.Thread] = None
        self._stop_camera_flag = False
        self._is_camera_running = False
        
        self._lock = threading.RLock()
        
        self._last_emotion: str = 'neutral'
        self._last_face_detected: bool = False
        
        self._setup_dependencies()
        self._setup_event_listeners()
        self._setup_view_callbacks()
        
        logger.info("MainController 初始化完成")
    
    def _setup_dependencies(self):
        self._timer_service.set_focus_service(self._focus_service)
        
        self._main_view.update_focus_gauge(1.0)
        self._main_view.update_fatigue_gauge(0.0)
        self._main_view.update_timer_display(config.DEFAULT_WORK_MINUTES * 60)
    
    def _setup_event_listeners(self):
        self._face_service.add_event_listener(
            EventType.FACE_DETECTED, self._on_face_detected
        )
        self._face_service.add_event_listener(
            EventType.FACE_LOST, self._on_face_lost
        )
        self._face_service.add_event_listener(
            EventType.CAMERA_ERROR, self._on_camera_error
        )
        self._face_service.add_event_listener(
            EventType.CAMERA_RECOVERED, self._on_camera_recovered
        )
        
        self._focus_service.add_event_listener(
            EventType.FOCUS_UPDATE, self._on_focus_update
        )
        self._focus_service.add_event_listener(
            EventType.FATIGUE_UPDATE, self._on_fatigue_update
        )
        self._focus_service.add_event_listener(
            EventType.FLOW_STATE_CHANGED, self._on_flow_state_changed
        )
        
        self._timer_service.add_event_listener(
            EventType.TIMER_TICK, self._on_timer_tick
        )
        self._timer_service.add_event_listener(
            EventType.TIMER_STATE_CHANGED, self._on_timer_state_changed
        )
        self._timer_service.add_event_listener(
            EventType.WORK_FINISHED, self._on_work_finished
        )
        self._timer_service.add_event_listener(
            EventType.BREAK_FINISHED, self._on_break_finished
        )
        self._timer_service.add_event_listener(
            EventType.EXTENSION_APPLIED, self._on_extension_applied
        )
        self._timer_service.add_event_listener(
            EventType.FORCE_BREAK_TRIGGERED, self._on_force_break_triggered
        )
    
    def _setup_view_callbacks(self):
        self._main_view.set_callback('start_work', self._handle_start_work)
        self._main_view.set_callback('toggle_pause', self._handle_toggle_pause)
        self._main_view.set_callback('skip_phase', self._handle_skip_phase)
        self._main_view.set_callback('reset_timer', self._handle_reset_timer)
        self._main_view.set_callback('toggle_camera', self._handle_toggle_camera)
        
        self._main_view.set_close_callback(self._handle_close)
        
        self._notification_view.set_callback('start_work', self._handle_start_work)
    
    def _queue_task(self, task: UITask):
        self._event_queue.put(task)
    
    def _start_ui_updater(self):
        if self._ui_update_task is not None:
            return
        
        self._ui_update_task = self._main_view.after(
            self.UI_UPDATE_INTERVAL_MS,
            self._process_ui_updates
        )
    
    def _stop_ui_updater(self):
        if self._ui_update_task is not None:
            self._main_view.after_cancel(self._ui_update_task)
            self._ui_update_task = None
    
    def _process_ui_updates(self):
        tasks = self._event_queue.get_all()
        
        for task in tasks:
            try:
                task.execute(self._main_view)
            except Exception as e:
                logger.error(f"Error executing UI task: {e}")
        
        self._ui_update_task = self._main_view.after(
            self.UI_UPDATE_INTERVAL_MS,
            self._process_ui_updates
        )
    
    def _on_face_detected(self, event: FaceDetectedEvent):
        self._last_face_detected = True
        
        self._queue_task(UITaskFactory.update_face_status(True))
        
        if event.emotion_info:
            emotion = event.emotion_info.get('dominant_emotion', 'neutral')
            if emotion != self._last_emotion:
                self._last_emotion = emotion
                self._queue_task(UITaskFactory.update_emotion(emotion))
        
        if event.frame is not None:
            self._queue_task(UITaskFactory.update_video_frame(event.frame.copy()))
    
    def _on_face_lost(self, event: FaceLostEvent):
        self._last_face_detected = False
        self._queue_task(UITaskFactory.update_face_status(False))
    
    def _on_camera_error(self, event: CameraErrorEvent):
        logger.warning(f"Camera error: {event.error_message}")
        
        self._main_view.after(0, lambda: self._notification_view.show_camera_error(
            error_message=event.error_message,
            recoverable=event.recoverable
        ))
    
    def _on_camera_recovered(self, event: CameraRecoveredEvent):
        logger.info(f"Camera recovered after {event.recovery_attempts} attempts")
        
        self._main_view.after(0, lambda: self._notification_view.show_camera_recovered(
            recovery_attempts=event.recovery_attempts
        ))
    
    def _on_focus_update(self, event: FocusUpdateEvent):
        self._queue_task(UITaskFactory.update_focus(event.focus_score))
    
    def _on_fatigue_update(self, event: FatigueUpdateEvent):
        self._queue_task(UITaskFactory.update_fatigue(event.fatigue_score))
        self._queue_task(UITaskFactory.update_yawn_count(event.yawn_count))
        self._queue_task(UITaskFactory.update_frown_count(event.frown_count))
    
    def _on_flow_state_changed(self, event: FlowStateEvent):
        duration_minutes = event.flow_duration_seconds / 60
        self._queue_task(UITaskFactory.update_flow(event.is_in_flow, duration_minutes))
    
    def _on_timer_tick(self, event: TimerTickEvent):
        self._queue_task(UITaskFactory.update_timer(event.remaining_seconds))
        
        timer_status = self._timer_service.get_status()
        self._queue_task(UITaskFactory.update_extension_count(
            timer_status.extension_count,
            timer_status.max_extensions
        ))
    
    def _on_timer_state_changed(self, event: TimerStateChangedEvent):
        state_colors = {
            'idle': '#888888',
            'working': '#00ff88',
            'short_break': '#00d4ff',
            'long_break': '#ffcc00',
            'paused': '#ffcc00',
            'finished': '#00ff88'
        }
        
        color = state_colors.get(event.new_state, '#ffffff')
        self._queue_task(UITaskFactory.update_state(event.new_state, color))
        
        if event.new_state == 'working':
            self._queue_task(UITaskFactory.set_button_state('start', False))
            self._queue_task(UITaskFactory.set_button_state('pause', True))
            self._queue_task(UITaskFactory.set_button_state('skip', True))
        elif event.new_state == 'paused':
            self._queue_task(UITaskFactory.set_pause_button_text(True))
        elif event.new_state in ['short_break', 'long_break']:
            self._queue_task(UITaskFactory.set_pause_button_text(False))
        elif event.new_state == 'idle':
            self._queue_task(UITaskFactory.set_button_state('start', True))
            self._queue_task(UITaskFactory.set_button_state('pause', False))
            self._queue_task(UITaskFactory.set_button_state('skip', False))
            self._queue_task(UITaskFactory.set_pause_button_text(False))
    
    def _on_work_finished(self, event: WorkFinishedEvent):
        self._queue_task(UITaskFactory.update_pomodoro_count(event.completed_count))
        
        self._main_view.after(0, lambda: self._notification_view.show_work_finished(
            completed_count=event.completed_count,
            is_long_break=event.is_long_break_next
        ))
    
    def _on_break_finished(self, event: BreakFinishedEvent):
        self._main_view.after(0, self._notification_view.show_break_finished)
    
    def _on_extension_applied(self, event: ExtensionEvent):
        self._queue_task(UITaskFactory.update_extension_count(
            event.extension_count,
            event.max_extensions
        ))
        
        self._main_view.after(0, lambda: self._notification_view.show_extension(
            minutes_added=event.minutes_added,
            extension_count=event.extension_count,
            max_extensions=event.max_extensions
        ))
    
    def _on_force_break_triggered(self, event: ForceBreakEvent):
        self._main_view.after(0, lambda: self._notification_view.show_force_break(
            fatigue_score=event.fatigue_score
        ))
    
    def _handle_start_work(self):
        if not self._is_camera_running:
            self._start_camera()
        
        self._timer_service.start_work()
    
    def _handle_toggle_pause(self):
        current_state = self._timer_service.state
        
        if current_state == TimerState.PAUSED:
            self._timer_service.resume()
        else:
            self._timer_service.pause()
    
    def _handle_skip_phase(self):
        self._timer_service.skip_to_next_phase()
    
    def _handle_reset_timer(self):
        self._timer_service.reset()
        self._queue_task(UITaskFactory.update_timer(config.DEFAULT_WORK_MINUTES * 60))
        self._queue_task(UITaskFactory.update_state('idle', '#888888'))
        self._queue_task(UITaskFactory.update_pomodoro_count(0))
        self._queue_task(UITaskFactory.update_extension_count(0, config.MAX_EXTENSIONS))
    
    def _handle_toggle_camera(self):
        if self._is_camera_running:
            self._stop_camera()
        else:
            self._start_camera()
    
    def _start_camera(self):
        with self._lock:
            if self._is_camera_running:
                return
            
            try:
                if not self._face_service.initialize():
                    self._main_view.show_error_message(
                        "摄像头错误",
                        "无法开启摄像头！请检查摄像头连接。"
                    )
                    return
                
                self._stop_camera_flag = False
                self._is_camera_running = True
                self._queue_task(UITaskFactory.set_camera_button_text(True))
                
                self._camera_thread = threading.Thread(
                    target=self._camera_loop,
                    daemon=True
                )
                self._camera_thread.start()
                
                logger.info("摄像头线程已启动")
                
            except CameraInitializationError as e:
                logger.error(f"摄像头初始化失败: {e}")
                self._main_view.show_error_message(
                    "摄像头初始化失败",
                    str(e)
                )
            except Exception as e:
                logger.error(f"启动摄像头时发生错误: {e}")
                self._main_view.show_error_message(
                    "错误",
                    f"启动摄像头时发生错误: {e}"
                )
    
    def _stop_camera(self):
        with self._lock:
            if not self._is_camera_running:
                return
            
            self._stop_camera_flag = True
            
            if self._camera_thread and self._camera_thread.is_alive():
                self._camera_thread.join(timeout=2.0)
            
            self._face_service.release()
            self._is_camera_running = False
            self._queue_task(UITaskFactory.set_camera_button_text(False))
            self._queue_task(UITaskFactory.clear_video())
            self._queue_task(UITaskFactory.update_face_status(False))
            
            logger.info("摄像头已停止")
    
    def _camera_loop(self):
        consecutive_failures = 0
        max_failures = 30
        
        while not self._stop_camera_flag:
            try:
                if not self._face_service.is_camera_ready:
                    time.sleep(0.1)
                    continue
                
                ret, frame = self._face_service.read_frame()
                
                if not ret or frame is None:
                    consecutive_failures += 1
                    
                    if consecutive_failures >= max_failures:
                        logger.warning(
                            f"连续 {consecutive_failures} 次读取帧失败，尝试恢复..."
                        )
                        
                        if self._face_service.total_recovery_attempts < self._face_service.MAX_RECOVERY_ATTEMPTS:
                            success = self._face_service.try_recover()
                            if success:
                                consecutive_failures = 0
                            else:
                                logger.error("摄像头恢复失败")
                        else:
                            logger.error("已达到最大恢复尝试次数")
                            self._stop_camera_flag = True
                    
                    time.sleep(0.1)
                    continue
                
                consecutive_failures = 0
                
                result = self._face_service.analyze_frame(frame)
                
                if self._timer_service.state == TimerState.WORKING:
                    self._evaluate_focus(result)
                
                time.sleep(self.CAMERA_THREAD_SLEEP_MS / 1000.0)
                
            except Exception as e:
                logger.error(f"摄像头循环错误: {e}")
                consecutive_failures += 1
                time.sleep(0.5)
        
        logger.info("摄像头循环已结束")
    
    def _evaluate_focus(self, face_result: FaceAnalysisResult):
        self._focus_service.evaluate(
            face_detected=face_result.face_detected,
            eye_info=face_result.eye_info,
            mouth_info=face_result.mouth_info,
            emotion_info=face_result.emotion_info
        )
        
        stats = self._focus_service.get_statistics()
        
        if stats.get('is_in_flow', False):
            duration = stats.get('flow_duration_minutes', 0)
            self._queue_task(UITaskFactory.update_flow(True, duration))
    
    def _handle_close(self):
        logger.info("正在关闭应用程序...")
        
        self._stop_ui_updater()
        self._stop_camera()
        self._timer_service.stop()
        self._notification_view.close()
        self._event_queue.close()
        
        self._main_view.destroy()
        logger.info("应用程序已关闭")
    
    def run(self):
        self._start_ui_updater()
        logger.info("应用程序主循环开始")
        self._main_view.mainloop()
