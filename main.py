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
    
    def get_achievement_service(self) -> AchievementService | None:
        if not config.ACHIEVEMENT_ENABLED:
            return None
        
        if self._achievement_service is None:
            self._achievement_service = AchievementService()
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
    print("🧠 MindFlow - 自适应专注力管理系统 (增强版)")
    print("=" * 60)
    print("\n正在启动系统，请稍候...")
    
    logger.info("=" * 60)
    logger.info("MindFlow 应用程序启动 (增强版)")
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
    print(f"  • 强制休息机制: {'启用' if config.RESTRICTION_ENABLED else '禁用'}")
    print(f"  • 数据持久化: {'启用' if config.DATA_STORE_ENABLED else '禁用'}")
    print(f"  • LLM复盘引擎: {'启用' if config.REVIEW_ENABLED else '禁用'}")
    print(f"  • WebSocket同步: {'启用' if config.SYNC_ENABLED else '禁用'}")
    print(f"  • 成就系统 (NFT模拟): {'启用' if config.ACHIEVEMENT_ENABLED else '禁用'}")
    
    try:
        print("\n初始化依赖注入容器...")
        container = DependencyContainer()
        
        print("初始化所有服务...")
        container.initialize_all()
        print("✓ 所有服务初始化完成")
        
        print("\n" + "=" * 60)
        print("🚀 MindFlow 增强版系统已成功启动！")
        print("=" * 60)
        print("\n架构说明:")
        print("  • Model层: FaceService, FocusService, TimerService")
        print("  • 新增服务:")
        print("    - RestrictionService: 强制休息机制")
        print("    - DataStoreService: 数据持久化")
        print("    - ReviewService: LLM复盘引擎")
        print("    - SyncService: WebSocket同步")
        print("    - AchievementService: 成就系统 (NFT模拟)")
        print("  • View层: MainView, NotificationView")
        print("  • Controller层: MainController")
        
        print("\n新功能说明:")
        print("1. 强制休息机制:")
        print("   - 检测到高疲劳时显示警告")
        print("   - 连续忽略后启动鼠标锁定和视频遮罩")
        print("   - 强制用户进行物理休息")
        
        print("\n2. 数据持久化:")
        print("   - 自动保存每日专注数据")
        print("   - 支持历史数据查询")
        print("   - 数据保留30天")
        
        print("\n3. LLM复盘引擎:")
        print("   - 集成通义千问 API")
        print("   - 每日生成个性化复盘报告")
        print("   - 提供心理洞察力和改进建议")
        
        print("\n4. WebSocket同步:")
        print("   - 端口 8765 监听连接")
        print("   - 实时同步专注状态到手机端")
        print("   - 心流状态时建议勿扰模式")
        
        print("\n5. 成就系统 (NFT模拟):")
        print("   - 14个成就定义 (普通到传说级)")
        print("   - 解锁成就时自动铸造模拟NFT")
        print("   - SHA256哈希确保唯一性")
        
        print("\n使用说明:")
        print("1. 点击「📷 开启摄像头」开始面部检测")
        print("2. 点击「▶️ 开始工作」启动番茄钟")
        print("3. 系统会自动检测您的专注状态并调整计时")
        print("4. 高疲劳时会显示警告，连续忽略将启动强制休息")
        print("5. 会话数据自动保存，成就自动解锁")
        
        print("\n祝您工作愉快！")
        
        logger.info("MindFlow 增强版应用程序启动成功")
        container.run()
        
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
