import json
import os
import time
import threading
import logging
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
import uuid

import config
from core.events import EventType, ReviewGeneratedEvent

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class ReviewStatus(Enum):
    IDLE = "idle"
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class ReviewResult:
    review_id: str
    review_date: str
    generated_at: datetime
    summary: str
    insights: List[str]
    suggestions: List[str]
    mood_analysis: str
    productivity_score: float
    focus_analysis: str
    fatigue_analysis: str
    raw_response: str


class ReviewService:
    SYSTEM_PROMPT = """你是一位专业的生产力教练和心理健康顾问。你的任务是分析用户的专注度数据，生成有洞察力、有温度的每日复盘报告。

分析要点：
1. 专注度分析：平均专注度、心流状态时长、专注波动情况
2. 疲劳分析：平均疲劳度、打哈欠和皱眉次数、疲劳趋势
3. 情绪模式：从数据中推断用户可能的情绪状态
4. 改进建议：基于数据给出具体、可执行的建议

报告风格：
- 温暖、鼓励、有同理心
- 避免过于机械的语言
- 给予积极反馈，同时指出改进空间
- 语言简洁但有深度

请以JSON格式返回结果，包含以下字段：
{
    "summary": "一句话总结今日整体表现",
    "insights": ["3-5个关键洞察点"],
    "suggestions": ["3-5个具体改进建议"],
    "mood_analysis": "对用户情绪状态的分析",
    "focus_analysis": "详细的专注度分析",
    "fatigue_analysis": "详细的疲劳分析",
    "productivity_score": 0.0到1.0之间的分数
}"""

    def __init__(self, enabled: bool = True):
        self._enabled = enabled and config.REVIEW_ENABLED
        self._lock = threading.RLock()
        
        self._api_key = config.QWEN_API_KEY
        self._model = config.QWEN_MODEL
        self._base_url = config.QWEN_BASE_URL
        
        self._status = ReviewStatus.IDLE
        self._last_review: Optional[ReviewResult] = None
        self._review_history: Dict[str, ReviewResult] = {}
        
        self._data_dir = config.DATA_STORE_DIRECTORY
        self._reviews_dir = os.path.join(self._data_dir, "reviews")
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        
        self._openai_available = False
        self._client = None
        
        try:
            from openai import OpenAI
            self._client = OpenAI
            self._openai_available = True
            logger.info("OpenAI 库已加载，LLM复盘功能可用")
        except ImportError:
            logger.warning("OpenAI 库未安装，LLM复盘功能将不可用。运行: pip install openai")
            self._openai_available = False
        
        self._initialize_directory()
        
        logger.info(f"ReviewService 初始化完成 (enabled={self._enabled})")
    
    def _initialize_directory(self):
        if not self._enabled:
            return
        
        try:
            os.makedirs(self._reviews_dir, exist_ok=True)
        except Exception as e:
            logger.error(f"创建复盘目录失败: {e}")
    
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
    
    def is_ready(self) -> bool:
        if not self._enabled:
            return False
        if not self._openai_available:
            return False
        if not self._api_key:
            logger.warning("QWEN_API_KEY 未配置，LLM复盘功能不可用")
            return False
        return True
    
    def generate_review(self, daily_data: Dict[str, Any], 
                        session_data_list: List[Dict[str, Any]] = None) -> Optional[ReviewResult]:
        if not self.is_ready():
            logger.warning("ReviewService 未就绪，无法生成复盘")
            return None
        
        with self._lock:
            if self._status == ReviewStatus.GENERATING:
                logger.warning("复盘正在生成中，请等待完成")
                return None
            
            self._status = ReviewStatus.GENERATING
        
        try:
            review_date = daily_data.get('date', datetime.now().strftime('%Y-%m-%d'))
            
            context = self._build_context(daily_data, session_data_list or [])
            
            user_prompt = f"""请基于以下数据分析用户今日的工作状态：

日期：{review_date}

{context}

请给出温暖、有洞察力的复盘报告。"""
            
            response = self._call_llm_api(user_prompt)
            
            if response is None:
                with self._lock:
                    self._status = ReviewStatus.FAILED
                return None
            
            review_result = self._parse_response(response, review_date)
            
            if review_result:
                with self._lock:
                    self._last_review = review_result
                    self._review_history[review_date] = review_result
                    self._status = ReviewStatus.COMPLETED
                
                self._save_review(review_result)
                
                self._emit_event(ReviewGeneratedEvent(
                    review_date=review_result.review_date,
                    review_id=review_result.review_id,
                    summary=review_result.summary,
                    insights=review_result.insights,
                    suggestions=review_result.suggestions,
                    mood_analysis=review_result.mood_analysis,
                    productivity_score=review_result.productivity_score
                ))
                
                logger.info(f"复盘报告已生成: {review_date}")
            
            return review_result
            
        except Exception as e:
            logger.error(f"生成复盘报告失败: {e}")
            with self._lock:
                self._status = ReviewStatus.FAILED
            return None
    
    def _build_context(self, daily_data: Dict[str, Any], 
                       session_data_list: List[Dict[str, Any]]) -> str:
        lines = []
        
        total_sessions = daily_data.get('total_sessions', 0)
        total_focus_minutes = daily_data.get('total_focus_minutes', 0)
        total_flow_minutes = daily_data.get('total_flow_minutes', 0)
        avg_focus = daily_data.get('avg_daily_focus', 0)
        total_yawns = daily_data.get('total_yawns', 0)
        total_frowns = daily_data.get('total_frowns', 0)
        pomodoros = daily_data.get('pomodoros_completed', 0)
        
        lines.append(f"今日统计：")
        lines.append(f"- 工作会话数：{total_sessions} 个")
        lines.append(f"- 总专注时长：{total_focus_minutes:.1f} 分钟")
        lines.append(f"- 心流状态时长：{total_flow_minutes:.1f} 分钟")
        lines.append(f"- 平均专注度：{avg_focus:.1%}")
        lines.append(f"- 完成番茄钟：{pomodoros} 个")
        lines.append(f"- 打哈欠次数：{total_yawns} 次")
        lines.append(f"- 皱眉次数：{total_frowns} 次")
        
        if session_data_list:
            lines.append("\n各会话详情：")
            for i, session in enumerate(session_data_list, 1):
                duration = session.get('duration_minutes', 0)
                avg_f = session.get('avg_focus', 0)
                avg_fatigue = session.get('avg_fatigue', 0)
                flow = session.get('flow_duration_minutes', 0)
                
                lines.append(f"\n会话 {i}：")
                lines.append(f"  - 时长：{duration:.1f} 分钟")
                lines.append(f"  - 平均专注度：{avg_f:.1%}")
                lines.append(f"  - 平均疲劳度：{avg_fatigue:.1%}")
                lines.append(f"  - 心流时长：{flow:.1f} 分钟")
        
        if total_yawns > 5 or total_frowns > 5:
            lines.append("\n疲劳指标：")
            if total_yawns > 5:
                lines.append(f"- 打哈欠较多（{total_yawns}次），可能存在疲劳")
            if total_frowns > 5:
                lines.append(f"- 皱眉较多（{total_frowns}次），可能存在压力或困惑")
        
        if total_flow_minutes > 60:
            lines.append(f"\n亮点：今日心流状态长达 {total_flow_minutes:.1f} 分钟，表现出色！")
        
        return "\n".join(lines)
    
    def _call_llm_api(self, user_prompt: str) -> Optional[str]:
        if not self._openai_available or not self._client:
            return None
        
        try:
            from openai import OpenAI
            
            client = OpenAI(
                api_key=self._api_key,
                base_url=self._base_url
            )
            
            response = client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.7,
                max_tokens=2000
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            logger.error(f"调用LLM API失败: {e}")
            return None
    
    def _parse_response(self, response: str, review_date: str) -> Optional[ReviewResult]:
        try:
            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            
            if json_start == -1 or json_end == 0:
                logger.error("响应中未找到JSON格式数据")
                return None
            
            json_str = response[json_start:json_end]
            data = json.loads(json_str)
            
            review_id = str(uuid.uuid4())[:8]
            
            return ReviewResult(
                review_id=review_id,
                review_date=review_date,
                generated_at=datetime.now(),
                summary=data.get('summary', ''),
                insights=data.get('insights', []),
                suggestions=data.get('suggestions', []),
                mood_analysis=data.get('mood_analysis', ''),
                productivity_score=data.get('productivity_score', 0.5),
                focus_analysis=data.get('focus_analysis', ''),
                fatigue_analysis=data.get('fatigue_analysis', ''),
                raw_response=response
            )
            
        except Exception as e:
            logger.error(f"解析LLM响应失败: {e}")
            return None
    
    def _save_review(self, review: ReviewResult):
        if not self._enabled:
            return
        
        try:
            review_data = {
                'review_id': review.review_id,
                'review_date': review.review_date,
                'generated_at': review.generated_at.isoformat(),
                'summary': review.summary,
                'insights': review.insights,
                'suggestions': review.suggestions,
                'mood_analysis': review.mood_analysis,
                'productivity_score': review.productivity_score,
                'focus_analysis': review.focus_analysis,
                'fatigue_analysis': review.fatigue_analysis
            }
            
            filename = f"review_{review.review_date}.json"
            filepath = os.path.join(self._reviews_dir, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(review_data, f, ensure_ascii=False, indent=2)
            
            logger.info(f"复盘报告已保存: {filepath}")
            
        except Exception as e:
            logger.error(f"保存复盘报告失败: {e}")
    
    def get_review(self, date: str = None) -> Optional[ReviewResult]:
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')
        
        with self._lock:
            return self._review_history.get(date)
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'openai_available': self._openai_available,
                'api_key_configured': bool(self._api_key),
                'status': self._status.value,
                'has_last_review': self._last_review is not None,
                'review_history_count': len(self._review_history)
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
