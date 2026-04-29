import json
import os
import time
import threading
import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from enum import Enum
from collections import deque
import uuid

import config
from core.events import EventType, SessionSavedEvent

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class SessionState(Enum):
    IDLE = "idle"
    ACTIVE = "active"
    PAUSED = "paused"


@dataclass
class FocusDataPoint:
    timestamp: float
    focus_score: float
    fatigue_score: float
    is_in_flow: bool
    yawn_count: int
    frown_count: int


@dataclass
class SessionRecord:
    session_id: str
    start_time: float
    end_time: Optional[float] = None
    duration_minutes: float = 0.0
    avg_focus: float = 0.0
    avg_fatigue: float = 0.0
    min_focus: float = 1.0
    max_focus: float = 0.0
    min_fatigue: float = 0.0
    max_fatigue: float = 0.0
    flow_duration_minutes: float = 0.0
    total_yawns: int = 0
    total_frowns: int = 0
    pomodoros_completed: int = 0
    extensions_used: int = 0
    force_breaks: int = 0
    focus_history: List[Dict[str, Any]] = field(default_factory=list)
    emotion_summary: Dict[str, int] = field(default_factory=dict)


@dataclass
class DailyRecord:
    date: str
    total_sessions: int = 0
    total_focus_minutes: float = 0.0
    total_flow_minutes: float = 0.0
    avg_daily_focus: float = 0.0
    avg_daily_fatigue: float = 0.0
    total_yawns: int = 0
    total_frowns: int = 0
    pomodoros_completed: int = 0
    sessions: List[str] = field(default_factory=list)


class DataStoreService:
    def __init__(self, enabled: bool = True):
        self._enabled = enabled and config.DATA_STORE_ENABLED
        self._lock = threading.RLock()
        
        self._data_dir = config.DATA_STORE_DIRECTORY
        self._sessions_dir = os.path.join(self._data_dir, "sessions")
        self._daily_dir = os.path.join(self._data_dir, "daily")
        
        self._current_session: Optional[SessionRecord] = None
        self._session_state = SessionState.IDLE
        self._data_buffer: deque = deque(maxlen=1000)
        
        self._last_save_time = 0.0
        self._save_interval = config.SESSION_DATA_INTERVAL_SECONDS
        
        self._event_listeners: Dict[EventType, List[callable]] = {}
        
        self._initialize_directories()
        self._cleanup_old_data()
        
        logger.info(f"DataStoreService 初始化完成 (enabled={self._enabled})")
    
    def _initialize_directories(self):
        if not self._enabled:
            return
        
        try:
            os.makedirs(self._data_dir, exist_ok=True)
            os.makedirs(self._sessions_dir, exist_ok=True)
            os.makedirs(self._daily_dir, exist_ok=True)
            logger.info(f"数据目录已初始化: {self._data_dir}")
        except Exception as e:
            logger.error(f"创建数据目录失败: {e}")
    
    def _cleanup_old_data(self):
        if not self._enabled:
            return
        
        retention_days = config.DATA_STORE_RETENTION_DAYS
        cutoff_date = datetime.now() - timedelta(days=retention_days)
        
        try:
            for filename in os.listdir(self._sessions_dir):
                if filename.endswith(".json"):
                    filepath = os.path.join(self._sessions_dir, filename)
                    file_time = datetime.fromtimestamp(os.path.getmtime(filepath))
                    if file_time < cutoff_date:
                        os.remove(filepath)
                        logger.debug(f"已删除过期会话数据: {filename}")
            
            for filename in os.listdir(self._daily_dir):
                if filename.endswith(".json"):
                    filepath = os.path.join(self._daily_dir, filename)
                    file_time = datetime.fromtimestamp(os.path.getmtime(filepath))
                    if file_time < cutoff_date:
                        os.remove(filepath)
                        logger.debug(f"已删除过期日报数据: {filename}")
        
        except Exception as e:
            logger.error(f"清理过期数据失败: {e}")
    
    def add_event_listener(self, event_type: EventType, callback: callable):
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
    
    def start_session(self) -> str:
        if not self._enabled:
            return ""
        
        with self._lock:
            session_id = str(uuid.uuid4())[:8]
            
            self._current_session = SessionRecord(
                session_id=session_id,
                start_time=time.time()
            )
            self._session_state = SessionState.ACTIVE
            self._data_buffer.clear()
            
            logger.info(f"会话已开始: {session_id}")
            return session_id
    
    def end_session(self, pomodoros_completed: int = 0, extensions_used: int = 0, force_breaks: int = 0) -> Optional[SessionRecord]:
        if not self._enabled or self._current_session is None:
            return None
        
        with self._lock:
            if self._session_state == SessionState.IDLE:
                return None
            
            self._current_session.end_time = time.time()
            self._current_session.duration_minutes = (
                self._current_session.end_time - self._current_session.start_time
            ) / 60.0
            
            self._current_session.pomodoros_completed = pomodoros_completed
            self._current_session.extensions_used = extensions_used
            self._current_session.force_breaks = force_breaks
            
            if len(self._data_buffer) > 0:
                focus_scores = [d.focus_score for d in self._data_buffer]
                fatigue_scores = [d.fatigue_score for d in self._data_buffer]
                
                self._current_session.avg_focus = sum(focus_scores) / len(focus_scores)
                self._current_session.avg_fatigue = sum(fatigue_scores) / len(fatigue_scores)
                self._current_session.min_focus = min(focus_scores)
                self._current_session.max_focus = max(focus_scores)
                self._current_session.min_fatigue = min(fatigue_scores)
                self._current_session.max_fatigue = max(fatigue_scores)
                
                flow_count = sum(1 for d in self._data_buffer if d.is_in_flow)
                self._current_session.flow_duration_minutes = (
                    flow_count * self._save_interval / 60.0
                )
                
                if len(self._data_buffer) > 0:
                    last_data = self._data_buffer[-1]
                    self._current_session.total_yawns = last_data.yawn_count
                    self._current_session.total_frowns = last_data.frown_count
                
                self._current_session.focus_history = [
                    {
                        'timestamp': d.timestamp,
                        'focus_score': d.focus_score,
                        'fatigue_score': d.fatigue_score,
                        'is_in_flow': d.is_in_flow
                    }
                    for d in self._data_buffer
                ]
            
            saved_session = self._save_session(self._current_session)
            self._update_daily_record(self._current_session)
            
            self._emit_event(SessionSavedEvent(
                session_id=self._current_session.session_id,
                duration_minutes=self._current_session.duration_minutes,
                avg_focus=self._current_session.avg_focus,
                avg_fatigue=self._current_session.avg_fatigue,
                flow_duration_minutes=self._current_session.flow_duration_minutes,
                total_yawns=self._current_session.total_yawns,
                total_frowns=self._current_session.total_frowns,
                pomodoros_completed=self._current_session.pomodoros_completed
            ))
            
            logger.info(
                f"会话已结束: {self._current_session.session_id}, "
                f"时长: {self._current_session.duration_minutes:.1f}分钟, "
                f"平均专注度: {self._current_session.avg_focus:.2f}"
            )
            
            ended_session = self._current_session
            self._current_session = None
            self._session_state = SessionState.IDLE
            
            return ended_session
    
    def record_data_point(self, focus_score: float, fatigue_score: float, 
                           is_in_flow: bool, yawn_count: int, frown_count: int):
        if not self._enabled or self._session_state != SessionState.ACTIVE:
            return
        
        current_time = time.time()
        
        data_point = FocusDataPoint(
            timestamp=current_time,
            focus_score=focus_score,
            fatigue_score=fatigue_score,
            is_in_flow=is_in_flow,
            yawn_count=yawn_count,
            frown_count=frown_count
        )
        
        with self._lock:
            self._data_buffer.append(data_point)
            
            if current_time - self._last_save_time >= self._save_interval:
                self._last_save_time = current_time
    
    def _save_session(self, session: SessionRecord) -> bool:
        if not self._enabled:
            return False
        
        try:
            session_data = asdict(session)
            session_data['start_time_iso'] = datetime.fromtimestamp(session.start_time).isoformat()
            if session.end_time:
                session_data['end_time_iso'] = datetime.fromtimestamp(session.end_time).isoformat()
            
            filename = f"session_{session.session_id}_{datetime.now().strftime('%Y%m%d')}.json"
            filepath = os.path.join(self._sessions_dir, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(session_data, f, ensure_ascii=False, indent=2)
            
            logger.info(f"会话数据已保存: {filepath}")
            return True
            
        except Exception as e:
            logger.error(f"保存会话数据失败: {e}")
            return False
    
    def _update_daily_record(self, session: SessionRecord):
        if not self._enabled:
            return
        
        try:
            today = datetime.now().strftime('%Y-%m-%d')
            daily_file = os.path.join(self._daily_dir, f"daily_{today}.json")
            
            daily_record: Dict[str, Any] = {
                'date': today,
                'total_sessions': 0,
                'total_focus_minutes': 0.0,
                'total_flow_minutes': 0.0,
                'avg_daily_focus': 0.0,
                'avg_daily_fatigue': 0.0,
                'total_yawns': 0,
                'total_frowns': 0,
                'pomodoros_completed': 0,
                'sessions': [],
                'focus_scores': []
            }
            
            if os.path.exists(daily_file):
                with open(daily_file, 'r', encoding='utf-8') as f:
                    daily_record = json.load(f)
            
            daily_record['total_sessions'] += 1
            daily_record['total_focus_minutes'] += session.duration_minutes
            daily_record['total_flow_minutes'] += session.flow_duration_minutes
            daily_record['total_yawns'] += session.total_yawns
            daily_record['total_frowns'] += session.total_frowns
            daily_record['pomodoros_completed'] += session.pomodoros_completed
            daily_record['sessions'].append(session.session_id)
            daily_record['focus_scores'].append(session.avg_focus)
            
            if daily_record['focus_scores']:
                daily_record['avg_daily_focus'] = sum(daily_record['focus_scores']) / len(daily_record['focus_scores'])
            
            with open(daily_file, 'w', encoding='utf-8') as f:
                json.dump(daily_record, f, ensure_ascii=False, indent=2)
            
            logger.debug(f"日报记录已更新: {daily_file}")
            
        except Exception as e:
            logger.error(f"更新日报记录失败: {e}")
    
    def get_daily_record(self, date: str = None) -> Optional[Dict[str, Any]]:
        if not self._enabled:
            return None
        
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')
        
        daily_file = os.path.join(self._daily_dir, f"daily_{date}.json")
        
        if os.path.exists(daily_file):
            try:
                with open(daily_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"读取日报记录失败: {e}")
        
        return None
    
    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        if not self._enabled:
            return None
        
        try:
            for filename in os.listdir(self._sessions_dir):
                if session_id in filename and filename.endswith(".json"):
                    filepath = os.path.join(self._sessions_dir, filename)
                    with open(filepath, 'r', encoding='utf-8') as f:
                        return json.load(f)
        except Exception as e:
            logger.error(f"读取会话数据失败: {e}")
        
        return None
    
    def get_current_session_status(self) -> Dict[str, Any]:
        with self._lock:
            if self._current_session is None:
                return {
                    'enabled': self._enabled,
                    'session_state': self._session_state.value,
                    'has_active_session': False
                }
            
            elapsed_minutes = (time.time() - self._current_session.start_time) / 60.0
            data_points = len(self._data_buffer)
            
            return {
                'enabled': self._enabled,
                'session_state': self._session_state.value,
                'has_active_session': True,
                'session_id': self._current_session.session_id,
                'elapsed_minutes': round(elapsed_minutes, 2),
                'data_points_collected': data_points
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def has_active_session(self) -> bool:
        with self._lock:
            return self._session_state == SessionState.ACTIVE
