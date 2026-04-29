import json
import os
import time
import threading
import logging
import hashlib
import math
import secrets
import uuid
from typing import Dict, Any, List, Optional, Callable, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from collections import OrderedDict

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


class NFTRarity(Enum):
    COMMON = "Common"
    UNCOMMON = "Uncommon"
    RARE = "Rare"
    EPIC = "Epic"
    LEGENDARY = "Legendary"


RARITY_CONFIG = {
    NFTRarity.COMMON: {
        'min_duration': 0,
        'max_duration': 15,
        'min_flow': 0,
        'color': '#9CA3AF',
        'weight': 1
    },
    NFTRarity.UNCOMMON: {
        'min_duration': 15,
        'max_duration': 30,
        'min_flow': 30,
        'color': '#10B981',
        'weight': 2
    },
    NFTRarity.RARE: {
        'min_duration': 30,
        'max_duration': 60,
        'min_flow': 50,
        'color': '#3B82F6',
        'weight': 4
    },
    NFTRarity.EPIC: {
        'min_duration': 60,
        'max_duration': 90,
        'min_flow': 70,
        'color': '#8B5CF6',
        'weight': 8
    },
    NFTRarity.LEGENDARY: {
        'min_duration': 90,
        'max_duration': 999999,
        'min_flow': 85,
        'color': '#F59E0B',
        'weight': 16
    }
}


RARITY_ORDER = [NFTRarity.COMMON, NFTRarity.UNCOMMON, NFTRarity.RARE, NFTRarity.EPIC, NFTRarity.LEGENDARY]


@dataclass
class NFTSessionMetrics:
    duration_minutes: float = 0.0
    avg_focus: float = 0.0
    avg_flow_value: float = 0.0
    flow_duration_minutes: float = 0.0
    total_yawns: int = 0
    force_breaks: int = 0
    pomodoros_completed: int = 0
    session_quality_score: float = 0.0


@dataclass
class NFTTrait:
    trait_type: str
    value: Any
    display_type: Optional[str] = None
    max_value: Optional[int] = None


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
    def __init__(self, enabled: bool = True, wallet_manager=None):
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
        
        self._wallet_manager = wallet_manager
        self._eth_account_available = False
        
        self._check_web3()
        self._check_eth_account()
        
        self._load_data()
        
        logger.info(
            f"BlockchainService 初始化完成 (enabled={self._enabled}, "
            f"web3_available={self._web3_available}, "
            f"wallet_manager={'已集成' if wallet_manager else '未集成'})"
        )
    
    def _check_eth_account(self):
        try:
            from eth_account import Account
            Account.enable_unaudited_hdwallet_features()
            self._eth_account_available = True
            logger.info("eth_account 库已加载，HD钱包功能可用")
        except ImportError:
            logger.warning("eth_account 未安装，HD钱包功能将不可用。运行: pip install eth-account")
            self._eth_account_available = False
        except Exception as e:
            logger.warning(f"eth_account 初始化失败: {e}")
    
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
    
    def generate_and_connect_wallet(self, word_count: int = 12, 
                                     network: NetworkType = None) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        if not self._wallet_manager:
            return False, "WalletManager 未初始化", None
        
        if not self._wallet_manager.is_hd_available:
            return False, "eth_account 库未安装", None
        
        try:
            mnemonic, private_key, address = self._wallet_manager.generate_mnemonic(word_count)
            
            wallet_name = f"MindFlow Wallet ({word_count} words)"
            wallet_id, _ = self._wallet_manager.create_keystore(
                private_key=private_key,
                password="",
                wallet_name=wallet_name
            )
            
            if network:
                connected, msg = self.connect_network(network)
                if not connected:
                    logger.warning(f"连接网络失败: {msg}")
            
            if self._w3 and self._w3.is_connected():
                self.connect_wallet(private_key)
            
            wallet_info = {
                'wallet_id': wallet_id,
                'address': address,
                'mnemonic': mnemonic,
                'private_key': private_key,
                'word_count': word_count
            }
            
            logger.info(f"已生成并连接新钱包: {address[:6]}...{address[-4:]}")
            
            return True, "钱包已生成并保存", wallet_info
        
        except Exception as e:
            logger.error(f"生成钱包失败: {e}")
            return False, str(e), None
    
    def connect_from_mnemonic(self, mnemonic: str, 
                               passphrase: str = "",
                               hd_path: str = None,
                               network: NetworkType = None,
                               save_wallet: bool = True,
                               wallet_name: str = "") -> Tuple[bool, str, Optional[str]]:
        if not self._wallet_manager:
            return False, "WalletManager 未初始化", None
        
        try:
            private_key, address = self._wallet_manager.mnemonic_to_private_key(
                mnemonic=mnemonic,
                passphrase=passphrase,
                hd_path=hd_path
            )
            
            wallet_id = None
            if save_wallet:
                wallet_id, _ = self._wallet_manager.create_keystore(
                    private_key=private_key,
                    password="",
                    wallet_name=wallet_name or f"Imported via Mnemonic"
                )
            
            if network:
                connected, msg = self.connect_network(network)
                if not connected:
                    logger.warning(f"连接网络失败: {msg}")
            
            if self._w3 and self._w3.is_connected():
                self.connect_wallet(private_key)
            
            logger.info(f"已从助记词恢复钱包: {address[:6]}...{address[-4:]}")
            
            return True, f"钱包已恢复: {address[:6]}...{address[-4:]}", wallet_id
        
        except Exception as e:
            logger.error(f"从助记词恢复钱包失败: {e}")
            return False, str(e), None
    
    def import_metamask_keystore(self, keystore_json: str, 
                                   password: str,
                                   network: NetworkType = None,
                                   wallet_name: str = "") -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        if not self._wallet_manager:
            return False, "WalletManager 未初始化", None
        
        try:
            private_key, address = self._wallet_manager.decrypt_keystore(
                json.loads(keystore_json),
                password
            )
            
            wallet_id, _ = self._wallet_manager.import_metamask_keystore(
                keystore_json=keystore_json,
                password=password,
                wallet_name=wallet_name or f"MetaMask Import"
            )
            
            if network:
                connected, msg = self.connect_network(network)
                if not connected:
                    logger.warning(f"连接网络失败: {msg}")
            
            if self._w3 and self._w3.is_connected():
                self.connect_wallet(private_key)
            
            wallet_info = {
                'wallet_id': wallet_id,
                'address': address,
                'wallet_type': 'metamask'
            }
            
            logger.info(f"已导入MetaMask钱包: {address[:6]}...{address[-4:]}")
            
            return True, "MetaMask钱包已导入", wallet_info
        
        except Exception as e:
            logger.error(f"导入MetaMask钱包失败: {e}")
            return False, str(e), None
    
    def import_metamask_keystore_file(self, filepath: str,
                                        password: str,
                                        network: NetworkType = None,
                                        wallet_name: str = "") -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                keystore_json = f.read()
            
            return self.import_metamask_keystore(
                keystore_json=keystore_json,
                password=password,
                network=network,
                wallet_name=wallet_name
            )
        
        except Exception as e:
            logger.error(f"读取MetaMask Keystore文件失败: {e}")
            return False, str(e), None
    
    def connect_default_wallet(self, network: NetworkType = None) -> Tuple[bool, str]:
        if not self._wallet_manager:
            return False, "WalletManager 未初始化", None
        
        default_wallet = self._wallet_manager.get_default_wallet()
        if not default_wallet:
            return False, "没有默认钱包，请先生成或导入钱包"
        
        keystore_path = self._wallet_manager.get_keystore_path(default_wallet.address)
        if not keystore_path:
            return False, f"找不到钱包 {default_wallet.wallet_id} 的 Keystore 文件"
        
        try:
            with open(keystore_path, 'r', encoding='utf-8') as f:
                keystore_data = json.load(f)
            
            private_key, address = self._wallet_manager.decrypt_keystore(
                keystore_data,
                password=""
            )
            
            if network:
                connected, msg = self.connect_network(network)
                if not connected:
                    logger.warning(f"连接网络失败: {msg}")
            
            if self._w3 and self._w3.is_connected():
                self.connect_wallet(private_key)
            
            logger.info(f"已连接默认钱包: {address[:6]}...{address[-4:]}")
            
            return True, f"已连接默认钱包: {address[:6]}...{address[-4:]}"
        
        except Exception as e:
            logger.error(f"连接默认钱包失败: {e}")
            return False, str(e)
    
    def list_managed_wallets(self) -> List[Dict[str, Any]]:
        if not self._wallet_manager:
            return []
        
        return self._wallet_manager.list_wallets()
    
    def get_wallet_status(self) -> Dict[str, Any]:
        with self._lock:
            status = {
                'wallet_manager_available': self._wallet_manager is not None,
                'has_managed_wallets': self._wallet_manager.has_wallets if self._wallet_manager else False,
                'managed_wallet_count': self._wallet_manager.wallet_count if self._wallet_manager else 0,
                'eth_account_available': self._eth_account_available,
                'web3_available': self._web3_available,
                'wallet_connected': self._wallet is not None and self._wallet.is_connected,
                'wallet_address': self._wallet.address if self._wallet else None,
                'wallet_balance_eth': self._wallet.balance_eth if self._wallet else 0.0
            }
            
            if self._wallet_manager:
                default_wallet = self._wallet_manager.get_default_wallet()
                status['default_wallet'] = {
                    'wallet_id': default_wallet.wallet_id,
                    'address': default_wallet.address,
                    'name': default_wallet.name,
                    'wallet_type': default_wallet.wallet_type.value
                } if default_wallet else None
            
            return status
    
    def calculate_rarity_from_session(self, metrics: NFTSessionMetrics, 
                                         base_rarity_str: str) -> Tuple[NFTRarity, Dict[str, float]]:
        rarity_map = {
            'common': NFTRarity.COMMON,
            'uncommon': NFTRarity.UNCOMMON,
            'rare': NFTRarity.RARE,
            'epic': NFTRarity.EPIC,
            'legendary': NFTRarity.LEGENDARY
        }
        
        base_rarity = rarity_map.get(base_rarity_str.lower(), NFTRarity.COMMON)
        base_index = RARITY_ORDER.index(base_rarity)
        
        duration_factor = self._calculate_duration_factor(metrics.duration_minutes)
        flow_factor = self._calculate_flow_factor(metrics.avg_flow_value)
        focus_factor = self._calculate_focus_factor(metrics.avg_focus)
        no_interruption_factor = self._calculate_no_interruption_factor(
            metrics.total_yawns, metrics.force_breaks
        )
        
        total_upgrade = duration_factor + flow_factor + focus_factor + no_interruption_factor
        upgrade_levels = math.floor(total_upgrade)
        
        final_index = min(base_index + upgrade_levels, len(RARITY_ORDER) - 1)
        final_rarity = RARITY_ORDER[final_index]
        
        upgrade_breakdown = {
            'duration_factor': duration_factor,
            'flow_factor': flow_factor,
            'focus_factor': focus_factor,
            'no_interruption_factor': no_interruption_factor,
            'total_upgrade': total_upgrade,
            'base_index': base_index,
            'final_index': final_index
        }
        
        logger.info(
            f"稀有度计算: 基础={base_rarity.value}, "
            f"会话时长={metrics.duration_minutes:.1f}分钟, "
            f"心流值={metrics.avg_flow_value:.1f}%, "
            f"专注度={metrics.avg_focus:.1%}, "
            f"升级因子={total_upgrade:.2f}, "
            f"最终稀有度={final_rarity.value}"
        )
        
        return final_rarity, upgrade_breakdown
    
    def _calculate_duration_factor(self, duration_minutes: float) -> float:
        if duration_minutes < 15:
            return 0.0
        elif duration_minutes < 30:
            return 1.0
        elif duration_minutes < 45:
            return 1.5
        elif duration_minutes < 60:
            return 2.0
        elif duration_minutes < 75:
            return 2.5
        elif duration_minutes < 90:
            return 3.0
        else:
            return 4.0
    
    def _calculate_flow_factor(self, avg_flow_value: float) -> float:
        flow_pct = max(0.0, min(100.0, avg_flow_value))
        
        if flow_pct < 30:
            return 0.0
        elif flow_pct < 50:
            return 0.5
        elif flow_pct < 60:
            return 0.75
        elif flow_pct < 70:
            return 1.0
        elif flow_pct < 80:
            return 1.5
        elif flow_pct < 85:
            return 2.0
        elif flow_pct < 90:
            return 2.5
        else:
            return 3.0
    
    def _calculate_focus_factor(self, avg_focus: float) -> float:
        focus = max(0.0, min(1.0, avg_focus))
        
        if focus < 0.5:
            return 0.0
        elif focus < 0.6:
            return 0.2
        elif focus < 0.7:
            return 0.4
        elif focus < 0.8:
            return 0.6
        elif focus < 0.85:
            return 0.8
        elif focus < 0.9:
            return 1.0
        elif focus < 0.95:
            return 1.2
        else:
            return 1.5
    
    def _calculate_no_interruption_factor(self, yawns: int, force_breaks: int) -> float:
        if yawns == 0 and force_breaks == 0:
            return 0.5
        elif force_breaks == 0:
            return 0.25
        else:
            return 0.0
    
    def generate_traits(self, metrics: NFTSessionMetrics, 
                        achievement_data: Dict[str, Any],
                        final_rarity: NFTRarity,
                        upgrade_breakdown: Dict[str, float]) -> List[Dict[str, Any]]:
        traits = []
        
        traits.append({
            "trait_type": "Rarity",
            "value": final_rarity.value
        })
        
        traits.append({
            "trait_type": "Category",
            "value": achievement_data.get('category', 'milestone').capitalize()
        })
        
        traits.append({
            "trait_type": "Focus Session",
            "value": f"{int(metrics.duration_minutes)} min",
            "display_type": "number",
            "max_value": 180
        })
        
        flow_percent = int(max(0, min(100, metrics.avg_flow_value)))
        traits.append({
            "trait_type": "Flow Value",
            "value": f"{flow_percent}%",
            "display_type": "boost_percentage",
            "max_value": 100
        })
        
        focus_percent = int(max(0, min(100, metrics.avg_focus * 100)))
        traits.append({
            "trait_type": "Focus Score",
            "value": f"{focus_percent}%",
            "display_type": "boost_percentage",
            "max_value": 100
        })
        
        quality_score = self._calculate_quality_score(metrics, final_rarity)
        traits.append({
            "trait_type": "Session Quality",
            "value": quality_score,
            "display_type": "number",
            "max_value": 100
        })
        
        if metrics.flow_duration_minutes > 0:
            traits.append({
                "trait_type": "In Flow",
                "value": f"{int(metrics.flow_duration_minutes)} min"
            })
        
        distraction_level = self._calculate_distraction_level(
            metrics.total_yawns, metrics.force_breaks
        )
        traits.append({
            "trait_type": "Distraction Level",
            "value": distraction_level
        })
        
        if upgrade_breakdown.get('total_upgrade', 0) > 0:
            rarity_boost = min(5, int(math.ceil(upgrade_breakdown['total_upgrade'])))
            traits.append({
                "trait_type": "Rarity Boost",
                "value": f"+{rarity_boost}",
                "display_type": "boost_number"
            })
        
        traits.append({
            "trait_type": "Points",
            "value": achievement_data.get('points', 10)
        })
        
        return traits
    
    def _calculate_quality_score(self, metrics: NFTSessionMetrics, 
                                  final_rarity: NFTRarity) -> int:
        base_score = 50
        
        duration_score = min(30, metrics.duration_minutes / 3)
        flow_score = min(25, metrics.avg_flow_value / 4)
        focus_score = min(25, metrics.avg_focus * 30)
        
        if metrics.total_yawns == 0:
            base_score += 5
        if metrics.force_breaks == 0:
            base_score += 5
        
        rarity_weight = RARITY_CONFIG[final_rarity]['weight']
        rarity_bonus = (rarity_weight - 1) * 3
        
        total_score = base_score + duration_score + flow_score + focus_score + rarity_bonus
        
        return int(max(0, min(100, total_score)))
    
    def _calculate_distraction_level(self, yawns: int, force_breaks: int) -> str:
        if force_breaks > 0:
            return "High"
        elif yawns > 3:
            return "Medium"
        elif yawns > 0:
            return "Low"
        else:
            return "None"
    
    def _extract_session_metrics(self, metadata: Dict[str, Any],
                                   achievement_data: Dict[str, Any]) -> NFTSessionMetrics:
        metrics = NFTSessionMetrics()
        
        metrics.duration_minutes = float(metadata.get('session_duration', 0))
        
        avg_focus = metadata.get('session_avg_focus', 0)
        if avg_focus > 1.0:
            avg_focus = avg_focus / 100.0
        metrics.avg_focus = float(avg_focus)
        
        avg_flow_value = metadata.get('avg_flow_value', 0)
        if avg_flow_value <= 1.0 and avg_flow_value > 0:
            avg_flow_value = avg_flow_value * 100
        metrics.avg_flow_value = float(avg_flow_value)
        
        metrics.flow_duration_minutes = float(metadata.get('flow_duration_minutes', 0))
        metrics.total_yawns = int(metadata.get('total_yawns', 0))
        metrics.force_breaks = int(metadata.get('force_breaks', 0))
        metrics.pomodoros_completed = int(metadata.get('pomodoros_completed', 0))
        
        return metrics
    
    def generate_token_uri(self, achievement_data: Dict[str, Any], 
                            metadata: Dict[str, Any]) -> str:
        metrics = self._extract_session_metrics(metadata, achievement_data)
        
        base_rarity_str = achievement_data.get('rarity', 'common')
        final_rarity, upgrade_breakdown = self.calculate_rarity_from_session(
            metrics, base_rarity_str
        )
        
        traits = self.generate_traits(metrics, achievement_data, final_rarity, upgrade_breakdown)
        
        nft_metadata = {
            "name": achievement_data.get('name', 'MindFlow Achievement'),
            "description": achievement_data.get('description', ''),
            "image": f"data:image/svg+xml;base64,{self._generate_svg_icon(achievement_data, final_rarity)}",
            "external_url": "https://mindflow.app",
            "attributes": traits,
            "properties": {
                "achievement_id": achievement_data.get('achievement_id', ''),
                "unlocked_at": metadata.get('unlocked_at', time.time()),
                "session_id": metadata.get('session_id', ''),
                "total_sessions_at_unlock": metadata.get('total_sessions_at_unlock', 0),
                "ddr_adjusted": metadata.get('ddr_adjusted', False),
                "session_metrics": {
                    "duration_minutes": metrics.duration_minutes,
                    "avg_focus": metrics.avg_focus,
                    "avg_flow_value": metrics.avg_flow_value,
                    "flow_duration_minutes": metrics.flow_duration_minutes,
                    "total_yawns": metrics.total_yawns,
                    "force_breaks": metrics.force_breaks
                },
                "rarity_calculation": {
                    "base_rarity": base_rarity_str,
                    "final_rarity": final_rarity.value,
                    "upgrade_breakdown": upgrade_breakdown
                }
            }
        }
        
        json_str = json.dumps(nft_metadata, ensure_ascii=False, separators=(',', ':'))
        
        import base64
        encoded = base64.b64encode(json_str.encode('utf-8')).decode('utf-8')
        token_uri = f"data:application/json;base64,{encoded}"
        
        logger.info(f"已生成Token URI，稀有度: {final_rarity.value}")
        
        return token_uri
    
    def _generate_svg_icon(self, achievement_data: Dict[str, Any], 
                           final_rarity: NFTRarity = None) -> str:
        import base64
        
        icon = achievement_data.get('icon', '🏆')
        
        if final_rarity:
            color = RARITY_CONFIG[final_rarity]['color']
            rarity_text = final_rarity.value.upper()
        else:
            rarity = achievement_data.get('rarity', 'common').lower()
            rarity_colors = {
                'common': '#9CA3AF',
                'uncommon': '#10B981',
                'rare': '#3B82F6',
                'epic': '#8B5CF6',
                'legendary': '#F59E0B'
            }
            color = rarity_colors.get(rarity, '#9CA3AF')
            rarity_text = rarity.upper()
        
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
            <rect width="256" height="256" rx="24" fill="#1a1a2e"/>
            <rect x="16" y="16" width="224" height="224" rx="20" fill="none" stroke="{color}" stroke-width="4"/>
            <text x="128" y="140" font-size="80" text-anchor="middle" fill="{color}">{icon}</text>
            <text x="128" y="180" font-size="16" text-anchor="middle" fill="white" font-family="Arial">MindFlow</text>
            <text x="128" y="200" font-size="12" text-anchor="middle" fill="{color}" font-family="Arial">{rarity_text}</text>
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
