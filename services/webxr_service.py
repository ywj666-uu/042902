import json
import os
import time
import threading
import logging
import http.server
import socketserver
import urllib.parse
from typing import Dict, Any, List, Optional, Tuple, Set
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
import queue
import uuid

try:
    import websockets
    import asyncio
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False
    logging.warning("websockets 库未安装，WebSocket功能将不可用。运行: pip install websockets")

try:
    import flask
    FLASK_AVAILABLE = True
except ImportError:
    FLASK_AVAILABLE = False
    logging.warning("flask 库未安装，部分HTTP功能将受限。运行: pip install flask")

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


class WebXRService:
    DEFAULT_HTTP_PORT = 8765
    DEFAULT_WS_PORT = 8766
    
    def __init__(self, 
                 enabled: bool = True,
                 focus_proof_service=None,
                 redemption_service=None,
                 achievement_service=None,
                 timer_service=None,
                 focus_service=None):
        self._enabled = enabled and getattr(config, 'WEBXR_ENABLED', True)
        self._lock = threading.RLock()
        
        self._focus_proof_service = focus_proof_service
        self._redemption_service = redemption_service
        self._achievement_service = achievement_service
        self._timer_service = timer_service
        self._focus_service = focus_service
        
        self._http_port = getattr(config, 'WEBXR_HTTP_PORT', self.DEFAULT_HTTP_PORT)
        self._ws_port = getattr(config, 'WEBXR_WS_PORT', self.DEFAULT_WS_PORT)
        
        self._clients: Dict[str, WebXRClient] = {}
        self._workspace_state = ARWorkspaceState()
        
        self._message_queue: queue.Queue = queue.Queue()
        self._broadcast_queue: queue.Queue = queue.Queue()
        
        self._http_server: Optional[threading.Thread] = None
        self._ws_server: Optional[asyncio.AbstractServer] = None
        self._is_running = False
        
        self._update_thread: Optional[threading.Thread] = None
        self._should_stop = False
        
        self._static_dir = os.path.join(os.path.dirname(__file__), '..', 'webxr_static')
        
        logger.info(
            f"WebXRService 初始化完成 (enabled={self._enabled}, "
            f"http_port={self._http_port}, ws_port={self._ws_port})"
        )
    
    def _update_workspace_state(self):
        with self._lock:
            if self._timer_service:
                timer_status = self._timer_service.get_status()
                self._workspace_state.timer_remaining = timer_status.get('remaining_seconds', 0)
                self._workspace_state.timer_state = timer_status.get('state', 'idle')
                self._workspace_state.is_focusing = self._workspace_state.timer_state == 'focus'
            
            if self._focus_service:
                focus_state = self._focus_service.get_current_state()
                if focus_state:
                    self._workspace_state.focus_level = focus_state.get('focus_score', 0.0)
                    self._workspace_state.flow_value = focus_state.get('flow_value', 0.0)
            
            if self._focus_proof_service:
                self._workspace_state.digital_plant = self._focus_proof_service.get_ar_digital_plant_data()
            
            if self._achievement_service:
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
            
            if self._redemption_service:
                self._workspace_state.active_skins = self._get_active_skins()
    
    def _get_active_skins(self) -> List[str]:
        if not self._redemption_service:
            return []
        
        records = self._redemption_service.get_redemption_records(limit=20)
        active_skins = []
        
        for record in records:
            if record.get('category') == 'ar_skin':
                item_id = record.get('item_id', '')
                if item_id:
                    active_skins.append(item_id)
        
        return active_skins
    
    def get_workspace_state(self) -> Dict[str, Any]:
        with self._lock:
            self._update_workspace_state()
            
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
    
    def get_api_health(self) -> Dict[str, Any]:
        return {
            'status': 'running' if self._is_running else 'stopped',
            'timestamp': time.time(),
            'connected_clients': len(self._clients),
            'focus_proof_available': self._focus_proof_service is not None,
            'redemption_available': self._redemption_service is not None,
            'achievement_available': self._achievement_service is not None
        }
    
    def get_api_balance(self) -> Dict[str, Any]:
        if not self._focus_proof_service:
            return {'error': 'FocusProofService not available'}
        
        return self._focus_proof_service.get_balance()
    
    def get_api_proofs(self, limit: int = 20) -> Dict[str, Any]:
        if not self._focus_proof_service:
            return {'error': 'FocusProofService not available'}
        
        proofs = self._focus_proof_service.get_proofs(limit=limit)
        return {
            'proofs': proofs,
            'count': len(proofs),
            'timestamp': time.time()
        }
    
    def get_api_chain(self, limit: int = 10) -> Dict[str, Any]:
        if not self._focus_proof_service:
            return {'error': 'FocusProofService not available'}
        
        chain = self._focus_proof_service.get_chain(limit=limit)
        latest = self._focus_proof_service.get_latest_block()
        valid, msg = self._focus_proof_service.verify_chain()
        
        return {
            'chain': chain,
            'latest_block': latest,
            'chain_valid': valid,
            'validation_message': msg,
            'difficulty': '4 zeros',
            'timestamp': time.time()
        }
    
    def get_api_redemption_items(self, category: str = None) -> Dict[str, Any]:
        if not self._redemption_service:
            return {'error': 'RedemptionService not available'}
        
        if category == 'coffee':
            items = self._redemption_service.get_coffee_items()
        elif category == 'ar_skin':
            items = self._redemption_service.get_ar_skin_items()
        elif category == 'virtual':
            items = self._redemption_service.get_virtual_items()
        else:
            items = self._redemption_service.get_available_items()
        
        return {
            'items': items,
            'category': category or 'all',
            'timestamp': time.time()
        }
    
    def post_api_redeem(self, item_id: str) -> Dict[str, Any]:
        if not self._redemption_service:
            return {'success': False, 'error': 'RedemptionService not available'}
        
        success, message, result = self._redemption_service.redeem_item(item_id)
        
        return {
            'success': success,
            'message': message,
            'result': result,
            'timestamp': time.time()
        }
    
    def get_api_redemption_records(self, limit: int = 20) -> Dict[str, Any]:
        if not self._redemption_service:
            return {'error': 'RedemptionService not available'}
        
        records = self._redemption_service.get_redemption_records(limit=limit)
        
        return {
            'records': records,
            'count': len(records),
            'timestamp': time.time()
        }
    
    def get_api_achievements(self, limit: int = 20) -> Dict[str, Any]:
        if not self._achievement_service:
            return {'error': 'AchievementService not available'}
        
        achievements = self._achievement_service.get_latest_achievements(limit=limit)
        
        return {
            'achievements': achievements,
            'count': len(achievements),
            'timestamp': time.time()
        }
    
    def get_api_digital_plant(self) -> Dict[str, Any]:
        if not self._focus_proof_service:
            return {'error': 'FocusProofService not available'}
        
        plant_data = self._focus_proof_service.get_ar_digital_plant_data()
        
        return {
            'plant': plant_data,
            '3d_model_info': self._generate_3d_model_info(plant_data),
            'timestamp': time.time()
        }
    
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
    
    def get_client_count(self) -> int:
        with self._lock:
            return len(self._clients)
    
    def get_connected_clients(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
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
    
    def broadcast_message(self, message_type: str, data: Dict[str, Any]):
        message = {
            'type': message_type,
            'data': data,
            'timestamp': time.time()
        }
        self._broadcast_queue.put(message)
    
    def _create_http_handler(self):
        service = self
        
        class WebXRHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=service._static_dir, **kwargs)
            
            def do_GET(self):
                parsed_path = urllib.parse.urlparse(self.path)
                path = parsed_path.path
                query = urllib.parse.parse_qs(parsed_path.query)
                
                if path.startswith('/api/'):
                    self._handle_api_get(path, query)
                else:
                    if path == '/' or path == '/index.html':
                        self._serve_index_html()
                    else:
                        super().do_GET()
            
            def do_POST(self):
                parsed_path = urllib.parse.urlparse(self.path)
                path = parsed_path.path
                
                if path.startswith('/api/'):
                    self._handle_api_post(path)
                else:
                    self.send_error(404, "Not Found")
            
            def _handle_api_get(self, path: str, query: Dict[str, List[str]]):
                response = {}
                status = 200
                
                try:
                    if path == '/api/health':
                        response = service.get_api_health()
                    elif path == '/api/workspace':
                        response = service.get_workspace_state()
                    elif path == '/api/balance':
                        response = service.get_api_balance()
                    elif path == '/api/proofs':
                        limit = int(query.get('limit', [20])[0])
                        response = service.get_api_proofs(limit=limit)
                    elif path == '/api/chain':
                        limit = int(query.get('limit', [10])[0])
                        response = service.get_api_chain(limit=limit)
                    elif path == '/api/redemption/items':
                        category = query.get('category', [None])[0]
                        response = service.get_api_redemption_items(category=category)
                    elif path == '/api/redemption/records':
                        limit = int(query.get('limit', [20])[0])
                        response = service.get_api_redemption_records(limit=limit)
                    elif path == '/api/achievements':
                        limit = int(query.get('limit', [20])[0])
                        response = service.get_api_achievements(limit=limit)
                    elif path == '/api/digital-plant':
                        response = service.get_api_digital_plant()
                    elif path == '/api/clients':
                        response = {
                            'clients': service.get_connected_clients(),
                            'count': service.get_client_count()
                        }
                    else:
                        response = {'error': f'Unknown API endpoint: {path}'}
                        status = 404
                
                except Exception as e:
                    response = {'error': str(e)}
                    status = 500
                
                self._send_json_response(response, status)
            
            def _handle_api_post(self, path: str):
                response = {}
                status = 200
                
                try:
                    content_length = int(self.headers.get('Content-Length', 0))
                    body = self.rfile.read(content_length).decode('utf-8')
                    data = json.loads(body) if body else {}
                    
                    if path == '/api/redemption/redeem':
                        item_id = data.get('item_id', '')
                        if not item_id:
                            response = {'success': False, 'error': 'item_id is required'}
                            status = 400
                        else:
                            response = service.post_api_redeem(item_id)
                    
                    elif path == '/api/chain/mint':
                        if service._focus_proof_service:
                            count, proof_ids = service._focus_proof_service.mint_pending_proofs()
                            response = {
                                'success': count > 0,
                                'minted_count': count,
                                'proof_ids': proof_ids
                            }
                        else:
                            response = {'success': False, 'error': 'FocusProofService not available'}
                    
                    elif path == '/api/broadcast':
                        message_type = data.get('type', 'custom')
                        message_data = data.get('data', {})
                        service.broadcast_message(message_type, message_data)
                        response = {'success': True}
                    
                    else:
                        response = {'error': f'Unknown API endpoint: {path}'}
                        status = 404
                
                except Exception as e:
                    response = {'error': str(e)}
                    status = 500
                
                self._send_json_response(response, status)
            
            def _send_json_response(self, data: Dict[str, Any], status: int = 200):
                response = json.dumps(data, ensure_ascii=False)
                
                self.send_response(status)
                self.send_header('Content-type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                self.send_header('Content-Length', str(len(response.encode('utf-8'))))
                self.end_headers()
                
                self.wfile.write(response.encode('utf-8'))
            
            def _serve_index_html(self):
                html_content = self._generate_index_html()
                
                self.send_response(200)
                self.send_header('Content-type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(html_content.encode('utf-8'))))
                self.end_headers()
                
                self.wfile.write(html_content.encode('utf-8'))
            
            def _generate_index_html(self) -> str:
                return '''<!DOCTYPE html>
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
            const wsPort = window.location.port === '8765' ? '8766' : (parseInt(window.location.port) + 1);
            const wsUrl = `ws://${window.location.hostname}:${wsPort}`;
            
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
</html>'''
            
            def log_message(self, format, *args):
                logger.info(f"[HTTP] {format % args}")
        
        return WebXRHTTPRequestHandler
    
    def _run_http_server(self):
        try:
            handler = self._create_http_handler()
            
            with socketserver.TCPServer(("", self._http_port), handler) as httpd:
                self._http_server_thread = threading.current_thread()
                logger.info(f"HTTP 服务器已启动: http://localhost:{self._http_port}")
                httpd.serve_forever()
        
        except Exception as e:
            logger.error(f"HTTP 服务器启动失败: {e}")
    
    async def _ws_handler(self, websocket):
        client_id = str(uuid.uuid4())
        client = WebXRClient(
            client_id=client_id,
            connected_at=time.time(),
            last_seen=time.time(),
            mode=WebXRMode.SIMULATION
        )
        
        with self._lock:
            self._clients[client_id] = client
        
        logger.info(f"WebSocket 客户端已连接: {client_id}")
        
        try:
            async for message in websocket:
                try:
                    data = json.loads(message)
                    message_type = data.get('type', '')
                    
                    with self._lock:
                        if client_id in self._clients:
                            self._clients[client_id].last_seen = time.time()
                    
                    if message_type == 'subscribe':
                        channel = data.get('channel', '')
                        logger.info(f"客户端 {client_id} 订阅频道: {channel}")
                        
                        workspace_state = self.get_workspace_state()
                        await websocket.send(json.dumps({
                            'type': 'workspace_update',
                            'data': workspace_state,
                            'timestamp': time.time()
                        }))
                    
                    elif message_type == 'ping':
                        await websocket.send(json.dumps({
                            'type': 'pong',
                            'timestamp': time.time()
                        }))
                
                except json.JSONDecodeError:
                    logger.warning(f"收到无效的 WebSocket 消息: {message[:100]}")
        
        except Exception as e:
            logger.error(f"WebSocket 客户端错误: {e}")
        
        finally:
            with self._lock:
                if client_id in self._clients:
                    del self._clients[client_id]
            
            logger.info(f"WebSocket 客户端已断开: {client_id}")
    
    async def _broadcast_task(self):
        while not self._should_stop:
            try:
                try:
                    message = self._broadcast_queue.get(timeout=1.0)
                    
                    workspace_state = self.get_workspace_state()
                    update_message = {
                        'type': 'workspace_update',
                        'data': workspace_state,
                        'timestamp': time.time()
                    }
                    
                    logger.debug(f"准备广播工作空间更新")
                    
                except queue.Empty:
                    pass
            
            except Exception as e:
                logger.error(f"广播任务错误: {e}")
            
            await asyncio.sleep(0.1)
    
    async def _periodic_update_task(self):
        while not self._should_stop:
            try:
                with self._lock:
                    if self._clients:
                        workspace_state = self.get_workspace_state()
                        logger.debug(f"工作空间状态: focus={workspace_state.get('focus_level', 0)}, "
                                   f"flow={workspace_state.get('flow_value', 0)}")
            
            except Exception as e:
                logger.error(f"定期更新任务错误: {e}")
            
            await asyncio.sleep(1.0)
    
    async def _run_ws_server_async(self):
        if not WEBSOCKETS_AVAILABLE:
            logger.warning("websockets 库未安装，WebSocket 服务器未启动")
            return
        
        try:
            self._ws_server = await websockets.serve(
                self._ws_handler,
                "0.0.0.0",
                self._ws_port
            )
            
            logger.info(f"WebSocket 服务器已启动: ws://localhost:{self._ws_port}")
            
            asyncio.create_task(self._broadcast_task())
            asyncio.create_task(self._periodic_update_task())
            
            await self._ws_server.wait_closed()
        
        except Exception as e:
            logger.error(f"WebSocket 服务器启动失败: {e}")
    
    def _run_ws_server(self):
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            loop.run_until_complete(self._run_ws_server_async())
        
        except Exception as e:
            logger.error(f"WebSocket 服务器线程错误: {e}")
    
    def start(self) -> Tuple[bool, str]:
        if not self._enabled:
            return False, "WebXR 服务未启用"
        
        with self._lock:
            if self._is_running:
                return True, "服务已在运行"
            
            self._should_stop = False
            
            try:
                self._http_server = threading.Thread(
                    target=self._run_http_server,
                    daemon=True,
                    name="WebXR-HTTP"
                )
                self._http_server.start()
                
                if WEBSOCKETS_AVAILABLE:
                    self._ws_thread = threading.Thread(
                        target=self._run_ws_server,
                        daemon=True,
                        name="WebXR-WS"
                    )
                    self._ws_thread.start()
                
                self._is_running = True
                
                logger.info(f"WebXR 服务已启动，HTTP端口={self._http_port}, WebSocket端口={self._ws_port}")
                
                return (
                    True, 
                    f"WebXR服务已启动！\n"
                    f"HTTP界面: http://localhost:{self._http_port}\n"
                    f"WebSocket: ws://localhost:{self._ws_port}\n"
                    f"{'websockets可用' if WEBSOCKETS_AVAILABLE else 'websockets未安装'}"
                )
            
            except Exception as e:
                logger.error(f"启动 WebXR 服务失败: {e}")
                return False, str(e)
    
    def stop(self):
        with self._lock:
            if not self._is_running:
                return
            
            self._should_stop = True
            self._is_running = False
            
            if self._ws_server:
                self._ws_server.close()
            
            logger.info("WebXR 服务已停止")
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'running': self._is_running,
                'http_port': self._http_port,
                'ws_port': self._ws_port,
                'websockets_available': WEBSOCKETS_AVAILABLE,
                'flask_available': FLASK_AVAILABLE,
                'connected_clients': len(self._clients),
                'workspace_state': self.get_workspace_state()
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def is_running(self) -> bool:
        return self._is_running
