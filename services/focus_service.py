from typing import Dict, Optional, List, Callable
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
import time
import logging

import config
from core.events import (
    EventType, FocusUpdateEvent, FatigueUpdateEvent,
    FlowStateEvent
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class FocusStatus(Enum):
    UNKNOWN = "unknown"
    HIGHLY_FOCUSED = "highly_focused"
    FOCUSED = "focused"
    DISTRACTED = "distracted"
    NO_FACE = "no_face"


class FatigueStatus(Enum):
    NONE = "none"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


@dataclass
class FocusEvaluationResult:
    timestamp: float = field(default_factory=time.time)
    focus_score: float = 1.0
    fatigue_score: float = 0.0
    focus_status: FocusStatus = FocusStatus.UNKNOWN
    fatigue_status: FatigueStatus = FatigueStatus.NONE
    is_in_flow: bool = False
    is_fatigued: bool = False
    is_distracted: bool = False
    yawn_detected: bool = False
    frown_detected: bool = False
    gaze_distracted: bool = False


class FocusService:
    def __init__(self):
        self.focus_history = deque(maxlen=config.FOCUS_SMOOTHING_WINDOW)
        self.fatigue_history = deque(maxlen=config.FOCUS_SMOOTHING_WINDOW)
        
        self.yawn_detections = deque(maxlen=30)
        self.frown_detections = deque(maxlen=30)
        self.gaze_detections = deque(maxlen=10)
        
        self.total_yawns = 0
        self.total_frowns = 0
        
        self.current_focus_score = 1.0
        self.current_fatigue_score = 0.0
        
        self.flow_state_start = None
        self.is_in_flow = False
        self.session_start_time = None
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
    
    def add_event_listener(self, event_type: EventType, callback: Callable):
        if event_type not in self._event_listeners:
            self._event_listeners[event_type] = []
        self._event_listeners[event_type].append(callback)
    
    def _emit_event(self, event):
        event_type = event.event_type
        if event_type in self._event_listeners:
            for callback in self._event_listeners[event_type]:
                try:
                    callback(event)
                except Exception as e:
                    logger.error(f"Error in event listener for {event_type}: {e}")
    
    def start_session(self):
        self.session_start_time = time.time()
        self.total_yawns = 0
        self.total_frowns = 0
        self.focus_history.clear()
        self.fatigue_history.clear()
        self.yawn_detections.clear()
        self.frown_detections.clear()
        self.gaze_detections.clear()
        self.current_focus_score = 1.0
        self.current_fatigue_score = 0.0
        self.flow_state_start = None
        self.is_in_flow = False
        logger.info("专注度评估会话已开始")
    
    def end_session(self):
        logger.info("专注度评估会话已结束")
    
    def evaluate(self, 
                 face_detected: bool,
                 eye_info: Dict = None,
                 mouth_info: Dict = None,
                 emotion_info: Dict = None) -> FocusEvaluationResult:
        
        eye_info = eye_info or {}
        mouth_info = mouth_info or {}
        emotion_info = emotion_info or {}
        
        result = FocusEvaluationResult(
            focus_score=1.0,
            fatigue_score=0.0
        )
        
        if not face_detected:
            result.focus_score = 0.0
            result.fatigue_score = 0.5
            result.is_distracted = True
            result.focus_status = FocusStatus.NO_FACE
            self._update_history(result)
            return result
        
        if mouth_info.get('is_yawning', False):
            result.yawn_detected = True
            self._record_yawn()
        
        if emotion_info.get('is_frowning', False):
            result.frown_detected = True
            self._record_frown()
        
        gaze_direction = eye_info.get('gaze_direction', 'center')
        if gaze_direction != 'center':
            result.gaze_distracted = True
            self._record_gaze_distraction()
        
        result.focus_score = self._calculate_focus_score(
            eye_info, mouth_info, emotion_info, result
        )
        result.fatigue_score = self._calculate_fatigue_score(result)
        
        if result.fatigue_score >= config.FATIGUE_THRESHOLD:
            result.is_fatigued = True
            result.fatigue_status = FatigueStatus.HIGH
            result.focus_status = FocusStatus.DISTRACTED
        elif result.focus_score < 0.5:
            result.is_distracted = True
            result.focus_status = FocusStatus.DISTRACTED
            result.fatigue_status = FatigueStatus.LOW
        elif result.focus_score >= config.EXTENSION_THRESHOLD:
            result.is_in_flow = self._check_flow_state(result.focus_score)
            if result.is_in_flow:
                result.focus_status = FocusStatus.HIGHLY_FOCUSED
            else:
                result.focus_status = FocusStatus.FOCUSED
            result.fatigue_status = FatigueStatus.NONE
        else:
            result.focus_status = FocusStatus.FOCUSED
            result.fatigue_status = FatigueStatus.LOW
        
        self.current_focus_score = result.focus_score
        self.current_fatigue_score = result.fatigue_score
        self._update_history(result)
        
        self._emit_focus_events(result)
        
        return result
    
    def _record_yawn(self):
        current_time = time.time()
        if (len(self.yawn_detections) == 0 or 
            current_time - self.yawn_detections[-1] > config.YAWN_DURATION_THRESHOLD):
            self.yawn_detections.append(current_time)
            self.total_yawns += 1
            logger.debug("检测到打哈欠")
    
    def _record_frown(self):
        current_time = time.time()
        if (len(self.frown_detections) == 0 or 
            current_time - self.frown_detections[-1] > config.FROWN_DURATION_THRESHOLD):
            self.frown_detections.append(current_time)
            self.total_frowns += 1
            logger.debug("检测到皱眉")
    
    def _record_gaze_distraction(self):
        current_time = time.time()
        self.gaze_detections.append(current_time)
    
    def _calculate_focus_score(self, eye_info: Dict, mouth_info: Dict, 
                                 emotion_info: Dict, result: FocusEvaluationResult) -> float:
        score = 1.0
        
        if not eye_info.get('eyes_detected', False):
            score -= 0.3
        
        if eye_info.get('eyes_closed', False):
            score -= 0.4
        
        if result.gaze_distracted:
            recent_distractions = len([
                t for t in self.gaze_detections 
                if time.time() - t < 2.0
            ])
            if recent_distractions > 2:
                score -= 0.3
        
        if result.yawn_detected:
            score -= 0.2
        
        if emotion_info:
            if emotion_info.get('is_frowning', False):
                score -= 0.15
            
            dominant = emotion_info.get('dominant_emotion', 'neutral')
            if dominant in ['sad', 'angry', 'disgust']:
                score -= 0.1
            elif dominant == 'happy':
                score += 0.05
        
        return max(0.0, min(1.0, score))
    
    def _calculate_fatigue_score(self, result: FocusEvaluationResult) -> float:
        score = 0.0
        
        current_time = time.time()
        window_seconds = 60.0
        
        recent_yawns = len([
            t for t in self.yawn_detections
            if current_time - t < window_seconds
        ])
        if recent_yawns >= config.YAWN_THRESHOLD:
            score += 0.4
        elif recent_yawns > 0:
            score += 0.1 * recent_yawns
        
        recent_frowns = len([
            t for t in self.frown_detections
            if current_time - t < window_seconds
        ])
        if recent_frowns >= config.FROWN_THRESHOLD:
            score += 0.3
        elif recent_frowns > 0:
            score += 0.08 * recent_frowns
        
        if result.focus_score < 0.3:
            score += 0.3
        elif result.focus_score < 0.5:
            score += 0.15
        
        if self.session_start_time:
            elapsed_minutes = (current_time - self.session_start_time) / 60
            if elapsed_minutes > 30:
                score += 0.1
        
        return min(1.0, score)
    
    def _check_flow_state(self, current_focus: float) -> bool:
        if len(self.focus_history) < 5:
            return False
        
        recent_scores = [
            entry.get('focus_score', 0) 
            for entry in list(self.focus_history)[-5:]
        ]
        average_focus = sum(recent_scores) / len(recent_scores)
        
        was_in_flow = self.is_in_flow
        
        if average_focus >= config.EXTENSION_THRESHOLD and current_focus >= config.EXTENSION_THRESHOLD:
            if not self.is_in_flow:
                self.is_in_flow = True
                self.flow_state_start = time.time()
                logger.info("检测到心流状态")
            return True
        else:
            if self.is_in_flow:
                self.is_in_flow = False
                logger.info("心流状态已结束")
            return False
    
    def _update_history(self, result: FocusEvaluationResult):
        self.focus_history.append({
            'timestamp': result.timestamp,
            'focus_score': result.focus_score
        })
        self.fatigue_history.append({
            'timestamp': result.timestamp,
            'fatigue_score': result.fatigue_score
        })
    
    def _emit_focus_events(self, result: FocusEvaluationResult):
        self._emit_event(FocusUpdateEvent(
            focus_score=result.focus_score,
            smoothed_focus=self.get_average_focus()
        ))
        
        self._emit_event(FatigueUpdateEvent(
            fatigue_score=result.fatigue_score,
            yawn_count=self.total_yawns,
            frown_count=self.total_frowns
        ))
        
        if self.is_in_flow != self._was_in_flow():
            self._emit_event(FlowStateEvent(
                is_in_flow=self.is_in_flow,
                flow_duration_seconds=self.get_flow_duration_seconds()
            ))
    
    def _was_in_flow(self) -> bool:
        if len(self.focus_history) < 2:
            return False
        return len(self.focus_history) >= 2 and self.is_in_flow
    
    def get_average_focus(self, window_seconds: float = 60.0) -> float:
        if len(self.focus_history) == 0:
            return self.current_focus_score
        
        current_time = time.time()
        recent_scores = [
            entry.get('focus_score', 0)
            for entry in self.focus_history
            if current_time - entry.get('timestamp', 0) < window_seconds
        ]
        
        if not recent_scores:
            return self.current_focus_score
        
        return sum(recent_scores) / len(recent_scores)
    
    def get_average_fatigue(self, window_seconds: float = 60.0) -> float:
        if len(self.fatigue_history) == 0:
            return self.current_fatigue_score
        
        current_time = time.time()
        recent_scores = [
            entry.get('fatigue_score', 0)
            for entry in self.fatigue_history
            if current_time - entry.get('timestamp', 0) < window_seconds
        ]
        
        if not recent_scores:
            return self.current_fatigue_score
        
        return sum(recent_scores) / len(recent_scores)
    
    def get_flow_duration_seconds(self) -> float:
        if not self.is_in_flow or self.flow_state_start is None:
            return 0.0
        return time.time() - self.flow_state_start
    
    def should_extend_work_time(self) -> bool:
        if not self.is_in_flow:
            return False
        
        avg_focus = self.get_average_focus(window_seconds=120.0)
        return avg_focus >= config.EXTENSION_THRESHOLD
    
    def should_force_break(self) -> bool:
        avg_fatigue = self.get_average_fatigue(window_seconds=30.0)
        return avg_fatigue >= config.FATIGUE_THRESHOLD
    
    def get_statistics(self) -> Dict:
        elapsed_minutes = 0.0
        if self.session_start_time:
            elapsed_minutes = (time.time() - self.session_start_time) / 60
        
        return {
            'elapsed_minutes': round(elapsed_minutes, 2),
            'total_yawns': self.total_yawns,
            'total_frowns': self.total_frowns,
            'current_focus_score': round(self.current_focus_score, 2),
            'current_fatigue_score': round(self.current_fatigue_score, 2),
            'average_focus': round(self.get_average_focus(), 2),
            'average_fatigue': round(self.get_average_fatigue(), 2),
            'is_in_flow': self.is_in_flow,
            'flow_duration_minutes': round(self.get_flow_duration_seconds() / 60, 2)
        }
