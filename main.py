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
    
    if missing_deps:
        logger.error(f"缺少依赖: {', '.join(missing_deps)}")
        return False, missing_deps
    
    return True, []


class DependencyContainer:
    def __init__(self):
        self._face_service: Optional[FaceService] = None
        self._focus_service: Optional[FocusService] = None
        self._timer_service: Optional[TimerService] = None
        self._main_view: Optional[MainView] = None
        self._notification_view: Optional[NotificationView] = None
        self._controller: Optional[MainController] = None
        
        self._root: Optional[tk.Tk] = None
    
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
            
            self._controller = MainController(
                face_service=face_service,
                focus_service=focus_service,
                timer_service=timer_service,
                main_view=main_view,
                notification_view=notification_view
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
    print("🧠 MindFlow - 自适应专注力管理系统 (MVC架构)")
    print("=" * 60)
    print("\n正在启动系统，请稍候...")
    
    logger.info("=" * 60)
    logger.info("MindFlow 应用程序启动 (MVC架构)")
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
    
    print("✓ 依赖检查通过")
    
    try:
        print("初始化依赖注入容器...")
        container = DependencyContainer()
        
        print("初始化所有服务...")
        container.initialize_all()
        print("✓ 所有服务初始化完成")
        
        print("\n" + "=" * 60)
        print("🚀 MindFlow 系统已成功启动！")
        print("=" * 60)
        print("\n架构说明:")
        print("  • Model层: FaceService, FocusService, TimerService")
        print("  • View层: MainView, NotificationView")
        print("  • Controller层: MainController")
        print("\n线程安全:")
        print("  • 使用 queue.Queue 进行线程间通信")
        print("  • 使用 root.after() 在主线程更新UI")
        print("  • 子线程不直接操作GUI组件")
        print("\n使用说明:")
        print("1. 点击「📷 开启摄像头」开始面部检测")
        print("2. 点击「▶️ 开始工作」启动番茄钟")
        print("3. 系统会自动检测您的专注状态并调整计时")
        print("   - 检测到心流状态时自动延长工作时间")
        print("   - 检测到疲劳时强制休息提醒")
        print("   - 摄像头异常时自动尝试恢复")
        print("\n祝您工作愉快！")
        
        logger.info("MindFlow 应用程序启动成功")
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
