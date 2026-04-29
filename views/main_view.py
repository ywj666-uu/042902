import tkinter as tk
from tkinter import ttk, messagebox
from typing import Optional, Callable, Dict, Any
import logging
from enum import Enum
import numpy as np
from PIL import Image, ImageTk
import cv2

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class ViewState(Enum):
    IDLE = "idle"
    WORKING = "working"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"
    PAUSED = "paused"


class MainView:
    def __init__(self, root: Optional[tk.Tk] = None):
        self.root = root if root else tk.Tk()
        self.root.title("MindFlow - 自适应专注力管理系统")
        self.root.geometry("1000x750")
        self.root.resizable(True, True)
        self.root.configure(bg='#1a1a2e')
        
        self._callbacks: Dict[str, Callable] = {}
        
        self._video_canvas: Optional[tk.Canvas] = None
        self._timer_label: Optional[ttk.Label] = None
        self._state_label: Optional[ttk.Label] = None
        self._pomodoro_count_label: Optional[ttk.Label] = None
        self._focus_canvas: Optional[tk.Canvas] = None
        self._fatigue_canvas: Optional[tk.Canvas] = None
        self._focus_value_label: Optional[ttk.Label] = None
        self._fatigue_value_label: Optional[ttk.Label] = None
        self._flow_indicator: Optional[ttk.Label] = None
        self._yawn_indicator: Optional[ttk.Label] = None
        self._frown_indicator: Optional[ttk.Label] = None
        self._extension_label: Optional[ttk.Label] = None
        self._face_status_label: Optional[ttk.Label] = None
        self._emotion_label: Optional[ttk.Label] = None
        
        self._start_button: Optional[ttk.Button] = None
        self._pause_button: Optional[ttk.Button] = None
        self._skip_button: Optional[ttk.Button] = None
        self._reset_button: Optional[ttk.Button] = None
        self._camera_button: Optional[ttk.Button] = None
        
        self._current_photo: Optional[ImageTk.PhotoImage] = None
        
        self._setup_styles()
        self._create_widgets()
        
        logger.info("MainView 初始化完成")
    
    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use('clam')
        
        style.configure('Title.TLabel',
                       font=('Microsoft YaHei UI', 24, 'bold'),
                       background='#1a1a2e',
                       foreground='#00d4ff')
        
        style.configure('Timer.TLabel',
                       font=('Microsoft YaHei UI', 48, 'bold'),
                       background='#16213e',
                       foreground='#e94560')
        
        style.configure('Stat.TLabel',
                       font=('Microsoft YaHei UI', 12),
                       background='#1a1a2e',
                       foreground='#0f3460')
        
        style.configure('BigStat.TLabel',
                       font=('Microsoft YaHei UI', 16, 'bold'),
                       background='#1a1a2e',
                       foreground='#00d4ff')
        
        style.configure('Status.TLabel',
                       font=('Microsoft YaHei UI', 14),
                       background='#16213e',
                       foreground='#ffffff')
        
        style.configure('Action.TButton',
                       font=('Microsoft YaHei UI', 12, 'bold'),
                       padding=(20, 10),
                       background='#0f3460')
        
        style.configure('Green.TButton',
                       font=('Microsoft YaHei UI', 12, 'bold'),
                       padding=(20, 10),
                       background='#00ff88',
                       foreground='#1a1a2e')
        
        style.configure('Red.TButton',
                       font=('Microsoft YaHei UI', 12, 'bold'),
                       padding=(20, 10),
                       background='#e94560',
                       foreground='#ffffff')
        
        style.configure('Yellow.TButton',
                       font=('Microsoft YaHei UI', 12, 'bold'),
                       padding=(20, 10),
                       background='#ffcc00',
                       foreground='#1a1a2e')
        
        style.configure('Gauge.TLabel',
                       font=('Microsoft YaHei UI', 14, 'bold'),
                       background='#16213e')
        
        style.configure('Indicator.TLabel',
                       font=('Microsoft YaHei UI', 10),
                       background='#16213e')
    
    def _create_widgets(self):
        main_frame = tk.Frame(self.root, bg='#1a1a2e')
        main_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
        
        title_label = ttk.Label(main_frame, text="🧠 MindFlow", style='Title.TLabel')
        title_label.pack(pady=(0, 20))
        
        content_frame = tk.Frame(main_frame, bg='#1a1a2e')
        content_frame.pack(fill=tk.BOTH, expand=True)
        
        self._create_video_panel(content_frame)
        self._create_control_panel(content_frame)
        self._create_buttons(main_frame)
    
    def _create_video_panel(self, parent):
        left_frame = tk.Frame(parent, bg='#16213e', relief=tk.RIDGE, bd=2)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        
        video_title = ttk.Label(left_frame, text="📹 面部检测", style='Status.TLabel')
        video_title.pack(pady=10)
        
        self._video_canvas = tk.Canvas(
            left_frame, 
            width=400, 
            height=300, 
            bg='#0f3460',
            highlightthickness=0
        )
        self._video_canvas.pack(padx=20, pady=10)
        
        self._face_status_label = ttk.Label(
            left_frame, 
            text="面部: 未检测到", 
            style='Indicator.TLabel',
            foreground='#ff6b6b'
        )
        self._face_status_label.pack(pady=5)
        
        self._emotion_label = ttk.Label(
            left_frame, 
            text="表情: -", 
            style='Indicator.TLabel',
            foreground='#ffffff'
        )
        self._emotion_label.pack(pady=5)
    
    def _create_control_panel(self, parent):
        right_frame = tk.Frame(parent, bg='#1a1a2e')
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(10, 0))
        
        self._create_timer_section(right_frame)
        self._create_stats_section(right_frame)
    
    def _create_timer_section(self, parent):
        timer_frame = tk.Frame(parent, bg='#16213e', relief=tk.RIDGE, bd=2)
        timer_frame.pack(fill=tk.X, pady=(0, 15))
        
        timer_title = ttk.Label(timer_frame, text="⏰ 计时器", style='Status.TLabel')
        timer_title.pack(pady=10)
        
        self._timer_label = ttk.Label(timer_frame, text="25:00", style='Timer.TLabel')
        self._timer_label.pack(pady=20)
        
        self._state_label = ttk.Label(
            timer_frame, 
            text="状态: 待机中", 
            style='Status.TLabel',
            foreground='#888888'
        )
        self._state_label.pack(pady=10)
        
        self._pomodoro_count_label = ttk.Label(
            timer_frame, 
            text="已完成: 0 个番茄钟", 
            style='BigStat.TLabel'
        )
        self._pomodoro_count_label.pack(pady=10)
    
    def _create_stats_section(self, parent):
        stats_frame = tk.Frame(parent, bg='#16213e', relief=tk.RIDGE, bd=2)
        stats_frame.pack(fill=tk.BOTH, expand=True)
        
        stats_title = ttk.Label(stats_frame, text="📊 状态指标", style='Status.TLabel')
        stats_title.pack(pady=10)
        
        self._create_focus_gauge(stats_frame)
        self._create_fatigue_gauge(stats_frame)
        self._create_indicators(stats_frame)
    
    def _create_focus_gauge(self, parent):
        focus_container = tk.Frame(parent, bg='#16213e')
        focus_container.pack(fill=tk.X, padx=20, pady=10)
        
        focus_label = ttk.Label(focus_container, text="专注度", style='Gauge.TLabel')
        focus_label.pack(anchor=tk.W)
        
        self._focus_canvas = tk.Canvas(
            focus_container,
            width=300,
            height=30,
            bg='#0f3460',
            highlightthickness=0
        )
        self._focus_canvas.pack(pady=5)
        
        self._focus_value_label = ttk.Label(
            focus_container,
            text="0%",
            style='Gauge.TLabel',
            foreground='#00ff88'
        )
        self._focus_value_label.pack(anchor=tk.E)
    
    def _create_fatigue_gauge(self, parent):
        fatigue_container = tk.Frame(parent, bg='#16213e')
        fatigue_container.pack(fill=tk.X, padx=20, pady=10)
        
        fatigue_label = ttk.Label(fatigue_container, text="疲劳度", style='Gauge.TLabel')
        fatigue_label.pack(anchor=tk.W)
        
        self._fatigue_canvas = tk.Canvas(
            fatigue_container,
            width=300,
            height=30,
            bg='#0f3460',
            highlightthickness=0
        )
        self._fatigue_canvas.pack(pady=5)
        
        self._fatigue_value_label = ttk.Label(
            fatigue_container,
            text="0%",
            style='Gauge.TLabel',
            foreground='#e94560'
        )
        self._fatigue_value_label.pack(anchor=tk.E)
    
    def _create_indicators(self, parent):
        indicators_frame = tk.Frame(parent, bg='#16213e')
        indicators_frame.pack(fill=tk.X, padx=20, pady=10)
        
        self._flow_indicator = ttk.Label(
            indicators_frame,
            text="🌊 心流状态: 未激活",
            style='Indicator.TLabel',
            foreground='#666666'
        )
        self._flow_indicator.pack(anchor=tk.W, pady=2)
        
        self._yawn_indicator = ttk.Label(
            indicators_frame,
            text="😴 打哈欠: 0 次",
            style='Indicator.TLabel',
            foreground='#ffffff'
        )
        self._yawn_indicator.pack(anchor=tk.W, pady=2)
        
        self._frown_indicator = ttk.Label(
            indicators_frame,
            text="😠 皱眉: 0 次",
            style='Indicator.TLabel',
            foreground='#ffffff'
        )
        self._frown_indicator.pack(anchor=tk.W, pady=2)
        
        extension_frame = tk.Frame(parent, bg='#16213e')
        extension_frame.pack(fill=tk.X, padx=20, pady=10)
        
        self._extension_label = ttk.Label(
            extension_frame,
            text="⏱️ 时间延长: 0/3 次",
            style='Indicator.TLabel',
            foreground='#00d4ff'
        )
        self._extension_label.pack(anchor=tk.W)
    
    def _create_buttons(self, parent):
        button_frame = tk.Frame(parent, bg='#1a1a2e')
        button_frame.pack(fill=tk.X, pady=20)
        
        self._start_button = ttk.Button(
            button_frame,
            text="▶️ 开始工作",
            style='Green.TButton',
            command=lambda: self._trigger_callback('start_work')
        )
        self._start_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self._pause_button = ttk.Button(
            button_frame,
            text="⏸️ 暂停",
            style='Yellow.TButton',
            command=lambda: self._trigger_callback('toggle_pause'),
            state=tk.DISABLED
        )
        self._pause_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self._skip_button = ttk.Button(
            button_frame,
            text="⏭️ 跳过",
            style='Action.TButton',
            command=lambda: self._trigger_callback('skip_phase'),
            state=tk.DISABLED
        )
        self._skip_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self._reset_button = ttk.Button(
            button_frame,
            text="🔄 重置",
            style='Red.TButton',
            command=lambda: self._trigger_callback('reset_timer')
        )
        self._reset_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self._camera_button = ttk.Button(
            button_frame,
            text="📷 开启摄像头",
            style='Action.TButton',
            command=lambda: self._trigger_callback('toggle_camera')
        )
        self._camera_button.pack(side=tk.LEFT, padx=10, expand=True)
    
    def set_callback(self, event_name: str, callback: Callable):
        self._callbacks[event_name] = callback
    
    def _trigger_callback(self, event_name: str):
        if event_name in self._callbacks:
            try:
                self._callbacks[event_name]()
            except Exception as e:
                logger.error(f"Callback error for {event_name}: {e}")
    
    def set_close_callback(self, callback: Callable):
        self.root.protocol("WM_DELETE_WINDOW", callback)
    
    def update_timer_display(self, remaining_seconds: int):
        minutes, seconds = divmod(remaining_seconds, 60)
        time_str = f"{minutes:02d}:{seconds:02d}"
        if self._timer_label:
            self._timer_label.configure(text=time_str)
    
    def update_state_display(self, state: str, color: str = '#ffffff'):
        state_texts = {
            'idle': "状态: 待机中",
            'working': "状态: 工作中",
            'short_break': "状态: 短休息",
            'long_break': "状态: 长休息",
            'paused': "状态: 已暂停",
            'finished': "状态: 已完成"
        }
        text = state_texts.get(state, f"状态: {state}")
        if self._state_label:
            self._state_label.configure(text=text, foreground=color)
    
    def update_pomodoro_count(self, count: int):
        if self._pomodoro_count_label:
            self._pomodoro_count_label.configure(text=f"已完成: {count} 个番茄钟")
    
    def update_focus_gauge(self, value: float):
        if not self._focus_canvas:
            return
        
        self._focus_canvas.delete("all")
        
        self._focus_canvas.create_rectangle(
            0, 0, 300, 30,
            fill='#0f3460',
            outline=''
        )
        
        fill_width = int(value * 300)
        
        if value >= 0.7:
            color = '#00ff88'
        elif value >= 0.5:
            color = '#ffcc00'
        else:
            color = '#e94560'
        
        self._focus_canvas.create_rectangle(
            0, 0, fill_width, 30,
            fill=color,
            outline=''
        )
        
        percentage = int(value * 100)
        if self._focus_value_label:
            self._focus_value_label.configure(text=f"{percentage}%")
    
    def update_fatigue_gauge(self, value: float):
        if not self._fatigue_canvas:
            return
        
        self._fatigue_canvas.delete("all")
        
        self._fatigue_canvas.create_rectangle(
            0, 0, 300, 30,
            fill='#0f3460',
            outline=''
        )
        
        fill_width = int(value * 300)
        
        if value >= 0.7:
            color = '#e94560'
        elif value >= 0.4:
            color = '#ffcc00'
        else:
            color = '#00ff88'
        
        self._fatigue_canvas.create_rectangle(
            0, 0, fill_width, 30,
            fill=color,
            outline=''
        )
        
        percentage = int(value * 100)
        if self._fatigue_value_label:
            self._fatigue_value_label.configure(text=f"{percentage}%")
    
    def update_flow_indicator(self, is_in_flow: bool, duration_minutes: float = 0.0):
        if not self._flow_indicator:
            return
        
        if is_in_flow:
            text = f"🌊 心流状态: 激活中 ({duration_minutes:.1f}分钟)"
            color = '#00ff88'
        else:
            text = "🌊 心流状态: 未激活"
            color = '#666666'
        
        self._flow_indicator.configure(text=text, foreground=color)
    
    def update_yawn_count(self, count: int):
        if self._yawn_indicator:
            self._yawn_indicator.configure(text=f"😴 打哈欠: {count} 次")
    
    def update_frown_count(self, count: int):
        if self._frown_indicator:
            self._frown_indicator.configure(text=f"😠 皱眉: {count} 次")
    
    def update_extension_count(self, count: int, max_count: int = 3):
        if self._extension_label:
            self._extension_label.configure(text=f"⏱️ 时间延长: {count}/{max_count} 次")
    
    def update_face_status(self, detected: bool):
        if not self._face_status_label:
            return
        
        if detected:
            text = "面部: 已检测"
            color = '#00ff88'
        else:
            text = "面部: 未检测到"
            color = '#ff6b6b'
        
        self._face_status_label.configure(text=text, foreground=color)
    
    def update_emotion_display(self, emotion: str):
        emotion_map = {
            'neutral': '😐 平静',
            'happy': '😊 开心',
            'sad': '😢 难过',
            'angry': '😠 生气',
            'fear': '😨 害怕',
            'surprise': '😲 惊讶',
            'disgust': '😒 厌恶'
        }
        display_text = emotion_map.get(emotion, f"😐 {emotion}")
        
        if self._emotion_label:
            self._emotion_label.configure(text=f"表情: {display_text}")
    
    def update_video_frame(self, frame: np.ndarray):
        if not self._video_canvas:
            return
        
        try:
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            canvas_width = self._video_canvas.winfo_width()
            canvas_height = self._video_canvas.winfo_height()
            
            if canvas_width <= 1:
                canvas_width = 400
            if canvas_height <= 1:
                canvas_height = 300
            
            h, w = rgb_frame.shape[:2]
            scale = min(canvas_width / w, canvas_height / h)
            new_w = int(w * scale)
            new_h = int(h * scale)
            
            resized = cv2.resize(rgb_frame, (new_w, new_h))
            image = Image.fromarray(resized)
            photo = ImageTk.PhotoImage(image)
            
            self._video_canvas.delete("all")
            x_offset = (canvas_width - new_w) // 2
            y_offset = (canvas_height - new_h) // 2
            self._video_canvas.create_image(x_offset, y_offset, anchor=tk.NW, image=photo)
            
            self._current_photo = photo
            
        except Exception as e:
            logger.debug(f"更新视频帧错误: {e}")
    
    def clear_video_canvas(self):
        if self._video_canvas:
            self._video_canvas.delete("all")
            self._current_photo = None
    
    def set_button_state(self, button_name: str, enabled: bool):
        button_map = {
            'start': self._start_button,
            'pause': self._pause_button,
            'skip': self._skip_button,
            'reset': self._reset_button,
            'camera': self._camera_button
        }
        
        button = button_map.get(button_name)
        if button:
            button.configure(state=tk.NORMAL if enabled else tk.DISABLED)
    
    def set_camera_button_text(self, is_running: bool):
        if self._camera_button:
            text = "📷 关闭摄像头" if is_running else "📷 开启摄像头"
            self._camera_button.configure(text=text)
    
    def set_pause_button_text(self, is_paused: bool):
        if self._pause_button:
            text = "▶️ 继续" if is_paused else "⏸️ 暂停"
            self._pause_button.configure(text=text)
    
    def show_error_message(self, title: str, message: str):
        messagebox.showerror(title, message)
    
    def show_info_message(self, title: str, message: str):
        messagebox.showinfo(title, message)
    
    def after(self, ms: int, callback: Callable):
        return self.root.after(ms, callback)
    
    def after_cancel(self, task_id):
        self.root.after_cancel(task_id)
    
    def mainloop(self):
        logger.info("MainView 主循环开始")
        self.root.mainloop()
    
    def destroy(self):
        self.root.destroy()
