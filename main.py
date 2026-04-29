import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import logging
import tkinter as tk
from tkinter import messagebox

import config
from face_detector import FaceDetector
from focus_evaluator import FocusEvaluator
from pomodoro_timer import AdaptivePomodoroTimer
from ui_interface import MindFlowUI

logging.basicConfig(
    level=config.LOG_LEVEL,
    filename=config.LOG_FILE,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def check_dependencies():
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
        logger.error(f"Missing dependencies: {', '.join(missing_deps)}")
        return False, missing_deps
    
    return True, []


def main():
    print("=" * 60)
    print("🧠 MindFlow - 自适应专注力管理系统")
    print("=" * 60)
    print("\n正在启动系统，请稍候...")
    
    logger.info("=" * 60)
    logger.info("MindFlow application starting")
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
        print("初始化面部检测模块...")
        face_detector = FaceDetector()
        print("✓ 面部检测模块初始化完成")
        
        print("初始化专注度评估模块...")
        focus_evaluator = FocusEvaluator()
        print("✓ 专注度评估模块初始化完成")
        
        print("初始化番茄计时器模块...")
        timer = AdaptivePomodoroTimer()
        timer.set_focus_evaluator(focus_evaluator)
        print("✓ 番茄计时器模块初始化完成")
        
        print("初始化用户界面...")
        app = MindFlowUI(face_detector, focus_evaluator, timer)
        print("✓ 用户界面初始化完成")
        
        print("\n" + "=" * 60)
        print("🚀 MindFlow 系统已成功启动！")
        print("=" * 60)
        print("\n使用说明:")
        print("1. 点击「📷 开启摄像头」开始面部检测")
        print("2. 点击「▶️ 开始工作」启动番茄钟")
        print("3. 系统会自动检测您的专注状态并调整计时")
        print("   - 检测到心流状态时自动延长工作时间")
        print("   - 检测到疲劳时强制休息提醒")
        print("\n祝您工作愉快！")
        
        logger.info("MindFlow application started successfully")
        app.run()
        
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
