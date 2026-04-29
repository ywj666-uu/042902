import time
import threading
from typing import Callable, Dict, Optional, List
from enum import Enum
import logging
from dataclasses import dataclass, field

import config
from core.events import (
    EventType, TimerTickEvent, TimerStateChangedEvent,
    WorkFinishedEvent, BreakFinishedEvent, ExtensionEvent,
    ForceBreakEvent
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class TimerState(Enum):
    IDLE = "idle"
    WORKING = "working"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"
    PAUSED = "paused"
    FINISHED = "finished"


@dataclass
class TimerStatus:
    state: TimerState = TimerState.IDLE
    remaining_seconds: int = 0
    total_seconds: int = 0
    completed_pomodoros: int = 0
    extension_count: int = 0
    force_break_count: int = 0
    max_extensions: int = config.MAX_EXTENSIONS
    
    @property
    def remaining_time_str(self) -> str:
        minutes, seconds = divmod(self.remaining_seconds, 60)
        return f"{minutes:02d}:{seconds:02d}"


class TimerService:
    def __init__(self):
        self._state = TimerState.IDLE
        self._previous_active_state: Optional[TimerState] = None
        
        self.work_minutes = config.DEFAULT_WORK_MINUTES
        self.short_break_minutes = config.DEFAULT_BREAK_MINUTES
        self.long_break_minutes = config.DEFAULT_LONG_BREAK_MINUTES
        self.pomodoros_before_long_break = config.POMODOROS_BEFORE_LONG_BREAK
        
        self._total_seconds = 0
        self._remaining_seconds = 0
        self._start_time: Optional[float] = None
        self._paused_elapsed: int = 0
        
        self._completed_pomodoros = 0
        self._extension_count = 0
        self._force_break_count = 0
        
        self._timer_thread: Optional[threading.Thread] = None
        self._stop_timer_flag = False
        
        self._focus_service = None
        self._last_extension_check = 0
        self._extension_check_interval = 60
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        
        self._lock = threading.RLock()
    
    def add_event_listener(self, event_type: EventType, callback: Callable):
        with self._lock:
            if event_type not in self._event_listeners:
                self._event_listeners[event_type] = []
            self._event_listeners[event_type].append(callback)
    
    def _emit_event(self, event):
        with self._lock:
            listeners = self._event_listeners.get(event.event_type, [])
        
        for callback in listeners:
            try:
                callback(event)
            except Exception as e:
                logger.error(f"Error in event listener for {event.event_type}: {e}")
    
    def set_focus_service(self, focus_service):
        self._focus_service = focus_service
    
    def _get_state_duration(self, state: TimerState) -> int:
        if state == TimerState.WORKING:
            return self.work_minutes * 60
        elif state == TimerState.SHORT_BREAK:
            return self.short_break_minutes * 60
        elif state == TimerState.LONG_BREAK:
            return self.long_break_minutes * 60
        return 0
    
    def _transition_to_state(self, new_state: TimerState):
        with self._lock:
            old_state = self._state
            
            if new_state != TimerState.PAUSED:
                self._previous_active_state = new_state
                self._total_seconds = self._get_state_duration(new_state)
                self._remaining_seconds = self._total_seconds
                self._paused_elapsed = 0
            
            self._state = new_state
        
        logger.info(f"状态转换: {old_state.value} -> {new_state.value}")
        
        self._emit_event(TimerStateChangedEvent(
            old_state=old_state.value,
            new_state=new_state.value
        ))
    
    def start_work(self):
        with self._lock:
            if self._state in [TimerState.WORKING, TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
                return
            
            self._extension_count = 0
            self._last_extension_check = 0
            
            if self._focus_service:
                self._focus_service.start_session()
        
        self._transition_to_state(TimerState.WORKING)
        self._start_timer_thread()
        logger.info("工作会话已开始")
    
    def start_short_break(self):
        self._transition_to_state(TimerState.SHORT_BREAK)
        self._start_timer_thread()
        logger.info("短休息已开始")
    
    def start_long_break(self):
        self._transition_to_state(TimerState.LONG_BREAK)
        self._start_timer_thread()
        logger.info("长休息已开始")
    
    def pause(self):
        with self._lock:
            if self._state not in [TimerState.WORKING, TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
                return
            
            self._stop_timer_flag = True
        
        if self._timer_thread and self._timer_thread.is_alive():
            self._timer_thread.join(timeout=2.0)
        
        with self._lock:
            elapsed = int(time.time() - self._start_time) if self._start_time else 0
            self._paused_elapsed = self._total_seconds - self._remaining_seconds
            
            previous_state = self._state
            self._state = TimerState.PAUSED
        
        logger.info(f"计时器已暂停，之前状态: {previous_state.value}")
        
        self._emit_event(TimerStateChangedEvent(
            old_state=previous_state.value,
            new_state=TimerState.PAUSED.value
        ))
    
    def resume(self):
        with self._lock:
            if self._state != TimerState.PAUSED:
                return
            
            if self._previous_active_state:
                self._state = self._previous_active_state
            else:
                self._state = TimerState.WORKING
        
        self._start_timer_thread(resume=True)
        logger.info("计时器已恢复")
    
    def stop(self):
        with self._lock:
            self._stop_timer_flag = True
        
        if self._timer_thread and self._timer_thread.is_alive():
            self._timer_thread.join(timeout=2.0)
        
        with self._lock:
            self._state = TimerState.IDLE
            self._total_seconds = 0
            self._remaining_seconds = 0
            self._start_time = None
            self._paused_elapsed = 0
        
        logger.info("计时器已停止")
    
    def reset(self):
        self.stop()
        with self._lock:
            self._completed_pomodoros = 0
            self._extension_count = 0
            self._force_break_count = 0
            self._previous_active_state = None
        logger.info("计时器已重置")
    
    def _start_timer_thread(self, resume: bool = False):
        with self._lock:
            self._stop_timer_flag = False
            
            if resume:
                self._start_time = time.time() - self._paused_elapsed
            else:
                self._start_time = time.time()
            
            self._timer_thread = threading.Thread(target=self._timer_loop, daemon=True)
        
        self._timer_thread.start()
    
    def _timer_loop(self):
        while not self._stop_timer_flag:
            with self._lock:
                if self._start_time is None:
                    break
                
                elapsed = int(time.time() - self._start_time)
                self._remaining_seconds = max(0, self._total_seconds - elapsed)
            
            self._emit_event(TimerTickEvent(
                remaining_seconds=self._remaining_seconds,
                total_seconds=self._total_seconds
            ))
            
            with self._lock:
                current_state = self._state
            
            if current_state == TimerState.WORKING:
                self._check_adaptive_logic()
            
            if self._remaining_seconds <= 0:
                break
            
            time.sleep(1.0)
        
        with self._lock:
            should_finish = not self._stop_timer_flag and self._remaining_seconds <= 0
        
        if should_finish:
            self._on_timer_finished()
    
    def _check_adaptive_logic(self):
        if not self._focus_service:
            return
        
        current_time = time.time()
        
        if self._focus_service.should_force_break():
            self._trigger_force_break()
            return
        
        with self._lock:
            last_check = self._last_extension_check
        
        if current_time - last_check > self._extension_check_interval:
            with self._lock:
                self._last_extension_check = current_time
            
            if self._focus_service.should_extend_work_time():
                self._check_and_apply_extension()
    
    def _check_and_apply_extension(self):
        with self._lock:
            if self._extension_count >= config.MAX_EXTENSIONS:
                logger.info("已达到最大延长次数，不再延长")
                return
            
            remaining_minutes = self._remaining_seconds / 60
            
            if remaining_minutes >= 2.0:
                return
        
        extension_seconds = config.EXTENSION_MINUTES * 60
        
        with self._lock:
            self._total_seconds += extension_seconds
            self._remaining_seconds += extension_seconds
            self._extension_count += 1
            count = self._extension_count
        
        logger.info(
            f"工作时间已延长 {config.EXTENSION_MINUTES} 分钟. "
            f"延长次数: {count}"
        )
        
        self._emit_event(ExtensionEvent(
            minutes_added=config.EXTENSION_MINUTES,
            extension_count=count,
            max_extensions=config.MAX_EXTENSIONS
        ))
    
    def _trigger_force_break(self):
        logger.info("由于疲劳，触发强制休息")
        
        with self._lock:
            self._force_break_count += 1
            self._stop_timer_flag = True
            self._completed_pomodoros += 1
            completed = self._completed_pomodoros
        
        self._emit_event(ForceBreakEvent(
            reason="fatigue",
            fatigue_score=self._focus_service.current_fatigue_score if self._focus_service else 0.0
        ))
        
        if completed % self.pomodoros_before_long_break == 0:
            self._transition_to_state(TimerState.LONG_BREAK)
        else:
            self._transition_to_state(TimerState.SHORT_BREAK)
        
        self._start_timer_thread()
    
    def _on_timer_finished(self):
        with self._lock:
            current_state = self._state
        
        if current_state == TimerState.WORKING:
            with self._lock:
                self._completed_pomodoros += 1
                completed = self._completed_pomodoros
            
            logger.info(f"工作会话已完成. 已完成番茄钟: {completed}")
            
            is_long_break_next = completed % self.pomodoros_before_long_break == 0
            
            self._emit_event(WorkFinishedEvent(
                completed_count=completed,
                is_long_break_next=is_long_break_next
            ))
            
            if is_long_break_next:
                self.start_long_break()
            else:
                self.start_short_break()
        
        elif current_state in [TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
            logger.info("休息已结束")
            
            break_type = "long" if current_state == TimerState.LONG_BREAK else "short"
            
            self._emit_event(BreakFinishedEvent(
                break_type=break_type
            ))
            
            self._transition_to_state(TimerState.IDLE)
    
    def skip_to_next_phase(self):
        with self._lock:
            current_state = self._state
            self._stop_timer_flag = True
        
        if current_state == TimerState.WORKING:
            with self._lock:
                self._completed_pomodoros += 1
                completed = self._completed_pomodoros
            
            is_long_break_next = completed % self.pomodoros_before_long_break == 0
            
            self._emit_event(WorkFinishedEvent(
                completed_count=completed,
                is_long_break_next=is_long_break_next
            ))
            
            if is_long_break_next:
                self.start_long_break()
            else:
                self.start_short_break()
        
        elif current_state in [TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
            break_type = "long" if current_state == TimerState.LONG_BREAK else "short"
            
            self._emit_event(BreakFinishedEvent(
                break_type=break_type
            ))
            
            self.start_work()
    
    def get_status(self) -> TimerStatus:
        with self._lock:
            return TimerStatus(
                state=self._state,
                remaining_seconds=self._remaining_seconds,
                total_seconds=self._total_seconds,
                completed_pomodoros=self._completed_pomodoros,
                extension_count=self._extension_count,
                force_break_count=self._force_break_count
            )
    
    def set_custom_durations(self, 
                            work_minutes: int = None, 
                            short_break_minutes: int = None,
                            long_break_minutes: int = None):
        with self._lock:
            if work_minutes is not None:
                self.work_minutes = work_minutes
            if short_break_minutes is not None:
                self.short_break_minutes = short_break_minutes
            if long_break_minutes is not None:
                self.long_break_minutes = long_break_minutes
        
        logger.info(
            f"已设置自定义时长: 工作={self.work_minutes}分钟, "
            f"短休息={self.short_break_minutes}分钟, "
            f"长休息={self.long_break_minutes}分钟"
        )
    
    @property
    def state(self) -> TimerState:
        with self._lock:
            return self._state
    
    @property
    def remaining_seconds(self) -> int:
        with self._lock:
            return self._remaining_seconds
    
    @property
    def completed_pomodoros(self) -> int:
        with self._lock:
            return self._completed_pomodoros
