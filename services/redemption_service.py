import json
import os
import time
import threading
import logging
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
import uuid

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class RedemptionStatus(Enum):
    AVAILABLE = "available"
    PENDING = "pending"
    REDEEMED = "redeemed"
    EXPIRED = "expired"


class PartnerType(Enum):
    COFFEE_SHOP = "coffee_shop"
    AR_MARKETPLACE = "ar_marketplace"
    RETAIL = "retail"


CHANGCHUN_COFFEE_PARTNERS = [
    {
        'partner_id': 'cc_001',
        'name': '长春咖啡时光',
        'location': '朝阳区同志街',
        'type': PartnerType.COFFEE_SHOP,
        'items': [
            {'item_id': 'cc_001_01', 'name': '美式咖啡（中杯）', 'points_cost': 15, 'value': '¥28'},
            {'item_id': 'cc_001_02', 'name': '拿铁咖啡（中杯）', 'points_cost': 20, 'value': '¥32'},
            {'item_id': 'cc_001_03', 'name': '卡布奇诺（大杯）', 'points_cost': 25, 'value': '¥38'},
            {'item_id': 'cc_001_04', 'name': '咖啡兑换券（任意）', 'points_cost': 35, 'value': '¥50'}
        ]
    },
    {
        'partner_id': 'cc_002',
        'name': '云朵咖啡馆',
        'location': '净月开发区博硕路',
        'type': PartnerType.COFFEE_SHOP,
        'items': [
            {'item_id': 'cc_002_01', 'name': '手冲单品咖啡', 'points_cost': 25, 'value': '¥35'},
            {'item_id': 'cc_002_02', 'name': 'Dirty咖啡', 'points_cost': 22, 'value': '¥30'},
            {'item_id': 'cc_002_03', 'name': '冰美式+可颂套餐', 'points_cost': 30, 'value': '¥45'}
        ]
    },
    {
        'partner_id': 'cc_003',
        'name': '东北师范大学咖啡屋',
        'location': '南关区人民大街',
        'type': PartnerType.COFFEE_SHOP,
        'items': [
            {'item_id': 'cc_003_01', 'name': '学生特惠美式', 'points_cost': 10, 'value': '¥18'},
            {'item_id': 'cc_003_02', 'name': '抹茶拿铁', 'points_cost': 18, 'value': '¥28'}
        ]
    }
]

AR_SKIN_ITEMS = [
    {
        'item_id': 'ar_001_01',
        'name': '数字盆栽 - 樱花皮肤',
        'description': '为您的3D数字盆栽添加樱花盛开效果',
        'points_cost': 50,
        'rarity': 'Rare',
        'preview_color': '#FFB7C5',
        'effects': ['cherry_blossom', 'pink_glow']
    },
    {
        'item_id': 'ar_002_01',
        'name': '专注光环 - 极光效果',
        'description': '在专注时显示北极光环绕效果',
        'points_cost': 80,
        'rarity': 'Epic',
        'preview_color': '#00FFFF',
        'effects': ['aurora_borealis', 'floating_particles']
    },
    {
        'item_id': 'ar_003_01',
        'name': '工作台 - 星空主题',
        'description': '将您的AR工作台背景替换为宇宙星空',
        'points_cost': 100,
        'rarity': 'Legendary',
        'preview_color': '#191970',
        'effects': ['starry_sky', 'shooting_stars', 'constellations']
    },
    {
        'item_id': 'ar_004_01',
        'name': '成就展示柜 - 金色主题',
        'description': '豪华金色展示柜用于展示您的NFT成就',
        'points_cost': 60,
        'rarity': 'Rare',
        'preview_color': '#FFD700',
        'effects': ['golden_frame', 'sparkles']
    },
    {
        'item_id': 'ar_005_01',
        'name': '专注计时器 - 水晶风格',
        'description': '水晶质感的3D计时器悬浮在您面前',
        'points_cost': 40,
        'rarity': 'Uncommon',
        'preview_color': '#ADD8E6',
        'effects': ['crystal_refraction', 'soft_glow']
    }
]

VIRTUAL_ITEMS = [
    {
        'item_id': 'virtual_001',
        'name': '双倍经验卡（24小时）',
        'description': '未来24小时内专注凭证积分翻倍',
        'points_cost': 30,
        'duration_hours': 24,
        'multiplier': 2.0
    },
    {
        'item_id': 'virtual_002',
        'name': '稀有度提升卡',
        'description': '下一个专注凭证自动提升一个稀有等级',
        'points_cost': 25,
        'uses': 1
    }
]


@dataclass
class RedemptionItem:
    item_id: str
    name: str
    description: str
    category: str
    points_cost: float
    partner_id: Optional[str] = None
    partner_name: Optional[str] = None
    location: Optional[str] = None
    value: Optional[str] = None
    rarity: Optional[str] = None
    preview_color: Optional[str] = None
    effects: List[str] = field(default_factory=list)
    duration_hours: Optional[int] = None
    multiplier: Optional[float] = None
    uses: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RedemptionRecord:
    redemption_id: str
    item_id: str
    item_name: str
    category: str
    points_spent: float
    status: RedemptionStatus
    created_at: float
    redeemed_at: Optional[float] = None
    expires_at: Optional[float] = None
    code: Optional[str] = None
    partner_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class RedemptionService:
    EXPIRY_DAYS_COFFEE = 30
    EXPIRY_DAYS_AR = 365
    
    def __init__(self, 
                 enabled: bool = True,
                 focus_proof_service=None,
                 wallet_manager=None):
        self._enabled = enabled and getattr(config, 'REDEMPTION_ENABLED', True)
        self._lock = threading.RLock()
        
        self._focus_proof_service = focus_proof_service
        self._wallet_manager = wallet_manager
        
        self._items: Dict[str, RedemptionItem] = {}
        self._records: Dict[str, RedemptionRecord] = {}
        self._active_multipliers: List[Dict[str, Any]] = []
        self._rarity_boost_count = 0
        
        self._items_file = os.path.join(config.DATA_STORE_DIRECTORY, "redemption_items.json")
        self._records_file = os.path.join(config.DATA_STORE_DIRECTORY, "redemption_records.json")
        
        self._initialize_items()
        self._load_data()
        
        logger.info(
            f"RedemptionService 初始化完成 (enabled={self._enabled}, "
            f"items={len(self._items)}, records={len(self._records)})"
        )
    
    def _initialize_items(self):
        for partner in CHANGCHUN_COFFEE_PARTNERS:
            for item in partner['items']:
                ri = RedemptionItem(
                    item_id=item['item_id'],
                    name=item['name'],
                    description=f"可在 {partner['name']} ({partner['location']}) 兑换",
                    category='coffee',
                    points_cost=item['points_cost'],
                    partner_id=partner['partner_id'],
                    partner_name=partner['name'],
                    location=partner['location'],
                    value=item.get('value')
                )
                self._items[ri.item_id] = ri
        
        for item in AR_SKIN_ITEMS:
            ri = RedemptionItem(
                item_id=item['item_id'],
                name=item['name'],
                description=item['description'],
                category='ar_skin',
                points_cost=item['points_cost'],
                rarity=item.get('rarity'),
                preview_color=item.get('preview_color'),
                effects=item.get('effects', []),
                metadata={'ar_skin': True}
            )
            self._items[ri.item_id] = ri
        
        for item in VIRTUAL_ITEMS:
            ri = RedemptionItem(
                item_id=item['item_id'],
                name=item['name'],
                description=item['description'],
                category='virtual_item',
                points_cost=item['points_cost'],
                duration_hours=item.get('duration_hours'),
                multiplier=item.get('multiplier'),
                uses=item.get('uses')
            )
            self._items[ri.item_id] = ri
    
    def _load_data(self):
        try:
            if os.path.exists(self._records_file):
                with open(self._records_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                records_data = data.get('records', {})
                for rec_id, rec_data in records_data.items():
                    try:
                        record = RedemptionRecord(
                            redemption_id=rec_data.get('redemption_id', rec_id),
                            item_id=rec_data.get('item_id', ''),
                            item_name=rec_data.get('item_name', ''),
                            category=rec_data.get('category', ''),
                            points_spent=rec_data.get('points_spent', 0.0),
                            status=RedemptionStatus(rec_data.get('status', 'available')),
                            created_at=rec_data.get('created_at', time.time()),
                            redeemed_at=rec_data.get('redeemed_at'),
                            expires_at=rec_data.get('expires_at'),
                            code=rec_data.get('code'),
                            partner_id=rec_data.get('partner_id'),
                            metadata=rec_data.get('metadata', {})
                        )
                        self._records[rec_id] = record
                    except Exception as e:
                        logger.error(f"加载兑换记录失败: {e}")
                
                self._active_multipliers = data.get('active_multipliers', [])
                self._rarity_boost_count = data.get('rarity_boost_count', 0)
                
                self._cleanup_expired()
                
                logger.info(f"已加载 {len(self._records)} 条兑换记录")
        
        except Exception as e:
            logger.error(f"加载兑换数据失败: {e}")
    
    def _save_data(self):
        try:
            records_data = {}
            for rec_id, record in self._records.items():
                records_data[rec_id] = {
                    'redemption_id': record.redemption_id,
                    'item_id': record.item_id,
                    'item_name': record.item_name,
                    'category': record.category,
                    'points_spent': record.points_spent,
                    'status': record.status.value,
                    'created_at': record.created_at,
                    'redeemed_at': record.redeemed_at,
                    'expires_at': record.expires_at,
                    'code': record.code,
                    'partner_id': record.partner_id,
                    'metadata': record.metadata
                }
            
            data = {
                'records': records_data,
                'active_multipliers': self._active_multipliers,
                'rarity_boost_count': self._rarity_boost_count,
                'saved_at': time.time()
            }
            
            data_dir = os.path.dirname(self._records_file)
            if not os.path.exists(data_dir):
                os.makedirs(data_dir, exist_ok=True)
            
            with open(self._records_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logger.debug("兑换数据已保存")
        
        except Exception as e:
            logger.error(f"保存兑换数据失败: {e}")
    
    def _cleanup_expired(self):
        now = time.time()
        expired_count = 0
        
        for record in self._records.values():
            if record.status == RedemptionStatus.PENDING and record.expires_at:
                if now > record.expires_at:
                    record.status = RedemptionStatus.EXPIRED
                    expired_count += 1
        
        if expired_count > 0:
            logger.info(f"已清理 {expired_count} 个过期兑换码")
            self._save_data()
    
    def _generate_redemption_code(self) -> str:
        import random
        import string
        
        chars = string.ascii_uppercase + string.digits
        code = f"MF-{''.join(random.choices(chars, k=4))}-{''.join(random.choices(chars, k=4))}-{''.join(random.choices(chars, k=4))}"
        return code
    
    def get_available_items(self, category: str = None) -> List[Dict[str, Any]]:
        result = []
        
        for item_id, item in self._items.items():
            if category and item.category != category:
                continue
            
            result.append({
                'item_id': item.item_id,
                'name': item.name,
                'description': item.description,
                'category': item.category,
                'points_cost': item.points_cost,
                'partner_id': item.partner_id,
                'partner_name': item.partner_name,
                'location': item.location,
                'value': item.value,
                'rarity': item.rarity,
                'preview_color': item.preview_color,
                'effects': item.effects,
                'duration_hours': item.duration_hours,
                'multiplier': item.multiplier,
                'uses': item.uses
            })
        
        result.sort(key=lambda x: x['points_cost'])
        return result
    
    def get_coffee_items(self) -> List[Dict[str, Any]]:
        items = self.get_available_items('coffee')
        
        result = {}
        for item in items:
            partner_id = item.get('partner_id')
            if partner_id not in result:
                result[partner_id] = {
                    'partner_id': partner_id,
                    'partner_name': item.get('partner_name'),
                    'location': item.get('location'),
                    'items': []
                }
            result[partner_id]['items'].append(item)
        
        return list(result.values())
    
    def get_ar_skin_items(self) -> List[Dict[str, Any]]:
        return self.get_available_items('ar_skin')
    
    def get_virtual_items(self) -> List[Dict[str, Any]]:
        return self.get_available_items('virtual_item')
    
    def redeem_item(self, item_id: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        if not self._enabled:
            return False, "兑换系统未启用", None
        
        if not self._focus_proof_service:
            return False, "FocusProofService 不可用", None
        
        with self._lock:
            item = self._items.get(item_id)
            if not item:
                return False, f"未找到兑换物品: {item_id}", None
            
            balance = self._focus_proof_service.get_balance()
            available_points = balance.get('available_points', 0)
            
            if available_points < item.points_cost:
                return (
                    False, 
                    f"积分不足，需要 {item.points_cost} 点，当前可用 {available_points} 点", 
                    None
                )
            
            if item.category == 'virtual_item':
                return self._redeem_virtual_item(item)
            else:
                return self._redeem_physical_or_ar_item(item)
    
    def _redeem_virtual_item(self, item: RedemptionItem) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        balance = self._focus_proof_service.get_balance()
        available_points = balance.get('available_points', 0)
        
        if hasattr(self._focus_proof_service, '_balance'):
            self._focus_proof_service._balance.available_points -= item.points_cost
            self._focus_proof_service._balance.redeemed_points += item.points_cost
            self._focus_proof_service._save_balance()
        
        if item.multiplier and item.duration_hours:
            multiplier_data = {
                'multiplier': item.multiplier,
                'start_time': time.time(),
                'end_time': time.time() + (item.duration_hours * 3600),
                'item_id': item.item_id,
                'item_name': item.name
            }
            self._active_multipliers.append(multiplier_data)
            
            logger.info(f"已激活 {item.multiplier}x 积分乘数，持续 {item.duration_hours} 小时")
        
        if item.item_id == 'virtual_002' and item.uses:
            self._rarity_boost_count += item.uses
            logger.info(f"已获得 {item.uses} 个稀有度提升")
        
        redemption_id = f"RD_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        record = RedemptionRecord(
            redemption_id=redemption_id,
            item_id=item.item_id,
            item_name=item.name,
            category=item.category,
            points_spent=item.points_cost,
            status=RedemptionStatus.REDEEMED,
            created_at=time.time(),
            redeemed_at=time.time()
        )
        self._records[redemption_id] = record
        self._save_data()
        
        result = {
            'redemption_id': redemption_id,
            'item_id': item.item_id,
            'item_name': item.name,
            'points_spent': item.points_cost,
            'status': 'redeemed',
            'multiplier_active': item.multiplier is not None,
            'rarity_boost_added': self._rarity_boost_count
        }
        
        logger.info(f"成功兑换虚拟物品: {item.name}")
        
        return True, f"成功兑换 {item.name}！", result
    
    def _redeem_physical_or_ar_item(self, item: RedemptionItem) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        balance = self._focus_proof_service.get_balance()
        available_points = balance.get('available_points', 0)
        
        if hasattr(self._focus_proof_service, '_balance'):
            self._focus_proof_service._balance.available_points -= item.points_cost
            self._focus_proof_service._balance.redeemed_points += item.points_cost
            self._focus_proof_service._save_balance()
        
        code = self._generate_redemption_code()
        
        expiry_days = self.EXPIRY_DAYS_COFFEE if item.category == 'coffee' else self.EXPIRY_DAYS_AR
        expires_at = time.time() + (expiry_days * 24 * 3600)
        
        redemption_id = f"RD_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        record = RedemptionRecord(
            redemption_id=redemption_id,
            item_id=item.item_id,
            item_name=item.name,
            category=item.category,
            points_spent=item.points_cost,
            status=RedemptionStatus.PENDING,
            created_at=time.time(),
            expires_at=expires_at,
            code=code,
            partner_id=item.partner_id
        )
        self._records[redemption_id] = record
        self._save_data()
        
        result = {
            'redemption_id': redemption_id,
            'item_id': item.item_id,
            'item_name': item.name,
            'points_spent': item.points_cost,
            'code': code,
            'status': 'pending',
            'expires_at': expires_at,
            'expires_at_formatted': datetime.fromtimestamp(expires_at).strftime('%Y-%m-%d %H:%M'),
            'partner_name': item.partner_name,
            'location': item.location,
            'value': item.value,
            'category': item.category,
            'preview_color': item.preview_color,
            'effects': item.effects
        }
        
        if item.category == 'coffee':
            logger.info(f"成功生成咖啡兑换码: {code}")
            message = f"兑换成功！您的咖啡兑换码是：{code}\n"
            message += f"可在 {item.partner_name} ({item.location}) 使用\n"
            message += f"有效期至：{datetime.fromtimestamp(expires_at).strftime('%Y-%m-%d')}"
        else:
            logger.info(f"成功兑换AR皮肤: {item.name}")
            message = f"成功兑换AR皮肤：{item.name}！\n"
            message += "您可以在WebXR端查看和使用该皮肤效果。"
        
        return True, message, result
    
    def get_redemption_records(self, status: RedemptionStatus = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            result = []
            records = list(self._records.values())
            records.sort(key=lambda x: x.created_at, reverse=True)
            
            for record in records[:limit]:
                if status and record.status != status:
                    continue
                
                result.append({
                    'redemption_id': record.redemption_id,
                    'item_id': record.item_id,
                    'item_name': record.item_name,
                    'category': record.category,
                    'points_spent': record.points_spent,
                    'status': record.status.value,
                    'created_at': record.created_at,
                    'created_at_formatted': datetime.fromtimestamp(record.created_at).strftime('%Y-%m-%d %H:%M'),
                    'redeemed_at': record.redeemed_at,
                    'expires_at': record.expires_at,
                    'expires_at_formatted': datetime.fromtimestamp(record.expires_at).strftime('%Y-%m-%d %H:%M') if record.expires_at else None,
                    'code': record.code,
                    'partner_id': record.partner_id
                })
            
            return result
    
    def get_pending_redemptions(self) -> List[Dict[str, Any]]:
        return self.get_redemption_records(status=RedemptionStatus.PENDING)
    
    def get_active_multipliers(self) -> List[Dict[str, Any]]:
        now = time.time()
        active = []
        
        for m in self._active_multipliers:
            if now < m.get('end_time', 0):
                remaining_hours = (m['end_time'] - now) / 3600
                active.append({
                    'multiplier': m['multiplier'],
                    'item_name': m['item_name'],
                    'remaining_hours': round(remaining_hours, 2),
                    'end_time': m['end_time']
                })
        
        return active
    
    def get_current_multiplier(self) -> float:
        active = self.get_active_multipliers()
        if active:
            return max(m['multiplier'] for m in active)
        return 1.0
    
    def get_rarity_boost_count(self) -> int:
        return self._rarity_boost_count
    
    def use_rarity_boost(self) -> bool:
        with self._lock:
            if self._rarity_boost_count > 0:
                self._rarity_boost_count -= 1
                self._save_data()
                logger.info("已使用1个稀有度提升")
                return True
            return False
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            balance = {'available_points': 0}
            if self._focus_proof_service:
                balance = self._focus_proof_service.get_balance()
            
            return {
                'enabled': self._enabled,
                'total_items': len(self._items),
                'total_redemptions': len(self._records),
                'pending_redemptions': len([r for r in self._records.values() if r.status == RedemptionStatus.PENDING]),
                'available_points': balance.get('available_points', 0),
                'active_multipliers': self.get_active_multipliers(),
                'current_multiplier': self.get_current_multiplier(),
                'rarity_boost_count': self._rarity_boost_count
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
