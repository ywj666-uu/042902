import json
import os
import time
import threading
import logging
import math
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from collections import deque
import statistics

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class DDRState(Enum):
    INITIALIZING = "initializing"
    CALIBRATING = "calibrating"
    ACTIVE = "active"


class AdjustmentDirection(Enum):
    LOWER = "lower"
    MAINTAIN = "maintain"
    RAISE = "raise"


@dataclass
class UserBaseline:
    total_sessions: int = 0
    calibration_sessions: int = 0
    
    avg_session_duration: float = 0.0
    median_session_duration: float = 0.0
    std_session_duration: float = 0.0
    
    avg_focus_score: float = 0.0
    median_focus_score: float = 0.0
    std_focus_score: float = 0.0
    
    avg_flow_duration: float = 0.0
    median_flow_duration: float = 0.0
    std_flow_duration: float = 0.0
    
    avg_daily_pomodoros: float = 0.0
    
    skill_level: float = 0.5
    last_updated: float = 0.0


@dataclass
class DynamicThreshold:
    original_value: Any
    adjusted_value: Any
    adjustment_factor: float
    direction: AdjustmentDirection
    reason: str
    based_on_sessions: int


@dataclass
class DDRMetrics:
    session_durations: List[float] = field(default_factory=list)
    focus_scores: List[float] = field(default_factory=list)
    flow_durations: List[float] = field(default_factory=list)
    daily_pomodoros: Dict[str, int] = field(default_factory=dict)


class DDRService:
    MIN_CALIBRATION_SESSIONS = 5
    MAX_HISTORY_SESSIONS = 50
    
    BASELINE_ADJUSTMENT_LOWER_THRESHOLD = 0.5
    BASELINE_ADJUSTMENT_UPPER_THRESHOLD = 1.5
    
    MIN_ADJUSTMENT_FACTOR = 0.3
    MAX_ADJUSTMENT_FACTOR = 2.0
    
    ACHIEVEMENT_CATEGORIES = {
        'sessions': {'base_key': 'total_sessions', 'metric': 'count'},
        'flow': {'base_key': 'avg_flow_duration', 'metric': 'duration'},
        'avg_focus': {'base_key': 'avg_focus_score', 'metric': 'score'},
        'pomodoros': {'base_key': 'avg_daily_pomodoros', 'metric': 'count'},
    }
    
    def __init__(self, enabled: bool = True, data_store_service=None):
        self._enabled = enabled and getattr(config, 'DDR_ENABLED', True)
        self._lock = threading.RLock()
        
        self._data_store_service = data_store_service
        
        self._data_file = os.path.join(config.DATA_STORE_DIRECTORY, "ddr_baseline.json")
        self._metrics_file = os.path.join(config.DATA_STORE_DIRECTORY, "ddr_metrics.json")
        
        self._state = DDRState.INITIALIZING
        self._baseline = UserBaseline()
        self._metrics = DDRMetrics()
        
        self._cached_thresholds: Dict[str, DynamicThreshold] = {}
        self._threshold_cache_time: float = 0.0
        self._THRESHOLD_CACHE_TTL = 300
        
        self._sklearn_available = False
        self._scaler = None
        
        try:
            import sklearn
            from sklearn.preprocessing import StandardScaler
            self._sklearn_available = True
            self._scaler = StandardScaler()
            logger.info("scikit-learn 已加载，DDR将使用高级统计模型")
        except ImportError:
            logger.info("scikit-learn 未安装，DDR将使用基础统计方法")
            self._sklearn_available = False
        
        self._load_data()
        
        if self._baseline.total_sessions >= self.MIN_CALIBRATION_SESSIONS:
            self._state = DDRState.ACTIVE
        elif self._baseline.total_sessions > 0:
            self._state = DDRState.CALIBRATING
        
        logger.info(
            f"DDRService 初始化完成 (enabled={self._enabled}, "
            f"state={self._state.value}, "
            f"calibrated_sessions={self._baseline.total_sessions})"
        )
    
    def _load_data(self):
        try:
            data_dir = config.DATA_STORE_DIRECTORY
            if not os.path.exists(data_dir):
                os.makedirs(data_dir, exist_ok=True)
            
            if os.path.exists(self._data_file):
                with open(self._data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                baseline_data = data.get('baseline', {})
                for key, value in baseline_data.items():
                    if hasattr(self._baseline, key):
                        setattr(self._baseline, key, value)
                
                logger.info(f"已加载DDR基线数据: {self._baseline.total_sessions} 个会话")
            
            if os.path.exists(self._metrics_file):
                with open(self._metrics_file, 'r', encoding='utf-8') as f:
                    metrics_data = json.load(f)
                
                self._metrics.session_durations = metrics_data.get('session_durations', [])
                self._metrics.focus_scores = metrics_data.get('focus_scores', [])
                self._metrics.flow_durations = metrics_data.get('flow_durations', [])
                self._metrics.daily_pomodoros = metrics_data.get('daily_pomodoros', {})
                
                logger.info(f"已加载DDR指标数据: {len(self._metrics.session_durations)} 条记录")
        
        except Exception as e:
            logger.error(f"加载DDR数据失败: {e}")
    
    def _save_data(self):
        try:
            data = {
                'baseline': asdict(self._baseline),
                'saved_at': time.time()
            }
            
            with open(self._data_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            metrics_data = {
                'session_durations': self._metrics.session_durations[-self.MAX_HISTORY_SESSIONS:],
                'focus_scores': self._metrics.focus_scores[-self.MAX_HISTORY_SESSIONS:],
                'flow_durations': self._metrics.flow_durations[-self.MAX_HISTORY_SESSIONS:],
                'daily_pomodoros': self._metrics.daily_pomodoros,
                'saved_at': time.time()
            }
            
            with open(self._metrics_file, 'w', encoding='utf-8') as f:
                json.dump(metrics_data, f, ensure_ascii=False, indent=2)
            
            logger.debug("DDR数据已保存")
        
        except Exception as e:
            logger.error(f"保存DDR数据失败: {e}")
    
    def record_session(self, session_data: Dict[str, Any]):
        if not self._enabled:
            return
        
        with self._lock:
            duration = session_data.get('duration_minutes', 0)
            avg_focus = session_data.get('avg_focus', 0)
            flow_duration = session_data.get('flow_duration_minutes', 0)
            pomodoros = session_data.get('pomodoros_completed', 0)
            
            if duration > 0:
                self._metrics.session_durations.append(duration)
            
            if avg_focus > 0:
                self._metrics.focus_scores.append(avg_focus)
            
            if flow_duration >= 0:
                self._metrics.flow_durations.append(flow_duration)
            
            today = datetime.now().strftime('%Y-%m-%d')
            if today not in self._metrics.daily_pomodoros:
                self._metrics.daily_pomodoros[today] = 0
            self._metrics.daily_pomodoros[today] += pomodoros
            
            self._metrics.session_durations = self._metrics.session_durations[-self.MAX_HISTORY_SESSIONS:]
            self._metrics.focus_scores = self._metrics.focus_scores[-self.MAX_HISTORY_SESSIONS:]
            self._metrics.flow_durations = self._metrics.flow_durations[-self.MAX_HISTORY_SESSIONS:]
            
            self._recalculate_baseline()
            
            self._save_data()
            
            self._clear_threshold_cache()
            
            logger.info(
                f"DDR已记录会话: 时长={duration:.1f}分钟, "
                f"专注度={avg_focus:.1%}, "
                f"心流={flow_duration:.1f}分钟, "
                f"番茄钟={pomodoros}个"
            )
    
    def _recalculate_baseline(self):
        if len(self._metrics.session_durations) == 0:
            return
        
        sessions_for_calc = min(len(self._metrics.session_durations), self.MAX_HISTORY_SESSIONS)
        
        recent_durations = self._metrics.session_durations[-sessions_for_calc:]
        recent_focus = self._metrics.focus_scores[-sessions_for_calc:] if self._metrics.focus_scores else []
        recent_flow = self._metrics.flow_durations[-sessions_for_calc:] if self._metrics.flow_durations else []
        
        self._baseline.total_sessions = len(self._metrics.session_durations)
        self._baseline.calibration_sessions = sessions_for_calc
        
        if len(recent_durations) > 0:
            self._baseline.avg_session_duration = statistics.mean(recent_durations)
            self._baseline.median_session_duration = statistics.median(recent_durations)
            if len(recent_durations) >= 2:
                self._baseline.std_session_duration = statistics.stdev(recent_durations)
            else:
                self._baseline.std_session_duration = 0.0
        
        if len(recent_focus) > 0:
            self._baseline.avg_focus_score = statistics.mean(recent_focus)
            self._baseline.median_focus_score = statistics.median(recent_focus)
            if len(recent_focus) >= 2:
                self._baseline.std_focus_score = statistics.stdev(recent_focus)
            else:
                self._baseline.std_focus_score = 0.0
        
        if len(recent_flow) > 0:
            self._baseline.avg_flow_duration = statistics.mean(recent_flow)
            self._baseline.median_flow_duration = statistics.median(recent_flow)
            if len(recent_flow) >= 2:
                self._baseline.std_flow_duration = statistics.stdev(recent_flow)
            else:
                self._baseline.std_flow_duration = 0.0
        
        if self._metrics.daily_pomodoros:
            pomodoro_values = list(self._metrics.daily_pomodoros.values())
            if pomodoro_values:
                self._baseline.avg_daily_pomodoros = statistics.mean(pomodoro_values)
        
        self._baseline.skill_level = self._calculate_skill_level()
        self._baseline.last_updated = time.time()
        
        if self._baseline.total_sessions >= self.MIN_CALIBRATION_SESSIONS:
            self._state = DDRState.ACTIVE
        elif self._baseline.total_sessions > 0:
            self._state = DDRState.CALIBRATING
        
        logger.info(
            f"DDR基线已更新: 会话数={self._baseline.total_sessions}, "
            f"状态={self._state.value}, "
            f"平均时长={self._baseline.avg_session_duration:.1f}分钟, "
            f"平均专注度={self._baseline.avg_focus_score:.1%}, "
            f"技能等级={self._baseline.skill_level:.1%}"
        )
    
    def _calculate_skill_level(self) -> float:
        if self._baseline.total_sessions == 0:
            return 0.5
        
        focus_factor = self._baseline.avg_focus_score
        duration_factor = min(1.0, self._baseline.avg_session_duration / 45.0)
        flow_factor = min(1.0, self._baseline.avg_flow_duration / 30.0)
        
        weights = {
            'focus': 0.4,
            'duration': 0.3,
            'flow': 0.3
        }
        
        skill_level = (
            focus_factor * weights['focus'] +
            duration_factor * weights['duration'] +
            flow_factor * weights['flow']
        )
        
        return max(0.0, min(1.0, skill_level))
    
    def _clear_threshold_cache(self):
        with self._lock:
            self._cached_thresholds.clear()
            self._threshold_cache_time = 0.0
    
    def _is_cache_valid(self) -> bool:
        return time.time() - self._threshold_cache_time < self._THRESHOLD_CACHE_TTL
    
    def get_dynamic_threshold(self, achievement_id: str, 
                              original_conditions: Dict[str, Any],
                              category: str = None) -> DynamicThreshold:
        if not self._enabled:
            return DynamicThreshold(
                original_value=original_conditions,
                adjusted_value=original_conditions,
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason="DDR未启用",
                based_on_sessions=0
            )
        
        cache_key = achievement_id
        with self._lock:
            if self._is_cache_valid() and cache_key in self._cached_thresholds:
                return self._cached_thresholds[cache_key]
        
        with self._lock:
            if self._state in [DDRState.INITIALIZING, DDRState.CALIBRATING]:
                remaining = self.MIN_CALIBRATION_SESSIONS - self._baseline.total_sessions
                result = DynamicThreshold(
                    original_value=original_conditions.copy(),
                    adjusted_value=original_conditions.copy(),
                    adjustment_factor=1.0,
                    direction=AdjustmentDirection.MAINTAIN,
                    reason=f"校准中，还需{remaining}个会话",
                    based_on_sessions=self._baseline.total_sessions
                )
                self._cached_thresholds[cache_key] = result
                return result
        
        cond_type = original_conditions.get('type', '')
        
        if cond_type == 'flow':
            return self._adjust_flow_threshold(achievement_id, original_conditions)
        elif cond_type == 'sessions':
            return self._adjust_count_threshold(achievement_id, original_conditions, 'sessions')
        elif cond_type == 'pomodoros':
            return self._adjust_count_threshold(achievement_id, original_conditions, 'pomodoros')
        elif cond_type == 'avg_focus':
            return self._adjust_focus_threshold(achievement_id, original_conditions)
        elif cond_type == 'streak':
            return DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason="连续天数成就不适用动态调整",
                based_on_sessions=self._baseline.total_sessions
            )
        elif cond_type == 'time_window':
            return DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason="时间窗口成就不适用动态调整",
                based_on_sessions=self._baseline.total_sessions
            )
        elif cond_type == 'no_yawn':
            return DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason="健康类成就不适用动态调整",
                based_on_sessions=self._baseline.total_sessions
            )
        
        return DynamicThreshold(
            original_value=original_conditions.copy(),
            adjusted_value=original_conditions.copy(),
            adjustment_factor=1.0,
            direction=AdjustmentDirection.MAINTAIN,
            reason="未知条件类型",
            based_on_sessions=self._baseline.total_sessions
        )
    
    def _adjust_flow_threshold(self, achievement_id: str, 
                                original_conditions: Dict[str, Any]) -> DynamicThreshold:
        original_duration = original_conditions.get('duration_minutes', 30)
        
        user_avg_flow = self._baseline.avg_flow_duration
        
        if user_avg_flow == 0:
            return DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason="用户尚未进入过心流状态，使用原始门槛",
                based_on_sessions=self._baseline.total_sessions
            )
        
        ratio = original_duration / max(user_avg_flow, 1.0)
        
        if ratio > self.BASELINE_ADJUSTMENT_UPPER_THRESHOLD:
            skill_factor = 0.5 + self._baseline.skill_level * 0.5
            target_ratio = 1.0 + (self.BASELINE_ADJUSTMENT_UPPER_THRESHOLD - 1.0) * skill_factor
            
            adjustment_factor = target_ratio / ratio
            adjustment_factor = max(self.MIN_ADJUSTMENT_FACTOR, 
                                    min(1.0, adjustment_factor))
            
            adjusted_duration = max(1, int(original_duration * adjustment_factor))
            
            adjusted_conditions = original_conditions.copy()
            adjusted_conditions['duration_minutes'] = adjusted_duration
            
            result = DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=adjusted_conditions,
                adjustment_factor=adjustment_factor,
                direction=AdjustmentDirection.LOWER,
                reason=f"用户平均心流时长({user_avg_flow:.1f}分钟)远低于原始门槛({original_duration}分钟)，已调整为{adjusted_duration}分钟",
                based_on_sessions=self._baseline.total_sessions
            )
        
        elif ratio < self.BASELINE_ADJUSTMENT_LOWER_THRESHOLD:
            if self._baseline.skill_level > 0.7:
                adjustment_factor = min(1.2, 1.0 / ratio)
                adjusted_duration = int(original_duration * adjustment_factor)
                
                adjusted_conditions = original_conditions.copy()
                adjusted_conditions['duration_minutes'] = adjusted_duration
                
                result = DynamicThreshold(
                    original_value=original_conditions.copy(),
                    adjusted_value=adjusted_conditions,
                    adjustment_factor=adjustment_factor,
                    direction=AdjustmentDirection.RAISE,
                    reason=f"用户表现优秀，已提高挑战性",
                    based_on_sessions=self._baseline.total_sessions
                )
            else:
                result = DynamicThreshold(
                    original_value=original_conditions.copy(),
                    adjusted_value=original_conditions.copy(),
                    adjustment_factor=1.0,
                    direction=AdjustmentDirection.MAINTAIN,
                    reason="用户表现良好，保持原始门槛",
                    based_on_sessions=self._baseline.total_sessions
                )
        else:
            result = DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason=f"用户平均心流时长({user_avg_flow:.1f}分钟)与原始门槛({original_duration}分钟)匹配",
                based_on_sessions=self._baseline.total_sessions
            )
        
        with self._lock:
            self._cached_thresholds[achievement_id] = result
        
        return result
    
    def _adjust_count_threshold(self, achievement_id: str, 
                                 original_conditions: Dict[str, Any],
                                 count_type: str) -> DynamicThreshold:
        if count_type == 'sessions':
            original_count = original_conditions.get('count', 1)
            user_avg = self._baseline.total_sessions / max(1, self._baseline.calibration_sessions)
            baseline = self._baseline.avg_session_duration
        else:
            original_count = original_conditions.get('daily_count', 5)
            user_avg = self._baseline.avg_daily_pomodoros
            baseline = user_avg
        
        if user_avg == 0:
            return DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason="数据不足，使用原始门槛",
                based_on_sessions=self._baseline.total_sessions
            )
        
        ratio = original_count / max(user_avg, 0.1)
        
        if ratio > 2.0:
            adjustment_factor = max(0.5, 2.0 / ratio)
            adjusted_count = max(1, int(original_count * adjustment_factor))
            
            adjusted_conditions = original_conditions.copy()
            if count_type == 'sessions':
                adjusted_conditions['count'] = adjusted_count
            else:
                adjusted_conditions['daily_count'] = adjusted_count
            
            result = DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=adjusted_conditions,
                adjustment_factor=adjustment_factor,
                direction=AdjustmentDirection.LOWER,
                reason=f"用户平均{count_type}数({user_avg:.1f})远低于原始门槛({original_count})，已调整为{adjusted_count}",
                based_on_sessions=self._baseline.total_sessions
            )
        else:
            result = DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason=f"用户平均{count_type}数({user_avg:.1f})与原始门槛({original_count})匹配",
                based_on_sessions=self._baseline.total_sessions
            )
        
        with self._lock:
            self._cached_thresholds[achievement_id] = result
        
        return result
    
    def _adjust_focus_threshold(self, achievement_id: str, 
                                 original_conditions: Dict[str, Any]) -> DynamicThreshold:
        original_threshold = original_conditions.get('threshold', 0.9)
        user_avg = self._baseline.avg_focus_score
        
        if user_avg == 0:
            return DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason="数据不足，使用原始门槛",
                based_on_sessions=self._baseline.total_sessions
            )
        
        diff = original_threshold - user_avg
        
        if diff > 0.2:
            adjustment_factor = max(0.8, 1.0 - diff)
            adjusted_threshold = max(0.5, original_threshold * adjustment_factor)
            adjusted_threshold = round(adjusted_threshold, 2)
            
            adjusted_conditions = original_conditions.copy()
            adjusted_conditions['threshold'] = adjusted_threshold
            
            result = DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=adjusted_conditions,
                adjustment_factor=adjustment_threshold / original_threshold,
                direction=AdjustmentDirection.LOWER,
                reason=f"用户平均专注度({user_avg:.0%})远低于原始门槛({original_threshold:.0%})，已调整为{adjusted_threshold:.0%}",
                based_on_sessions=self._baseline.total_sessions
            )
        else:
            result = DynamicThreshold(
                original_value=original_conditions.copy(),
                adjusted_value=original_conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason=f"用户平均专注度({user_avg:.0%})与原始门槛({original_threshold:.0%})匹配",
                based_on_sessions=self._baseline.total_sessions
            )
        
        with self._lock:
            self._cached_thresholds[achievement_id] = result
        
        return result
    
    def check_achievement_conditions(self, 
                                       achievement_id: str,
                                       original_conditions: Dict[str, Any],
                                       session_data: Dict[str, Any],
                                       stats_data: Dict[str, Any],
                                       daily_data: Dict[str, Any] = None) -> Tuple[bool, DynamicThreshold]:
        if not self._enabled:
            return self._check_original_conditions(original_conditions, session_data, stats_data, daily_data), None
        
        threshold = self.get_dynamic_threshold(achievement_id, original_conditions)
        
        adjusted_conditions = threshold.adjusted_value
        
        result = self._check_original_conditions(adjusted_conditions, session_data, stats_data, daily_data)
        
        return result, threshold
    
    def _check_original_conditions(self, conditions: Dict[str, Any],
                                    session_data: Dict[str, Any],
                                    stats_data: Dict[str, Any],
                                    daily_data: Dict[str, Any] = None) -> bool:
        cond_type = conditions.get('type', '')
        
        if cond_type == 'sessions':
            required = conditions.get('count', 0)
            return stats_data.get('total_sessions', 0) >= required
        
        elif cond_type == 'pomodoros':
            daily_count = conditions.get('daily_count', 0)
            today = datetime.now().strftime('%Y-%m-%d')
            return stats_data.get('daily_pomodoros', {}).get(today, 0) >= daily_count
        
        elif cond_type == 'flow':
            duration = conditions.get('duration_minutes', 0)
            flow_minutes = session_data.get('flow_duration_minutes', 0)
            return flow_minutes >= duration
        
        elif cond_type == 'avg_focus':
            threshold = conditions.get('threshold', 0)
            avg_focus = session_data.get('avg_focus', 0)
            return avg_focus >= threshold
        
        elif cond_type == 'no_yawn':
            return session_data.get('total_yawns', 0) == 0
        
        elif cond_type == 'time_window':
            start_hour = conditions.get('start_hour', 0)
            end_hour = conditions.get('end_hour', 24)
            current_hour = datetime.now().hour
            
            if end_hour > 24:
                return (current_hour >= start_hour) or (current_hour < end_hour - 24)
            return start_hour <= current_hour < end_hour
        
        elif cond_type == 'streak':
            days = conditions.get('days_without_force_break', 0)
            return stats_data.get('days_without_force_break', 0) >= days
        
        return False
    
    def get_baseline_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'state': self._state.value,
                'sklearn_available': self._sklearn_available,
                'total_sessions': self._baseline.total_sessions,
                'calibration_sessions': self._baseline.calibration_sessions,
                'min_calibration_required': self.MIN_CALIBRATION_SESSIONS,
                'avg_session_duration': round(self._baseline.avg_session_duration, 2),
                'median_session_duration': round(self._baseline.median_session_duration, 2),
                'avg_focus_score': round(self._baseline.avg_focus_score, 2),
                'avg_flow_duration': round(self._baseline.avg_flow_duration, 2),
                'skill_level': round(self._baseline.skill_level, 2),
                'last_updated': self._baseline.last_updated,
                'cached_thresholds_count': len(self._cached_thresholds)
            }
    
    def get_all_adjustments(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            return {
                aid: {
                    'original': th.original_value,
                    'adjusted': th.adjusted_value,
                    'factor': th.adjustment_factor,
                    'direction': th.direction.value,
                    'reason': th.reason,
                    'based_on_sessions': th.based_on_sessions
                }
                for aid, th in self._cached_thresholds.items()
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def is_active(self) -> bool:
        return self._state == DDRState.ACTIVE
    
    @property
    def is_calibrating(self) -> bool:
        return self._state == DDRState.CALIBRATING
