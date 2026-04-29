import tkinter as tk
from tkinter import ttk
from typing import Optional, Callable, Dict
from enum import Enum
import logging

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class NotificationType(Enum):
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


class NotificationView:
    def __init__(self, parent: tk.Tk):
        self._parent = parent
        self._current_window: Optional[tk.Toplevel] = None
        self._callbacks: Dict[str, Callable] = {}
    
    def set_callback(self, event_name: str, callback: Callable):
        self._callbacks[event_name] = callback
    
    def _trigger_callback(self, event_name: str, *args, **kwargs):
        if event_name in self._callbacks:
            try:
                self._callbacks[event_name](*args, **kwargs)
            except Exception as e:
                logger.error(f"Notification callback error: {e}")
    
    def show_work_finished(self, completed_count: int, is_long_break: bool = False):
        self._close_existing()
        
        self._current_window = tk.Toplevel(self._parent)
        self._current_window.title("MindFlow 提醒")
        self._current_window.geometry("420x220")
        self._current_window.configure(bg='#1a1a2e')
        self._current_window.attributes('-topmost', True)
        self._current_window.resizable(False, False)
        
        if is_long_break:
            message = (
                f"🎉 太棒了！已完成 {completed_count} 个番茄钟！\n\n"
                "现在开始长休息（15分钟），好好放松一下吧！"
            )
        else:
            message = (
                f"🎉 太棒了！已完成 {completed_count} 个番茄钟！\n\n"
                "现在开始短休息（5分钟），休息一下眼睛！"
            )
        
        self._create_notification_content(
            title="工作完成！",
            message=message,
            notification_type=NotificationType.SUCCESS,
            button_text="知道了",
            button_command=self._close_and_notify('work_finished_acknowledged')
        )
        
        self._center_window(self._current_window)
        self._current_window.lift()
    
    def show_break_finished(self):
        self._close_existing()
        
        self._current_window = tk.Toplevel(self._parent)
        self._current_window.title("MindFlow 提醒")
        self._current_window.geometry("400x200")
        self._current_window.configure(bg='#1a1a2e')
        self._current_window.attributes('-topmost', True)
        self._current_window.resizable(False, False)
        
        message = "⏰ 休息结束！\n\n准备好开始下一个番茄钟了吗？"
        
        self._create_notification_content(
            title="休息结束",
            message=message,
            notification_type=NotificationType.INFO,
            button_text="开始工作",
            button_command=lambda: self._close_and_notify('start_work')()
        )
        
        self._center_window(self._current_window)
        self._current_window.lift()
    
    def show_extension(self, minutes_added: int, extension_count: int, max_extensions: int):
        self._close_existing()
        
        self._current_window = tk.Toplevel(self._parent)
        self._current_window.title("MindFlow 心流检测")
        self._current_window.geometry("420x180")
        self._current_window.configure(bg='#1a1a2e')
        self._current_window.attributes('-topmost', True)
        self._current_window.resizable(False, False)
        
        message = (
            f"🌊 检测到心流状态！\n\n"
            f"已自动延长工作时间 {minutes_added} 分钟\n"
            f"（第 {extension_count} 次延长 / 最多 {max_extensions} 次）"
        )
        
        self._create_notification_content(
            title="心流状态",
            message=message,
            notification_type=NotificationType.SUCCESS,
            show_button=False
        )
        
        self._center_window(self._current_window)
        self._current_window.lift()
        
        self._current_window.after(3000, self._close_existing)
    
    def show_force_break(self, fatigue_score: float):
        self._close_existing()
        
        self._current_window = tk.Toplevel(self._parent)
        self._current_window.title("MindFlow 休息提醒")
        self._current_window.geometry("480x280")
        self._current_window.configure(bg='#1a1a2e')
        self._current_window.attributes('-topmost', True)
        self._current_window.resizable(False, False)
        
        fatigue_percentage = int(fatigue_score * 100)
        
        message = (
            f"😴 检测到疲劳征兆！\n\n"
            f"当前疲劳度: {fatigue_percentage}%\n\n"
            "系统检测到您出现了以下疲劳信号：\n"
            "• 频繁打哈欠\n"
            "• 持续皱眉\n"
            "• 注意力不集中\n\n"
            "现在开始强制休息，请注意劳逸结合！"
        )
        
        self._create_notification_content(
            title="疲劳提醒",
            message=message,
            notification_type=NotificationType.WARNING,
            button_text="开始休息",
            button_command=self._close_and_notify('force_break_acknowledged')
        )
        
        self._center_window(self._current_window)
        self._current_window.lift()
    
    def show_camera_error(self, error_message: str, recoverable: bool = True):
        self._close_existing()
        
        self._current_window = tk.Toplevel(self._parent)
        self._current_window.title("MindFlow 摄像头错误")
        self._current_window.geometry("450x200")
        self._current_window.configure(bg='#1a1a2e')
        self._current_window.attributes('-topmost', True)
        self._current_window.resizable(False, False)
        
        if recoverable:
            message = (
                f"⚠️ 摄像头连接问题\n\n"
                f"{error_message}\n\n"
                "系统将尝试自动恢复..."
            )
        else:
            message = (
                f"❌ 摄像头错误\n\n"
                f"{error_message}\n\n"
                "请检查摄像头连接后重试。"
            )
        
        notification_type = NotificationType.WARNING if recoverable else NotificationType.ERROR
        
        self._create_notification_content(
            title="摄像头错误",
            message=message,
            notification_type=notification_type,
            show_button=not recoverable,
            button_text="确定",
            button_command=self._close_and_notify('camera_error_acknowledged')
        )
        
        self._center_window(self._current_window)
        self._current_window.lift()
    
    def show_camera_recovered(self, recovery_attempts: int):
        self._close_existing()
        
        self._current_window = tk.Toplevel(self._parent)
        self._current_window.title("MindFlow 通知")
        self._current_window.geometry("400x150")
        self._current_window.configure(bg='#1a1a2e')
        self._current_window.attributes('-topmost', True)
        self._current_window.resizable(False, False)
        
        message = (
            f"✅ 摄像头已恢复\n\n"
            f"经过 {recovery_attempts} 次尝试后成功恢复连接。"
        )
        
        self._create_notification_content(
            title="摄像头恢复",
            message=message,
            notification_type=NotificationType.SUCCESS,
            show_button=False
        )
        
        self._center_window(self._current_window)
        self._current_window.lift()
        
        self._current_window.after(2000, self._close_existing)
    
    def _create_notification_content(self, 
                                     title: str,
                                     message: str,
                                     notification_type: NotificationType,
                                     show_button: bool = True,
                                     button_text: str = "确定",
                                     button_command: Optional[Callable] = None):
        if not self._current_window:
            return
        
        color_map = {
            NotificationType.INFO: '#00d4ff',
            NotificationType.SUCCESS: '#00ff88',
            NotificationType.WARNING: '#ffcc00',
            NotificationType.ERROR: '#e94560'
        }
        
        title_color = color_map.get(notification_type, '#ffffff')
        
        title_label = tk.Label(
            self._current_window,
            text=title,
            font=('Microsoft YaHei UI', 16, 'bold'),
            bg='#1a1a2e',
            fg=title_color
        )
        title_label.pack(pady=(15, 10))
        
        message_label = tk.Label(
            self._current_window,
            text=message,
            font=('Microsoft YaHei UI', 11),
            bg='#1a1a2e',
            fg='#ffffff',
            wraplength=400,
            justify=tk.LEFT
        )
        message_label.pack(padx=20, pady=10, fill=tk.X)
        
        if show_button:
            style = ttk.Style()
            if notification_type == NotificationType.SUCCESS:
                button_style = 'Green.TButton'
            elif notification_type == NotificationType.ERROR:
                button_style = 'Red.TButton'
            else:
                button_style = 'Action.TButton'
            
            button = ttk.Button(
                self._current_window,
                text=button_text,
                style=button_style,
                command=button_command or self._close_existing
            )
            button.pack(pady=15)
    
    def _close_and_notify(self, event_name: str) -> Callable:
        def callback():
            self._close_existing()
            self._trigger_callback(event_name)
        return callback
    
    def _close_existing(self):
        if self._current_window:
            try:
                self._current_window.destroy()
            except tk.TclError:
                pass
            self._current_window = None
    
    def _center_window(self, window: tk.Toplevel):
        window.update_idletasks()
        
        parent_x = self._parent.winfo_x()
        parent_y = self._parent.winfo_y()
        parent_width = self._parent.winfo_width()
        parent_height = self._parent.winfo_height()
        
        width = window.winfo_width()
        height = window.winfo_height()
        
        x = parent_x + (parent_width - width) // 2
        y = parent_y + (parent_height - height) // 2
        
        window.geometry(f'{width}x{height}+{x}+{y}')
    
    def close(self):
        self._close_existing()
