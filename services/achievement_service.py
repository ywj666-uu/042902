import json
import os
import time
import threading
import logging
import hashlib
from typing import Dict, Any, List, Optional, Callable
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


@dataclass
class UnlockedAchievement:
    achievement_id: str
    unlocked_at: float
    session_id: str
    metadata: Dict[str, Any]
    nft_token: Optional[str] = None
    nft_minted_at: Optional[float] = None


@dataclass
class SimulatedNFT:
    token_id: str
    achievement_id: str
    minted_at: float
    token_hash: str
    metadata: Dict[str, Any]
    rarity: str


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

    def __init__(self, enabled: bool = True):
        self._enabled = enabled and config.ACHIEVEMENT_ENABLED
        self._lock = threading.RLock()
        
        self._data_file = config.ACHIEVEMENT_DATA_FILE
        self._simulate_nft = config.ACHIEVEMENT_NFT_SIMULATION
        
        self._unlocked_achievements: Dict[str, UnlockedAchievement] = {}
        self._nft_tokens: Dict[str, SimulatedNFT] = {}
        self._stats: Dict[str, Any] = {
            'total_sessions': 0,
            'total_pomodoros': 0,
            'total_flow_minutes': 0.0,
            'daily_pomodoros': {},
            'days_without_force_break': 0,
            'total_points': 0
        }
        
        self._definitions_map: Dict[str, AchievementDefinition] = {
            a.achievement_id: a for a in self.ACHIEVEMENT_DEFINITIONS
        }
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        
        self._load_data()
        
        logger.info(f"AchievementService 初始化完成 (enabled={self._enabled})")
        logger.info(f"已定义 {len(self.ACHIEVEMENT_DEFINITIONS)} 个成就")
    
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
                
                unlocked_data = data.get('unlocked_achievements', {})
                for aid, ua_data in unlocked_data.items():
                    self._unlocked_achievements[aid] = UnlockedAchievement(
                        achievement_id=ua_data.get('achievement_id', aid),
                        unlocked_at=ua_data.get('unlocked_at', time.time()),
                        session_id=ua_data.get('session_id', ''),
                        metadata=ua_data.get('metadata', {}),
                        nft_token=ua_data.get('nft_token'),
                        nft_minted_at=ua_data.get('nft_minted_at')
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
                
                logger.info(
                    f"已加载成就数据: {len(self._unlocked_achievements)} 个已解锁成就, "
                    f"{len(self._nft_tokens)} 个NFT"
                )
        
        except Exception as e:
            logger.error(f"加载成就数据失败: {e}")
    
    def _save_data(self):
        if not self._enabled:
            return
        
        try:
            data = {
                'stats': self._stats,
                'unlocked_achievements': {
                    aid: {
                        'achievement_id': ua.achievement_id,
                        'unlocked_at': ua.unlocked_at,
                        'session_id': ua.session_id,
                        'metadata': ua.metadata,
                        'nft_token': ua.nft_token,
                        'nft_minted_at': ua.nft_minted_at
                    }
                    for aid, ua in self._unlocked_achievements.items()
                },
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
    
    def check_and_unlock(self, session_data: Dict[str, Any], 
                          daily_data: Dict[str, Any] = None) -> List[str]:
        if not self._enabled:
            return []
        
        unlocked = []
        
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
            
            conditions_to_check = [
                ('sessions', self._stats['total_sessions']),
                ('pomodoros', self._stats['daily_pomodoros'].get(today, 0)),
                ('flow', flow_minutes),
                ('avg_focus', session_data.get('avg_focus', 0)),
                ('no_yawn', session_data.get('total_yawns', 0) == 0),
                ('time_window', datetime.now().hour),
            ]
            
            for definition in self.ACHIEVEMENT_DEFINITIONS:
                if self.is_unlocked(definition.achievement_id):
                    continue
                
                if self._check_conditions(definition, session_data, daily_data):
                    unlocked.append(self._unlock_achievement(definition, session_data))
        
        if unlocked:
            self._save_data()
        
        return unlocked
    
    def _check_conditions(self, definition: AchievementDefinition,
                          session_data: Dict[str, Any],
                          daily_data: Dict[str, Any] = None) -> bool:
        conditions = definition.conditions
        cond_type = conditions.get('type', '')
        
        if cond_type == 'sessions':
            required = conditions.get('count', 0)
            return self._stats['total_sessions'] >= required
        
        elif cond_type == 'pomodoros':
            daily_count = conditions.get('daily_count', 0)
            today = datetime.now().strftime('%Y-%m-%d')
            return self._stats['daily_pomodoros'].get(today, 0) >= daily_count
        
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
            return self._stats['days_without_force_break'] >= days
        
        return False
    
    def _unlock_achievement(self, definition: AchievementDefinition,
                            session_data: Dict[str, Any]) -> str:
        achievement_id = definition.achievement_id
        
        unlocked = UnlockedAchievement(
            achievement_id=achievement_id,
            unlocked_at=time.time(),
            session_id=session_data.get('session_id', ''),
            metadata={
                'session_avg_focus': session_data.get('avg_focus', 0),
                'session_duration': session_data.get('duration_minutes', 0),
                'total_sessions_at_unlock': self._stats['total_sessions']
            }
        )
        
        self._unlocked_achievements[achievement_id] = unlocked
        self._stats['total_points'] += definition.points
        
        nft_token = None
        if self._simulate_nft:
            nft_token = self._mint_simulated_nft(definition, unlocked)
            unlocked.nft_token = nft_token.token_id
            unlocked.nft_minted_at = nft_token.minted_at
        
        logger.info(
            f"成就已解锁: {definition.name} ({definition.rarity.value}) "
            f"+{definition.points}点"
        )
        
        self._emit_event(AchievementUnlockedEvent(
            achievement_id=achievement_id,
            achievement_name=definition.name,
            achievement_description=definition.description,
            achievement_rarity=definition.rarity.value,
            unlocked_at=datetime.fromtimestamp(unlocked.unlocked_at)
        ))
        
        if nft_token:
            self._emit_event(AchievementNFTMintedEvent(
                nft_id=nft_token.token_id,
                achievement_id=achievement_id,
                token_hash=nft_token.token_hash,
                minted_at=datetime.fromtimestamp(nft_token.minted_at),
                metadata=nft_token.metadata
            ))
        
        return achievement_id
    
    def _mint_simulated_nft(self, definition: AchievementDefinition,
                            unlocked: UnlockedAchievement) -> SimulatedNFT:
        token_id = str(uuid.uuid4())[:12]
        
        hash_input = (
            f"{token_id}{definition.achievement_id}{unlocked.unlocked_at}"
            f"{self._stats['total_sessions']}"
        )
        
        token_hash = hashlib.sha256(hash_input.encode()).hexdigest()
        
        prefix = "0" * config.NFT_DIFFICULTY
        while not token_hash.startswith(prefix):
            hash_input += str(time.time())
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
                'session_id': unlocked.session_id
            },
            rarity=definition.rarity.value
        )
        
        self._nft_tokens[token_id] = nft
        
        logger.info(f"模拟NFT已铸造: {token_id} (哈希: {token_hash[:16]}...)")
        
        return nft
    
    def get_unlocked_achievements(self) -> List[Dict[str, Any]]:
        with self._lock:
            result = []
            for aid, ua in self._unlocked_achievements.items():
                definition = self._definitions_map.get(aid)
                if definition:
                    result.append({
                        'achievement_id': aid,
                        'name': definition.name,
                        'description': definition.description,
                        'rarity': definition.rarity.value,
                        'icon': definition.icon,
                        'points': definition.points,
                        'unlocked_at': ua.unlocked_at,
                        'session_id': ua.session_id,
                        'nft_token': ua.nft_token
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
                    'rarity': nft.rarity
                }
                for nft in self._nft_tokens.values()
            ]
    
    def get_all_definitions(self) -> List[Dict[str, Any]]:
        return [
            {
                'achievement_id': a.achievement_id,
                'name': a.name,
                'description': a.description,
                'rarity': a.rarity.value,
                'category': a.category,
                'icon': a.icon,
                'points': a.points,
                'is_unlocked': self.is_unlocked(a.achievement_id)
            }
            for a in self.ACHIEVEMENT_DEFINITIONS
        ]
    
    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'total_sessions': self._stats['total_sessions'],
                'total_pomodoros': self._stats['total_pomodoros'],
                'total_flow_minutes': round(self._stats['total_flow_minutes'], 2),
                'total_points': self._stats['total_points'],
                'unlocked_count': len(self._unlocked_achievements),
                'nft_count': len(self._nft_tokens),
                'days_without_force_break': self._stats['days_without_force_break']
            }
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'simulate_nft': self._simulate_nft,
                'total_definitions': len(self.ACHIEVEMENT_DEFINITIONS),
                'unlocked_count': len(self._unlocked_achievements),
                'nft_count': len(self._nft_tokens),
                'total_points': self._stats['total_points']
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
