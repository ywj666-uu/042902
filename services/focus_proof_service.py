import json
import os
import time
import threading
import logging
import hashlib
import math
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
import uuid
import secrets

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class FocusProofType(Enum):
    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"
    MILESTONE = "milestone"


class ProofRarity(Enum):
    BRONZE = "Bronze"
    SILVER = "Silver"
    GOLD = "Gold"
    PLATINUM = "Platinum"
    DIAMOND = "Diamond"


class RedemptionItemType(Enum):
    COFFEE = "coffee"
    AR_SKIN = "ar_skin"
    VIRTUAL_ITEM = "virtual_item"
    DISCOUNT = "discount"


PROOF_RARITY_CONFIG = {
    ProofRarity.BRONZE: {
        'min_minutes': 0,
        'max_minutes': 30,
        'points': 1,
        'color': '#CD7F32',
        'multiplier': 1.0
    },
    ProofRarity.SILVER: {
        'min_minutes': 30,
        'max_minutes': 60,
        'points': 3,
        'color': '#C0C0C0',
        'multiplier': 1.5
    },
    ProofRarity.GOLD: {
        'min_minutes': 60,
        'max_minutes': 120,
        'points': 8,
        'color': '#FFD700',
        'multiplier': 2.0
    },
    ProofRarity.PLATINUM: {
        'min_minutes': 120,
        'max_minutes': 240,
        'points': 20,
        'color': '#E5E4E2',
        'multiplier': 3.0
    },
    ProofRarity.DIAMOND: {
        'min_minutes': 240,
        'max_minutes': 999999,
        'points': 50,
        'color': '#B9F2FF',
        'multiplier': 5.0
    }
}


PROOF_TYPE_MULTIPLIER = {
    FocusProofType.HOURLY: 1.0,
    FocusProofType.DAILY: 1.5,
    FocusProofType.WEEKLY: 2.5,
    FocusProofType.MILESTONE: 3.0
}


@dataclass
class FocusSessionProof:
    proof_id: str
    proof_type: FocusProofType
    start_time: float
    end_time: float
    total_minutes: float
    avg_focus: float
    avg_flow_value: float
    total_yawns: int
    force_breaks: int
    
    rarity: ProofRarity
    points: float
    
    chain_hash: str
    block_number: int
    minted_at: float
    redeemed: bool = False
    redeemed_at: Optional[float] = None
    redemption_item: Optional[str] = None
    
    session_ids: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def calculate_hash(self) -> str:
        hash_input = (
            f"{self.proof_id}{self.start_time}{self.end_time}"
            f"{self.total_minutes}{self.avg_focus}{self.avg_flow_value}"
            f"{self.total_yawns}{self.force_breaks}{self.minted_at}"
            f"{secrets.randbelow(1000000)}"
        )
        return hashlib.sha256(hash_input.encode()).hexdigest()


@dataclass
class PoWBlock:
    block_number: int
    previous_hash: str
    timestamp: float
    proof_ids: List[str]
    nonce: int
    hash: str
    
    def calculate_hash(self) -> str:
        hash_input = (
            f"{self.block_number}{self.previous_hash}{self.timestamp}"
            f"{'-'.join(self.proof_ids)}{self.nonce}"
        )
        return hashlib.sha256(hash_input.encode()).hexdigest()


@dataclass
class UserFocusBalance:
    total_minutes: float = 0.0
    total_proofs: int = 0
    total_points: float = 0.0
    available_points: float = 0.0
    redeemed_points: float = 0.0
    
    by_rarity: Dict[str, int] = field(default_factory=lambda: {
        'Bronze': 0, 'Silver': 0, 'Gold': 0, 'Platinum': 0, 'Diamond': 0
    })
    by_type: Dict[str, int] = field(default_factory=lambda: {
        'hourly': 0, 'daily': 0, 'weekly': 0, 'milestone': 0
    })


class FocusProofService:
    DIFFICULTY_PREFIX = "0000"
    MAX_BLOCK_PROOFS = 10
    
    def __init__(self, 
                 enabled: bool = True,
                 wallet_manager=None,
                 blockchain_service=None,
                 data_store_service=None):
        self._enabled = enabled and getattr(config, 'FOCUS_PROOF_ENABLED', True)
        self._lock = threading.RLock()
        
        self._wallet_manager = wallet_manager
        self._blockchain_service = blockchain_service
        self._data_store_service = data_store_service
        
        self._proofs: Dict[str, FocusSessionProof] = {}
        self._chain: List[PoWBlock] = []
        self._pending_proofs: List[FocusSessionProof] = []
        self._balance = UserFocusBalance()
        
        self._data_file = os.path.join(config.DATA_STORE_DIRECTORY, "focus_proofs.json")
        self._chain_file = os.path.join(config.DATA_STORE_DIRECTORY, "pow_chain.json")
        self._balance_file = os.path.join(config.DATA_STORE_DIRECTORY, "focus_balance.json")
        
        self._event_listeners: Dict[str, List[callable]] = {}
        
        self._load_data()
        
        if not self._chain:
            self._create_genesis_block()
        
        logger.info(
            f"FocusProofService 初始化完成 (enabled={self._enabled}, "
            f"proofs={len(self._proofs)}, chain_blocks={len(self._chain)})"
        )
    
    def _create_genesis_block(self):
        genesis = PoWBlock(
            block_number=0,
            previous_hash="0" * 64,
            timestamp=time.time(),
            proof_ids=[],
            nonce=0,
            hash=""
        )
        
        genesis.nonce = self._mine_nonce(genesis)
        genesis.hash = genesis.calculate_hash()
        
        self._chain = [genesis]
        self._save_chain()
        
        logger.info(f"创世区块已创建: {genesis.hash[:16]}...")
    
    def _mine_nonce(self, block: PoWBlock) -> int:
        nonce = 0
        while True:
            block.nonce = nonce
            current_hash = block.calculate_hash()
            if current_hash.startswith(self.DIFFICULTY_PREFIX):
                return nonce
            nonce += 1
    
    def _load_data(self):
        try:
            if os.path.exists(self._data_file):
                with open(self._data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                proofs_data = data.get('proofs', {})
                for proof_id, proof_data in proofs_data.items():
                    try:
                        proof = FocusSessionProof(
                            proof_id=proof_data.get('proof_id', proof_id),
                            proof_type=FocusProofType(proof_data.get('proof_type', 'hourly')),
                            start_time=proof_data.get('start_time', time.time()),
                            end_time=proof_data.get('end_time', time.time()),
                            total_minutes=proof_data.get('total_minutes', 0.0),
                            avg_focus=proof_data.get('avg_focus', 0.0),
                            avg_flow_value=proof_data.get('avg_flow_value', 0.0),
                            total_yawns=proof_data.get('total_yawns', 0),
                            force_breaks=proof_data.get('force_breaks', 0),
                            rarity=ProofRarity(proof_data.get('rarity', 'Bronze')),
                            points=proof_data.get('points', 0.0),
                            chain_hash=proof_data.get('chain_hash', ''),
                            block_number=proof_data.get('block_number', 0),
                            minted_at=proof_data.get('minted_at', time.time()),
                            redeemed=proof_data.get('redeemed', False),
                            redeemed_at=proof_data.get('redeemed_at'),
                            redemption_item=proof_data.get('redemption_item'),
                            session_ids=proof_data.get('session_ids', []),
                            metadata=proof_data.get('metadata', {})
                        )
                        self._proofs[proof_id] = proof
                    except Exception as e:
                        logger.error(f"加载专注凭证失败: {e}")
                
                self._pending_proofs = []
                pending_data = data.get('pending_proofs', [])
                for p_data in pending_data:
                    try:
                        proof = FocusSessionProof(
                            proof_id=p_data.get('proof_id', str(uuid.uuid4())),
                            proof_type=FocusProofType(p_data.get('proof_type', 'hourly')),
                            start_time=p_data.get('start_time', time.time()),
                            end_time=p_data.get('end_time', time.time()),
                            total_minutes=p_data.get('total_minutes', 0.0),
                            avg_focus=p_data.get('avg_focus', 0.0),
                            avg_flow_value=p_data.get('avg_flow_value', 0.0),
                            total_yawns=p_data.get('total_yawns', 0),
                            force_breaks=p_data.get('force_breaks', 0),
                            rarity=ProofRarity(p_data.get('rarity', 'Bronze')),
                            points=p_data.get('points', 0.0),
                            chain_hash=p_data.get('chain_hash', ''),
                            block_number=p_data.get('block_number', 0),
                            minted_at=p_data.get('minted_at', time.time()),
                            redeemed=p_data.get('redeemed', False),
                            session_ids=p_data.get('session_ids', []),
                            metadata=p_data.get('metadata', {})
                        )
                        self._pending_proofs.append(proof)
                    except Exception as e:
                        logger.error(f"加载待处理凭证失败: {e}")
                
                logger.info(f"已加载 {len(self._proofs)} 个专注凭证, {len(self._pending_proofs)} 个待处理")
        
        except Exception as e:
            logger.error(f"加载专注凭证数据失败: {e}")
        
        try:
            if os.path.exists(self._chain_file):
                with open(self._chain_file, 'r', encoding='utf-8') as f:
                    chain_data = json.load(f)
                
                self._chain = []
                for block_data in chain_data.get('blocks', []):
                    block = PoWBlock(
                        block_number=block_data.get('block_number', 0),
                        previous_hash=block_data.get('previous_hash', ''),
                        timestamp=block_data.get('timestamp', time.time()),
                        proof_ids=block_data.get('proof_ids', []),
                        nonce=block_data.get('nonce', 0),
                        hash=block_data.get('hash', '')
                    )
                    self._chain.append(block)
                
                logger.info(f"已加载 {len(self._chain)} 个PoW区块")
        
        except Exception as e:
            logger.error(f"加载PoW链数据失败: {e}")
        
        try:
            if os.path.exists(self._balance_file):
                with open(self._balance_file, 'r', encoding='utf-8') as f:
                    balance_data = json.load(f)
                
                self._balance.total_minutes = balance_data.get('total_minutes', 0.0)
                self._balance.total_proofs = balance_data.get('total_proofs', 0)
                self._balance.total_points = balance_data.get('total_points', 0.0)
                self._balance.available_points = balance_data.get('available_points', 0.0)
                self._balance.redeemed_points = balance_data.get('redeemed_points', 0.0)
                self._balance.by_rarity = balance_data.get('by_rarity', self._balance.by_rarity)
                self._balance.by_type = balance_data.get('by_type', self._balance.by_type)
                
                logger.info(f"已加载用户专注余额: {self._balance.available_points} 点可用")
        
        except Exception as e:
            logger.error(f"加载专注余额失败: {e}")
    
    def _save_data(self):
        try:
            proofs_data = {}
            for proof_id, proof in self._proofs.items():
                proofs_data[proof_id] = {
                    'proof_id': proof.proof_id,
                    'proof_type': proof.proof_type.value,
                    'start_time': proof.start_time,
                    'end_time': proof.end_time,
                    'total_minutes': proof.total_minutes,
                    'avg_focus': proof.avg_focus,
                    'avg_flow_value': proof.avg_flow_value,
                    'total_yawns': proof.total_yawns,
                    'force_breaks': proof.force_breaks,
                    'rarity': proof.rarity.value,
                    'points': proof.points,
                    'chain_hash': proof.chain_hash,
                    'block_number': proof.block_number,
                    'minted_at': proof.minted_at,
                    'redeemed': proof.redeemed,
                    'redeemed_at': proof.redeemed_at,
                    'redemption_item': proof.redemption_item,
                    'session_ids': proof.session_ids,
                    'metadata': proof.metadata
                }
            
            pending_data = []
            for proof in self._pending_proofs:
                pending_data.append({
                    'proof_id': proof.proof_id,
                    'proof_type': proof.proof_type.value,
                    'start_time': proof.start_time,
                    'end_time': proof.end_time,
                    'total_minutes': proof.total_minutes,
                    'avg_focus': proof.avg_focus,
                    'avg_flow_value': proof.avg_flow_value,
                    'total_yawns': proof.total_yawns,
                    'force_breaks': proof.force_breaks,
                    'rarity': proof.rarity.value,
                    'points': proof.points,
                    'chain_hash': proof.chain_hash,
                    'block_number': proof.block_number,
                    'minted_at': proof.minted_at,
                    'session_ids': proof.session_ids,
                    'metadata': proof.metadata
                })
            
            data = {
                'proofs': proofs_data,
                'pending_proofs': pending_data,
                'saved_at': time.time()
            }
            
            data_dir = os.path.dirname(self._data_file)
            if not os.path.exists(data_dir):
                os.makedirs(data_dir, exist_ok=True)
            
            with open(self._data_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logger.debug("专注凭证数据已保存")
        
        except Exception as e:
            logger.error(f"保存专注凭证数据失败: {e}")
    
    def _save_chain(self):
        try:
            chain_data = {
                'blocks': [
                    {
                        'block_number': b.block_number,
                        'previous_hash': b.previous_hash,
                        'timestamp': b.timestamp,
                        'proof_ids': b.proof_ids,
                        'nonce': b.nonce,
                        'hash': b.hash
                    }
                    for b in self._chain
                ],
                'saved_at': time.time()
            }
            
            with open(self._chain_file, 'w', encoding='utf-8') as f:
                json.dump(chain_data, f, ensure_ascii=False, indent=2)
            
            logger.debug("PoW链已保存")
        
        except Exception as e:
            logger.error(f"保存PoW链失败: {e}")
    
    def _save_balance(self):
        try:
            balance_data = {
                'total_minutes': self._balance.total_minutes,
                'total_proofs': self._balance.total_proofs,
                'total_points': self._balance.total_points,
                'available_points': self._balance.available_points,
                'redeemed_points': self._balance.redeemed_points,
                'by_rarity': self._balance.by_rarity,
                'by_type': self._balance.by_type,
                'saved_at': time.time()
            }
            
            with open(self._balance_file, 'w', encoding='utf-8') as f:
                json.dump(balance_data, f, ensure_ascii=False, indent=2)
            
            logger.debug("专注余额已保存")
        
        except Exception as e:
            logger.error(f"保存专注余额失败: {e}")
    
    def _calculate_rarity(self, total_minutes: float, 
                          avg_focus: float,
                          avg_flow_value: float,
                          proof_type: FocusProofType) -> Tuple[ProofRarity, float]:
        effective_minutes = total_minutes
        
        if avg_focus > 0.8:
            effective_minutes *= 1.3
        elif avg_focus > 0.6:
            effective_minutes *= 1.1
        
        if avg_flow_value > 70:
            effective_minutes *= 1.2
        elif avg_flow_value > 50:
            effective_minutes *= 1.1
        
        type_multiplier = PROOF_TYPE_MULTIPLIER.get(proof_type, 1.0)
        effective_minutes *= type_multiplier
        
        for rarity in reversed(ProofRarity):
            config = PROOF_RARITY_CONFIG[rarity]
            if effective_minutes >= config['min_minutes']:
                base_points = config['points']
                final_points = base_points * type_multiplier
                return rarity, final_points
        
        return ProofRarity.BRONZE, 1.0 * type_multiplier
    
    def create_proof_from_session(self, 
                                   session_data: Dict[str, Any],
                                   proof_type: FocusProofType = FocusProofType.HOURLY) -> Tuple[bool, Optional[FocusSessionProof]]:
        if not self._enabled:
            return False, None
        
        try:
            total_minutes = session_data.get('duration_minutes', 0.0)
            if total_minutes < 1:
                return False, None
            
            avg_focus = session_data.get('avg_focus', 0.0)
            avg_flow_value = session_data.get('avg_flow_value', 0.0)
            total_yawns = session_data.get('total_yawns', 0)
            force_breaks = session_data.get('force_breaks', 0)
            session_id = session_data.get('session_id', '')
            
            rarity, points = self._calculate_rarity(
                total_minutes, avg_focus, avg_flow_value, proof_type
            )
            
            proof_id = f"FP_{int(time.time())}_{uuid.uuid4().hex[:8]}"
            
            proof = FocusSessionProof(
                proof_id=proof_id,
                proof_type=proof_type,
                start_time=session_data.get('start_time', time.time()),
                end_time=session_data.get('end_time', time.time()),
                total_minutes=total_minutes,
                avg_focus=avg_focus,
                avg_flow_value=avg_flow_value,
                total_yawns=total_yawns,
                force_breaks=force_breaks,
                rarity=rarity,
                points=points,
                chain_hash="",
                block_number=0,
                minted_at=time.time(),
                session_ids=[session_id] if session_id else [],
                metadata={
                    'session_data': session_data,
                    'created_from': 'session'
                }
            )
            
            with self._lock:
                self._pending_proofs.append(proof)
                self._save_data()
            
            logger.info(
                f"已创建专注凭证: {proof_id}, "
                f"时长={total_minutes:.1f}分钟, "
                f"稀有度={rarity.value}, "
                f"积分={points:.1f}"
            )
            
            return True, proof
        
        except Exception as e:
            logger.error(f"创建专注凭证失败: {e}")
            return False, None
    
    def mint_pending_proofs(self) -> Tuple[int, List[str]]:
        if not self._enabled:
            return 0, []
        
        with self._lock:
            if not self._pending_proofs:
                logger.info("没有待铸造的专注凭证")
                return 0, []
            
            proofs_to_mint = self._pending_proofs[:self.MAX_BLOCK_PROOFS]
            self._pending_proofs = self._pending_proofs[self.MAX_BLOCK_PROOFS:]
            
            last_block = self._chain[-1] if self._chain else None
            if not last_block:
                self._create_genesis_block()
                last_block = self._chain[-1]
            
            proof_ids = [p.proof_id for p in proofs_to_mint]
            
            new_block = PoWBlock(
                block_number=last_block.block_number + 1,
                previous_hash=last_block.hash,
                timestamp=time.time(),
                proof_ids=proof_ids,
                nonce=0,
                hash=""
            )
            
            logger.info(f"开始挖矿区块 {new_block.block_number}, 包含 {len(proof_ids)} 个凭证...")
            new_block.nonce = self._mine_nonce(new_block)
            new_block.hash = new_block.calculate_hash()
            
            for proof in proofs_to_mint:
                proof.chain_hash = new_block.hash
                proof.block_number = new_block.block_number
                self._proofs[proof.proof_id] = proof
                
                self._balance.total_minutes += proof.total_minutes
                self._balance.total_proofs += 1
                self._balance.total_points += proof.points
                self._balance.available_points += proof.points
                
                rarity_key = proof.rarity.value
                if rarity_key in self._balance.by_rarity:
                    self._balance.by_rarity[rarity_key] += 1
                
                type_key = proof.proof_type.value
                if type_key in self._balance.by_type:
                    self._balance.by_type[type_key] += 1
            
            self._chain.append(new_block)
            
            self._save_data()
            self._save_chain()
            self._save_balance()
            
            logger.info(
                f"区块 {new_block.block_number} 已成功铸造! "
                f"哈希: {new_block.hash[:16]}..., "
                f"凭证数: {len(proofs_to_mint)}"
            )
            
            return len(proofs_to_mint), proof_ids
    
    def get_balance(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'total_minutes': round(self._balance.total_minutes, 2),
                'total_proofs': self._balance.total_proofs,
                'total_points': round(self._balance.total_points, 2),
                'available_points': round(self._balance.available_points, 2),
                'redeemed_points': round(self._balance.redeemed_points, 2),
                'by_rarity': self._balance.by_rarity.copy(),
                'by_type': self._balance.by_type.copy()
            }
    
    def get_proofs(self, limit: int = 50, redeemed: bool = None) -> List[Dict[str, Any]]:
        with self._lock:
            result = []
            proofs_list = list(self._proofs.values())
            proofs_list.sort(key=lambda x: x.minted_at, reverse=True)
            
            for proof in proofs_list[:limit]:
                if redeemed is not None and proof.redeemed != redeemed:
                    continue
                
                result.append({
                    'proof_id': proof.proof_id,
                    'proof_type': proof.proof_type.value,
                    'start_time': proof.start_time,
                    'end_time': proof.end_time,
                    'total_minutes': round(proof.total_minutes, 2),
                    'avg_focus': round(proof.avg_focus, 2),
                    'avg_flow_value': round(proof.avg_flow_value, 2),
                    'rarity': proof.rarity.value,
                    'points': round(proof.points, 2),
                    'chain_hash': proof.chain_hash,
                    'block_number': proof.block_number,
                    'minted_at': proof.minted_at,
                    'redeemed': proof.redeemed,
                    'redeemed_at': proof.redeemed_at,
                    'redemption_item': proof.redemption_item,
                    'metadata': proof.metadata
                })
            
            return result
    
    def get_chain(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            result = []
            blocks = self._chain[-limit:] if limit > 0 else self._chain
            
            for block in blocks:
                result.append({
                    'block_number': block.block_number,
                    'previous_hash': block.previous_hash,
                    'timestamp': block.timestamp,
                    'proof_count': len(block.proof_ids),
                    'proof_ids': block.proof_ids,
                    'nonce': block.nonce,
                    'hash': block.hash
                })
            
            return result
    
    def get_latest_block(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            if not self._chain:
                return None
            
            block = self._chain[-1]
            return {
                'block_number': block.block_number,
                'previous_hash': block.previous_hash,
                'timestamp': block.timestamp,
                'proof_count': len(block.proof_ids),
                'proof_ids': block.proof_ids,
                'nonce': block.nonce,
                'hash': block.hash
            }
    
    def get_pending_count(self) -> int:
        with self._lock:
            return len(self._pending_proofs)
    
    def verify_chain(self) -> Tuple[bool, str]:
        with self._lock:
            if len(self._chain) < 2:
                return True, "链太短，无需验证"
            
            for i in range(1, len(self._chain)):
                current = self._chain[i]
                previous = self._chain[i - 1]
                
                if current.previous_hash != previous.hash:
                    return False, f"区块 {i} 的前哈希不匹配"
                
                if not current.hash.startswith(self.DIFFICULTY_PREFIX):
                    return False, f"区块 {i} 的哈希不满足难度要求"
                
                recalculated = current.calculate_hash()
                if recalculated != current.hash:
                    return False, f"区块 {i} 的哈希无效"
            
            return True, "链验证通过"
    
    def get_ar_digital_plant_data(self) -> Dict[str, Any]:
        with self._lock:
            total_minutes = self._balance.total_minutes
            avg_focus = 0.0
            recent_proofs = sorted(
                [p for p in self._proofs.values() if not p.redeemed],
                key=lambda x: x.minted_at,
                reverse=True
            )[:10]
            
            if recent_proofs:
                avg_focus = sum(p.avg_focus for p in recent_proofs) / len(recent_proofs)
            
            growth_stage = "seed"
            if total_minutes > 600:
                growth_stage = "tree"
            elif total_minutes > 300:
                growth_stage = "bush"
            elif total_minutes > 120:
                growth_stage = "plant"
            elif total_minutes > 30:
                growth_stage = "sprout"
            
            rarity_distribution = self._balance.by_rarity.copy()
            
            dominant_rarity = "Bronze"
            max_count = 0
            for rarity, count in rarity_distribution.items():
                if count > max_count:
                    max_count = count
                    dominant_rarity = rarity
            
            colors = {
                'Bronze': '#CD7F32',
                'Silver': '#C0C0C0',
                'Gold': '#FFD700',
                'Platinum': '#E5E4E2',
                'Diamond': '#B9F2FF'
            }
            
            primary_color = colors.get(dominant_rarity, '#CD7F32')
            
            health = min(100, max(0, int(avg_focus * 100 + 20)))
            
            leaves_count = min(10, int(total_minutes / 60) + 1)
            flowers_count = min(5, int(rarity_distribution.get('Gold', 0) + rarity_distribution.get('Platinum', 0) + rarity_distribution.get('Diamond', 0)))
            
            return {
                'growth_stage': growth_stage,
                'total_focus_minutes': round(total_minutes, 2),
                'average_focus': round(avg_focus, 2),
                'health': health,
                'primary_color': primary_color,
                'dominant_rarity': dominant_rarity,
                'leaves_count': leaves_count,
                'flowers_count': flowers_count,
                'rarity_distribution': rarity_distribution,
                'available_points': round(self._balance.available_points, 2),
                'total_proofs': self._balance.total_proofs,
                'timestamp': time.time()
            }
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            chain_valid, chain_msg = self.verify_chain()
            
            return {
                'enabled': self._enabled,
                'balance': self.get_balance(),
                'pending_proofs_count': len(self._pending_proofs),
                'total_proofs': len(self._proofs),
                'chain_blocks': len(self._chain),
                'chain_valid': chain_valid,
                'chain_validation_message': chain_msg,
                'difficulty_prefix': self.DIFFICULTY_PREFIX,
                'max_block_proofs': self.MAX_BLOCK_PROOFS
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
