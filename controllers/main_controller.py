import threading
import time
import logging
from typing import Optional, Dict, Any
from dataclasses import dataclass

import config
from services.face_service import FaceService, FaceAnalysisResult
from services.focus_service import FocusService, FocusEvaluationResult
from services.timer_service import TimerService, TimerState
from services.restriction_service import RestrictionService
from services.data_store_service import DataStoreService
from services.review_service import ReviewService
from services.sync_service import SyncService
from services.achievement_service import AchievementService
from views.main_view import MainView
from views.notification_view import NotificationView, NotificationType
from controllers.event_queue import EventQueue, UITask, UITaskFactory
from core.events import (
    EventType, FaceDetectedEvent, FaceLostEvent,
    FocusUpdateEvent, FatigueUpdateEvent, FlowStateEvent,
    TimerTickEvent, TimerStateChangedEvent, WorkFinishedEvent,
    BreakFinishedEvent, ExtensionEvent, ForceBreakEvent,
    CameraErrorEvent, CameraRecoveredEvent,
    RestrictionStartedEvent, RestrictionEndedEvent, RestrictionWarningEvent,
    SessionSavedEvent, ReviewGeneratedEvent,
    SyncClientConnectedEvent, SyncClientDisconnectedEvent, SyncStateSyncedEvent,
    AchievementUnlockedEvent, AchievementNFTMintedEvent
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
                 notification_view: NotificationView,
                 restriction_service: Optional[RestrictionService] = None,
                 data_store_service: Optional[DataStoreService] = None,
                 review_service: Optional[ReviewService] = None,
                 sync_service: Optional[SyncService] = None,
                 achievement_service: Optional[AchievementService] = None):
        
        self._face_service = face_service
        self._focus_service = focus_service
        self._timer_service = timer_service
        self._main_view = main_view
        self._notification_view = notification_view
        
        self._restriction_service = restriction_service
        self._data_store_service = data_store_service
        self._review_service = review_service
        self._sync_service = sync_service
        self._achievement_service = achievement_service
        
        self._event_queue = EventQueue(maxsize=200)
        self._ui_update_task: Optional[str] = None
        
        self._camera_thread: Optional[threading.Thread] = None
        self._stop_camera_flag = False
        self._is_camera_running = False
        
        self._lock = threading.RLock()
        
        self._last_emotion: str = 'neutral'
        self._last_face_detected: bool = False
        
        self._last_data_record_time: float = 0
        
        self._setup_dependencies()
        self._setup_event_listeners()
        self._setup_view_callbacks()
        self._setup_new_services()
        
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
    
    def _setup_new_services(self):
        if self._restriction_service:
            self._restriction_service.add_event_listener(
                EventType.RESTRICTION_STARTED, self._on_restriction_started
            )
            self._restriction_service.add_event_listener(
                EventType.RESTRICTION_ENDED, self._on_restriction_ended
            )
            self._restriction_service.add_event_listener(
                EventType.RESTRICTION_WARNING, self._on_restriction_warning
            )
            logger.info("RestrictionService 事件监听器已设置")
        
        if self._data_store_service:
            self._data_store_service.add_event_listener(
                EventType.SESSION_SAVED, self._on_session_saved
            )
            logger.info("DataStoreService 事件监听器已设置")
        
        if self._review_service:
            self._review_service.add_event_listener(
                EventType.REVIEW_GENERATED, self._on_review_generated
            )
            logger.info("ReviewService 事件监听器已设置")
        
        if self._sync_service:
            self._sync_service.add_event_listener(
                EventType.SYNC_CLIENT_CONNECTED, self._on_sync_client_connected
            )
            self._sync_service.add_event_listener(
                EventType.SYNC_CLIENT_DISCONNECTED, self._on_sync_client_disconnected
            )
            logger.info("SyncService 事件监听器已设置")
        
        if self._achievement_service:
            self._achievement_service.add_event_listener(
                EventType.ACHIEVEMENT_UNLOCKED, self._on_achievement_unlocked
            )
            self._achievement_service.add_event_listener(
                EventType.ACHIEVEMENT_NFT_MINTED, self._on_achievement_nft_minted
            )
            logger.info("AchievementService 事件监听器已设置")
    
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
                task.execute(self._main_view, self._notification_view)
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
            frame_copy = event.frame.copy()
            
            if self._restriction_service and self._restriction_service.is_restricting:
                self._restriction_service.apply_overlay_mask(frame_copy)
            
            self._queue_task(UITaskFactory.update_video_frame(frame_copy))
    
    def _on_face_lost(self, event: FaceLostEvent):
        self._last_face_detected = False
        self._queue_task(UITaskFactory.update_face_status(False))
    
    def _on_camera_error(self, event: CameraErrorEvent):
        logger.warning(f"Camera error: {event.error_message}")
        
        self._queue_task(UITaskFactory.show_camera_error(
            error_message=event.error_message,
            recoverable=event.recoverable
        ))
    
    def _on_camera_recovered(self, event: CameraRecoveredEvent):
        logger.info(f"Camera recovered after {event.recovery_attempts} attempts")
        
        self._queue_task(UITaskFactory.show_camera_recovered(
            recovery_attempts=event.recovery_attempts
        ))
    
    def _on_focus_update(self, event: FocusUpdateEvent):
        self._queue_task(UITaskFactory.update_focus(event.focus_score))
        self._record_data_if_needed()
        self._update_sync_state()
    
    def _on_fatigue_update(self, event: FatigueUpdateEvent):
        self._queue_task(UITaskFactory.update_fatigue(event.fatigue_score))
        self._queue_task(UITaskFactory.update_yawn_count(event.yawn_count))
        self._queue_task(UITaskFactory.update_frown_count(event.frown_count))
        
        if self._restriction_service and self._timer_service.state == TimerState.WORKING:
            self._restriction_service.update_fatigue(event.fatigue_score)
        
        self._record_data_if_needed()
        self._update_sync_state()
    
    def _on_flow_state_changed(self, event: FlowStateEvent):
        duration_minutes = event.flow_duration_seconds / 60
        self._queue_task(UITaskFactory.update_flow(event.is_in_flow, duration_minutes))
        
        if self._sync_service:
            self._sync_service.notify_flow_state(event.is_in_flow)
        
        self._update_sync_state()
    
    def _on_timer_tick(self, event: TimerTickEvent):
        self._queue_task(UITaskFactory.update_timer(event.remaining_seconds))
        
        timer_status = self._timer_service.get_status()
        self._queue_task(UITaskFactory.update_extension_count(
            timer_status.extension_count,
            timer_status.max_extensions
        ))
        
        self._update_sync_state()
    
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
        
        self._update_sync_state()
    
    def _on_work_finished(self, event: WorkFinishedEvent):
        self._queue_task(UITaskFactory.update_pomodoro_count(event.completed_count))
        
        self._queue_task(UITaskFactory.show_work_finished(
            completed_count=event.completed_count,
            is_long_break=event.is_long_break_next
        ))
        
        self._check_achievements()
    
    def _on_break_finished(self, event: BreakFinishedEvent):
        self._queue_task(UITaskFactory.show_break_finished())
    
    def _on_extension_applied(self, event: ExtensionEvent):
        self._queue_task(UITaskFactory.update_extension_count(
            event.extension_count,
            event.max_extensions
        ))
        
        self._queue_task(UITaskFactory.show_extension(
            minutes_added=event.minutes_added,
            extension_count=event.extension_count,
            max_extensions=event.max_extensions
        ))
    
    def _on_force_break_triggered(self, event: ForceBreakEvent):
        self._queue_task(UITaskFactory.show_force_break(
            fatigue_score=event.fatigue_score
        ))
    
    def _on_restriction_started(self, event: RestrictionStartedEvent):
        logger.warning(
            f"强制休息已启动: 持续 {event.duration_seconds}秒, "
            f"疲劳值: {event.fatigue_score:.2f}"
        )
        
        self._queue_task(UITaskFactory.show_error(
            "强制休息",
            f"由于连续忽略疲劳提醒，系统已启动强制休息。\n"
            f"请休息 {event.duration_seconds} 秒后再继续工作。"
        ))
    
    def _on_restriction_ended(self, event: RestrictionEndedEvent):
        logger.info(f"强制休息已结束，持续 {event.duration_seconds} 秒")
        
        self._queue_task(UITaskFactory.show_notification(
            "休息结束",
            "强制休息已结束，您可以继续工作了。"
        ))
    
    def _on_restriction_warning(self, event: RestrictionWarningEvent):
        logger.warning(
            f"疲劳警告 (等级 {event.warning_level}): "
            f"疲劳值 {event.fatigue_score:.2f}, "
            f"剩余忽略次数: {event.remaining_ignores}"
        )
        
        warning_msg = (
            f"检测到您处于高疲劳状态！\n"
            f"剩余忽略次数: {event.remaining_ignores}\n"
            f"建议立即休息，否则将启动强制休息。"
        )
        
        self._queue_task(UITaskFactory.show_error("疲劳警告", warning_msg))
    
    def _on_session_saved(self, event: SessionSavedEvent):
        logger.info(
            f"会话已保存: {event.session_id}, "
            f"时长: {event.duration_minutes:.1f}分钟, "
            f"平均专注度: {event.avg_focus:.2f}"
        )
    
    def _on_review_generated(self, event: ReviewGeneratedEvent):
        logger.info(f"复盘报告已生成: {event.review_date}")
        
        self._queue_task(UITaskFactory.show_notification(
            "每日复盘已生成",
            f"您的每日专注复盘报告已就绪，生产力评分: {event.productivity_score:.0%}"
        ))
    
    def _on_sync_client_connected(self, event: SyncClientConnectedEvent):
        logger.info(f"客户端已连接: {event.client_id} ({event.client_type})")
        
        self._queue_task(UITaskFactory.show_notification(
            "设备已同步",
            f"{event.client_type} 设备已连接，专注状态将实时同步"
        ))
    
    def _on_sync_client_disconnecteded(self, event: SyncClientDisconnectedEvent):
        logger.info(f"客户端已断开: {event.client_id}")
    
    def _on_achievement_unlocked(self, event: AchievementUnlockedEvent):
        logger.info(
            f"成就已解锁: {event.achievement_name} "
            f"({event.achievement_rarity})"
        )
        
        self._queue_task(UITaskFactory.show_notification(
            "🎉 成就解锁！",
            f"{event.achievement_name}\n{event.achievement_description}"
        ))
    
    def _on_achievement_nft_minted(self, event: AchievementNFTMintedEvent):
        logger.info(
            f"NFT已铸造: {event.nft_id}, "
            f"哈希: {event.token_hash[:16]}..."
        )
    
    def _record_data_if_needed(self):
        if not self._data_store_service or not self._data_store_service.has_active_session:
            return
        
        current_time = time.time()
        if current_time - self._last_data_record_time < config.SESSION_DATA_INTERVAL_SECONDS:
            return
        
        self._last_data_record_time = current_time
        
        self._data_store_service.record_data_point(
            focus_score=self._focus_service.current_focus_score,
            fatigue_score=self._focus_service.current_fatigue_score,
            is_in_flow=self._focus_service.is_in_flow,
            yawn_count=self._focus_service.total_yawns,
            frown_count=self._focus_service.total_frowns
        )
    
    def _update_sync_state(self):
        if not self._sync_service or not self._sync_service.is_running:
            return
        
        timer_status = self._timer_service.get_status()
        
        self._sync_service.update_state(
            timer_state=timer_status.state.value,
            remaining_seconds=timer_status.remaining_seconds,
            focus_score=self._focus_service.current_focus_score,
            fatigue_score=self._focus_service.current_fatigue_score,
            is_in_flow=self._focus_service.is_in_flow,
            is_camera_running=self._is_camera_running,
            pomodoros_completed=timer_status.completed_pomodoros,
            yawn_count=self._focus_service.total_yawns,
            frown_count=self._focus_service.total_frowns
        )
    
    def _check_achievements(self):
        if not self._achievement_service:
            return
        
        timer_status = self._timer_service.get_status()
        
        session_data = {
            'session_id': '',
            'duration_minutes': 0,
            'avg_focus': self._focus_service.get_average_focus(),
            'avg_fatigue': self._focus_service.get_average_fatigue(),
            'flow_duration_minutes': self._focus_service.get_flow_duration_seconds() / 60.0,
            'total_yawns': self._focus_service.total_yawns,
            'total_frowns': self._focus_service.total_frowns,
            'pomodoros_completed': timer_status.completed_pomodoros,
            'extensions_used': timer_status.extension_count,
            'force_breaks': timer_status.force_break_count
        }
        
        daily_data = self._data_store_service.get_daily_record() if self._data_store_service else None
        
        unlocked = self._achievement_service.check_and_unlock(session_data, daily_data)
        
        if unlocked:
            logger.info(f"已解锁 {len(unlocked)} 个成就")
    
    def _handle_start_work(self):
        if not self._is_camera_running:
            self._start_camera()
        
        if self._data_store_service:
            self._data_store_service.start_session()
            logger.info("数据记录会话已开始")
        
        if self._restriction_service:
            self._restriction_service.reset_ignore_count()
        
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
        if self._data_store_service and self._data_store_service.has_active_session:
            timer_status = self._timer_service.get_status()
            self._data_store_service.end_session(
                pomodoros_completed=timer_status.completed_pomodoros,
                extensions_used=timer_status.extension_count,
                force_breaks=timer_status.force_break_count
            )
            self._check_achievements()
        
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
                    self._queue_task(UITaskFactory.show_error(
                        "摄像头错误",
                        "无法开启摄像头！请检查摄像头连接。"
                    ))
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
                self._queue_task(UITaskFactory.show_error(
                    "摄像头初始化失败",
                    str(e)
                ))
            except Exception as e:
                logger.error(f"启动摄像头时发生错误: {e}")
                self._queue_task(UITaskFactory.show_error(
                    "错误",
                    f"启动摄像头时发生错误: {e}"
                ))
    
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
        while not self._stop_camera_flag:
            try:
                if not self._face_service.is_camera_ready:
                    time.sleep(0.1)
                    continue
                
                ret, frame = self._face_service.read_frame()
                
                if not ret or frame is None:
                    time.sleep(0.1)
                    continue
                
                result = self._face_service.analyze_frame(frame)
                
                if self._timer_service.state == TimerState.WORKING:
                    self._evaluate_focus(result)
                
                time.sleep(self.CAMERA_THREAD_SLEEP_MS / 1000.0)
                
            except CameraDisconnectedError:
                logger.error("摄像头连接已断开，无法恢复")
                self._queue_task(UITaskFactory.show_camera_error(
                    error_message="摄像头连接已断开，无法自动恢复。请检查摄像头后重新启动。",
                    recoverable=False
                ))
                
                with self._lock:
                    self._stop_camera_flag = True
                    self._is_camera_running = False
                
                self._queue_task(UITaskFactory.set_camera_button_text(False))
                self._queue_task(UITaskFactory.clear_video())
                self._queue_task(UITaskFactory.update_face_status(False))
                
                break
                
            except Exception as e:
                logger.error(f"摄像头循环错误: {e}")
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
        
        if self._data_store_service and self._data_store_service.has_active_session:
            timer_status = self._timer_service.get_status()
            self._data_store_service.end_session(
                pomodoros_completed=timer_status.completed_pomodoros,
                extensions_used=timer_status.extension_count,
                force_breaks=timer_status.force_break_count
            )
            self._check_achievements()
        
        if self._sync_service and self._sync_service.is_running:
            self._sync_service.stop()
        
        self._notification_view.close()
        self._event_queue.close()
        
        self._main_view.destroy()
        logger.info("应用程序已关闭")
    
    def run(self):
        self._start_ui_updater()
        
        if self._sync_service and self._sync_service.is_ready():
            self._sync_service.start()
            logger.info(f"WebSocket 同步服务已启动，端口: {config.SYNC_WEBSOCKET_PORT}")
        
        logger.info("应用程序主循环开始")
        self._main_view.mainloop()
