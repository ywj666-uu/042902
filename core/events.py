from enum import Enum, auto
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List
from datetime import datetime
import numpy as np


class EventType(Enum):
    FACE_DETECTED = auto()
    FACE_LOST = auto()
    FOCUS_UPDATE = auto()
    FATIGUE_UPDATE = auto()
    FLOW_STATE_CHANGED = auto()
    TIMER_TICK = auto()
    TIMER_STATE_CHANGED = auto()
    WORK_FINISHED = auto()
    BREAK_FINISHED = auto()
    EXTENSION_APPLIED = auto()
    FORCE_BREAK_TRIGGERED = auto()
    CAMERA_ERROR = auto()
    CAMERA_RECOVERED = auto()
    NOTIFICATION = auto()
    APPLICATION_SHUTDOWN = auto()
    RESTRICTION_STARTED = auto()
    RESTRICTION_ENDED = auto()
    RESTRICTION_WARNING = auto()
    SESSION_SAVED = auto()
    REVIEW_GENERATED = auto()
    SYNC_CLIENT_CONNECTED = auto()
    SYNC_CLIENT_DISCONNECTED = auto()
    SYNC_STATE_SYNCED = auto()
    ACHIEVEMENT_UNLOCKED = auto()
    ACHIEVEMENT_NFT_MINTED = auto()


@dataclass
class Event:
    event_type: EventType
    timestamp: datetime = field(default_factory=datetime.now)
    data: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'event_type': self.event_type.name,
            'timestamp': self.timestamp.isoformat(),
            'data': self.data
        }


@dataclass
class FaceDetectedEvent(Event):
    event_type: EventType = EventType.FACE_DETECTED
    face_info: Dict[str, int] = field(default_factory=dict)
    eye_info: Dict[str, Any] = field(default_factory=dict)
    mouth_info: Dict[str, Any] = field(default_factory=dict)
    emotion_info: Dict[str, Any] = field(default_factory=dict)
    frame: Optional[np.ndarray] = None


@dataclass
class FaceLostEvent(Event):
    event_type: EventType = EventType.FACE_LOST


@dataclass
class FocusUpdateEvent(Event):
    event_type: EventType = EventType.FOCUS_UPDATE
    focus_score: float = 1.0
    smoothed_focus: float = 1.0


@dataclass
class FatigueUpdateEvent(Event):
    event_type: EventType = EventType.FATIGUE_UPDATE
    fatigue_score: float = 0.0
    yawn_count: int = 0
    frown_count: int = 0


@dataclass
class FlowStateEvent(Event):
    event_type: EventType = EventType.FLOW_STATE_CHANGED
    is_in_flow: bool = False
    flow_duration_seconds: float = 0.0


@dataclass
class TimerTickEvent(Event):
    event_type: EventType = EventType.TIMER_TICK
    remaining_seconds: int = 0
    total_seconds: int = 0


@dataclass
class TimerStateChangedEvent(Event):
    event_type: EventType = EventType.TIMER_STATE_CHANGED
    old_state: str = ""
    new_state: str = ""


@dataclass
class WorkFinishedEvent(Event):
    event_type: EventType = EventType.WORK_FINISHED
    completed_count: int = 0
    is_long_break_next: bool = False


@dataclass
class BreakFinishedEvent(Event):
    event_type: EventType = EventType.BREAK_FINISHED
    break_type: str = "short"


@dataclass
class ExtensionEvent(Event):
    event_type: EventType = EventType.EXTENSION_APPLIED
    minutes_added: int = 0
    extension_count: int = 0
    max_extensions: int = 0


@dataclass
class ForceBreakEvent(Event):
    event_type: EventType = EventType.FORCE_BREAK_TRIGGERED
    reason: str = "fatigue"
    fatigue_score: float = 0.0


@dataclass
class CameraErrorEvent(Event):
    event_type: EventType = EventType.CAMERA_ERROR
    error_message: str = ""
    error_type: str = ""
    recoverable: bool = True


@dataclass
class CameraRecoveredEvent(Event):
    event_type: EventType = EventType.CAMERA_RECOVERED
    recovery_attempts: int = 0


@dataclass
class NotificationEvent(Event):
    event_type: EventType = EventType.NOTIFICATION
    title: str = ""
    message: str = ""
    notification_type: str = "info"
    auto_close_ms: int = 0


@dataclass
class RestrictionStartedEvent(Event):
    event_type: EventType = EventType.RESTRICTION_STARTED
    reason: str = "high_fatigue"
    duration_seconds: int = 30
    fatigue_score: float = 0.0
    ignore_count: int = 0


@dataclass
class RestrictionEndedEvent(Event):
    event_type: EventType = EventType.RESTRICTION_ENDED
    reason: str = "timeout"
    duration_seconds: int = 30


@dataclass
class RestrictionWarningEvent(Event):
    event_type: EventType = EventType.RESTRICTION_WARNING
    warning_level: int = 1
    fatigue_score: float = 0.0
    remaining_ignores: int = 2


@dataclass
class SessionSavedEvent(Event):
    event_type: EventType = EventType.SESSION_SAVED
    session_id: str = ""
    duration_minutes: float = 0.0
    avg_focus: float = 0.0
    avg_fatigue: float = 0.0
    flow_duration_minutes: float = 0.0
    total_yawns: int = 0
    total_frowns: int = 0
    pomodoros_completed: int = 0


@dataclass
class ReviewGeneratedEvent(Event):
    event_type: EventType = EventType.REVIEW_GENERATED
    review_date: str = ""
    review_id: str = ""
    summary: str = ""
    insights: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    mood_analysis: str = ""
    productivity_score: float = 0.0


@dataclass
class SyncClientConnectedEvent(Event):
    event_type: EventType = EventType.SYNC_CLIENT_CONNECTED
    client_id: str = ""
    client_type: str = "mobile"
    connection_time: datetime = field(default_factory=datetime.now)


@dataclass
class SyncClientDisconnectedEvent(Event):
    event_type: EventType = EventType.SYNC_CLIENT_DISCONNECTED
    client_id: str = ""
    reason: str = "normal"


@dataclass
class SyncStateSyncedEvent(Event):
    event_type: EventType = EventType.SYNC_STATE_SYNCED
    state_type: str = ""
    state_data: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AchievementUnlockedEvent(Event):
    event_type: EventType = EventType.ACHIEVEMENT_UNLOCKED
    achievement_id: str = ""
    achievement_name: str = ""
    achievement_description: str = ""
    achievement_rarity: str = "common"
    unlocked_at: datetime = field(default_factory=datetime.now)


@dataclass
class AchievementNFTMintedEvent(Event):
    event_type: EventType = EventType.ACHIEVEMENT_NFT_MINTED
    nft_id: str = ""
    achievement_id: str = ""
    token_hash: str = ""
    minted_at: datetime = field(default_factory=datetime.now)
    metadata: Dict[str, Any] = field(default_factory=dict)
