import threading
import time
import logging
from typing import Callable, Dict, List, Optional, Any
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime

import config
from core.events import (
    EventType, RestrictionStartedEvent, RestrictionEndedEvent,
    RestrictionWarningEvent
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class RestrictionState(Enum):
    IDLE = "idle"
    WARNING = "warning"
    ACTIVE = "active"


@dataclass
class RestrictionStatus:
    state: RestrictionState = RestrictionState.IDLE
    current_fatigue: float = 0.0
    ignore_count: int = 0
    max_ignores: int = config.RESTRICTION_IGNORE_COUNT
    restriction_start_time: Optional[float] = None
    restriction_duration: int = config.RESTRICTION_DURATION_SECONDS
    is_restricting: bool = False


class RestrictionService:
    def __init__(self, enabled: bool = True):
        self._enabled = enabled and config.RESTRICTION_ENABLED
        self._lock = threading.RLock()
        
        self._status = RestrictionStatus()
        self._fatigue_threshold = config.RESTRICTION_FATIGUE_THRESHOLD
        self._max_ignores = config.RESTRICTION_IGNORE_COUNT
        self._restriction_duration = config.RESTRICTION_DURATION_SECONDS
        
        self._restriction_thread: Optional[threading.Thread] = None
        self._stop_restriction_flag = False
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        
        self._pynput_available = False
        self._mouse_listener = None
        self._mouse_controller = None
        
        try:
            from pynput import mouse
            self._mouse_controller = mouse.Controller()
            self._pynput_available = True
            logger.info("Pynput 库已加载，鼠标限制功能可用")
        except ImportError:
            logger.warning("Pynput 库未安装，鼠标锁定功能将不可用。运行: pip install pynput")
            self._pynput_available = False
        
        logger.info(f"RestrictionService 初始化完成 (enabled={self._enabled})")
    
    def add_event_listener(self, event_type: EventType, callback: Callable):
        with self._lock:
            if event_type not in self._event_listeners:
                self._event_listeners[event_type] = []
            self._event_listeners[event_type].append(callback)
    
    def _emit_event(self, event):
        event_type = event.event_type
        listeners = self._event_listeners.get(event_type, [])
        
        for callback in listeners:
            try:
                callback(event)
            except Exception as e:
                logger.error(f"事件监听器错误 {event_type}: {e}")
    
    def update_fatigue(self, fatigue_score: float) -> bool:
        if not self._enabled:
            return False
        
        with self._lock:
            self._status.current_fatigue = fatigue_score
            
            if self._status.is_restricting:
                return True
            
            if fatigue_score >= self._fatigue_threshold:
                if self._status.ignore_count < self._max_ignores:
                    self._status.ignore_count += 1
                    remaining = self._max_ignores - self._status.ignore_count
                    
                    logger.warning(
                        f"检测到高疲劳 ({fatigue_score:.2f})，"
                        f"剩余忽略次数: {remaining}"
                    )
                    
                    self._emit_event(RestrictionWarningEvent(
                        warning_level=self._status.ignore_count,
                        fatigue_score=fatigue_score,
                        remaining_ignores=remaining
                    ))
                    return False
                else:
                    logger.critical(
                        f"已达到最大忽略次数 ({self._max_ignores})，"
                        f"启动强制休息机制。疲劳值: {fatigue_score:.2f}"
                    )
                    self._start_restriction(fatigue_score)
                    return True
        
        return False
    
    def _start_restriction(self, fatigue_score: float):
        with self._lock:
            if self._status.is_restricting:
                return
            
            self._status.state = RestrictionState.ACTIVE
            self._status.is_restricting = True
            self._status.restriction_start_time = time.time()
            self._stop_restriction_flag = False
        
        self._emit_event(RestrictionStartedEvent(
            reason="high_fatigue",
            duration_seconds=self._restriction_duration,
            fatigue_score=fatigue_score,
            ignore_count=self._status.ignore_count
        ))
        
        self._restriction_thread = threading.Thread(
            target=self._restriction_loop,
            daemon=True
        )
        self._restriction_thread.start()
        
        logger.info("强制休息线程已启动")
    
    def _restriction_loop(self):
        start_time = time.time()
        end_time = start_time + self._restriction_duration
        
        locked_position = None
        if self._pynput_available and self._mouse_controller:
            try:
                locked_position = self._mouse_controller.position
                logger.info(f"鼠标位置已锁定: {locked_position}")
            except Exception as e:
                logger.error(f"获取鼠标位置失败: {e}")
        
        while time.time() < end_time and not self._stop_restriction_flag:
            if self._pynput_available and self._mouse_controller and locked_position:
                try:
                    self._mouse_controller.position = locked_position
                except Exception as e:
                    logger.debug(f"重置鼠标位置失败: {e}")
            
            remaining = int(end_time - time.time())
            if remaining % 5 == 0:
                logger.debug(f"强制休息剩余: {remaining}秒")
            
            time.sleep(0.05)
        
        with self._lock:
            self._status.is_restricting = False
            self._status.state = RestrictionState.IDLE
            self._status.ignore_count = 0
            self._status.restriction_start_time = None
        
        actual_duration = int(time.time() - start_time)
        self._emit_event(RestrictionEndedEvent(
            reason="timeout" if not self._stop_restriction_flag else "cancelled",
            duration_seconds=actual_duration
        ))
        
        logger.info(f"强制休息已结束，持续 {actual_duration} 秒")
    
    def stop_restriction(self):
        with self._lock:
            if not self._status.is_restricting:
                return
            
            self._stop_restriction_flag = True
        
        if self._restriction_thread and self._restriction_thread.is_alive():
            self._restriction_thread.join(timeout=2.0)
        
        logger.info("强制休息已被手动停止")
    
    def reset_ignore_count(self):
        with self._lock:
            self._status.ignore_count = 0
            logger.info("忽略计数器已重置")
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            remaining = 0
            if self._status.restriction_start_time and self._status.is_restricting:
                elapsed = time.time() - self._status.restriction_start_time
                remaining = max(0, self._restriction_duration - int(elapsed))
            
            return {
                'enabled': self._enabled,
                'state': self._status.state.value,
                'current_fatigue': round(self._status.current_fatigue, 2),
                'ignore_count': self._status.ignore_count,
                'max_ignores': self._max_ignores,
                'is_restricting': self._status.is_restricting,
                'remaining_seconds': remaining,
                'pynput_available': self._pynput_available
            }
    
    @property
    def is_restricting(self) -> bool:
        with self._lock:
            return self._status.is_restricting
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    def apply_overlay_mask(self, frame) -> bool:
        if not self._status.is_restricting:
            return False
        
        try:
            import cv2
            import numpy as np
            
            h, w = frame.shape[:2]
            
            overlay = np.full((h, w, 3), config.RESTRICTION_MASK_COLOR, dtype=np.uint8)
            
            alpha = config.RESTRICTION_MASK_ALPHA
            cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)
            
            remaining = 0
            if self._status.restriction_start_time:
                elapsed = time.time() - self._status.restriction_start_time
                remaining = max(0, self._restriction_duration - int(elapsed))
            
            text = f"强制休息中 - {remaining}秒"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 1.2
            thickness = 3
            
            text_size = cv2.getTextSize(text, font, font_scale, thickness)[0]
            text_x = (w - text_size[0]) // 2
            text_y = (h + text_size[1]) // 2
            
            cv2.putText(frame, text, (text_x, text_y), font, font_scale,
                       (255, 255, 255), thickness, cv2.LINE_AA)
            
            sub_text = "请休息眼睛，放松一下"
            sub_scale = 0.8
            sub_thickness = 2
            sub_size = cv2.getTextSize(sub_text, font, sub_scale, sub_thickness)[0]
            sub_x = (w - sub_size[0]) // 2
            sub_y = text_y + 40
            
            cv2.putText(frame, sub_text, (sub_x, sub_y), font, sub_scale,
                       (200, 200, 200), sub_thickness, cv2.LINE_AA)
            
            return True
            
        except Exception as e:
            logger.error(f"应用遮罩层失败: {e}")
            return False
