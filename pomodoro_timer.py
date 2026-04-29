import time
import threading
from typing import Callable, Dict, Optional
from enum import Enum
import logging
import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class TimerState(Enum):
    IDLE = "idle"
    WORKING = "working"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"
    PAUSED = "paused"
    FINISHED = "finished"


class AdaptivePomodoroTimer:
    def __init__(self):
        self.state = TimerState.IDLE
        self.work_minutes = config.DEFAULT_WORK_MINUTES
        self.short_break_minutes = config.DEFAULT_BREAK_MINUTES
        self.long_break_minutes = config.DEFAULT_LONG_BREAK_MINUTES
        self.pomodoros_before_long_break = config.POMODOROS_BEFORE_LONG_BREAK
        
        self.total_seconds = 0
        self.remaining_seconds = 0
        self.start_time = None
        self.pause_time = None
        
        self.completed_pomodoros = 0
        self.extension_count = 0
        self.force_break_count = 0
        
        self.timer_thread = None
        self._stop_timer = False
        
        self.on_state_change: Optional[Callable] = None
        self.on_tick: Optional[Callable] = None
        self.on_work_finished: Optional[Callable] = None
        self.on_break_finished: Optional[Callable] = None
        self.on_extension: Optional[Callable] = None
        self.on_force_break: Optional[Callable] = None
        
        self.focus_evaluator = None
        self._last_extension_check = 0
        self._extension_check_interval = 60
        
    def set_focus_evaluator(self, evaluator):
        self.focus_evaluator = evaluator
    
    def _get_state_duration_seconds(self, state: TimerState) -> int:
        if state == TimerState.WORKING:
            return self.work_minutes * 60
        elif state == TimerState.SHORT_BREAK:
            return self.short_break_minutes * 60
        elif state == TimerState.LONG_BREAK:
            return self.long_break_minutes * 60
        return 0
    
    def _transition_to_state(self, new_state: TimerState):
        old_state = self.state
        self.state = new_state
        
        if new_state != TimerState.PAUSED:
            self.total_seconds = self._get_state_duration_seconds(new_state)
            self.remaining_seconds = self.total_seconds
        
        logger.info(f"State transition: {old_state.value} -> {new_state.value}")
        
        if self.on_state_change:
            self.on_state_change(old_state, new_state)
    
    def start_work(self):
        if self.state in [TimerState.WORKING, TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
            return
        
        self.extension_count = 0
        self._last_extension_check = 0
        
        if self.focus_evaluator:
            self.focus_evaluator.start_session()
        
        self._transition_to_state(TimerState.WORKING)
        self._start_timer_thread()
        logger.info("Work session started")
    
    def start_short_break(self):
        self._transition_to_state(TimerState.SHORT_BREAK)
        self._start_timer_thread()
        logger.info("Short break started")
    
    def start_long_break(self):
        self._transition_to_state(TimerState.LONG_BREAK)
        self._start_timer_thread()
        logger.info("Long break started")
    
    def pause(self):
        if self.state not in [TimerState.WORKING, TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
            return
        
        self._stop_timer = True
        if self.timer_thread and self.timer_thread.is_alive():
            self.timer_thread.join(timeout=2.0)
        
        self.pause_time = time.time()
        previous_state = self.state
        self.state = TimerState.PAUSED
        
        logger.info(f"Timer paused from {previous_state.value}")
        
        if self.on_state_change:
            self.on_state_change(previous_state, TimerState.PAUSED)
    
    def resume(self):
        if self.state != TimerState.PAUSED:
            return
        
        if self.total_seconds == self._get_state_duration_seconds(TimerState.WORKING):
            self._transition_to_state(TimerState.WORKING)
        elif self.total_seconds == self._get_state_duration_seconds(TimerState.SHORT_BREAK):
            self._transition_to_state(TimerState.SHORT_BREAK)
        else:
            self._transition_to_state(TimerState.LONG_BREAK)
        
        self._start_timer_thread()
        logger.info("Timer resumed")
    
    def stop(self):
        self._stop_timer = True
        if self.timer_thread and self.timer_thread.is_alive():
            self.timer_thread.join(timeout=2.0)
        
        self.state = TimerState.IDLE
        self.total_seconds = 0
        self.remaining_seconds = 0
        self.start_time = None
        self.pause_time = None
        logger.info("Timer stopped")
    
    def reset(self):
        self.stop()
        self.completed_pomodoros = 0
        self.extension_count = 0
        self.force_break_count = 0
        self.extension_count = 0
        logger.info("Timer reset")
    
    def _start_timer_thread(self):
        self._stop_timer = False
        self.start_time = time.time()
        self.timer_thread = threading.Thread(target=self._timer_loop, daemon=True)
        self.timer_thread.start()
    
    def _timer_loop(self):
        while not self._stop_timer and self.remaining_seconds > 0:
            elapsed = time.time() - self.start_time
            self.remaining_seconds = max(0, self.total_seconds - int(elapsed))
            
            if self.on_tick:
                self.on_tick(self.remaining_seconds, self.state)
            
            if self.state == TimerState.WORKING:
                self._check_adaptive_logic()
            
            time.sleep(1.0)
        
        if not self._stop_timer and self.remaining_seconds == 0:
            self._on_timer_finished()
    
    def _check_adaptive_logic(self):
        if not self.focus_evaluator:
            return
        
        current_time = time.time()
        
        if self.focus_evaluator.should_force_break():
            self._trigger_force_break()
            return
        
        if current_time - self._last_extension_check > self._extension_check_interval:
            self._last_extension_check = current_time
            
            if self.focus_evaluator.should_extend_work_time():
                self._check_and_apply_extension()
    
    def _check_and_apply_extension(self):
        if self.extension_count >= config.MAX_EXTENSIONS:
            logger.info("Maximum extensions reached, not extending")
            return
        
        remaining_minutes = self.remaining_seconds / 60
        
        if remaining_minutes < 2.0:
            extension_seconds = config.EXTENSION_MINUTES * 60
            self.total_seconds += extension_seconds
            self.remaining_seconds += extension_seconds
            self.extension_count += 1
            
            logger.info(f"Work time extended by {config.EXTENSION_MINUTES} minutes. "
                       f"Extension count: {self.extension_count}")
            
            if self.on_extension:
                self.on_extension(config.EXTENSION_MINUTES, self.extension_count)
    
    def _trigger_force_break(self):
        logger.info("Force break triggered due to fatigue")
        self.force_break_count += 1
        self._stop_timer = True
        
        if self.on_force_break:
            self.on_force_break()
        
        self.completed_pomodoros += 1
        
        if self.completed_pomodoros % self.pomodoros_before_long_break == 0:
            self._transition_to_state(TimerState.LONG_BREAK)
        else:
            self._transition_to_state(TimerState.SHORT_BREAK)
        
        self._start_timer_thread()
    
    def _on_timer_finished(self):
        if self.state == TimerState.WORKING:
            self.completed_pomodoros += 1
            logger.info(f"Work session finished. Completed pomodoros: {self.completed_pomodoros}")
            
            if self.on_work_finished:
                self.on_work_finished(self.completed_pomodoros)
            
            if self.completed_pomodoros % self.pomodoros_before_long_break == 0:
                self.start_long_break()
            else:
                self.start_short_break()
        
        elif self.state in [TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
            logger.info("Break finished")
            
            if self.on_break_finished:
                self.on_break_finished(self.state)
            
            self._transition_to_state(TimerState.IDLE)
    
    def skip_to_next_phase(self):
        if self.state == TimerState.WORKING:
            self._stop_timer = True
            self.completed_pomodoros += 1
            
            if self.on_work_finished:
                self.on_work_finished(self.completed_pomodoros)
            
            if self.completed_pomodoros % self.pomodoros_before_long_break == 0:
                self.start_long_break()
            else:
                self.start_short_break()
        
        elif self.state in [TimerState.SHORT_BREAK, TimerState.LONG_BREAK]:
            self._stop_timer = True
            
            if self.on_break_finished:
                self.on_break_finished(self.state)
            
            self.start_work()
    
    def get_status(self) -> Dict:
        minutes, seconds = divmod(self.remaining_seconds, 60)
        
        return {
            'state': self.state.value,
            'remaining_seconds': self.remaining_seconds,
            'remaining_time': f"{minutes:02d}:{seconds:02d}",
            'total_seconds': self.total_seconds,
            'completed_pomodoros': self.completed_pomodoros,
            'extension_count': self.extension_count,
            'force_break_count': self.force_break_count,
            'max_extensions': config.MAX_EXTENSIONS
        }
    
    def set_custom_durations(self, work_minutes: int = None, 
                            short_break_minutes: int = None,
                            long_break_minutes: int = None):
        if work_minutes is not None:
            self.work_minutes = work_minutes
        if short_break_minutes is not None:
            self.short_break_minutes = short_break_minutes
        if long_break_minutes is not None:
            self.long_break_minutes = long_break_minutes
        
        logger.info(f"Custom durations set: work={self.work_minutes}min, "
                   f"short_break={self.short_break_minutes}min, "
                   f"long_break={self.long_break_minutes}min")
