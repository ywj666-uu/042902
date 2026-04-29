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
import secrets

import config
from core.events import (
    EventType, AchievementNFTMintedEvent
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class NetworkType(Enum):
    ETHEREUM_MAINNET = "ethereum_mainnet"
    ETHEREUM_SEPOLIA = "ethereum_sepolia"
    ETHEREUM_GOERLI = "ethereum_goerli"
    POLYGON_MAINNET = "polygon_mainnet"
    POLYGON_MUMBAI = "polygon_mumbai"
    LOCAL_HARDHAT = "local_hardhat"


class NFTState(Enum):
    PENDING = "pending"
    MINTING = "minting"
    MINTED = "minted"
    CONFIRMED = "confirmed"
    FAILED = "failed"


NETWORK_CONFIGS = {
    NetworkType.ETHEREUM_MAINNET: {
        "rpc_url": "https://mainnet.infura.io/v3/",
        "chain_id": 1,
        "name": "Ethereum Mainnet",
        "symbol": "ETH",
        "block_explorer": "https://etherscan.io/tx/"
    },
    NetworkType.ETHEREUM_SEPOLIA: {
        "rpc_url": "https://sepolia.infura.io/v3/",
        "chain_id": 11155111,
        "name": "Ethereum Sepolia",
        "symbol": "ETH",
        "block_explorer": "https://sepolia.etherscan.io/tx/"
    },
    NetworkType.ETHEREUM_GOERLI: {
        "rpc_url": "https://goerli.infura.io/v3/",
        "chain_id": 5,
        "name": "Ethereum Goerli",
        "symbol": "ETH",
        "block_explorer": "https://goerli.etherscan.io/tx/"
    },
    NetworkType.POLYGON_MAINNET: {
        "rpc_url": "https://polygon-rpc.com/",
        "chain_id": 137,
        "name": "Polygon Mainnet",
        "symbol": "MATIC",
        "block_explorer": "https://polygonscan.com/tx/"
    },
    NetworkType.POLYGON_MUMBAI: {
        "rpc_url": "https://rpc-mumbai.maticvigil.com/",
        "chain_id": 80001,
        "name": "Polygon Mumbai",
        "symbol": "MATIC",
        "block_explorer": "https://mumbai.polygonscan.com/tx/"
    },
    NetworkType.LOCAL_HARDHAT: {
        "rpc_url": "http://127.0.0.1:8545/",
        "chain_id": 31337,
        "name": "Local Hardhat",
        "symbol": "ETH",
        "block_explorer": "http://127.0.0.1:8545/tx/"
    }
}


MINDFLOW_NFT_ABI = [
    {
        "inputs": [],
        "stateMutability": "nonpayable",
        "type": "constructor"
    },
    {
        "anonymous": False,
        "inputs": [
            {
                "indexed": True,
                "internalType": "address",
                "name": "owner",
                "type": "address"
            },
            {
                "indexed": True,
                "internalType": "address",
                "name": "approved",
                "type": "address"
            },
            {
                "indexed": True,
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            }
        ],
        "name": "Approval",
        "type": "event"
    },
    {
        "anonymous": False,
        "inputs": [
            {
                "indexed": True,
                "internalType": "address",
                "name": "owner",
                "type": "address"
            },
            {
                "indexed": True,
                "internalType": "address",
                "name": "operator",
                "type": "address"
            },
            {
                "indexed": False,
                "internalType": "bool",
                "name": "approved",
                "type": "bool"
            }
        ],
        "name": "ApprovalForAll",
        "type": "event"
    },
    {
        "anonymous": False,
        "inputs": [
            {
                "indexed": True,
                "internalType": "address",
                "name": "previousOwner",
                "type": "address"
            },
            {
                "indexed": True,
                "internalType": "address",
                "name": "newOwner",
                "type": "address"
            }
        ],
        "name": "OwnershipTransferred",
        "type": "event"
    },
    {
        "anonymous": False,
        "inputs": [
            {
                "indexed": True,
                "internalType": "address",
                "name": "from",
                "type": "address"
            },
            {
                "indexed": True,
                "internalType": "address",
                "name": "to",
                "type": "address"
            },
            {
                "indexed": True,
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            }
        ],
        "name": "Transfer",
        "type": "event"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "to",
                "type": "address"
            },
            {
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            }
        ],
        "name": "approve",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "owner",
                "type": "address"
            }
        ],
        "name": "balanceOf",
        "outputs": [
            {
                "internalType": "uint256",
                "name": "",
                "type": "uint256"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            }
        ],
        "name": "getApproved",
        "outputs": [
            {
                "internalType": "address",
                "name": "",
                "type": "address"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "owner",
                "type": "address"
            },
            {
                "internalType": "address",
                "name": "operator",
                "type": "address"
            }
        ],
        "name": "isApprovedForAll",
        "outputs": [
            {
                "internalType": "bool",
                "name": "",
                "type": "bool"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "name",
        "outputs": [
            {
                "internalType": "string",
                "name": "",
                "type": "string"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "owner",
        "outputs": [
            {
                "internalType": "address",
                "name": "",
                "type": "address"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "to",
                "type": "address"
            },
            {
                "internalType": "string",
                "name": "tokenURI",
                "type": "string"
            },
            {
                "internalType": "string",
                "name": "achievementId",
                "type": "string"
            }
        ],
        "name": "safeMint",
        "outputs": [
            {
                "internalType": "uint256",
                "name": "",
                "type": "uint256"
            }
        ],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "from",
                "type": "address"
            },
            {
                "internalType": "address",
                "name": "to",
                "type": "address"
            },
            {
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            }
        ],
        "name": "safeTransferFrom",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "from",
                "type": "address"
            },
            {
                "internalType": "address",
                "name": "to",
                "type": "address"
            },
            {
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            },
            {
                "internalType": "bytes",
                "name": "data",
                "type": "bytes"
            }
        ],
        "name": "safeTransferFrom",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "operator",
                "type": "address"
            },
            {
                "internalType": "bool",
                "name": "approved",
                "type": "bool"
            }
        ],
        "name": "setApprovalForAll",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "bytes4",
                "name": "interfaceId",
                "type": "bytes4"
            }
        ],
        "name": "supportsInterface",
        "outputs": [
            {
                "internalType": "bool",
                "name": "",
                "type": "bool"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [],
        "name": "symbol",
        "outputs": [
            {
                "internalType": "string",
                "name": "",
                "type": "string"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            }
        ],
        "name": "tokenURI",
        "outputs": [
            {
                "internalType": "string",
                "name": "",
                "type": "string"
            }
        ],
        "stateMutability": "view",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "from",
                "type": "address"
            },
            {
                "internalType": "address",
                "name": "to",
                "type": "address"
            },
            {
                "internalType": "uint256",
                "name": "tokenId",
                "type": "uint256"
            }
        ],
        "name": "transferFrom",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    },
    {
        "inputs": [
            {
                "internalType": "address",
                "name": "newOwner",
                "type": "address"
            }
        ],
        "name": "transferOwnership",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function"
    }
]


@dataclass
class WalletInfo:
    address: str
    network: NetworkType
    balance_wei: int = 0
    balance_eth: float = 0.0
    is_connected: bool = False


@dataclass
class OnChainNFT:
    token_id: int
    achievement_id: str
    owner_address: str
    token_uri: str
    transaction_hash: str
    minted_at: float
    state: NFTState
    block_number: int = 0
    confirmations: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)


class BlockchainService:
    def __init__(self, enabled: bool = True):
        self._enabled = enabled and getattr(config, 'BLOCKCHAIN_ENABLED', False)
        self._lock = threading.RLock()
        
        self._web3_available = False
        self._w3 = None
        self._contract = None
        
        self._network: NetworkType = NetworkType.ETHEREUM_SEPOLIA
        self._wallet: Optional[WalletInfo] = None
        self._private_key: str = ""
        
        self._contract_address: str = getattr(config, 'NFT_CONTRACT_ADDRESS', '')
        self._infura_api_key: str = getattr(config, 'INFURA_API_KEY', '')
        
        self._minted_nfts: Dict[int, OnChainNFT] = {}
        self._pending_mints: Dict[str, OnChainNFT] = {}
        
        self._data_file = os.path.join(config.DATA_STORE_DIRECTORY, "blockchain_data.json")
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        
        self._check_web3()
        
        self._load_data()
        
        logger.info(
            f"BlockchainService 初始化完成 (enabled={self._enabled}, "
            f"web3_available={self._web3_available})"
        )
    
    def _check_web3(self):
        try:
            from web3 import Web3
            self._web3_available = True
            logger.info("web3.py 已加载，区块链功能可用")
        except ImportError:
            logger.warning("web3.py 未安装，区块链功能将不可用。运行: pip install web3")
            self._web3_available = False
    
    def _load_data(self):
        try:
            if os.path.exists(self._data_file):
                with open(self._data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                nfts_data = data.get('minted_nfts', {})
                for token_id_str, nft_data in nfts_data.items():
                    try:
                        token_id = int(token_id_str)
                        nft = OnChainNFT(
                            token_id=token_id,
                            achievement_id=nft_data.get('achievement_id', ''),
                            owner_address=nft_data.get('owner_address', ''),
                            token_uri=nft_data.get('token_uri', ''),
                            transaction_hash=nft_data.get('transaction_hash', ''),
                            minted_at=nft_data.get('minted_at', time.time()),
                            state=NFTState(nft_data.get('state', 'minted')),
                            block_number=nft_data.get('block_number', 0),
                            confirmations=nft_data.get('confirmations', 0),
                            metadata=nft_data.get('metadata', {})
                        )
                        self._minted_nfts[token_id] = nft
                    except Exception as e:
                        logger.error(f"加载NFT数据失败: {e}")
                
                logger.info(f"已加载 {len(self._minted_nfts)} 个区块链NFT记录")
        
        except Exception as e:
            logger.error(f"加载区块链数据失败: {e}")
    
    def _save_data(self):
        try:
            data = {
                'minted_nfts': {
                    str(token_id): {
                        'token_id': nft.token_id,
                        'achievement_id': nft.achievement_id,
                        'owner_address': nft.owner_address,
                        'token_uri': nft.token_uri,
                        'transaction_hash': nft.transaction_hash,
                        'minted_at': nft.minted_at,
                        'state': nft.state.value,
                        'block_number': nft.block_number,
                        'confirmations': nft.confirmations,
                        'metadata': nft.metadata
                    }
                    for token_id, nft in self._minted_nfts.items()
                },
                'saved_at': time.time()
            }
            
            data_dir = os.path.dirname(self._data_file)
            if not os.path.exists(data_dir):
                os.makedirs(data_dir, exist_ok=True)
            
            with open(self._data_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logger.debug("区块链数据已保存")
        
        except Exception as e:
            logger.error(f"保存区块链数据失败: {e}")
    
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
    
    def connect_network(self, network: NetworkType, infura_api_key: str = None) -> Tuple[bool, str]:
        if not self._web3_available:
            return False, "web3.py 未安装"
        
        if infura_api_key:
            self._infura_api_key = infura_api_key
        
        network_config = NETWORK_CONFIGS.get(network)
        if not network_config:
            return False, f"未知的网络类型: {network}"
        
        try:
            from web3 import Web3
            
            rpc_url = network_config['rpc_url']
            if network != NetworkType.LOCAL_HARDHAT and self._infura_api_key:
                rpc_url = rpc_url + self._infura_api_key
            
            self._w3 = Web3(Web3.HTTPProvider(rpc_url))
            
            if not self._w3.is_connected():
                return False, f"无法连接到 {network_config['name']}"
            
            self._network = network
            logger.info(f"已连接到 {network_config['name']}")
            
            if self._contract_address:
                self._initialize_contract()
            
            return True, f"已连接到 {network_config['name']}"
        
        except Exception as e:
            logger.error(f"连接网络失败: {e}")
            return False, str(e)
    
    def _initialize_contract(self):
        if not self._w3 or not self._contract_address:
            return
        
        try:
            from web3 import Web3
            
            checksum_address = Web3.to_checksum_address(self._contract_address)
            self._contract = self._w3.eth.contract(
                address=checksum_address,
                abi=MINDFLOW_NFT_ABI
            )
            logger.info(f"已初始化合约: {self._contract_address}")
            
            try:
                name = self._contract.functions.name().call()
                symbol = self._contract.functions.symbol().call()
                logger.info(f"合约信息: {name} ({symbol})")
            except Exception as e:
                logger.warning(f"获取合约信息失败: {e}")
        
        except Exception as e:
            logger.error(f"初始化合约失败: {e}")
            self._contract = None
    
    def connect_wallet(self, private_key: str, network: NetworkType = None) -> Tuple[bool, str]:
        if not self._web3_available:
            return False, "web3.py 未安装"
        
        if network:
            connected, msg = self.connect_network(network)
            if not connected:
                return False, msg
        
        if not self._w3 or not self._w3.is_connected():
            return False, "请先连接到区块链网络"
        
        try:
            from web3 import Web3
            
            self._private_key = private_key
            
            account = self._w3.eth.account.from_key(private_key)
            address = account.address
            
            balance_wei = self._w3.eth.get_balance(address)
            balance_eth = self._w3.from_wei(balance_wei, 'ether')
            
            self._wallet = WalletInfo(
                address=address,
                network=self._network,
                balance_wei=balance_wei,
                balance_eth=float(balance_eth),
                is_connected=True
            )
            
            network_config = NETWORK_CONFIGS.get(self._network, {})
            symbol = network_config.get('symbol', 'ETH')
            
            logger.info(
                f"钱包已连接: {address[:6]}...{address[-4:]}, "
                f"余额: {balance_eth} {symbol}"
            )
            
            return True, f"钱包已连接，余额: {balance_eth} {symbol}"
        
        except Exception as e:
            logger.error(f"连接钱包失败: {e}")
            return False, str(e)
    
    def generate_token_uri(self, achievement_data: Dict[str, Any], 
                            metadata: Dict[str, Any]) -> str:
        nft_metadata = {
            "name": achievement_data.get('name', 'MindFlow Achievement'),
            "description": achievement_data.get('description', ''),
            "image": f"data:image/svg+xml;base64,{self._generate_svg_icon(achievement_data)}",
            "attributes": [
                {
                    "trait_type": "Category",
                    "value": achievement_data.get('category', 'milestone')
                },
                {
                    "trait_type": "Rarity",
                    "value": achievement_data.get('rarity', 'common')
                },
                {
                    "trait_type": "Points",
                    "value": achievement_data.get('points', 10)
                }
            ],
            "properties": {
                "achievement_id": achievement_data.get('achievement_id', ''),
                "unlocked_at": metadata.get('unlocked_at', time.time()),
                "session_id": metadata.get('session_id', ''),
                "total_sessions_at_unlock": metadata.get('total_sessions_at_unlock', 0)
            }
        }
        
        json_str = json.dumps(nft_metadata, ensure_ascii=False, separators=(',', ':'))
        
        import base64
        encoded = base64.b64encode(json_str.encode('utf-8')).decode('utf-8')
        token_uri = f"data:application/json;base64,{encoded}"
        
        return token_uri
    
    def _generate_svg_icon(self, achievement_data: Dict[str, Any]) -> str:
        import base64
        
        icon = achievement_data.get('icon', '🏆')
        rarity = achievement_data.get('rarity', 'common')
        
        rarity_colors = {
            'common': '#9CA3AF',
            'uncommon': '#10B981',
            'rare': '#3B82F6',
            'epic': '#8B5CF6',
            'legendary': '#F59E0B'
        }
        
        color = rarity_colors.get(rarity, '#9CA3AF')
        
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
            <rect width="256" height="256" rx="24" fill="#1a1a2e"/>
            <rect x="16" y="16" width="224" height="224" rx="20" fill="none" stroke="{color}" stroke-width="4"/>
            <text x="128" y="140" font-size="80" text-anchor="middle" fill="{color}">{icon}</text>
            <text x="128" y="180" font-size="16" text-anchor="middle" fill="white" font-family="Arial">MindFlow</text>
            <text x="128" y="200" font-size="12" text-anchor="middle" fill="{color}" font-family="Arial">{rarity.upper()}</text>
        </svg>'''
        
        return base64.b64encode(svg.encode('utf-8')).decode('utf-8')
    
    def mint_nft(self, achievement_data: Dict[str, Any], 
                 metadata: Dict[str, Any]) -> Tuple[bool, str, Optional[OnChainNFT]]:
        if not self._enabled:
            return False, "区块链功能未启用", None
        
        if not self._web3_available:
            return False, "web3.py 未安装", None
        
        if not self._wallet or not self._wallet.is_connected:
            return False, "请先连接钱包", None
        
        if not self._contract:
            return False, "合约未初始化", None
        
        try:
            achievement_id = achievement_data.get('achievement_id', '')
            token_uri = self.generate_token_uri(achievement_data, metadata)
            
            logger.info(f"开始铸造NFT: {achievement_id}")
            
            nonce = self._w3.eth.get_transaction_count(self._wallet.address)
            gas_price = self._w3.eth.gas_price
            
            mint_txn = self._contract.functions.safeMint(
                self._wallet.address,
                token_uri,
                achievement_id
            ).build_transaction({
                'from': self._wallet.address,
                'nonce': nonce,
                'gas': 2000000,
                'gasPrice': gas_price,
                'chainId': NETWORK_CONFIGS[self._network]['chain_id']
            })
            
            signed_txn = self._w3.eth.account.sign_transaction(
                mint_txn,
                private_key=self._private_key
            )
            
            tx_hash = self._w3.eth.send_raw_transaction(signed_txn.rawTransaction)
            tx_hash_hex = self._w3.to_hex(tx_hash)
            
            logger.info(f"交易已发送: {tx_hash_hex}")
            
            network_config = NETWORK_CONFIGS.get(self._network, {})
            explorer_url = network_config.get('block_explorer', '')
            if explorer_url:
                full_url = f"{explorer_url}{tx_hash_hex}"
                logger.info(f"查看交易: {full_url}")
            
            pending_nft = OnChainNFT(
                token_id=0,
                achievement_id=achievement_id,
                owner_address=self._wallet.address,
                token_uri=token_uri,
                transaction_hash=tx_hash_hex,
                minted_at=time.time(),
                state=NFTState.MINTING,
                metadata={
                    'achievement_data': achievement_data,
                    'unlock_metadata': metadata
                }
            )
            
            self._pending_mints[tx_hash_hex] = pending_nft
            
            threading.Thread(
                target=self._wait_for_confirmation,
                args=(tx_hash_hex,),
                daemon=True
            ).start()
            
            return True, f"交易已发送: {tx_hash_hex}", pending_nft
        
        except Exception as e:
            logger.error(f"铸造NFT失败: {e}")
            return False, str(e), None
    
    def _wait_for_confirmation(self, tx_hash: str):
        try:
            logger.info(f"等待交易确认: {tx_hash}")
            
            receipt = self._w3.eth.wait_for_transaction_receipt(tx_hash, timeout=300)
            
            if receipt['status'] == 1:
                logger.info(f"交易已确认: {tx_hash}")
                
                pending_nft = self._pending_mints.pop(tx_hash, None)
                if pending_nft:
                    token_id = 0
                    try:
                        transfer_event = self._contract.events.Transfer()
                        logs = transfer_event.get_logs(fromBlock=receipt['blockNumber'])
                        for log in logs:
                            if log['transactionHash'].hex() == tx_hash:
                                token_id = log['args']['tokenId']
                                break
                    except Exception as e:
                        logger.warning(f"获取tokenId失败: {e}")
                    
                    pending_nft.token_id = token_id
                    pending_nft.state = NFTState.MINTED
                    pending_nft.block_number = receipt['blockNumber']
                    pending_nft.confirmations = 1
                    
                    with self._lock:
                        self._minted_nfts[token_id] = pending_nft
                        self._save_data()
                    
                    self._emit_event(AchievementNFTMintedEvent(
                        nft_id=str(token_id),
                        achievement_id=pending_nft.achievement_id,
                        token_hash=tx_hash,
                        minted_at=datetime.fromtimestamp(pending_nft.minted_at),
                        metadata=pending_nft.metadata
                    ))
                    
                    logger.info(f"NFT已铸造成功: tokenId={token_id}")
            else:
                logger.error(f"交易失败: {tx_hash}")
                if tx_hash in self._pending_mints:
                    self._pending_mints[tx_hash].state = NFTState.FAILED
        
        except Exception as e:
            logger.error(f"等待确认失败: {e}")
            if tx_hash in self._pending_mints:
                self._pending_mints[tx_hash].state = NFTState.FAILED
    
    def update_wallet_balance(self) -> float:
        if not self._wallet or not self._w3:
            return 0.0
        
        try:
            balance_wei = self._w3.eth.get_balance(self._wallet.address)
            balance_eth = self._w3.from_wei(balance_wei, 'ether')
            
            self._wallet.balance_wei = balance_wei
            self._wallet.balance_eth = float(balance_eth)
            
            return float(balance_eth)
        
        except Exception as e:
            logger.error(f"更新余额失败: {e}")
            return 0.0
    
    def get_minted_nfts(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    'token_id': nft.token_id,
                    'achievement_id': nft.achievement_id,
                    'owner_address': nft.owner_address,
                    'token_uri': nft.token_uri,
                    'transaction_hash': nft.transaction_hash,
                    'minted_at': nft.minted_at,
                    'state': nft.state.value,
                    'block_number': nft.block_number,
                    'confirmations': nft.confirmations,
                    'metadata': nft.metadata
                }
                for nft in self._minted_nfts.values()
            ]
    
    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'enabled': self._enabled,
                'web3_available': self._web3_available,
                'network_connected': self._w3 is not None and self._w3.is_connected() if self._w3 else False,
                'current_network': self._network.value if self._network else None,
                'wallet_connected': self._wallet is not None and self._wallet.is_connected,
                'wallet_address': self._wallet.address if self._wallet else None,
                'wallet_balance_eth': self._wallet.balance_eth if self._wallet else 0.0,
                'contract_address': self._contract_address,
                'minted_nfts_count': len(self._minted_nfts),
                'pending_mints_count': len(self._pending_mints)
            }
    
    @property
    def is_enabled(self) -> bool:
        return self._enabled
    
    @property
    def is_connected(self) -> bool:
        return (
            self._web3_available and
            self._w3 is not None and
            self._w3.is_connected() and
            self._wallet is not None and
            self._wallet.is_connected
        )


def generate_new_wallet() -> Tuple[str, str, str]:
    try:
        from web3 import Web3
        from eth_account import Account
        
        Account.enable_unaudited_hdwallet_features()
        
        private_key = "0x" + secrets.token_hex(32)
        account = Account.from_key(private_key)
        
        address = account.address
        
        return address, private_key, "生成的新钱包（请妥善保存私钥）"
    
    except ImportError:
        return "", "", "web3.py 未安装"
    except Exception as e:
        return "", "", f"生成钱包失败: {e}"
