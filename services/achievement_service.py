import json
import os
import time
import threading
import logging
import hashlib
from typing import Dict, Any, List, Optional, Callable, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
import uuid

import config
from core.events import (
    EventType, AchievementUnlockedEvent, AchievementNFTMintedEvent
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class AchievementRarity(Enum):
    COMMON = "common"
    UNCOMMON = "uncommon"
    RARE = "rare"
    EPIC = "epic"
    LEGENDARY = "legendary"


class AdjustmentDirection(Enum):
    LOWER = "lower"
    MAINTAIN = "maintain"
    RAISE = "raise"


RARITY_COLORS = {
    AchievementRarity.COMMON: "#9CA3AF",
    AchievementRarity.UNCOMMON: "#10B981",
    AchievementRarity.RARE: "#3B82F6",
    AchievementRarity.EPIC: "#8B5CF6",
    AchievementRarity.LEGENDARY: "#F59E0B"
}


@dataclass
class AchievementDefinition:
    achievement_id: str
    name: str
    description: str
    rarity: AchievementRarity
    category: str
    icon: str
    conditions: Dict[str, Any]
    points: int = 10
    original_description: str = ""
    
    def __post_init__(self):
        if not self.original_description:
            self.original_description = self.description


@dataclass
class DynamicThreshold:
    achievement_id: str
    original_conditions: Dict[str, Any]
    adjusted_conditions: Dict[str, Any]
    adjustment_factor: float
    direction: AdjustmentDirection
    reason: str
    based_on_sessions: int
    applied_at: float = field(default_factory=time.time)


@dataclass
class UnlockedAchievement:
    achievement_id: str
    unlocked_at: float
    session_id: str
    metadata: Dict[str, Any]
    nft_token: Optional[str] = None
    nft_minted_at: Optional[float] = None
    is_on_chain: bool = False
    threshold_applied: Optional[DynamicThreshold] = None


@dataclass
class SimulatedNFT:
    token_id: str
    achievement_id: str
    minted_at: float
    token_hash: str
    metadata: Dict[str, Any]
    rarity: str


@dataclass
class AdjustmentHistory:
    achievement_id: str
    session_number: int
    user_baseline: Dict[str, Any]
    original_threshold: Any
    adjusted_threshold: Any
    adjustment_factor: float
    timestamp: float


class AchievementService:
    ACHIEVEMENT_DEFINITIONS: List[AchievementDefinition] = [
        AchievementDefinition(
            achievement_id="first_session",
            name="初次专注",
            description="完成第一个工作会话",
            rarity=AchievementRarity.COMMON,
            category="milestone",
            icon="🌟",
            conditions={"type": "sessions", "count": 1},
            points=10
        ),
        AchievementDefinition(
            achievement_id="five_sessions",
            name="稳步前行",
            description="完成5个工作会话",
            rarity=AchievementRarity.UNCOMMON,
            category="milestone",
            icon="📚",
            conditions={"type": "sessions", "count": 5},
            points=25
        ),
        AchievementDefinition(
            achievement_id="twenty_sessions",
            name="专注达人",
            description="完成20个工作会话",
            rarity=AchievementRarity.RARE,
            category="milestone",
            icon="🏆",
            conditions={"type": "sessions", "count": 20},
            points=50
        ),
        AchievementDefinition(
            achievement_id="first_flow",
            name="心流初体验",
            description="首次进入心流状态",
            rarity=AchievementRarity.UNCOMMON,
            category="flow",
            icon="💫",
            conditions={"type": "flow", "duration_minutes": 1},
            points=20
        ),
        AchievementDefinition(
            achievement_id="thirty_minutes_flow",
            name="深度沉浸",
            description="单次心流状态持续30分钟以上",
            rarity=AchievementRarity.RARE,
            category="flow",
            icon="🌊",
            conditions={"type": "flow", "duration_minutes": 30},
            points=50
        ),
        AchievementDefinition(
            achievement_id="sixty_minutes_flow",
            name="忘我境界",
            description="单次心流状态持续60分钟以上",
            rarity=AchievementRarity.EPIC,
            category="flow",
            icon="🌈",
            conditions={"type": "flow", "duration_minutes": 60},
            points=100
        ),
        AchievementDefinition(
            achievement_id="no_yawn_session",
            name="精神焕发",
            description="完成一个没有打哈欠的工作会话",
            rarity=AchievementRarity.COMMON,
            category="health",
            icon="😊",
            conditions={"type": "no_yawn"},
            points=15
        ),
        AchievementDefinition(
            achievement_id="high_focus_session",
            name="高度专注",
            description="完成一个平均专注度超过90%的会话",
            rarity=AchievementRarity.UNCOMMON,
            category="performance",
            icon="🎯",
            conditions={"type": "avg_focus", "threshold": 0.9},
            points=30
        ),
        AchievementDefinition(
            achievement_id="perfect_focus_session",
            name="完美专注",
            description="完成一个平均专注度100%的会话",
            rarity=AchievementRarity.LEGENDARY,
            category="performance",
            icon="👑",
            conditions={"type": "avg_focus", "threshold": 1.0},
            points=200
        ),
        AchievementDefinition(
            achievement_id="five_pomodoros",
            name="番茄大师",
            description="一天内完成5个番茄钟",
            rarity=AchievementRarity.UNCOMMON,
            category="pomodoro",
            icon="🍅",
            conditions={"type": "pomodoros", "daily_count": 5},
            points=30
        ),
        AchievementDefinition(
            achievement_id="early_bird",
            name="早起鸟",
            description="在早上6点到9点之间开始工作",
            rarity=AchievementRarity.RARE,
            category="schedule",
            icon="🌅",
            conditions={"type": "time_window", "start_hour": 6, "end_hour": 9},
            points=40
        ),
        AchievementDefinition(
            achievement_id="night_owl",
            name="夜猫子",
            description="在晚上10点到凌晨2点之间工作",
            rarity=AchievementRarity.RARE,
            category="schedule",
            icon="🦉",
            conditions={"type": "time_window", "start_hour": 22, "end_hour": 26},
            points=40
        ),
        AchievementDefinition(
            achievement_id="no_force_break_week",
            name="钢铁意志",
            description="连续一周没有触发强制休息",
            rarity=AchievementRarity.EPIC,
            category="health",
            icon="💪",
            conditions={"type": "streak", "days_without_force_break": 7},
            points=150
        ),
        AchievementDefinition(
            achievement_id="hundred_sessions",
            name="专注大师",
            description="完成100个工作会话",
            rarity=AchievementRarity.LEGENDARY,
            category="milestone",
            icon="🏅",
            conditions={"type": "sessions", "count": 100},
            points=500
        ),
    ]
    
    DDR_MIN_CALIBRATION_SESSIONS = 5
    DDR_BASELINE_ADJUSTMENT_LOWER_THRESHOLD = 0.5
    DDR_BASELINE_ADJUSTMENT_UPPER_THRESHOLD = 1.5
    DDR_MIN_ADJUSTMENT_FACTOR = 0.3
    DDR_MAX_ADJUSTMENT_FACTOR = 2.0

    def __init__(self, 
                 enabled: bool = True,
                 ddr_service=None,
                 blockchain_service=None):
        self._enabled = enabled and config.ACHIEVEMENT_ENABLED
        self._lock = threading.RLock()
        
        self._ddr_service = ddr_service
        self._blockchain_service = blockchain_service
        
        self._ddr_enabled = (
            self._ddr_service is not None and 
            getattr(self._ddr_service, 'is_enabled', False)
        )
        
        self._blockchain_enabled = (
            self._blockchain_service is not None and 
            getattr(self._blockchain_service, 'is_enabled', False)
        )
        
        self._data_file = config.ACHIEVEMENT_DATA_FILE
        self._simulate_nft = config.ACHIEVEMENT_NFT_SIMULATION
        
        self._unlocked_achievements: Dict[str, UnlockedAchievement] = {}
        self._nft_tokens: Dict[str, SimulatedNFT] = {}
        self._adjustment_history: List[AdjustmentHistory] = []
        
        self._stats: Dict[str, Any] = {
            'total_sessions': 0,
            'total_pomodoros': 0,
            'total_flow_minutes': 0.0,
            'daily_pomodoros': {},
            'days_without_force_break': 0,
            'total_points': 0
        }
        
        self._user_baseline: Dict[str, Any] = {
            'avg_session_duration': 0.0,
            'avg_focus_score': 0.0,
            'avg_flow_duration': 0.0,
            'session_durations': [],
            'focus_scores': [],
            'flow_durations': []
        }
        
        self._definitions_map: Dict[str, AchievementDefinition] = {
            a.achievement_id: a for a in self.ACHIEVEMENT_DEFINITIONS
        }
        
        self._dynamic_thresholds: Dict[str, DynamicThreshold] = {}
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        
        self._load_data()
        
        logger.info(f"AchievementService 初始化完成 (enabled={self._enabled})")
        logger.info(f"  - DDR服务: {'已启用' if self._ddr_enabled else '未启用'}")
        logger.info(f"  - 区块链服务: {'已启用' if self._blockchain_enabled else '未启用'}")
        logger.info(f"  - 已定义 {len(self.ACHIEVEMENT_DEFINITIONS)} 个成就")
    
    def _load_data(self):
        if not self._enabled:
            return
        
        try:
            data_dir = os.path.dirname(self._data_file)
            if data_dir and not os.path.exists(data_dir):
                os.makedirs(data_dir, exist_ok=True)
            
            if os.path.exists(self._data_file):
                with open(self._data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                stats_data = data.get('stats', {})
                self._stats.update(stats_data)
                
                baseline_data = data.get('user_baseline', {})
                self._user_baseline.update(baseline_data)
                
                unlocked_data = data.get('unlocked_achievements', {})
                for aid, ua_data in unlocked_data.items():
                    threshold_data = ua_data.get('threshold_applied')
                    threshold = None
                    if threshold_data:
                        direction_str = threshold_data.get('direction', 'maintain')
                        try:
                            direction = AdjustmentDirection(direction_str)
                        except ValueError:
                            direction = AdjustmentDirection.MAINTAIN
                        
                        threshold = DynamicThreshold(
                            achievement_id=threshold_data.get('achievement_id', ''),
                            original_conditions=threshold_data.get('original_conditions', {}),
                            adjusted_conditions=threshold_data.get('adjusted_conditions', {}),
                            adjustment_factor=threshold_data.get('adjustment_factor', 1.0),
                            direction=direction,
                            reason=threshold_data.get('reason', ''),
                            based_on_sessions=threshold_data.get('based_on_sessions', 0),
                            applied_at=threshold_data.get('applied_at', time.time())
                        )
                    
                    self._unlocked_achievements[aid] = UnlockedAchievement(
                        achievement_id=ua_data.get('achievement_id', aid),
                        unlocked_at=ua_data.get('unlocked_at', time.time()),
                        session_id=ua_data.get('session_id', ''),
                        metadata=ua_data.get('metadata', {}),
                        nft_token=ua_data.get('nft_token'),
                        nft_minted_at=ua_data.get('nft_minted_at'),
                        is_on_chain=ua_data.get('is_on_chain', False),
                        threshold_applied=threshold
                    )
                
                nft_data = data.get('nft_tokens', {})
                for tid, nft in nft_data.items():
                    self._nft_tokens[tid] = SimulatedNFT(
                        token_id=tid,
                        achievement_id=nft.get('achievement_id', ''),
                        minted_at=nft.get('minted_at', time.time()),
                        token_hash=nft.get('token_hash', ''),
                        metadata=nft.get('metadata', {}),
                        rarity=nft.get('rarity', 'common')
                    )
                
                history_data = data.get('adjustment_history', [])
                for h in history_data:
                    self._adjustment_history.append(AdjustmentHistory(
                        achievement_id=h.get('achievement_id', ''),
                        session_number=h.get('session_number', 0),
                        user_baseline=h.get('user_baseline', {}),
                        original_threshold=h.get('original_threshold'),
                        adjusted_threshold=h.get('adjusted_threshold'),
                        adjustment_factor=h.get('adjustment_factor', 1.0),
                        timestamp=h.get('timestamp', time.time())
                    ))
                
                logger.info(
                    f"已加载成就数据: {len(self._unlocked_achievements)} 个已解锁成就, "
                    f"{len(self._nft_tokens)} 个NFT, "
                    f"{len(self._adjustment_history)} 条调整记录"
                )
        
        except Exception as e:
            logger.error(f"加载成就数据失败: {e}")
    
    def _save_data(self):
        if not self._enabled:
            return
        
        try:
            unlocked_dict = {}
            for aid, ua in self._unlocked_achievements.items():
                threshold_dict = None
                if ua.threshold_applied:
                    threshold_dict = {
                        'achievement_id': ua.threshold_applied.achievement_id,
                        'original_conditions': ua.threshold_applied.original_conditions,
                        'adjusted_conditions': ua.threshold_applied.adjusted_conditions,
                        'adjustment_factor': ua.threshold_applied.adjustment_factor,
                        'direction': ua.threshold_applied.direction.value,
                        'reason': ua.threshold_applied.reason,
                        'based_on_sessions': ua.threshold_applied.based_on_sessions,
                        'applied_at': ua.threshold_applied.applied_at
                    }
                
                unlocked_dict[aid] = {
                    'achievement_id': ua.achievement_id,
                    'unlocked_at': ua.unlocked_at,
                    'session_id': ua.session_id,
                    'metadata': ua.metadata,
                    'nft_token': ua.nft_token,
                    'nft_minted_at': ua.nft_minted_at,
                    'is_on_chain': ua.is_on_chain,
                    'threshold_applied': threshold_dict
                }
            
            history_list = []
            for h in self._adjustment_history[-100:]:
                history_list.append({
                    'achievement_id': h.achievement_id,
                    'session_number': h.session_number,
                    'user_baseline': h.user_baseline,
                    'original_threshold': h.original_threshold,
                    'adjusted_threshold': h.adjusted_threshold,
                    'adjustment_factor': h.adjustment_factor,
                    'timestamp': h.timestamp
                })
            
            data = {
                'stats': self._stats,
                'user_baseline': self._user_baseline,
                'unlocked_achievements': unlocked_dict,
                'nft_tokens': {
                    tid: {
                        'token_id': nft.token_id,
                        'achievement_id': nft.achievement_id,
                        'minted_at': nft.minted_at,
                        'token_hash': nft.token_hash,
                        'metadata': nft.metadata,
                        'rarity': nft.rarity
                    }
                    for tid, nft in self._nft_tokens.items()
                },
                'adjustment_history': history_list,
                'saved_at': time.time()
            }
            
            data_dir = os.path.dirname(self._data_file)
            if data_dir and not os.path.exists(data_dir):
                os.makedirs(data_dir, exist_ok=True)
            
            with open(self._data_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logger.debug("成就数据已保存")
        
        except Exception as e:
            logger.error(f"保存成就数据失败: {e}")
    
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
    
    def is_unlocked(self, achievement_id: str) -> bool:
        with self._lock:
            return achievement_id in self._unlocked_achievements
    
    def _update_user_baseline(self, session_data: Dict[str, Any]):
        duration = session_data.get('duration_minutes', 0)
        avg_focus = session_data.get('avg_focus', 0)
        flow_duration = session_data.get('flow_duration_minutes', 0)
        pomodoros = session_data.get('pomodoros_completed', 0)
        
        if duration > 0:
            self._user_baseline['session_durations'].append(duration)
            if len(self._user_baseline['session_durations']) > 50:
                self._user_baseline['session_durations'] = self._user_baseline['session_durations'][-50:]
        
        if avg_focus > 0:
            self._user_baseline['focus_scores'].append(avg_focus)
            if len(self._user_baseline['focus_scores']) > 50:
                self._user_baseline['focus_scores'] = self._user_baseline['focus_scores'][-50:]
        
        if flow_duration >= 0:
            self._user_baseline['flow_durations'].append(flow_duration)
            if len(self._user_baseline['flow_durations']) > 50:
                self._user_baseline['flow_durations'] = self._user_baseline['flow_durations'][-50:]
        
        if len(self._user_baseline['session_durations']) > 0:
            self._user_baseline['avg_session_duration'] = (
                sum(self._user_baseline['session_durations']) / 
                len(self._user_baseline['session_durations'])
            )
        
        if len(self._user_baseline['focus_scores']) > 0:
            self._user_baseline['avg_focus_score'] = (
                sum(self._user_baseline['focus_scores']) / 
                len(self._user_baseline['focus_scores'])
            )
        
        if len(self._user_baseline['flow_durations']) > 0:
            self._user_baseline['avg_flow_duration'] = (
                sum(self._user_baseline['flow_durations']) / 
                len(self._user_baseline['flow_durations'])
            )
        
        logger.debug(
            f"用户基线已更新: "
            f"平均会话时长={self._user_baseline['avg_session_duration']:.1f}分钟, "
            f"平均专注度={self._user_baseline['avg_focus_score']:.1%}, "
            f"平均心流时长={self._user_baseline['avg_flow_duration']:.1f}分钟"
        )
    
    def _calculate_dynamic_threshold(self, achievement_def: AchievementDefinition) -> DynamicThreshold:
        achievement_id = achievement_def.achievement_id
        conditions = achievement_def.conditions
        cond_type = conditions.get('type', '')
        
        total_sessions = self._stats['total_sessions']
        
        if self._ddr_service and hasattr(self._ddr_service, 'get_dynamic_threshold'):
            try:
                return self._ddr_service.get_dynamic_threshold(
                    achievement_id,
                    conditions.copy()
                )
            except Exception as e:
                logger.warning(f"DDR服务获取动态门槛失败，使用本地计算: {e}")
        
        if total_sessions < self.DDR_MIN_CALIBRATION_SESSIONS:
            remaining = self.DDR_MIN_CALIBRATION_SESSIONS - total_sessions
            return DynamicThreshold(
                achievement_id=achievement_id,
                original_conditions=conditions.copy(),
                adjusted_conditions=conditions.copy(),
                adjustment_factor=1.0,
                direction=AdjustmentDirection.MAINTAIN,
                reason=f"校准中，还需{remaining}个会话",
                based_on_sessions=total_sessions
            )
        
        avg_duration = self._user_baseline.get('avg_session_duration', 0)
        avg_focus = self._user_baseline.get('avg_focus_score', 0)
        avg_flow = self._user_baseline.get('avg_flow_duration', 0)
        
        if cond_type == 'flow':
            original_duration = conditions.get('duration_minutes', 30)
            
            if avg_flow == 0:
                return DynamicThreshold(
                    achievement_id=achievement_id,
                    original_conditions=conditions.copy(),
                    adjusted_conditions=conditions.copy(),
                    adjustment_factor=1.0,
                    direction=AdjustmentDirection.MAINTAIN,
                    reason="用户尚未进入过心流状态，使用原始门槛",
                    based_on_sessions=total_sessions
                )
            
            ratio = original_duration / max(avg_flow, 1.0)
            
            if ratio > self.DDR_BASELINE_ADJUSTMENT_UPPER_THRESHOLD:
                target_ratio = 1.0
                adjustment_factor = target_ratio / ratio
                adjustment_factor = max(self.DDR_MIN_ADJUSTMENT_FACTOR, 
                                        min(1.0, adjustment_factor))
                
                adjusted_duration = max(1, int(original_duration * adjustment_factor))
                
                adjusted_conditions = conditions.copy()
                adjusted_conditions['duration_minutes'] = adjusted_duration
                
                return DynamicThreshold(
                    achievement_id=achievement_id,
                    original_conditions=conditions.copy(),
                    adjusted_conditions=adjusted_conditions,
                    adjustment_factor=adjustment_factor,
                    direction=AdjustmentDirection.LOWER,
                    reason=f"用户平均心流时长({avg_flow:.1f}分钟)远低于原始门槛({original_duration}分钟)，已调整为{adjusted_duration}分钟",
                    based_on_sessions=total_sessions
                )
            else:
                return DynamicThreshold(
                    achievement_id=achievement_id,
                    original_conditions=conditions.copy(),
                    adjusted_conditions=conditions.copy(),
                    adjustment_factor=1.0,
                    direction=AdjustmentDirection.MAINTAIN,
                    reason=f"用户平均心流时长({avg_flow:.1f}分钟)与原始门槛({original_duration}分钟)匹配",
                    based_on_sessions=total_sessions
                )
        
        elif cond_type == 'avg_focus':
            original_threshold = conditions.get('threshold', 0.9)
            
            diff = original_threshold - avg_focus
            
            if diff > 0.2 and avg_focus > 0:
                adjustment_factor = max(0.8, 1.0 - diff)
                adjusted_threshold = max(0.5, original_threshold * adjustment_factor)
                adjusted_threshold = round(adjusted_threshold, 2)
                
                adjusted_conditions = conditions.copy()
                adjusted_conditions['threshold'] = adjusted_threshold
                
                return DynamicThreshold(
                    achievement_id=achievement_id,
                    original_conditions=conditions.copy(),
                    adjusted_conditions=adjusted_conditions,
                    adjustment_factor=adjusted_threshold / original_threshold,
                    direction=AdjustmentDirection.LOWER,
                    reason=f"用户平均专注度({avg_focus:.0%})远低于原始门槛({original_threshold:.0%})，已调整为{adjusted_threshold:.0%}",
                    based_on_sessions=total_sessions
                )
            else:
                return DynamicThreshold(
                    achievement_id=achievement_id,
                    original_conditions=conditions.copy(),
                    adjusted_conditions=conditions.copy(),
                    adjustment_factor=1.0,
                    direction=AdjustmentDirection.MAINTAIN,
                    reason=f"用户平均专注度({avg_focus:.0%})与原始门槛({original_threshold:.0%})匹配",
                    based_on_sessions=total_sessions
                )
        
        elif cond_type == 'sessions':
            original_count = conditions.get('count', 1)
            
            if total_sessions >= original_count:
                return DynamicThreshold(
                    achievement_id=achievement_id,
                    original_conditions=conditions.copy(),
                    adjusted_conditions=conditions.copy(),
                    adjustment_factor=1.0,
                    direction=AdjustmentDirection.MAINTAIN,
                    reason="用户已达到原始门槛",
                    based_on_sessions=total_sessions
                )
            
            if avg_duration > 0:
                estimated_time_to_target = (original_count - total_sessions) * avg_duration
                
                if estimated_time_to_target > 180:
                    adjustment_factor = max(0.5, total_sessions / original_count + 0.2)
                    adjusted_count = max(1, int(original_count * adjustment_factor))
                    
                    if total_sessions >= adjusted_count:
                        adjusted_conditions = conditions.copy()
                        adjusted_conditions['count'] = adjusted_count
                        
                        return DynamicThreshold(
                            achievement_id=achievement_id,
                            original_conditions=conditions.copy(),
                            adjusted_conditions=adjusted_conditions,
                            adjustment_factor=adjustment_factor,
                            direction=AdjustmentDirection.LOWER,
                            reason=f"用户进度较慢，已将会话数要求从{original_count}调整为{adjusted_count}",
                            based_on_sessions=total_sessions
                        )
        
        return DynamicThreshold(
            achievement_id=achievement_id,
            original_conditions=conditions.copy(),
            adjusted_conditions=conditions.copy(),
            adjustment_factor=1.0,
            direction=AdjustmentDirection.MAINTAIN,
            reason="无需调整，使用原始门槛",
            based_on_sessions=total_sessions
        )
    
    def _check_conditions(self, conditions: Dict[str, Any],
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
    
    def check_and_unlock(self, session_data: Dict[str, Any], 
                          daily_data: Dict[str, Any] = None) -> List[Dict[str, Any]]:
        if not self._enabled:
            return []
        
        unlocked_results = []
        
        with self._lock:
            self._stats['total_sessions'] += 1
            
            pomodoros = session_data.get('pomodoros_completed', 0)
            self._stats['total_pomodoros'] += pomodoros
            
            flow_minutes = session_data.get('flow_duration_minutes', 0)
            self._stats['total_flow_minutes'] += flow_minutes
            
            today = datetime.now().strftime('%Y-%m-%d')
            if today not in self._stats['daily_pomodoros']:
                self._stats['daily_pomodoros'][today] = 0
            self._stats['daily_pomodoros'][today] += pomodoros
            
            force_break = session_data.get('force_breaks', 0)
            if force_break == 0:
                self._stats['days_without_force_break'] += 1
            else:
                self._stats['days_without_force_break'] = 0
            
            self._update_user_baseline(session_data)
            
            for definition in self.ACHIEVEMENT_DEFINITIONS:
                if self.is_unlocked(definition.achievement_id):
                    continue
                
                threshold = self._calculate_dynamic_threshold(definition)
                
                if threshold.direction != AdjustmentDirection.MAINTAIN:
                    self._dynamic_thresholds[definition.achievement_id] = threshold
                    
                    self._adjustment_history.append(AdjustmentHistory(
                        achievement_id=definition.achievement_id,
                        session_number=self._stats['total_sessions'],
                        user_baseline=self._user_baseline.copy(),
                        original_threshold=threshold.original_conditions,
                        adjusted_threshold=threshold.adjusted_conditions,
                        adjustment_factor=threshold.adjustment_factor,
                        timestamp=time.time()
                    ))
                    
                    logger.info(
                        f"成就门槛已调整: {definition.name} "
                        f"({threshold.direction.value} x{threshold.adjustment_factor:.2f})"
                    )
                
                conditions_to_use = threshold.adjusted_conditions
                
                if self._check_conditions(conditions_to_use, session_data, self._stats, daily_data):
                    result = self._unlock_achievement(
                        definition, 
                        session_data, 
                        threshold if threshold.direction != AdjustmentDirection.MAINTAIN else None
                    )
                    unlocked_results.append(result)
        
        if unlocked_results:
            self._save_data()
        
        return unlocked_results
    
    def _unlock_achievement(self, definition: AchievementDefinition,
                            session_data: Dict[str, Any],
                            applied_threshold: DynamicThreshold = None) -> Dict[str, Any]:
        achievement_id = definition.achievement_id
        
        unlocked = UnlockedAchievement(
            achievement_id=achievement_id,
            unlocked_at=time.time(),
            session_id=session_data.get('session_id', ''),
            metadata={
                'session_avg_focus': session_data.get('avg_focus', 0),
                'session_duration': session_data.get('duration_minutes', 0),
                'total_sessions_at_unlock': self._stats['total_sessions']
            },
            threshold_applied=applied_threshold
        )
        
        self._unlocked_achievements[achievement_id] = unlocked
        self._stats['total_points'] += definition.points
        
        adjusted_desc = definition.description
        if applied_threshold:
            original_cond = applied_threshold.original_conditions
            adjusted_cond = applied_threshold.adjusted_conditions
            
            if original_cond.get('type') == 'flow':
                original = original_cond.get('duration_minutes', 0)
                adjusted = adjusted_cond.get('duration_minutes', 0)
                adjusted_desc = f"单次心流状态持续{adjusted}分钟以上 (原{original}分钟，已根据您的表现动态调整)"
            elif original_cond.get('type') == 'avg_focus':
                original = original_cond.get('threshold', 0)
                adjusted = adjusted_cond.get('threshold', 0)
                adjusted_desc = f"平均专注度超过{adjusted:.0%} (原{original:.0%}，已根据您的表现动态调整)"
            elif original_cond.get('type') == 'sessions':
                original = original_cond.get('count', 0)
                adjusted = adjusted_cond.get('count', 0)
                adjusted_desc = f"完成{adjusted}个工作会话 (原{original}个，已根据您的表现动态调整)"
        
        nft_token = None
        is_on_chain = False
        
        if self._blockchain_service and self._blockchain_service.is_connected:
            try:
                achievement_info = {
                    'achievement_id': achievement_id,
                    'name': definition.name,
                    'description': adjusted_desc,
                    'category': definition.category,
                    'rarity': definition.rarity.value,
                    'icon': definition.icon,
                    'points': definition.points
                }
                
                success, msg, on_chain_nft = self._blockchain_service.mint_nft(
                    achievement_info,
                    {
                        'unlocked_at': unlocked.unlocked_at,
                        'session_id': unlocked.session_id,
                        'total_sessions_at_unlock': self._stats['total_sessions'],
                        'ddr_adjusted': applied_threshold is not None
                    }
                )
                
                if success and on_chain_nft:
                    nft_token = on_chain_nft.transaction_hash
                    unlocked.nft_token = nft_token
                    unlocked.nft_minted_at = on_chain_nft.minted_at
                    unlocked.is_on_chain = True
                    is_on_chain = True
                    
                    logger.info(f"区块链NFT已铸造: {nft_token[:16]}...")
            
            except Exception as e:
                logger.error(f"铸造区块链NFT失败: {e}")
        
        if self._simulate_nft and not is_on_chain:
            nft_token = self._mint_simulated_nft(definition, unlocked, applied_threshold)
            unlocked.nft_token = nft_token.token_id
            unlocked.nft_minted_at = nft_token.minted_at
        
        logger.info(
            f"成就已解锁: {definition.name} ({definition.rarity.value}) "
            f"+{definition.points}点"
            f"{' (DDR已调整)' if applied_threshold else ''}"
            f"{' (已上链)' if is_on_chain else ''}"
        )
        
        self._emit_event(AchievementUnlockedEvent(
            achievement_id=achievement_id,
            achievement_name=definition.name,
            achievement_description=adjusted_desc,
            achievement_rarity=definition.rarity.value,
            unlocked_at=datetime.fromtimestamp(unlocked.unlocked_at)
        ))
        
        if nft_token:
            if is_on_chain:
                self._emit_event(AchievementNFTMintedEvent(
                    nft_id=nft_token,
                    achievement_id=achievement_id,
                    token_hash=nft_token,
                    minted_at=datetime.fromtimestamp(unlocked.nft_minted_at),
                    metadata={
                        'is_on_chain': True,
                        'ddr_adjusted': applied_threshold is not None
                    }
                ))
            else:
                self._emit_event(AchievementNFTMintedEvent(
                    nft_id=nft_token.token_id,
                    achievement_id=achievement_id,
                    token_hash=nft_token.token_hash,
                    minted_at=datetime.fromtimestamp(nft_token.minted_at),
                    metadata=nft_token.metadata
                ))
        
        return {
            'achievement_id': achievement_id,
            'name': definition.name,
            'description': adjusted_desc,
            'rarity': definition.rarity.value,
            'icon': definition.icon,
            'points': definition.points,
            'unlocked_at': unlocked.unlocked_at,
            'nft_token': unlocked.nft_token,
            'is_on_chain': is_on_chain,
            'ddr_adjusted': applied_threshold is not None,
            'adjustment_info': {
                'direction': applied_threshold.direction.value if applied_threshold else None,
                'factor': applied_threshold.adjustment_factor if applied_threshold else None,
                'reason': applied_threshold.reason if applied_threshold else None
            } if applied_threshold else None
        }
    
    def _mint_simulated_nft(self, definition: AchievementDefinition,
                            unlocked: UnlockedAchievement,
                            applied_threshold: DynamicThreshold = None) -> SimulatedNFT:
        token_id = str(uuid.uuid4())[:12]
        
        hash_input = (
            f"{token_id}{definition.achievement_id}{unlocked.unlocked_at}"
            f"{self._stats['total_sessions']}{time.time()}"
        )
        
        token_hash = hashlib.sha256(hash_input.encode()).hexdigest()
        
        prefix = "0" * config.NFT_DIFFICULTY
        nonce = 0
        while not token_hash.startswith(prefix):
            nonce += 1
            hash_input = f"{token_id}{definition.achievement_id}{unlocked.unlocked_at}{nonce}"
            token_hash = hashlib.sha256(hash_input.encode()).hexdigest()
        
        nft = SimulatedNFT(
            token_id=token_id,
            achievement_id=definition.achievement_id,
            minted_at=time.time(),
            token_hash=token_hash,
            metadata={
                'name': definition.name,
                'description': definition.description,
                'rarity': definition.rarity.value,
                'icon': definition.icon,
                'points': definition.points,
                'unlocked_at': unlocked.unlocked_at,
                'session_id': unlocked.session_id,
                'ddr_adjusted': applied_threshold is not None,
                'nonce': nonce
            },
            rarity=definition.rarity.value
        )
        
        self._nft_tokens[token_id] = nft
        
        logger.info(f"模拟NFT已铸造: {token_id} (哈希: {token_hash[:16]}...)")
        
        return nft
    
    def get_baseline_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'total_sessions': self._stats['total_sessions'],
                'calibration_complete': self._stats['total_sessions'] >= self.DDR_MIN_CALIBRATION_SESSIONS,
                'min_calibration_sessions': self.DDR_MIN_CALIBRATION_SESSIONS,
                'avg_session_duration': round(self._user_baseline.get('avg_session_duration', 0), 2),
                'avg_focus_score': round(self._user_baseline.get('avg_focus_score', 0), 2),
                'avg_flow_duration': round(self._user_baseline.get('avg_flow_duration', 0), 2),
                'ddr_enabled': self._ddr_enabled,
                'blockchain_enabled': self._blockchain_enabled
            }
    
    def get_dynamic_thresholds(self) -> Dict[str, Any]:
        with self._lock:
            result = {}
            for aid, th in self._dynamic_thresholds.items():
                definition = self._definitions_map.get(aid)
                result[aid] = {
                    'name': definition.name if definition else aid,
                    'original_conditions': th.original_conditions,
                    'adjusted_conditions': th.adjusted_conditions,
                    'adjustment_factor': th.adjustment_factor,
                    'direction': th.direction.value,
                    'reason': th.reason,
                    'based_on_sessions': th.based_on_sessions
                }
            return result
    
    def get_adjustment_history(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    'achievement_id': h.achievement_id,
                    'session_number': h.session_number,
                    'original_threshold': h.original_threshold,
                    'adjusted_threshold': h.adjusted_threshold,
                    'adjustment_factor': h.adjustment_factor,
                    'timestamp': h.timestamp
                }
                for h in self._adjustment_history[-20:]
            ]
    
    def get_unlocked_achievements(self) -> List[Dict[str, Any]]:
        with self._lock:
            result = []
            for aid, ua in self._unlocked_achievements.items():
                definition = self._definitions_map.get(aid)
                if definition:
                    ddr_info = None
                    if ua.threshold_applied:
                        ddr_info = {
                            'direction': ua.threshold_applied.direction.value,
                            'factor': ua.threshold_applied.adjustment_factor,
                            'reason': ua.threshold_applied.reason,
                            'original_conditions': ua.threshold_applied.original_conditions,
                            'adjusted_conditions': ua.threshold_applied.adjusted_conditions
                        }
                    
                    result.append({
                        'achievement_id': aid,
                        'name': definition.name,
                        'description': definition.description,
                        'rarity': definition.rarity.value,
                        'icon': definition.icon,
                        'points': definition.points,
                        'unlocked_at': ua.unlocked_at,
                        'session_id': ua.session_id,
                        'nft_token': ua.nft_token,
                        'is_on_chain': ua.is_on_chain,
                        'ddr_adjusted': ua.threshold_applied is not None,
                        'ddr_info': ddr_info
                    })
            return result
    
    def get_nft_collection(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    'token_id': nft.token_id,
                    'achievement_id': nft.achievement_id,
                    'token_hash': nft.token_hash,
                    'minted_at': nft.minted_at,
                    'metadata': nft.metadata,
                    'rarity': nft.rarity,
                    'is_on_chain': False
                }
                for nft in self._nft_tokens.values()
            ]
    
    def get_all_definitions(self, include_dynamic: bool = True) -> List[Dict[str, Any]]:
        result = []
        for a in self.ACHIEVEMENT_DEFINITIONS:
            threshold = None
            if include_dynamic and self._stats['total_sessions'] > 0:
                threshold = self._calculate_dynamic_threshold(a)
            
            result.append({
                'achievement_id': a.achievement_id,
                'name': a.name,
                'description': a.description,
                'rarity': a.rarity.value,
                'category': a.category,
                'icon': a.icon,
                'points': a.points,
                'conditions': a.conditions,
                'is_unlocked': self.is_unlocked(a.achievement_id),
                'dynamic_threshold': {
                    'adjusted_conditions': threshold.adjusted_conditions,
                    'adjustment_factor': threshold.adjustment_factor,
                    'direction': threshold.direction.value,
                    'reason': threshold.reason
                } if threshold and threshold.direction != AdjustmentDirection.MAINTAIN else None
            })
        return result
    
    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'total_sessions': self._stats['total_sessions'],
                'total_pomodoros': self._stats['total_pomodoros'],
                'total_flow_minutes': round(self._stats['total_flow_minutes'], 2),
                'total_points': self._stats['total_points'],
                'unlocked_count': len(self._unlocked_achievements),
                'nft_count': len(self._nft_tokens),
                'days_without_force_break': self._stats['days_without_force_break'],
                'ddr_enabled': self._ddr_enabled,
                'blockchain_enabled': self._blockchain_enabled
            }
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'simulate_nft': self._simulate_nft,
                'ddr_enabled': self._ddr_enabled,
                'blockchain_enabled': self._blockchain_enabled,
                'total_definitions': len(self.ACHIEVEMENT_DEFINITIONS),
                'unlocked_count': len(self._unlocked_achievements),
                'nft_count': len(self._nft_tokens),
                'total_points': self._stats['total_points'],
                'adjustment_history_count': len(self._adjustment_history)
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def ddr_enabled(self) -> bool:
        return self._ddr_enabled
    
    @property
    def blockchain_enabled(self) -> bool:
        return self._blockchain_enabled
