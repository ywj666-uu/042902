import asyncio
import json
import threading
import time
import logging
from typing import Dict, Any, List, Optional, Callable, Set
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
import uuid
import websockets
from websockets.server import WebSocketServerProtocol

import config
from core.events import (
    EventType, SyncClientConnectedEvent, SyncClientDisconnectedEvent,
    SyncStateSyncedEvent
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class SyncState(Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"


@dataclass
class ConnectedClient:
    client_id: str
    client_type: str
    websocket: Any
    connected_at: float
    last_heartbeat: float


@dataclass
class AppStateSnapshot:
    timestamp: float
    timer_state: str
    remaining_seconds: int
    focus_score: float
    fatigue_score: float
    is_in_flow: bool
    is_camera_running: bool
    pomodoros_completed: int
    yawn_count: int
    frown_count: int


class SyncService:
    def __init__(self, enabled: bool = True):
        self._enabled = enabled and config.SYNC_ENABLED
        self._lock = threading.RLock()
        
        self._host = config.SYNC_WEBSOCKET_HOST
        self._port = config.SYNC_WEBSOCKET_PORT
        self._max_connections = config.SYNC_MAX_CONNECTIONS
        self._heartbeat_interval = config.SYNC_HEARTBEAT_INTERVAL_SECONDS
        
        self._state = SyncState.STOPPED
        self._clients: Dict[str, ConnectedClient] = {}
        self._current_state: Optional[AppStateSnapshot] = None
        
        self._server_thread: Optional[threading.Thread] = None
        self._stop_flag = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server = None
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        
        self._websockets_available = False
        try:
            import websockets
            self._websockets_available = True
            logger.info("WebSockets 库已加载，同步功能可用")
        except ImportError:
            logger.warning("websockets 库未安装，WebSocket同步功能将不可用。运行: pip install websockets")
            self._websockets_available = False
        
        logger.info(f"SyncService 初始化完成 (enabled={self._enabled})")
    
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
        if not self._websockets_available:
            return False
        return True
    
    def start(self) -> bool:
        if not self.is_ready():
            logger.warning("SyncService 未就绪，无法启动")
            return False
        
        with self._lock:
            if self._state != SyncState.STOPPED:
                logger.warning("SyncService 已在运行中")
                return False
            
            self._state = SyncState.STARTING
            self._stop_flag = False
        
        self._server_thread = threading.Thread(
            target=self._run_server,
            daemon=True
        )
        self._server_thread.start()
        
        logger.info(f"WebSocket 服务器线程已启动，监听端口: {self._port}")
        return True
    
    def _run_server(self):
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            
            start_server = websockets.serve(
                self._handle_connection,
                self._host,
                self._port,
                loop=self._loop
            )
            
            with self._lock:
                self._state = SyncState.RUNNING
            
            logger.info(f"WebSocket 服务器已启动: ws://{self._host}:{self._port}")
            
            self._loop.run_until_complete(start_server)
            self._loop.run_until_complete(self._background_tasks())
            
        except Exception as e:
            logger.error(f"WebSocket 服务器启动失败: {e}")
            with self._lock:
                self._state = SyncState.STOPPED
    
    async def _background_tasks(self):
        while not self._stop_flag:
            try:
                await asyncio.sleep(self._heartbeat_interval)
                await self._check_heartbeats()
                await self._broadcast_state()
            except Exception as e:
                logger.error(f"后台任务错误: {e}")
    
    async def _check_heartbeats(self):
        current_time = time.time()
        timeout_seconds = self._heartbeat_interval * 3
        
        clients_to_remove = []
        
        with self._lock:
            for client_id, client in self._clients.items():
                if current_time - client.last_heartbeat > timeout_seconds:
                    clients_to_remove.append(client_id)
        
        for client_id in clients_to_remove:
            logger.info(f"客户端心跳超时，断开连接: {client_id}")
            await self._remove_client(client_id, "timeout")
    
    async def _handle_connection(self, websocket: WebSocketServerProtocol, path: str):
        client_id = str(uuid.uuid4())[:8]
        client_type = "unknown"
        
        try:
            hello_message = await asyncio.wait_for(
                websocket.recv(),
                timeout=5.0
            )
            
            try:
                data = json.loads(hello_message)
                if data.get('type') == 'hello':
                    client_type = data.get('client_type', 'unknown')
            except json.JSONDecodeError:
                pass
            
            client = ConnectedClient(
                client_id=client_id,
                client_type=client_type,
                websocket=websocket,
                connected_at=time.time(),
                last_heartbeat=time.time()
            )
            
            with self._lock:
                if len(self._clients) >= self._max_connections:
                    logger.warning(f"已达到最大连接数 ({self._max_connections})，拒绝新连接")
                    await websocket.send(json.dumps({
                        'type': 'error',
                        'message': 'Maximum connections reached'
                    }))
                    return
                
                self._clients[client_id] = client
            
            logger.info(f"客户端已连接: {client_id} (类型: {client_type})")
            
            self._emit_event(SyncClientConnectedEvent(
                client_id=client_id,
                client_type=client_type,
                connection_time=datetime.now()
            ))
            
            await websocket.send(json.dumps({
                'type': 'welcome',
                'client_id': client_id,
                'server_time': time.time()
            }))
            
            if self._current_state:
                await self._send_state_to_client(client, self._current_state)
            
            async for message in websocket:
                await self._handle_client_message(client, message)
                
        except asyncio.TimeoutError:
            logger.warning(f"客户端握手超时: {client_id}")
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"客户端连接已关闭: {client_id}")
        except Exception as e:
            logger.error(f"处理客户端连接时出错: {e}")
        finally:
            await self._remove_client(client_id, "disconnect")
    
    async def _handle_client_message(self, client: ConnectedClient, message: str):
        try:
            data = json.loads(message)
            msg_type = data.get('type', '')
            
            if msg_type == 'heartbeat':
                with self._lock:
                    client.last_heartbeat = time.time()
                
                await client.websocket.send(json.dumps({
                    'type': 'heartbeat_ack',
                    'server_time': time.time()
                }))
            
            elif msg_type == 'get_state':
                if self._current_state:
                    await self._send_state_to_client(client, self._current_state)
            
            elif msg_type == 'request_action':
                action = data.get('action', '')
                logger.info(f"收到客户端动作请求: {action} (来自: {client.client_id})")
                
                self._emit_event(SyncStateSyncedEvent(
                    state_type='action_request',
                    state_data={'action': action, 'client_id': client.client_id}
                ))
        
        except json.JSONDecodeError:
            logger.warning(f"收到无效的JSON消息: {client.client_id}")
        except Exception as e:
            logger.error(f"处理客户端消息时出错: {e}")
    
    async def _remove_client(self, client_id: str, reason: str):
        client = None
        
        with self._lock:
            if client_id in self._clients:
                client = self._clients.pop(client_id)
        
        if client:
            logger.info(f"客户端已移除: {client_id} (原因: {reason})")
            
            self._emit_event(SyncClientDisconnectedEvent(
                client_id=client_id,
                reason=reason
            ))
    
    async def _send_state_to_client(self, client: ConnectedClient, state: AppStateSnapshot):
        try:
            state_data = {
                'type': 'state_update',
                'timestamp': state.timestamp,
                'timer_state': state.timer_state,
                'remaining_seconds': state.remaining_seconds,
                'focus_score': state.focus_score,
                'fatigue_score': state.fatigue_score,
                'is_in_flow': state.is_in_flow,
                'is_camera_running': state.is_camera_running,
                'pomodoros_completed': state.pomodoros_completed,
                'yawn_count': state.yawn_count,
                'frown_count': state.frown_count
            }
            
            await client.websocket.send(json.dumps(state_data))
            
        except Exception as e:
            logger.error(f"发送状态到客户端失败: {client.client_id}, 错误: {e}")
    
    async def _broadcast_state(self):
        if self._current_state is None:
            return
        
        clients = []
        with self._lock:
            clients = list(self._clients.values())
        
        for client in clients:
            try:
                await self._send_state_to_client(client, self._current_state)
            except Exception as e:
                logger.debug(f"广播状态到客户端失败: {client.client_id}, 错误: {e}")
    
    def update_state(self, 
                     timer_state: str = "idle",
                     remaining_seconds: int = 0,
                     focus_score: float = 1.0,
                     fatigue_score: float = 0.0,
                     is_in_flow: bool = False,
                     is_camera_running: bool = False,
                     pomodoros_completed: int = 0,
                     yawn_count: int = 0,
                     frown_count: int = 0):
        if not self._enabled:
            return
        
        with self._lock:
            self._current_state = AppStateSnapshot(
                timestamp=time.time(),
                timer_state=timer_state,
                remaining_seconds=remaining_seconds,
                focus_score=focus_score,
                fatigue_score=fatigue_score,
                is_in_flow=is_in_flow,
                is_camera_running=is_camera_running,
                pomodoros_completed=pomodoros_completed,
                yawn_count=yawn_count,
                frown_count=frown_count
            )
        
        self._emit_event(SyncStateSyncedEvent(
            state_type='app_state',
            state_data=asdict(self._current_state)
        ))
    
    def notify_flow_state(self, is_in_flow: bool):
        if not self._enabled:
            return
        
        clients = []
        with self._lock:
            clients = list(self._clients.values())
        
        if clients and self._loop:
            async def send_dnd_notification():
                for client in clients:
                    try:
                        await client.websocket.send(json.dumps({
                            'type': 'flow_state',
                            'is_in_flow': is_in_flow,
                            'suggest_dnd': is_in_flow,
                            'timestamp': time.time()
                        }))
                    except Exception as e:
                        logger.debug(f"发送心流状态通知失败: {e}")
            
            asyncio.run_coroutine_threadsafe(
                send_dnd_notification(),
                self._loop
            )
        
        logger.info(f"已通知客户端心流状态变化: is_in_flow={is_in_flow}")
    
    def stop(self):
        with self._lock:
            if self._state == SyncState.STOPPED:
                return
            
            self._state = SyncState.STOPPING
            self._stop_flag = True
        
        logger.info("正在停止 WebSocket 服务器...")
        
        if self._loop:
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception as e:
                logger.error(f"停止事件循环失败: {e}")
        
        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=2.0)
        
        with self._lock:
            self._clients.clear()
            self._state = SyncState.STOPPED
        
        logger.info("WebSocket 服务器已停止")
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'websockets_available': self._websockets_available,
                'state': self._state.value,
                'port': self._port,
                'connected_clients': len(self._clients),
                'max_connections': self._max_connections,
                'has_current_state': self._current_state is not None
            }
    
    def get_connected_clients(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    'client_id': c.client_id,
                    'client_type': c.client_type,
                    'connected_at': c.connected_at,
                    'last_heartbeat': c.last_heartbeat
                }
                for c in self._clients.values()
            ]
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._state == SyncState.RUNNING
