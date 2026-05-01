import json
import os
import time
import asyncio
import threading
import logging
from typing import Dict, Any, List, Optional, Tuple, Callable, Awaitable
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
import uuid

try:
    import aiohttp
    from aiohttp import web
    AIOHTTP_AVAILABLE = True
except ImportError:
    AIOHTTP_AVAILABLE = False
    logging.warning("aiohttp 库未安装，异步HTTP功能将不可用。运行: pip install aiohttp")

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class WebXRMode(Enum):
    SIMULATION = "simulation"
    FULL = "full"
    STANDALONE = "standalone"


@dataclass
class WebXRClient:
    client_id: str
    connected_at: float
    last_seen: float
    mode: WebXRMode
    ws: Any = None
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    orientation: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)


@dataclass
class ARWorkspaceState:
    focus_level: float = 0.0
    flow_value: float = 0.0
    is_focusing: bool = False
    timer_remaining: float = 0.0
    timer_state: str = "idle"
    
    digital_plant: Dict[str, Any] = field(default_factory=dict)
    achievements_display: List[Dict[str, Any]] = field(default_factory=list)
    active_skins: List[str] = field(default_factory=list)
    
    notification_queue: List[Dict[str, Any]] = field(default_factory=list)


DEFAULT_INDEX_HTML = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>MindFlow WebXR - 虚实融合生产力空间</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0a0a1a; color: #fff; overflow: hidden; }
        #container { width: 100vw; height: 100vh; position: relative; }
        #status-bar { position: fixed; top: 0; left: 0; right: 0; background: rgba(0,0,0,0.7); padding: 12px 20px; display: flex; justify-content: space-between; align-items: center; z-index: 100; backdrop-filter: blur(10px); }
        .status-item { display: flex; align-items: center; gap: 8px; }
        .status-dot { width: 10px; height: 10px; border-radius: 50%; background: #10B981; }
        .status-dot.disconnected { background: #EF4444; }
        #xr-button { position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%); z-index: 100; padding: 16px 40px; font-size: 18px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); border: none; border-radius: 30px; color: white; cursor: pointer; font-weight: 600; box-shadow: 0 4px 20px rgba(102, 126, 234, 0.4); transition: all 0.3s ease; }
        #xr-button:hover { transform: translateX(-50%) scale(1.05); box-shadow: 0 6px 30px rgba(102, 126, 234, 0.6); }
        #xr-button:disabled { background: #4B5563; cursor: not-allowed; }
        #plant-display { position: fixed; bottom: 120px; left: 50%; transform: translateX(-50%); z-index: 50; text-align: center; }
        .plant-container { width: 200px; height: 250px; background: linear-gradient(180deg, #1a1a3e 0%, #0d0d1a 100%); border-radius: 20px; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; padding: 20px; box-shadow: 0 0 40px rgba(102, 126, 234, 0.2); border: 1px solid rgba(102, 126, 234, 0.3); }
        .plant-stem { width: 8px; background: linear-gradient(180deg, #22c55e 0%, #15803d 100%); border-radius: 4px; transition: height 0.5s ease; }
        .plant-pot { width: 60px; height: 30px; background: linear-gradient(180deg, #92400e 0%, #78350f 100%); border-radius: 0 0 15px 15px; margin-top: 5px; }
        .leaves-container { position: relative; display: flex; flex-wrap: wrap; justify-content: center; gap: 5px; }
        .leaf { width: 20px; height: 25px; background: linear-gradient(135deg, #4ade80 0%, #22c55e 100%); border-radius: 50% 0 50% 0; animation: sway 3s ease-in-out infinite; }
        @keyframes sway { 0%, 100% { transform: rotate(-5deg); } 50% { transform: rotate(5deg); } }
        .plant-info { margin-top: 15px; font-size: 14px; color: #9CA3AF; }
        .plant-growth { font-size: 24px; font-weight: bold; color: #4ade80; }
        #info-panel { position: fixed; right: 20px; top: 80px; width: 280px; background: rgba(0,0,0,0.7); border-radius: 15px; padding: 20px; z-index: 100; backdrop-filter: blur(10px); border: 1px solid rgba(255,255,255,0.1); }
        .info-title { font-size: 16px; font-weight: 600; margin-bottom: 15px; color: #667eea; }
        .metric-row { display: flex; justify-content: space-between; padding: 10px 0; border-bottom: 1px solid rgba(255,255,255,0.1); }
        .metric-label { color: #9CA3AF; font-size: 14px; }
        .metric-value { font-weight: 600; font-size: 14px; }
        .progress-bar { width: 100%; height: 8px; background: #1f2937; border-radius: 4px; margin-top: 8px; overflow: hidden; }
        .progress-fill { height: 100%; border-radius: 4px; transition: width 0.5s ease; }
        #api-links { position: fixed; left: 20px; bottom: 30px; z-index: 100; display: flex; flex-direction: column; gap: 10px; }
        .api-link { padding: 10px 20px; background: rgba(0,0,0,0.7); border-radius: 8px; color: #667eea; text-decoration: none; font-size: 13px; border: 1px solid rgba(102, 126, 234, 0.3); transition: all 0.3s ease; }
        .api-link:hover { background: rgba(102, 126, 234, 0.2); }
        .badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; margin-left: 8px; }
        .badge-rare { background: #3B82F6; }
        .badge-epic { background: #8B5CF6; }
        .badge-legendary { background: #F59E0B; }
    </style>
</head>
<body>
    <div id="container">
        <div id="status-bar">
            <div class="status-item">
                <div class="status-dot" id="connection-dot"></div>
                <span id="connection-status">连接中...</span>
            </div>
            <div class="status-item">
                <span>MindFlow WebXR</span>
            </div>
            <div class="status-item">
                <span id="balance-display">积分: 0</span>
            </div>
        </div>
        
        <div id="info-panel">
            <div class="info-title">🎯 专注状态</div>
            <div class="metric-row">
                <span class="metric-label">专注度</span>
                <span class="metric-value" id="focus-value">0%</span>
            </div>
            <div class="progress-bar">
                <div class="progress-fill" id="focus-bar" style="width: 0%; background: #22c55e;"></div>
            </div>
            <div class="metric-row">
                <span class="metric-label">心流值</span>
                <span class="metric-value" id="flow-value">0%</span>
            </div>
            <div class="progress-bar">
                <div class="progress-fill" id="flow-bar" style="width: 0%; background: #8B5CF6;"></div>
            </div>
            <div class="metric-row">
                <span class="metric-label">计时器</span>
                <span class="metric-value" id="timer-value">--:--</span>
            </div>
            
            <div class="info-title" style="margin-top: 20px;">🌿 数字盆栽</div>
            <div class="metric-row">
                <span class="metric-label">生长阶段</span>
                <span class="metric-value" id="growth-stage">种子</span>
            </div>
            <div class="metric-row">
                <span class="metric-label">健康度</span>
                <span class="metric-value" id="plant-health">0%</span>
            </div>
            <div class="progress-bar">
                <div class="progress-fill" id="health-bar" style="width: 0%; background: #4ade80;"></div>
            </div>
            <div class="metric-row">
                <span class="metric-label">累计专注</span>
                <span class="metric-value" id="total-minutes">0 分钟</span>
            </div>
        </div>
        
        <div id="plant-display">
            <div class="plant-container" id="plant-container">
                <div class="leaves-container" id="leaves-container"></div>
                <div class="plant-stem" id="plant-stem" style="height: 20px;"></div>
                <div class="plant-pot"></div>
            </div>
            <div class="plant-info">
                <div class="plant-growth" id="plant-growth">🌱 种子</div>
                <div>专注时间越长，盆栽生长越快</div>
            </div>
        </div>
        
        <button id="xr-button" disabled>
            🔮 进入 WebXR 沉浸式空间 (需要支持 WebXR 的浏览器)
        </button>
        
        <div id="api-links">
            <a href="/api/health" class="api-link" target="_blank">📊 系统状态</a>
            <a href="/api/workspace" class="api-link" target="_blank">🏠 工作空间</a>
            <a href="/api/chain" class="api-link" target="_blank">⛓️ 区块链</a>
            <a href="/api/proofs" class="api-link" target="_blank">📜 专注凭证</a>
            <a href="/api/redemption/items" class="api-link" target="_blank">🎁 兑换商店</a>
        </div>
    </div>
    
    <script>
        const API_BASE = window.location.origin;
        let ws = null;
        let reconnectAttempts = 0;
        const MAX_RECONNECT_ATTEMPTS = 5;
        
        function updateUI(data) {
            const focusLevel = data.focus_level || 0;
            const flowValue = data.flow_value || 0;
            const timerRemaining = data.timer_remaining || 0;
            
            document.getElementById('focus-value').textContent = Math.round(focusLevel * 100) + '%';
            document.getElementById('focus-bar').style.width = (focusLevel * 100) + '%';
            document.getElementById('flow-value').textContent = Math.round(flowValue) + '%';
            document.getElementById('flow-bar').style.width = flowValue + '%';
            
            const minutes = Math.floor(timerRemaining / 60);
            const seconds = Math.floor(timerRemaining % 60);
            document.getElementById('timer-value').textContent = 
                `${minutes.toString().padStart(2, '0')}:${seconds.toString().padStart(2, '0')}`;
            
            const plant = data.digital_plant || {};
            const growthStage = plant.growth_stage || 'seed';
            const stageNames = {
                'seed': '🌱 种子',
                'sprout': '🌿 幼苗',
                'plant': '🪴 盆栽',
                'bush': '🌳 灌木',
                'tree': '🌲 大树'
            };
            const stageHeights = { 'seed': 20, 'sprout': 40, 'plant': 70, 'bush': 100, 'tree': 130 };
            
            document.getElementById('plant-growth').textContent = stageNames[growthStage] || stageNames['seed'];
            document.getElementById('plant-stem').style.height = stageHeights[growthStage] + 'px';
            document.getElementById('growth-stage').textContent = stageNames[growthStage];
            document.getElementById('plant-health').textContent = Math.round(plant.health || 0) + '%';
            document.getElementById('health-bar').style.width = Math.round(plant.health || 0) + '%';
            document.getElementById('total-minutes').textContent = Math.round(plant.total_focus_minutes || 0) + ' 分钟';
            
            updateLeaves(plant.leaves_count || 1, plant.flowers_count || 0);
            
            if (plant.available_points !== undefined) {
                document.getElementById('balance-display').textContent = '积分: ' + Math.round(plant.available_points);
            }
        }
        
        function updateLeaves(leafCount, flowerCount) {
            const container = document.getElementById('leaves-container');
            container.innerHTML = '';
            
            for (let i = 0; i < Math.min(leafCount, 10); i++) {
                const leaf = document.createElement('div');
                leaf.className = 'leaf';
                leaf.style.animationDelay = (i * 0.3) + 's';
                leaf.style.transform = `rotate(${(i * 36) - 180}deg)`;
                container.appendChild(leaf);
            }
        }
        
        function connectWebSocket() {
            const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const wsUrl = `${protocol}//${window.location.host}/ws`;
            
            console.log('连接 WebSocket:', wsUrl);
            updateConnectionStatus('connecting');
            
            ws = new WebSocket(wsUrl);
            
            ws.onopen = function() {
                console.log('WebSocket 已连接');
                updateConnectionStatus('connected');
                reconnectAttempts = 0;
                
                ws.send(JSON.stringify({
                    type: 'subscribe',
                    channel: 'workspace_updates'
                }));
            };
            
            ws.onmessage = function(event) {
                try {
                    const message = JSON.parse(event.data);
                    console.log('收到消息:', message.type);
                    
                    if (message.type === 'workspace_update') {
                        updateUI(message.data);
                    }
                } catch (e) {
                    console.error('解析消息失败:', e);
                }
            };
            
            ws.onclose = function() {
                console.log('WebSocket 已断开');
                updateConnectionStatus('disconnected');
                
                if (reconnectAttempts < MAX_RECONNECT_ATTEMPTS) {
                    reconnectAttempts++;
                    console.log(`尝试重连 (${reconnectAttempts}/${MAX_RECONNECT_ATTEMPTS})...`);
                    setTimeout(connectWebSocket, 3000 * reconnectAttempts);
                }
            };
            
            ws.onerror = function(error) {
                console.error('WebSocket 错误:', error);
            };
        }
        
        function updateConnectionStatus(status) {
            const dot = document.getElementById('connection-dot');
            const text = document.getElementById('connection-status');
            
            if (status === 'connected') {
                dot.className = 'status-dot';
                text.textContent = '已连接';
                text.style.color = '#10B981';
            } else if (status === 'connecting') {
                dot.className = 'status-dot';
                dot.style.background = '#F59E0B';
                text.textContent = '连接中...';
                text.style.color = '#F59E0B';
            } else {
                dot.className = 'status-dot disconnected';
                text.textContent = '已断开';
                text.style.color = '#EF4444';
            }
        }
        
        async function fetchWorkspace() {
            try {
                const response = await fetch(`${API_BASE}/api/workspace`);
                const data = await response.json();
                updateUI(data);
            } catch (e) {
                console.error('获取工作空间状态失败:', e);
            }
        }
        
        function checkWebXRSupport() {
            if (navigator.xr) {
                navigator.xr.isSessionSupported('immersive-vr').then(supported => {
                    if (supported) {
                        document.getElementById('xr-button').disabled = false;
                        document.getElementById('xr-button').textContent = '🔮 进入 WebXR 沉浸式空间';
                    } else {
                        document.getElementById('xr-button').textContent = '📱 WebXR 沉浸式空间 (需要支持 WebXR 的设备)';
                    }
                }).catch(() => {
                    document.getElementById('xr-button').textContent = '📱 WebXR 沉浸式空间 (需要支持 WebXR 的设备)';
                });
            } else {
                document.getElementById('xr-button').textContent = '📱 WebXR 沉浸式空间 (需要支持 WebXR 的浏览器)';
            }
        }
        
        document.addEventListener('DOMContentLoaded', function() {
            checkWebXRSupport();
            fetchWorkspace();
            connectWebSocket();
            
            setInterval(fetchWorkspace, 5000);
        });
    </script>
</body>
</html>
'''


class AsyncWebXRService:
    DEFAULT_HTTP_PORT = 8765
    STATIC_DIR_NAME = "webxr_static"
    INDEX_FILENAME = "index.html"
    START_TIMEOUT = 5.0
    
    def __init__(self,
                 enabled: bool = True,
                 focus_proof_service=None,
                 redemption_service=None,
                 achievement_service=None,
                 timer_service=None,
                 focus_service=None):
        
        self._enabled = enabled and getattr(config, 'WEBXR_ENABLED', True)
        self._focus_proof_service = focus_proof_service
        self._redemption_service = redemption_service
        self._achievement_service = achievement_service
        self._timer_service = timer_service
        self._focus_service = focus_service
        
        self._http_port = getattr(config, 'WEBXR_HTTP_PORT', self.DEFAULT_HTTP_PORT)
        
        self._clients: Dict[str, WebXRClient] = {}
        self._workspace_state = ARWorkspaceState()
        
        self._is_running = False
        self._should_stop = False
        self._app: Optional[web.Application] = None
        self._runner: Optional[web.AppRunner] = None
        self._site: Optional[web.TCPSite] = None
        
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server_thread: Optional[threading.Thread] = None
        
        self._state_lock = asyncio.Lock()
        self._clients_lock = asyncio.Lock()
        
        self._startup_event: threading.Event = threading.Event()
        self._startup_error: Optional[str] = None
        
        self._broadcast_task: Optional[asyncio.Task] = None
        self._update_task: Optional[asyncio.Task] = None
        
        self._static_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            self.STATIC_DIR_NAME
        )
        
        self._static_resources_valid = False
        self._static_validation_errors: List[str] = []
        
        self._validate_static_resources()
        
        logger.info(
            f"AsyncWebXRService 初始化完成 (enabled={self._enabled}, "
            f"http_port={self._http_port}, "
            f"static_valid={self._static_resources_valid})"
        )
    
    def _validate_static_resources(self):
        errors = []
        
        if not os.path.exists(self._static_dir):
            errors.append(f"静态资源目录不存在: {self._static_dir}")
            
            try:
                os.makedirs(self._static_dir, exist_ok=True)
                logger.info(f"已创建静态资源目录: {self._static_dir}")
                errors = [f"已自动创建目录: {self._static_dir}"]
            except Exception as e:
                errors.append(f"无法创建目录: {e}")
                self._static_validation_errors = errors
                self._static_resources_valid = False
                return
        
        index_path = os.path.join(self._static_dir, self.INDEX_FILENAME)
        if not os.path.exists(index_path):
            errors.append(f"index.html 不存在: {index_path}")
            
            try:
                with open(index_path, 'w', encoding='utf-8') as f:
                    f.write(DEFAULT_INDEX_HTML)
                logger.info(f"已生成默认 index.html: {index_path}")
                errors = [f"已自动生成默认 index.html"]
            except Exception as e:
                errors.append(f"无法生成 index.html: {e}")
        
        self._static_validation_errors = errors
        self._static_resources_valid = os.path.exists(self._static_dir) and \
                                       os.path.exists(os.path.join(self._static_dir, self.INDEX_FILENAME))
        
        if self._static_resources_valid:
            logger.info(f"静态资源验证通过: {self._static_dir}")
        else:
            logger.warning(f"静态资源验证失败: {errors}")
    
    def get_static_validation_status(self) -> Tuple[bool, List[str]]:
        return self._static_resources_valid, self._static_validation_errors
    
    async def _update_workspace_state(self):
        async with self._state_lock:
            if self._timer_service:
                try:
                    timer_status = self._timer_service.get_status()
                    self._workspace_state.timer_remaining = timer_status.get('remaining_seconds', 0)
                    self._workspace_state.timer_state = timer_status.get('state', 'idle')
                    self._workspace_state.is_focusing = self._workspace_state.timer_state == 'focus'
                except Exception as e:
                    logger.debug(f"获取计时器状态失败: {e}")
            
            if self._focus_service:
                try:
                    focus_state = self._focus_service.get_current_state()
                    if focus_state:
                        self._workspace_state.focus_level = focus_state.get('focus_score', 0.0)
                        self._workspace_state.flow_value = focus_state.get('flow_value', 0.0)
                except Exception as e:
                    logger.debug(f"获取专注状态失败: {e}")
            
            if self._focus_proof_service:
                try:
                    self._workspace_state.digital_plant = self._focus_proof_service.get_ar_digital_plant_data()
                except Exception as e:
                    logger.debug(f"获取数字盆栽数据失败: {e}")
            
            if self._achievement_service:
                try:
                    achievements = self._achievement_service.get_latest_achievements(limit=10)
                    self._workspace_state.achievements_display = [
                        {
                            'name': a.get('name', ''),
                            'icon': a.get('icon', '🏆'),
                            'unlocked_at': a.get('unlocked_at', time.time()),
                            'rarity': a.get('rarity', 'common'),
                            'nft_id': a.get('nft_id')
                        }
                        for a in achievements
                    ]
                except Exception as e:
                    logger.debug(f"获取成就列表失败: {e}")
            
            if self._redemption_service:
                try:
                    self._workspace_state.active_skins = self._get_active_skins()
                except Exception as e:
                    logger.debug(f"获取激活皮肤失败: {e}")
    
    def _get_active_skins(self) -> List[str]:
        if not self._redemption_service:
            return []
        
        try:
            records = self._redemption_service.get_redemption_records(limit=20)
            active_skins = []
            
            for record in records:
                if record.get('category') == 'ar_skin':
                    item_id = record.get('item_id', '')
                    if item_id:
                        active_skins.append(item_id)
            
            return active_skins
        except Exception:
            return []
    
    async def get_workspace_state(self) -> Dict[str, Any]:
        await self._update_workspace_state()
        
        async with self._state_lock:
            return {
                'focus_level': round(self._workspace_state.focus_level, 2),
                'flow_value': round(self._workspace_state.flow_value, 2),
                'is_focusing': self._workspace_state.is_focusing,
                'timer_remaining': self._workspace_state.timer_remaining,
                'timer_state': self._workspace_state.timer_state,
                'digital_plant': self._workspace_state.digital_plant,
                'achievements_display': self._workspace_state.achievements_display,
                'active_skins': self._workspace_state.active_skins,
                'timestamp': time.time()
            }
    
    async def get_api_health(self, request: web.Request) -> web.Response:
        return web.json_response({
            'status': 'running' if self._is_running else 'stopped',
            'timestamp': time.time(),
            'connected_clients': len(self._clients),
            'focus_proof_available': self._focus_proof_service is not None,
            'redemption_available': self._redemption_service is not None,
            'achievement_available': self._achievement_service is not None,
            'static_resources_valid': self._static_resources_valid,
            'aiohttp_available': AIOHTTP_AVAILABLE
        })
    
    async def get_api_workspace(self, request: web.Request) -> web.Response:
        state = await self.get_workspace_state()
        return web.json_response(state)
    
    async def get_api_balance(self, request: web.Request) -> web.Response:
        if not self._focus_proof_service:
            return web.json_response({'error': 'FocusProofService not available'}, status=503)
        
        balance = self._focus_proof_service.get_balance()
        return web.json_response(balance)
    
    async def get_api_proofs(self, request: web.Request) -> web.Response:
        if not self._focus_proof_service:
            return web.json_response({'error': 'FocusProofService not available'}, status=503)
        
        limit = int(request.query.get('limit', 20))
        proofs = self._focus_proof_service.get_proofs(limit=limit)
        
        return web.json_response({
            'proofs': proofs,
            'count': len(proofs),
            'timestamp': time.time()
        })
    
    async def get_api_chain(self, request: web.Request) -> web.Response:
        if not self._focus_proof_service:
            return web.json_response({'error': 'FocusProofService not available'}, status=503)
        
        limit = int(request.query.get('limit', 10))
        chain = self._focus_proof_service.get_chain(limit=limit)
        latest = self._focus_proof_service.get_latest_block()
        valid, msg = self._focus_proof_service.verify_chain()
        
        return web.json_response({
            'chain': chain,
            'latest_block': latest,
            'chain_valid': valid,
            'validation_message': msg,
            'difficulty': '4 zeros',
            'timestamp': time.time()
        })
    
    async def get_api_redemption_items(self, request: web.Request) -> web.Response:
        if not self._redemption_service:
            return web.json_response({'error': 'RedemptionService not available'}, status=503)
        
        category = request.query.get('category')
        
        if category == 'coffee':
            items = self._redemption_service.get_coffee_items()
        elif category == 'ar_skin':
            items = self._redemption_service.get_ar_skin_items()
        elif category == 'virtual':
            items = self._redemption_service.get_virtual_items()
        else:
            items = self._redemption_service.get_available_items()
        
        return web.json_response({
            'items': items,
            'category': category or 'all',
            'timestamp': time.time()
        })
    
    async def post_api_redeem(self, request: web.Request) -> web.Response:
        if not self._redemption_service:
            return web.json_response({'success': False, 'error': 'RedemptionService not available'}, status=503)
        
        try:
            data = await request.json()
            item_id = data.get('item_id', '')
            
            if not item_id:
                return web.json_response({
                    'success': False,
                    'error': 'item_id is required'
                }, status=400)
            
            success, message, result = self._redemption_service.redeem_item(item_id)
            
            return web.json_response({
                'success': success,
                'message': message,
                'result': result,
                'timestamp': time.time()
            })
        
        except json.JSONDecodeError:
            return web.json_response({
                'success': False,
                'error': 'Invalid JSON'
            }, status=400)
    
    async def post_api_chain_mint(self, request: web.Request) -> web.Response:
        if not self._focus_proof_service:
            return web.json_response({'success': False, 'error': 'FocusProofService not available'}, status=503)
        
        count, proof_ids = self._focus_proof_service.mint_pending_proofs()
        
        return web.json_response({
            'success': count > 0,
            'minted_count': count,
            'proof_ids': proof_ids
        })
    
    async def get_api_redemption_records(self, request: web.Request) -> web.Response:
        if not self._redemption_service:
            return web.json_response({'error': 'RedemptionService not available'}, status=503)
        
        limit = int(request.query.get('limit', 20))
        records = self._redemption_service.get_redemption_records(limit=limit)
        
        return web.json_response({
            'records': records,
            'count': len(records),
            'timestamp': time.time()
        })
    
    async def get_api_achievements(self, request: web.Request) -> web.Response:
        if not self._achievement_service:
            return web.json_response({'error': 'AchievementService not available'}, status=503)
        
        limit = int(request.query.get('limit', 20))
        achievements = self._achievement_service.get_latest_achievements(limit=limit)
        
        return web.json_response({
            'achievements': achievements,
            'count': len(achievements),
            'timestamp': time.time()
        })
    
    async def get_api_digital_plant(self, request: web.Request) -> web.Response:
        if not self._focus_proof_service:
            return web.json_response({'error': 'FocusProofService not available'}, status=503)
        
        plant_data = self._focus_proof_service.get_ar_digital_plant_data()
        
        return web.json_response({
            'plant': plant_data,
            '3d_model_info': self._generate_3d_model_info(plant_data),
            'timestamp': time.time()
        })
    
    async def get_api_clients(self, request: web.Request) -> web.Response:
        async with self._clients_lock:
            clients_info = [
                {
                    'client_id': c.client_id,
                    'connected_at': c.connected_at,
                    'last_seen': c.last_seen,
                    'mode': c.mode.value,
                    'position': c.position,
                    'orientation': c.orientation
                }
                for c in self._clients.values()
            ]
        
        return web.json_response({
            'clients': clients_info,
            'count': len(clients_info)
        })
    
    def _generate_3d_model_info(self, plant_data: Dict[str, Any]) -> Dict[str, Any]:
        growth_stage = plant_data.get('growth_stage', 'seed')
        primary_color = plant_data.get('primary_color', '#CD7F32')
        health = plant_data.get('health', 100)
        leaves_count = plant_data.get('leaves_count', 1)
        flowers_count = plant_data.get('flowers_count', 0)
        
        stage_scales = {
            'seed': 0.3,
            'sprout': 0.5,
            'plant': 0.8,
            'bush': 1.2,
            'tree': 1.8
        }
        
        scale = stage_scales.get(growth_stage, 0.5)
        
        return {
            'model_type': 'procedural',
            'growth_stage': growth_stage,
            'scale': scale,
            'primary_color': primary_color,
            'health': health,
            'leaves_count': leaves_count,
            'flowers_count': flowers_count,
            'animations': ['sway', 'growth_pulse'] if health > 50 else ['wilting'],
            'glow_intensity': max(0.2, health / 100),
            'particle_effects': [
                {'type': 'sparkles', 'count': flowers_count * 3 + leaves_count},
                {'type': 'hearts', 'count': 1 if health > 90 else 0}
            ]
        }
    
    async def _ws_handler(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        
        client_id = str(uuid.uuid4())
        client = WebXRClient(
            client_id=client_id,
            connected_at=time.time(),
            last_seen=time.time(),
            mode=WebXRMode.SIMULATION,
            ws=ws
        )
        
        async with self._clients_lock:
            self._clients[client_id] = client
        
        logger.info(f"WebSocket 客户端已连接: {client_id}")
        
        try:
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                        message_type = data.get('type', '')
                        
                        async with self._clients_lock:
                            if client_id in self._clients:
                                self._clients[client_id].last_seen = time.time()
                        
                        if message_type == 'subscribe':
                            channel = data.get('channel', '')
                            logger.info(f"客户端 {client_id} 订阅频道: {channel}")
                            
                            workspace_state = await self.get_workspace_state()
                            await ws.send_json({
                                'type': 'workspace_update',
                                'data': workspace_state,
                                'timestamp': time.time()
                            })
                        
                        elif message_type == 'ping':
                            await ws.send_json({
                                'type': 'pong',
                                'timestamp': time.time()
                            })
                    
                    except json.JSONDecodeError:
                        logger.warning(f"收到无效的 WebSocket 消息: {msg.data[:100]}")
                
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    logger.error(f"WebSocket 连接错误: {ws.exception()}")
        
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"WebSocket 处理错误: {e}")
        
        finally:
            async with self._clients_lock:
                if client_id in self._clients:
                    del self._clients[client_id]
            
            logger.info(f"WebSocket 客户端已断开: {client_id}")
        
        return ws
    
    async def _broadcast_workspace_updates(self):
        interval = getattr(config, 'WEBXR_UPDATE_INTERVAL', 1.0)
        
        while not self._should_stop:
            try:
                async with self._clients_lock:
                    if not self._clients:
                        await asyncio.sleep(interval)
                        continue
                
                workspace_state = await self.get_workspace_state()
                message = {
                    'type': 'workspace_update',
                    'data': workspace_state,
                    'timestamp': time.time()
                }
                
                async with self._clients_lock:
                    clients_to_remove = []
                    for client_id, client in self._clients.items():
                        try:
                            if client.ws and not client.ws.closed:
                                await client.ws.send_json(message)
                        except Exception as e:
                            logger.debug(f"发送消息到客户端 {client_id} 失败: {e}")
                            clients_to_remove.append(client_id)
                    
                    for client_id in clients_to_remove:
                        del self._clients[client_id]
                
                await asyncio.sleep(interval)
            
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"广播任务错误: {e}")
                await asyncio.sleep(interval)
    
    async def _create_app(self) -> web.Application:
        app = web.Application()
        
        app.router.add_get('/api/health', self.get_api_health)
        app.router.add_get('/api/workspace', self.get_api_workspace)
        app.router.add_get('/api/balance', self.get_api_balance)
        app.router.add_get('/api/proofs', self.get_api_proofs)
        app.router.add_get('/api/chain', self.get_api_chain)
        app.router.add_get('/api/redemption/items', self.get_api_redemption_items)
        app.router.add_post('/api/redemption/redeem', self.post_api_redeem)
        app.router.add_get('/api/redemption/records', self.get_api_redemption_records)
        app.router.add_post('/api/chain/mint', self.post_api_chain_mint)
        app.router.add_get('/api/achievements', self.get_api_achievements)
        app.router.add_get('/api/digital-plant', self.get_api_digital_plant)
        app.router.add_get('/api/clients', self.get_api_clients)
        
        app.router.add_get('/ws', self._ws_handler)
        
        if self._static_resources_valid:
            app.router.add_static('/static/', path=self._static_dir, name='static')
        
        app.router.add_get('/', self._handle_index)
        app.router.add_get('/index.html', self._handle_index)
        
        return app
    
    async def _handle_index(self, request: web.Request) -> web.Response:
        index_path = os.path.join(self._static_dir, self.INDEX_FILENAME)
        
        if self._static_resources_valid and os.path.exists(index_path):
            try:
                with open(index_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                return web.Response(text=content, content_type='text/html; charset=utf-8')
            except Exception as e:
                logger.warning(f"读取 index.html 失败: {e}")
        
        return web.Response(text=DEFAULT_INDEX_HTML, content_type='text/html; charset=utf-8')
    
    async def _start_async(self):
        try:
            self._app = await self._create_app()
            
            self._runner = web.AppRunner(self._app)
            await self._runner.setup()
            
            self._site = web.TCPSite(self._runner, '0.0.0.0', self._http_port)
            await self._site.start()
            
            self._broadcast_task = asyncio.create_task(self._broadcast_workspace_updates())
            
            self._is_running = True
            self._startup_event.set()
            logger.info(f"Async WebXR 服务已启动: http://localhost:{self._http_port}")
        
        except Exception as e:
            self._startup_error = str(e)
            self._startup_event.set()
            logger.error(f"Async WebXR 服务启动失败: {e}")
            raise
    
    async def _stop_async(self):
        self._should_stop = True
        
        if self._broadcast_task:
            self._broadcast_task.cancel()
            try:
                await self._broadcast_task
            except asyncio.CancelledError:
                pass
        
        async with self._clients_lock:
            for client in self._clients.values():
                if client.ws and not client.ws.closed:
                    try:
                        await client.ws.close()
                    except:
                        pass
            self._clients.clear()
        
        if self._runner:
            await self._runner.cleanup()
        
        self._is_running = False
        self._startup_event.clear()
        logger.info("Async WebXR 服务已停止")
    
    def _run_server_thread(self):
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            
            self._loop.run_until_complete(self._start_async())
            
            try:
                self._loop.run_forever()
            except KeyboardInterrupt:
                pass
            
            self._loop.run_until_complete(self._stop_async())
        
        except Exception as e:
            logger.error(f"WebXR 服务器线程错误: {e}")
            if not self._startup_event.is_set():
                self._startup_error = str(e)
                self._startup_event.set()
    
    def start(self) -> Tuple[bool, str]:
        if not self._enabled:
            return False, "WebXR 服务未启用"
        
        if not AIOHTTP_AVAILABLE:
            return False, "aiohttp 库未安装。请运行: pip install aiohttp"
        
        if self._is_running:
            return True, "服务已在运行"
        
        try:
            self._startup_event.clear()
            self._startup_error = None
            self._should_stop = False
            
            self._server_thread = threading.Thread(
                target=self._run_server_thread,
                daemon=True,
                name="Async-WebXR"
            )
            self._server_thread.start()
            
            startup_ready = self._startup_event.wait(timeout=self.START_TIMEOUT)
            
            if not startup_ready:
                return False, f"服务启动超时 ({self.START_TIMEOUT}秒)"
            
            if self._startup_error:
                return False, f"服务启动失败: {self._startup_error}"
            
            if self._is_running:
                static_status, static_errors = self.get_static_validation_status()
                
                message = (
                    f"WebXR服务已启动！\n"
                    f"HTTP界面: http://localhost:{self._http_port}\n"
                    f"WebSocket: ws://localhost:{self._http_port}/ws\n"
                    f"静态资源: {'有效' if static_status else '警告'}"
                )
                
                if static_errors:
                    message += f"\n静态资源状态: {', '.join(static_errors)}"
                
                return True, message
            else:
                return False, "服务启动失败，请检查日志"
        
        except Exception as e:
            logger.error(f"启动 WebXR 服务失败: {e}")
            return False, str(e)
    
    def stop(self):
        if not self._is_running:
            return
        
        if self._loop:
            try:
                asyncio.run_coroutine_threadsafe(self._stop_async(), self._loop)
            except Exception as e:
                logger.error(f"停止 WebXR 服务失败: {e}")
    
    def get_status(self) -> Dict[str, Any]:
        return {
            'enabled': self._enabled,
            'running': self._is_running,
            'http_port': self._http_port,
            'aiohttp_available': AIOHTTP_AVAILABLE,
            'connected_clients': len(self._clients),
            'static_resources_valid': self._static_resources_valid,
            'static_dir': self._static_dir
        }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def is_running(self) -> bool:
        return self._is_running


if AIOHTTP_AVAILABLE:
    WebXRService = AsyncWebXRService
else:
    logger.warning("aiohttp 未安装，WebXRService 将使用兼容模式")
    
    class WebXRService:
        def __init__(self, *args, **kwargs):
            logger.warning("aiohttp 未安装，WebXRService 不可用。请运行: pip install aiohttp")
            self._enabled = False
        
        def start(self) -> Tuple[bool, str]:
            return False, "aiohttp 未安装。请运行: pip install aiohttp"
        
        def stop(self):
            pass
        
        def get_status(self) -> Dict[str, Any]:
            return {
                'enabled': False,
                'running': False,
                'error': 'aiohttp 未安装'
            }
        
        @property
        def is_enabled(self) -> bool:
            return False
        
        @property
        def is_running(self) -> bool:
            return False
