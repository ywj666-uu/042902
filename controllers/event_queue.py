import queue
import threading
from typing import Dict, Any, Optional, Callable, List
from dataclasses import dataclass, field
from enum import Enum, auto
import logging

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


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
    
    def execute(self, view):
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
                handler(view)
            else:
                logger.warning(f"Unknown task type: {self.task_type}")
            
            if self.callback:
                self.callback()
                
        except Exception as e:
            logger.error(f"Error executing UI task {self.task_type}: {e}")
    
    def _handle_update_timer(self, view):
        remaining = self.data.get('remaining_seconds', 0)
        view.update_timer_display(remaining)
    
    def _handle_update_state(self, view):
        state = self.data.get('state', 'idle')
        color = self.data.get('color', '#ffffff')
        view.update_state_display(state, color)
    
    def _handle_update_focus(self, view):
        value = self.data.get('value', 0.0)
        view.update_focus_gauge(value)
    
    def _handle_update_fatigue(self, view):
        value = self.data.get('value', 0.0)
        view.update_fatigue_gauge(value)
    
    def _handle_update_flow(self, view):
        is_in_flow = self.data.get('is_in_flow', False)
        duration = self.data.get('duration_minutes', 0.0)
        view.update_flow_indicator(is_in_flow, duration)
    
    def _handle_update_yawn(self, view):
        count = self.data.get('count', 0)
        view.update_yawn_count(count)
    
    def _handle_update_frown(self, view):
        count = self.data.get('count', 0)
        view.update_frown_count(count)
    
    def _handle_update_extension(self, view):
        count = self.data.get('count', 0)
        max_count = self.data.get('max_count', 3)
        view.update_extension_count(count, max_count)
    
    def _handle_update_face_status(self, view):
        detected = self.data.get('detected', False)
        view.update_face_status(detected)
    
    def _handle_update_emotion(self, view):
        emotion = self.data.get('emotion', 'neutral')
        view.update_emotion_display(emotion)
    
    def _handle_update_video_frame(self, view):
        frame = self.data.get('frame')
        if frame is not None:
            view.update_video_frame(frame)
    
    def _handle_update_pomodoro(self, view):
        count = self.data.get('count', 0)
        view.update_pomodoro_count(count)
    
    def _handle_show_notification(self, view):
        pass
    
    def _handle_set_button_state(self, view):
        button = self.data.get('button', '')
        enabled = self.data.get('enabled', True)
        view.set_button_state(button, enabled)
    
    def _handle_set_camera_button(self, view):
        is_running = self.data.get('is_running', False)
        view.set_camera_button_text(is_running)
    
    def _handle_set_pause_button(self, view):
        is_paused = self.data.get('is_paused', False)
        view.set_pause_button_text(is_paused)
    
    def _handle_clear_video(self, view):
        view.clear_video_canvas()
    
    def _handle_show_error(self, view):
        title = self.data.get('title', '错误')
        message = self.data.get('message', '')
        view.show_error_message(title, message)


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
