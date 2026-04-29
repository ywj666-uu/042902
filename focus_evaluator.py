from typing import Dict, Optional, List
from collections import deque
import time
import logging
import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class FocusEvaluator:
    def __init__(self):
        self.focus_history = deque(maxlen=config.FOCUS_SMOOTHING_WINDOW)
        self.fatigue_history = deque(maxlen=config.FOCUS_SMOOTHING_WINDOW)
        
        self.yawn_count = 0
        self.frown_count = 0
        self.gaze_distraction_count = 0
        
        self.session_start_time = None
        self.total_yawns = 0
        self.total_frowns = 0
        
        self.yawn_detections = deque(maxlen=30)
        self.frown_detections = deque(maxlen=30)
        self.gaze_detections = deque(maxlen=10)
        
        self.current_focus_score = 1.0
        self.current_fatigue_score = 0.0
        
        self.flow_state_start = None
        self.is_in_flow = False
        
    def start_session(self):
        self.session_start_time = time.time()
        self.yawn_count = 0
        self.frown_count = 0
        self.gaze_distraction_count = 0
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
        logger.info("Focus evaluation session started")
    
    def evaluate_frame(self, analysis_result: Dict) -> Dict:
        evaluation = {
            'timestamp': time.time(),
            'focus_score': 1.0,
            'fatigue_score': 0.0,
            'status': 'unknown',
            'is_fatigued': False,
            'is_distracted': False,
            'is_in_flow': False,
            'yawn_detected': False,
            'frown_detected': False,
            'gaze_distracted': False
        }
        
        if not analysis_result.get('face_detected', False):
            evaluation['focus_score'] = 0.0
            evaluation['fatigue_score'] = 0.5
            evaluation['is_distracted'] = True
            evaluation['status'] = 'no_face'
            self._update_history(evaluation)
            return evaluation
        
        eye_info = analysis_result.get('eye_info', {})
        mouth_info = analysis_result.get('mouth_info', {})
        emotion_info = analysis_result.get('emotion_info', {})
        
        if mouth_info.get('is_yawning', False):
            evaluation['yawn_detected'] = True
            self._record_yawn()
        
        if emotion_info and emotion_info.get('is_frowning', False):
            evaluation['frown_detected'] = True
            self._record_frown()
        
        gaze_direction = eye_info.get('gaze_direction', 'center')
        if gaze_direction != 'center':
            evaluation['gaze_distracted'] = True
            self._record_gaze_distraction()
        
        evaluation['focus_score'] = self._calculate_focus_score(
            eye_info, mouth_info, emotion_info, evaluation
        )
        evaluation['fatigue_score'] = self._calculate_fatigue_score(evaluation)
        
        if evaluation['fatigue_score'] >= config.FATIGUE_THRESHOLD:
            evaluation['is_fatigued'] = True
            evaluation['status'] = 'fatigued'
        elif evaluation['focus_score'] < 0.5:
            evaluation['is_distracted'] = True
            evaluation['status'] = 'distracted'
        elif evaluation['focus_score'] >= config.EXTENSION_THRESHOLD:
            evaluation['is_in_flow'] = self._check_flow_state(evaluation['focus_score'])
            if evaluation['is_in_flow']:
                evaluation['status'] = 'in_flow'
            else:
                evaluation['status'] = 'focused'
        else:
            evaluation['status'] = 'focused'
        
        self.current_focus_score = evaluation['focus_score']
        self.current_fatigue_score = evaluation['fatigue_score']
        self._update_history(evaluation)
        
        return evaluation
    
    def _record_yawn(self):
        current_time = time.time()
        if len(self.yawn_detections) == 0 or current_time - self.yawn_detections[-1] > config.YAWN_DURATION_THRESHOLD:
            self.yawn_detections.append(current_time)
            self.total_yawns += 1
            self.yawn_count += 1
            logger.debug("Yawn detected")
    
    def _record_frown(self):
        current_time = time.time()
        if len(self.frown_detections) == 0 or current_time - self.frown_detections[-1] > config.FROWN_DURATION_THRESHOLD:
            self.frown_detections.append(current_time)
            self.total_frowns += 1
            self.frown_count += 1
            logger.debug("Frown detected")
    
    def _record_gaze_distraction(self):
        current_time = time.time()
        self.gaze_detections.append(current_time)
        self.gaze_distraction_count += 1
    
    def _calculate_focus_score(self, eye_info: Dict, mouth_info: Dict, 
                                 emotion_info: Dict, evaluation: Dict) -> float:
        score = 1.0
        
        if not eye_info.get('eyes_detected', False):
            score -= 0.3
        
        if eye_info.get('eyes_closed', False):
            score -= 0.4
        
        if evaluation['gaze_distracted']:
            recent_distractions = len([
                t for t in self.gaze_detections 
                if time.time() - t < 2.0
            ])
            if recent_distractions > 2:
                score -= 0.3
        
        if evaluation['yawn_detected']:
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
    
    def _calculate_fatigue_score(self, evaluation: Dict) -> float:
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
        
        if evaluation['focus_score'] < 0.3:
            score += 0.3
        elif evaluation['focus_score'] < 0.5:
            score += 0.15
        
        if self.session_start_time:
            elapsed_minutes = (current_time - self.session_start_time) / 60
            if elapsed_minutes > 30:
                score += 0.1
        
        return min(1.0, score)
    
    def _check_flow_state(self, current_focus: float) -> bool:
        if len(self.focus_history) < 5:
            return False
        
        recent_scores = [entry.get('focus_score', 0) for entry in list(self.focus_history)[-5:]]
        average_focus = sum(recent_scores) / len(recent_scores)
        
        if average_focus >= config.EXTENSION_THRESHOLD and current_focus >= config.EXTENSION_THRESHOLD:
            if not self.is_in_flow:
                self.is_in_flow = True
                self.flow_state_start = time.time()
                logger.info("Flow state detected")
            return True
        else:
            if self.is_in_flow:
                self.is_in_flow = False
                logger.info("Flow state ended")
            return False
    
    def _update_history(self, evaluation: Dict):
        self.focus_history.append({
            'timestamp': evaluation['timestamp'],
            'focus_score': evaluation['focus_score']
        })
        self.fatigue_history.append({
            'timestamp': evaluation['timestamp'],
            'fatigue_score': evaluation['fatigue_score']
        })
    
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
    
    def get_session_statistics(self) -> Dict:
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
            'flow_duration_minutes': round(
                (time.time() - self.flow_state_start) / 60, 2
            ) if self.flow_state_start and self.is_in_flow else 0
        }
    
    def should_extend_work_time(self) -> bool:
        if not self.is_in_flow:
            return False
        
        avg_focus = self.get_average_focus(window_seconds=120.0)
        return avg_focus >= config.EXTENSION_THRESHOLD
    
    def should_force_break(self) -> bool:
        avg_fatigue = self.get_average_fatigue(window_seconds=30.0)
        return avg_fatigue >= config.FATIGUE_THRESHOLD
