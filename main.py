import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
import tkinter as tk
from tkinter import messagebox

import config
from services.face_service import FaceService
from services.focus_service import FocusService
from services.timer_service import TimerService
from services.restriction_service import RestrictionService
from services.data_store_service import DataStoreService
from services.review_service import ReviewService
from services.sync_service import SyncService
from services.achievement_service import AchievementService
from services.ddr_service import DDRService
from services.wallet_manager import WalletManager
from services.blockchain_service import BlockchainService
from services.focus_proof_service import FocusProofService
from services.redemption_service import RedemptionService
from services.webxr_service import WebXRService
from views.main_view import MainView
from views.notification_view import NotificationView
from controllers.main_controller import MainController
from core.exceptions import DependencyError

logging.basicConfig(
    level=config.LOG_LEVEL,
    filename=config.LOG_FILE,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def check_dependencies() -> tuple[bool, list[str]]:
    missing_deps = []
    
    try:
        import cv2
    except ImportError:
        missing_deps.append("opencv-python")
    
    try:
        import deepface
    except ImportError:
        missing_deps.append("deepface")
    
    try:
        import PIL
    except ImportError:
        missing_deps.append("Pillow")
    
    try:
        import numpy
    except ImportError:
        missing_deps.append("numpy")
    
    try:
        import pynput
    except ImportError:
        logger.info("pynput 未安装，鼠标锁定功能将不可用")
    
    try:
        import websockets
    except ImportError:
        logger.info("websockets 未安装，跨平台同步功能将不可用")
    
    try:
        from openai import OpenAI
    except ImportError:
        logger.info("openai 未安装，LLM复盘功能将不可用")
    
    try:
        import sklearn
    except ImportError:
        logger.info("scikit-learn 未安装，DDR高级统计模型将不可用")
    
    try:
        from web3 import Web3
    except ImportError:
        logger.info("web3.py 未安装，区块链功能将不可用")
    
    if missing_deps:
        logger.error(f"缺少核心依赖: {', '.join(missing_deps)}")
        return False, missing_deps
    
    return True, []


class DependencyContainer:
    def __init__(self):
        self._face_service: FaceService | None = None
        self._focus_service: FocusService | None = None
        self._timer_service: TimerService | None = None
        self._restriction_service: RestrictionService | None = None
        self._data_store_service: DataStoreService | None = None
        self._review_service: ReviewService | None = None
        self._sync_service: SyncService | None = None
        self._ddr_service: DDRService | None = None
        self._wallet_manager: WalletManager | None = None
        self._blockchain_service: BlockchainService | None = None
        self._focus_proof_service: FocusProofService | None = None
        self._redemption_service: RedemptionService | None = None
        self._webxr_service: WebXRService | None = None
        self._achievement_service: AchievementService | None = None
        self._main_view: MainView | None = None
        self._notification_view: NotificationView | None = None
        self._controller: MainController | None = None
        
        self._root: tk.Tk | None = None
    
    def get_root(self) -> tk.Tk:
        if self._root is None:
            self._root = tk.Tk()
        return self._root
    
    def get_face_service(self) -> FaceService:
        if self._face_service is None:
            self._face_service = FaceService(camera_index=config.CAMERA_INDEX)
            logger.info("FaceService 已创建")
        return self._face_service
    
    def get_focus_service(self) -> FocusService:
        if self._focus_service is None:
            self._focus_service = FocusService()
            logger.info("FocusService 已创建")
        return self._focus_service
    
    def get_timer_service(self) -> TimerService:
        if self._timer_service is None:
            self._timer_service = TimerService()
            logger.info("TimerService 已创建")
        return self._timer_service
    
    def get_restriction_service(self) -> RestrictionService | None:
        if not config.RESTRICTION_ENABLED:
            return None
        
        if self._restriction_service is None:
            self._restriction_service = RestrictionService()
            logger.info("RestrictionService 已创建")
        return self._restriction_service
    
    def get_data_store_service(self) -> DataStoreService | None:
        if not config.DATA_STORE_ENABLED:
            return None
        
        if self._data_store_service is None:
            self._data_store_service = DataStoreService()
            logger.info("DataStoreService 已创建")
        return self._data_store_service
    
    def get_review_service(self) -> ReviewService | None:
        if not config.REVIEW_ENABLED:
            return None
        
        if self._review_service is None:
            self._review_service = ReviewService()
            
            if not config.QWEN_API_KEY:
                logger.warning(
                    "QWEN_API_KEY 未配置，LLM复盘功能将不可用。\n"
                    "请在 config.py 中设置 QWEN_API_KEY，或设置环境变量。"
                )
            
            logger.info("ReviewService 已创建")
        return self._review_service
    
    def get_sync_service(self) -> SyncService | None:
        if not config.SYNC_ENABLED:
            return None
        
        if self._sync_service is None:
            self._sync_service = SyncService()
            logger.info("SyncService 已创建")
        return self._sync_service
    
    def get_ddr_service(self) -> DDRService | None:
        if not getattr(config, 'DDR_ENABLED', True):
            return None
        
        if self._ddr_service is None:
            data_store = self.get_data_store_service()
            self._ddr_service = DDRService(data_store_service=data_store)
            logger.info("DDRService 已创建")
        return self._ddr_service
    
    def get_wallet_manager(self) -> WalletManager | None:
        if not getattr(config, 'WALLET_MANAGER_ENABLED', True):
            return None
        
        if self._wallet_manager is None:
            self._wallet_manager = WalletManager()
            logger.info("WalletManager 已创建")
        return self._wallet_manager
    
    def get_blockchain_service(self) -> BlockchainService | None:
        if not getattr(config, 'BLOCKCHAIN_ENABLED', False):
            return None
        
        if self._blockchain_service is None:
            wallet_manager = self.get_wallet_manager()
            self._blockchain_service = BlockchainService(
                wallet_manager=wallet_manager
            )
            
            if not getattr(config, 'INFURA_API_KEY', ''):
                logger.warning(
                    "INFURA_API_KEY 未配置，区块链功能将不可用。\n"
                    "请在 config.py 中设置 INFURA_API_KEY。"
                )
            
            if not getattr(config, 'NFT_CONTRACT_ADDRESS', ''):
                logger.warning(
                    "NFT_CONTRACT_ADDRESS 未配置，区块链NFT铸造功能将不可用。"
                )
            
            logger.info("BlockchainService 已创建")
        return self._blockchain_service
    
    def get_focus_proof_service(self) -> FocusProofService | None:
        if not getattr(config, 'FOCUS_PROOF_ENABLED', True):
            return None
        
        if self._focus_proof_service is None:
            wallet_manager = self.get_wallet_manager()
            data_store = self.get_data_store_service()
            
            self._focus_proof_service = FocusProofService(
                wallet_manager=wallet_manager,
                data_store_service=data_store
            )
            logger.info("FocusProofService 已创建")
        return self._focus_proof_service
    
    def get_redemption_service(self) -> RedemptionService | None:
        if not getattr(config, 'REDEMPTION_ENABLED', True):
            return None
        
        if self._redemption_service is None:
            focus_proof_service = self.get_focus_proof_service()
            wallet_manager = self.get_wallet_manager()
            
            self._redemption_service = RedemptionService(
                focus_proof_service=focus_proof_service,
                wallet_manager=wallet_manager
            )
            logger.info("RedemptionService 已创建")
        return self._redemption_service
    
    def get_webxr_service(self) -> WebXRService | None:
        if not getattr(config, 'WEBXR_ENABLED', True):
            return None
        
        if self._webxr_service is None:
            focus_proof_service = self.get_focus_proof_service()
            redemption_service = self.get_redemption_service()
            achievement_service = self.get_achievement_service()
            timer_service = self.get_timer_service()
            focus_service = self.get_focus_service()
            
            self._webxr_service = WebXRService(
                focus_proof_service=focus_proof_service,
                redemption_service=redemption_service,
                achievement_service=achievement_service,
                timer_service=timer_service,
                focus_service=focus_service
            )
            logger.info("WebXRService 已创建")
        return self._webxr_service
    
    def get_achievement_service(self) -> AchievementService | None:
        if not config.ACHIEVEMENT_ENABLED:
            return None
        
        if self._achievement_service is None:
            ddr_service = self.get_ddr_service()
            blockchain_service = self.get_blockchain_service()
            
            self._achievement_service = AchievementService(
                ddr_service=ddr_service,
                blockchain_service=blockchain_service
            )
            logger.info("AchievementService 已创建")
        return self._achievement_service
    
    def get_main_view(self) -> MainView:
        if self._main_view is None:
            root = self.get_root()
            self._main_view = MainView(root=root)
            logger.info("MainView 已创建")
        return self._main_view
    
    def get_notification_view(self) -> NotificationView:
        if self._notification_view is None:
            root = self.get_root()
            self._notification_view = NotificationView(parent=root)
            logger.info("NotificationView 已创建")
        return self._notification_view
    
    def get_controller(self) -> MainController:
        if self._controller is None:
            face_service = self.get_face_service()
            focus_service = self.get_focus_service()
            timer_service = self.get_timer_service()
            main_view = self.get_main_view()
            notification_view = self.get_notification_view()
            
            restriction_service = self.get_restriction_service()
            data_store_service = self.get_data_store_service()
            review_service = self.get_review_service()
            sync_service = self.get_sync_service()
            achievement_service = self.get_achievement_service()
            
            self._controller = MainController(
                face_service=face_service,
                focus_service=focus_service,
                timer_service=timer_service,
                main_view=main_view,
                notification_view=notification_view,
                restriction_service=restriction_service,
                data_store_service=data_store_service,
                review_service=review_service,
                sync_service=sync_service,
                achievement_service=achievement_service
            )
            logger.info("MainController 已创建")
        
        return self._controller
    
    def initialize_all(self):
        _ = self.get_controller()
        logger.info("所有依赖已初始化")
    
    def run(self):
        controller = self.get_controller()
        logger.info("应用程序启动")
        controller.run()


def main():
    print("=" * 60)
    print("🧠 MindFlow - 自适应专注力管理系统 (增强版 v2)")
    print("=" * 60)
    print("\n正在启动系统，请稍候...")
    
    logger.info("=" * 60)
    logger.info("MindFlow 应用程序启动 (增强版 v2)")
    logger.info("=" * 60)
    
    deps_ok, missing = check_dependencies()
    if not deps_ok:
        error_msg = (
            "缺少必要的依赖包！\n\n"
            f"请安装以下包: {', '.join(missing)}\n\n"
            "运行命令: pip install -r requirements.txt"
        )
        logger.error(error_msg)
        
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("错误 - MindFlow", error_msg)
        root.destroy()
        sys.exit(1)
    
    print("✓ 核心依赖检查通过")
    
    print("\n功能模块状态:")
    print(f"  • DDR动态难度调节: {'启用' if getattr(config, 'DDR_ENABLED', True) else '禁用'}")
    print(f"  • 区块链NFT: {'启用' if getattr(config, 'BLOCKCHAIN_ENABLED', False) else '禁用'}")
    print(f"  • 钱包管理: {'启用' if getattr(config, 'WALLET_MANAGER_ENABLED', True) else '禁用'}")
    print(f"  • 专注凭证PoW: {'启用' if getattr(config, 'FOCUS_PROOF_ENABLED', True) else '禁用'}")
    print(f"  • 兑换系统: {'启用' if getattr(config, 'REDEMPTION_ENABLED', True) else '禁用'}")
    print(f"  • WebXR AR空间: {'启用' if getattr(config, 'WEBXR_ENABLED', True) else '禁用'}")
    print(f"  • 强制休息机制: {'启用' if config.RESTRICTION_ENABLED else '禁用'}")
    print(f"  • 数据持久化: {'启用' if config.DATA_STORE_ENABLED else '禁用'}")
    print(f"  • LLM复盘引擎: {'启用' if config.REVIEW_ENABLED else '禁用'}")
    print(f"  • WebSocket同步: {'启用' if config.SYNC_ENABLED else '禁用'}")
    
    try:
        print("\n初始化依赖注入容器...")
        container = DependencyContainer()
        
        print("初始化所有服务...")
        container.initialize_all()
        
        webxr_service = container.get_webxr_service()
        if webxr_service:
            print("\n启动WebXR服务...")
            success, msg = webxr_service.start()
            if success:
                print(f"  ✓ {msg}")
            else:
                print(f"  ✗ WebXR服务启动失败: {msg}")
        
        print("✓ 所有服务初始化完成")
        
        print("\n" + "=" * 60)
        print("🚀 MindFlow 虚实融合沉浸式生产力系统 v3 已成功启动！")
        print("=" * 60)
        
        print("\n核心功能说明:")
        
        print("\n1. 专注凭证PoW区块链 (FocusProofService):")
        print("   - 将每段专注时长封装为 NFT 凭证")
        print("   - 本地模拟 PoW 挖矿 (4个前导零)")
        print("   - 凭证稀有度: Bronze → Silver → Gold → Platinum → Diamond")
        print("   - 专注时间越长、心流值越高，稀有度越高")
        print("   - 3D数字盆栽根据累计专注时长生长")
        
        print("\n2. 虚实融合AR空间 (WebXRService):")
        print("   - HTTP界面: http://localhost:8765")
        print("   - WebSocket实时: ws://localhost:8766")
        print("   - 支持WebXR沉浸式体验 (兼容Apple Vision Pro)")
        print("   - 实时投影:")
        print("     • 3D数字盆栽 (随专注度生长)")
        print("     • 专注状态实时仪表板")
        print("     • NFT成就展示柜")
        print("     • 计时器3D悬浮显示")
        
        print("\n3. 兑换系统 (RedemptionService):")
        print("   - 长春本地咖啡品牌合作:")
        print("     • 长春咖啡时光 (朝阳区同志街)")
        print("     • 云朵咖啡馆 (净月博硕路)")
        print("     • 东师咖啡屋 (南关区人民大街)")
        print("   - AR皮肤兑换:")
        print("     • 樱花皮肤、极光效果、星空主题")
        print("     • 金色成就展示柜、水晶计时器")
        print("   - 虚拟道具:")
        print("     • 双倍经验卡、稀有度提升卡")
        
        print("\n4. 3D数字盆栽生长机制:")
        print("   - 种子: 0-30分钟")
        print("   - 幼苗: 30-120分钟")
        print("   - 盆栽: 120-300分钟")
        print("   - 灌木: 300-600分钟")
        print("   - 大树: 600分钟+")
        print("   - 健康度与专注度挂钩")
        print("   - 花朵数量反映稀有凭证数量")
        
        print("\n5. DDR动态难度调节系统:")
        print("   - 自动分析用户历史专注数据")
        print("   - 计算用户基线能力（平均会话时长、专注度、心流时长）")
        print("   - 根据基线动态调整成就门槛")
        
        print("\n6. 非托管钱包体系:")
        print("   - BIP-39助记词生成 (12/15/18/21/24词)")
        print("   - Keystore加密存储")
        print("   - MetaMask JSON导入")
        print("   - HD地址派生")
        
        print("\n7. 元数据生成引擎:")
        print("   - 实时数据 → NFT属性权重映射")
        print("   - 专注时长 → 稀有度动态升级")
        print("   - 心流值 → 属性计算因子")
        print("   - 生成Session Quality评分")
        
        print("\nAPI端点 (WebXR服务启动后):")
        print("   GET  /api/health          - 系统健康状态")
        print("   GET  /api/workspace       - 工作空间状态")
        print("   GET  /api/balance         - 专注积分余额")
        print("   GET  /api/proofs          - 专注凭证列表")
        print("   GET  /api/chain           - PoW区块链")
        print("   GET  /api/redemption/items - 兑换商店")
        print("   POST /api/redemption/redeem - 兑换物品")
        print("   GET  /api/digital-plant   - 数字盆栽数据")
        print("   GET  /api/achievements    - 成就列表")
        
        print("\n使用说明:")
        print("1. 点击「📷 开启摄像头」开始面部检测")
        print("2. 点击「▶️ 开始工作」启动番茄钟")
        print("3. 系统自动记录专注时长并生成PoW凭证")
        print("4. 累计积分可在WebXR端兑换咖啡或AR皮肤")
        print("5. 打开浏览器访问 http://localhost:8765 体验AR空间")
        
        print("\n祝您工作愉快！")
        
        logger.info("MindFlow 虚实融合沉浸式生产力系统 v3 启动成功")
        container.run()
        
        if webxr_service and webxr_service.is_running:
            webxr_service.stop()
            logger.info("WebXR服务已停止")
        
    except DependencyError as e:
        logger.error(f"依赖错误: {e}")
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("依赖错误 - MindFlow", str(e))
            root.destroy()
        except:
            print(f"\n依赖错误: {e}")
        sys.exit(1)
        
    except Exception as e:
        error_msg = f"系统启动失败: {str(e)}"
        logger.exception(error_msg)
        
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("错误 - MindFlow", error_msg)
            root.destroy()
        except:
            print(f"\n错误: {error_msg}")
        
        sys.exit(1)


if __name__ == "__main__":
    main()
