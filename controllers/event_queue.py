import queue
import threading
from typing import Dict, Any, Optional, Callable, List, Tuple
from dataclasses import dataclass, field
from enum import Enum, auto
import logging

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class NotificationType(Enum):
    CAMERA_ERROR = auto()
    CAMERA_RECOVERED = auto()
    WORK_FINISHED = auto()
    BREAK_FINISHED = auto()
    EXTENSION = auto()
    FORCE_BREAK = auto()


class UITaskType(Enum):
    UPDATE_TIMER = auto()
    UPDATE_STATE = auto()
    UPDATE_FOCUS = auto()
    UPDATE_FATIGUE = auto()
    UPDATE_FLOW = auto()
    UPDATE_YAWN = auto()
    UPDATE_FROWN = auto()
    UPDATE_EXTENSION = auto()
    UPDATE_FACE_STATUS = auto()
    UPDATE_EMOTION = auto()
    UPDATE_VIDEO_FRAME = auto()
    UPDATE_POMODORO_COUNT = auto()
    SHOW_NOTIFICATION = auto()
    SET_BUTTON_STATE = auto()
    SET_CAMERA_BUTTON_TEXT = auto()
    SET_PAUSE_BUTTON_TEXT = auto()
    CLEAR_VIDEO = auto()
    SHOW_ERROR = auto()


@dataclass
class UITask:
    task_type: UITaskType
    data: Dict[str, Any] = field(default_factory=dict)
    callback: Optional[Callable] = None
    
    def execute(self, main_view, notification_view=None):
        try:
            handlers = {
                UITaskType.UPDATE_TIMER: self._handle_update_timer,
                UITaskType.UPDATE_STATE: self._handle_update_state,
                UITaskType.UPDATE_FOCUS: self._handle_update_focus,
                UITaskType.UPDATE_FATIGUE: self._handle_update_fatigue,
                UITaskType.UPDATE_FLOW: self._handle_update_flow,
                UITaskType.UPDATE_YAWN: self._handle_update_yawn,
                UITaskType.UPDATE_FROWN: self._handle_update_frown,
                UITaskType.UPDATE_EXTENSION: self._handle_update_extension,
                UITaskType.UPDATE_FACE_STATUS: self._handle_update_face_status,
                UITaskType.UPDATE_EMOTION: self._handle_update_emotion,
                UITaskType.UPDATE_VIDEO_FRAME: self._handle_update_video_frame,
                UITaskType.UPDATE_POMODORO_COUNT: self._handle_update_pomodoro,
                UITaskType.SHOW_NOTIFICATION: self._handle_show_notification,
                UITaskType.SET_BUTTON_STATE: self._handle_set_button_state,
                UITaskType.SET_CAMERA_BUTTON_TEXT: self._handle_set_camera_button,
                UITaskType.SET_PAUSE_BUTTON_TEXT: self._handle_set_pause_button,
                UITaskType.CLEAR_VIDEO: self._handle_clear_video,
                UITaskType.SHOW_ERROR: self._handle_show_error,
            }
            
            handler = handlers.get(self.task_type)
            if handler:
                handler(main_view, notification_view)
            else:
                logger.warning(f"Unknown task type: {self.task_type}")
            
            if self.callback:
                self.callback()
                
        except Exception as e:
            logger.error(f"Error executing UI task {self.task_type}: {e}")
    
    def _handle_update_timer(self, main_view, notification_view):
        remaining = self.data.get('remaining_seconds', 0)
        main_view.update_timer_display(remaining)
    
    def _handle_update_state(self, main_view, notification_view):
        state = self.data.get('state', 'idle')
        color = self.data.get('color', '#ffffff')
        main_view.update_state_display(state, color)
    
    def _handle_update_focus(self, main_view, notification_view):
        value = self.data.get('value', 0.0)
        main_view.update_focus_gauge(value)
    
    def _handle_update_fatigue(self, main_view, notification_view):
        value = self.data.get('value', 0.0)
        main_view.update_fatigue_gauge(value)
    
    def _handle_update_flow(self, main_view, notification_view):
        is_in_flow = self.data.get('is_in_flow', False)
        duration = self.data.get('duration_minutes', 0.0)
        main_view.update_flow_indicator(is_in_flow, duration)
    
    def _handle_update_yawn(self, main_view, notification_view):
        count = self.data.get('count', 0)
        main_view.update_yawn_count(count)
    
    def _handle_update_frown(self, main_view, notification_view):
        count = self.data.get('count', 0)
        main_view.update_frown_count(count)
    
    def _handle_update_extension(self, main_view, notification_view):
        count = self.data.get('count', 0)
        max_count = self.data.get('max_count', 3)
        main_view.update_extension_count(count, max_count)
    
    def _handle_update_face_status(self, main_view, notification_view):
        detected = self.data.get('detected', False)
        main_view.update_face_status(detected)
    
    def _handle_update_emotion(self, main_view, notification_view):
        emotion = self.data.get('emotion', 'neutral')
        main_view.update_emotion_display(emotion)
    
    def _handle_update_video_frame(self, main_view, notification_view):
        frame = self.data.get('frame')
        if frame is not None:
            main_view.update_video_frame(frame)
    
    def _handle_update_pomodoro(self, main_view, notification_view):
        count = self.data.get('count', 0)
        main_view.update_pomodoro_count(count)
    
    def _handle_show_notification(self, main_view, notification_view):
        if notification_view is None:
            logger.warning("Notification view is None, cannot show notification")
            return
        
        notif_type = self.data.get('notification_type')
        
        if notif_type == NotificationType.CAMERA_ERROR:
            error_message = self.data.get('error_message', '')
            recoverable = self.data.get('recoverable', True)
            notification_view.show_camera_error(
                error_message=error_message,
                recoverable=recoverable
            )
        
        elif notif_type == NotificationType.CAMERA_RECOVERED:
            recovery_attempts = self.data.get('recovery_attempts', 0)
            notification_view.show_camera_recovered(
                recovery_attempts=recovery_attempts
            )
        
        elif notif_type == NotificationType.WORK_FINISHED:
            completed_count = self.data.get('completed_count', 0)
            is_long_break = self.data.get('is_long_break', False)
            notification_view.show_work_finished(
                completed_count=completed_count,
                is_long_break=is_long_break
            )
        
        elif notif_type == NotificationType.BREAK_FINISHED:
            notification_view.show_break_finished()
        
        elif notif_type == NotificationType.EXTENSION:
            minutes_added = self.data.get('minutes_added', 0)
            extension_count = self.data.get('extension_count', 0)
            max_extensions = self.data.get('max_extensions', 3)
            notification_view.show_extension(
                minutes_added=minutes_added,
                extension_count=extension_count,
                max_extensions=max_extensions
            )
        
        elif notif_type == NotificationType.FORCE_BREAK:
            fatigue_score = self.data.get('fatigue_score', 0.0)
            notification_view.show_force_break(
                fatigue_score=fatigue_score
            )
    
    def _handle_set_button_state(self, main_view, notification_view):
        button = self.data.get('button', '')
        enabled = self.data.get('enabled', True)
        main_view.set_button_state(button, enabled)
    
    def _handle_set_camera_button(self, main_view, notification_view):
        is_running = self.data.get('is_running', False)
        main_view.set_camera_button_text(is_running)
    
    def _handle_set_pause_button(self, main_view, notification_view):
        is_paused = self.data.get('is_paused', False)
        main_view.set_pause_button_text(is_paused)
    
    def _handle_clear_video(self, main_view, notification_view):
        main_view.clear_video_canvas()
    
    def _handle_show_error(self, main_view, notification_view):
        title = self.data.get('title', '错误')
        message = self.data.get('message', '')
        main_view.show_error_message(title, message)


class EventQueue:
    def __init__(self, maxsize: int = 100):
        self._queue: queue.Queue[UITask] = queue.Queue(maxsize=maxsize)
        self._lock = threading.RLock()
        self._closed = False
    
    def put(self, task: UITask, block: bool = True, timeout: float = 1.0) -> bool:
        if self._closed:
            return False
        
        try:
            self._queue.put(task, block=block, timeout=timeout)
            return True
        except queue.Full:
            logger.warning("Event queue is full, dropping task")
            return False
        except Exception as e:
            logger.error(f"Error putting task to queue: {e}")
            return False
    
    def get(self, block: bool = False, timeout: float = 0.1) -> Optional[UITask]:
        if self._closed:
            return None
        
        try:
            return self._queue.get(block=block, timeout=timeout)
        except queue.Empty:
            return None
        except Exception as e:
            logger.error(f"Error getting task from queue: {e}")
            return None
    
    def get_all(self) -> List[UITask]:
        tasks = []
        while True:
            task = self.get(block=False)
            if task is None:
                break
            tasks.append(task)
        return tasks
    
    def qsize(self) -> int:
        return self._queue.qsize()
    
    def is_empty(self) -> bool:
        return self._queue.empty()
    
    def close(self):
        with self._lock:
            self._closed = True
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
        logger.info("Event queue closed")
    
    @property
    def is_closed(self) -> bool:
        return self._closed


class UITaskFactory:
    @staticmethod
    def update_timer(remaining_seconds: int) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_TIMER,
            data={'remaining_seconds': remaining_seconds}
        )
    
    @staticmethod
    def update_state(state: str, color: str = '#ffffff') -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_STATE,
            data={'state': state, 'color': color}
        )
    
    @staticmethod
    def update_focus(value: float) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_FOCUS,
            data={'value': value}
        )
    
    @staticmethod
    def update_fatigue(value: float) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_FATIGUE,
            data={'value': value}
        )
    
    @staticmethod
    def update_flow(is_in_flow: bool, duration_minutes: float = 0.0) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_FLOW,
            data={'is_in_flow': is_in_flow, 'duration_minutes': duration_minutes}
        )
    
    @staticmethod
    def update_yawn_count(count: int) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_YAWN,
            data={'count': count}
        )
    
    @staticmethod
    def update_frown_count(count: int) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_FROWN,
            data={'count': count}
        )
    
    @staticmethod
    def update_extension_count(count: int, max_count: int = 3) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_EXTENSION,
            data={'count': count, 'max_count': max_count}
        )
    
    @staticmethod
    def update_face_status(detected: bool) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_FACE_STATUS,
            data={'detected': detected}
        )
    
    @staticmethod
    def update_emotion(emotion: str) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_EMOTION,
            data={'emotion': emotion}
        )
    
    @staticmethod
    def update_video_frame(frame) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_VIDEO_FRAME,
            data={'frame': frame}
        )
    
    @staticmethod
    def update_pomodoro_count(count: int) -> UITask:
        return UITask(
            task_type=UITaskType.UPDATE_POMODORO_COUNT,
            data={'count': count}
        )
    
    @staticmethod
    def set_button_state(button: str, enabled: bool) -> UITask:
        return UITask(
            task_type=UITaskType.SET_BUTTON_STATE,
            data={'button': button, 'enabled': enabled}
        )
    
    @staticmethod
    def set_camera_button_text(is_running: bool) -> UITask:
        return UITask(
            task_type=UITaskType.SET_CAMERA_BUTTON_TEXT,
            data={'is_running': is_running}
        )
    
    @staticmethod
    def set_pause_button_text(is_paused: bool) -> UITask:
        return UITask(
            task_type=UITaskType.SET_PAUSE_BUTTON_TEXT,
            data={'is_paused': is_paused}
        )
    
    @staticmethod
    def clear_video() -> UITask:
        return UITask(task_type=UITaskType.CLEAR_VIDEO)
    
    @staticmethod
    def show_error(title: str, message: str) -> UITask:
        return UITask(
            task_type=UITaskType.SHOW_ERROR,
            data={'title': title, 'message': message}
        )
    
    @staticmethod
    def show_camera_error(error_message: str, recoverable: bool = True) -> UITask:
        return UITask(
            task_type=UITaskType.SHOW_NOTIFICATION,
            data={
                'notification_type': NotificationType.CAMERA_ERROR,
                'error_message': error_message,
                'recoverable': recoverable
            }
        )
    
    @staticmethod
    def show_camera_recovered(recovery_attempts: int) -> UITask:
        return UITask(
            task_type=UITaskType.SHOW_NOTIFICATION,
            data={
                'notification_type': NotificationType.CAMERA_RECOVERED,
                'recovery_attempts': recovery_attempts
            }
        )
    
    @staticmethod
    def show_work_finished(completed_count: int, is_long_break: bool = False) -> UITask:
        return UITask(
            task_type=UITaskType.SHOW_NOTIFICATION,
            data={
                'notification_type': NotificationType.WORK_FINISHED,
                'completed_count': completed_count,
                'is_long_break': is_long_break
            }
        )
    
    @staticmethod
    def show_break_finished() -> UITask:
        return UITask(
            task_type=UITaskType.SHOW_NOTIFICATION,
            data={
                'notification_type': NotificationType.BREAK_FINISHED
            }
        )
    
    @staticmethod
    def show_extension(minutes_added: int, extension_count: int, max_extensions: int = 3) -> UITask:
        return UITask(
            task_type=UITaskType.SHOW_NOTIFICATION,
            data={
                'notification_type': NotificationType.EXTENSION,
                'minutes_added': minutes_added,
                'extension_count': extension_count,
                'max_extensions': max_extensions
            }
        )
    
    @staticmethod
    def show_force_break(fatigue_score: float) -> UITask:
        return UITask(
            task_type=UITaskType.SHOW_NOTIFICATION,
            data={
                'notification_type': NotificationType.FORCE_BREAK,
                'fatigue_score': fatigue_score
            }
        )
