import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk
import cv2
import numpy as np
import time
import threading
from typing import Optional, Dict
import logging
from collections import deque

import config
from face_detector import FaceDetector
from focus_evaluator import FocusEvaluator
from pomodoro_timer import AdaptivePomodoroTimer, TimerState

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class MindFlowUI:
    def __init__(self, 
                 face_detector: FaceDetector,
                 focus_evaluator: FocusEvaluator,
                 timer: AdaptivePomodoroTimer):
        
        self.face_detector = face_detector
        self.focus_evaluator = focus_evaluator
        self.timer = timer
        
        self.root = tk.Tk()
        self.root.title("MindFlow - 自适应专注力管理系统")
        self.root.geometry("1000x750")
        self.root.resizable(True, True)
        self.root.configure(bg='#1a1a2e')
        
        self.current_frame = None
        self.video_canvas = None
        self.is_running = False
        self.camera_thread = None
        self._stop_camera = False
        
        self.notification_window: Optional[tk.Toplevel] = None
        
        self.focus_history = deque(maxlen=50)
        self.fatigue_history = deque(maxlen=50)
        
        self._setup_styles()
        self._create_widgets()
        self._bind_events()
        
        self.timer.on_state_change = self._on_timer_state_change
        self.timer.on_tick = self._on_timer_tick
        self.timer.on_work_finished = self._on_work_finished
        self.timer.on_break_finished = self._on_break_finished
        self.timer.on_extension = self._on_extension
        self.timer.on_force_break = self._on_force_break
        
        logger.info("MindFlow UI initialized")
    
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
        
        left_frame = tk.Frame(content_frame, bg='#16213e', relief=tk.RIDGE, bd=2)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        
        video_title = ttk.Label(left_frame, text="📹 面部检测", style='Status.TLabel')
        video_title.pack(pady=10)
        
        self.video_canvas = tk.Canvas(
            left_frame, 
            width=400, 
            height=300, 
            bg='#0f3460',
            highlightthickness=0
        )
        self.video_canvas.pack(padx=20, pady=10)
        
        self.face_status_label = ttk.Label(
            left_frame, 
            text="面部: 未检测到", 
            style='Indicator.TLabel',
            foreground='#ff6b6b'
        )
        self.face_status_label.pack(pady=5)
        
        self.emotion_label = ttk.Label(
            left_frame, 
            text="表情: -", 
            style='Indicator.TLabel',
            foreground='#ffffff'
        )
        self.emotion_label.pack(pady=5)
        
        right_frame = tk.Frame(content_frame, bg='#1a1a2e')
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(10, 0))
        
        timer_frame = tk.Frame(right_frame, bg='#16213e', relief=tk.RIDGE, bd=2)
        timer_frame.pack(fill=tk.X, pady=(0, 15))
        
        timer_title = ttk.Label(timer_frame, text="⏰ 计时器", style='Status.TLabel')
        timer_title.pack(pady=10)
        
        self.timer_label = ttk.Label(timer_frame, text="25:00", style='Timer.TLabel')
        self.timer_label.pack(pady=20)
        
        self.state_label = ttk.Label(
            timer_frame, 
            text="状态: 待机中", 
            style='Status.TLabel',
            foreground='#888888'
        )
        self.state_label.pack(pady=10)
        
        self.pomodoro_count_label = ttk.Label(
            timer_frame, 
            text="已完成: 0 个番茄钟", 
            style='BigStat.TLabel'
        )
        self.pomodoro_count_label.pack(pady=10)
        
        stats_frame = tk.Frame(right_frame, bg='#16213e', relief=tk.RIDGE, bd=2)
        stats_frame.pack(fill=tk.BOTH, expand=True)
        
        stats_title = ttk.Label(stats_frame, text="📊 状态指标", style='Status.TLabel')
        stats_title.pack(pady=10)
        
        focus_container = tk.Frame(stats_frame, bg='#16213e')
        focus_container.pack(fill=tk.X, padx=20, pady=10)
        
        focus_label = ttk.Label(focus_container, text="专注度", style='Gauge.TLabel')
        focus_label.pack(anchor=tk.W)
        
        self.focus_canvas = tk.Canvas(
            focus_container,
            width=300,
            height=30,
            bg='#0f3460',
            highlightthickness=0
        )
        self.focus_canvas.pack(pady=5)
        
        self.focus_value_label = ttk.Label(
            focus_container,
            text="0%",
            style='Gauge.TLabel',
            foreground='#00ff88'
        )
        self.focus_value_label.pack(anchor=tk.E)
        
        fatigue_container = tk.Frame(stats_frame, bg='#16213e')
        fatigue_container.pack(fill=tk.X, padx=20, pady=10)
        
        fatigue_label = ttk.Label(fatigue_container, text="疲劳度", style='Gauge.TLabel')
        fatigue_label.pack(anchor=tk.W)
        
        self.fatigue_canvas = tk.Canvas(
            fatigue_container,
            width=300,
            height=30,
            bg='#0f3460',
            highlightthickness=0
        )
        self.fatigue_canvas.pack(pady=5)
        
        self.fatigue_value_label = ttk.Label(
            fatigue_container,
            text="0%",
            style='Gauge.TLabel',
            foreground='#e94560'
        )
        self.fatigue_value_label.pack(anchor=tk.E)
        
        indicators_frame = tk.Frame(stats_frame, bg='#16213e')
        indicators_frame.pack(fill=tk.X, padx=20, pady=10)
        
        self.flow_indicator = ttk.Label(
            indicators_frame,
            text="🌊 心流状态: 未激活",
            style='Indicator.TLabel',
            foreground='#666666'
        )
        self.flow_indicator.pack(anchor=tk.W, pady=2)
        
        self.yawn_indicator = ttk.Label(
            indicators_frame,
            text="😴 打哈欠: 0 次",
            style='Indicator.TLabel',
            foreground='#ffffff'
        )
        self.yawn_indicator.pack(anchor=tk.W, pady=2)
        
        self.frown_indicator = ttk.Label(
            indicators_frame,
            text="😠 皱眉: 0 次",
            style='Indicator.TLabel',
            foreground='#ffffff'
        )
        self.frown_indicator.pack(anchor=tk.W, pady=2)
        
        extension_frame = tk.Frame(stats_frame, bg='#16213e')
        extension_frame.pack(fill=tk.X, padx=20, pady=10)
        
        self.extension_label = ttk.Label(
            extension_frame,
            text="⏱️ 时间延长: 0/3 次",
            style='Indicator.TLabel',
            foreground='#00d4ff'
        )
        self.extension_label.pack(anchor=tk.W)
        
        button_frame = tk.Frame(main_frame, bg='#1a1a2e')
        button_frame.pack(fill=tk.X, pady=20)
        
        self.start_button = ttk.Button(
            button_frame,
            text="▶️ 开始工作",
            style='Green.TButton',
            command=self._start_work
        )
        self.start_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self.pause_button = ttk.Button(
            button_frame,
            text="⏸️ 暂停",
            style='Yellow.TButton',
            command=self._toggle_pause,
            state=tk.DISABLED
        )
        self.pause_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self.skip_button = ttk.Button(
            button_frame,
            text="⏭️ 跳过",
            style='Action.TButton',
            command=self._skip_phase,
            state=tk.DISABLED
        )
        self.skip_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self.reset_button = ttk.Button(
            button_frame,
            text="🔄 重置",
            style='Red.TButton',
            command=self._reset_timer
        )
        self.reset_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self.camera_button = ttk.Button(
            button_frame,
            text="📷 开启摄像头",
            style='Action.TButton',
            command=self._toggle_camera
        )
        self.camera_button.pack(side=tk.LEFT, padx=10, expand=True)
        
        self._draw_initial_gauges()
    
    def _draw_initial_gauges(self):
        self._update_focus_gauge(1.0)
        self._update_fatigue_gauge(0.0)
    
    def _update_focus_gauge(self, value: float):
        self.focus_canvas.delete("all")
        
        bg_rect = self.focus_canvas.create_rectangle(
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
        
        fill_rect = self.focus_canvas.create_rectangle(
            0, 0, fill_width, 30,
            fill=color,
            outline=''
        )
        
        percentage = int(value * 100)
        self.focus_value_label.configure(text=f"{percentage}%")
    
    def _update_fatigue_gauge(self, value: float):
        self.fatigue_canvas.delete("all")
        
        bg_rect = self.fatigue_canvas.create_rectangle(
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
        
        fill_rect = self.fatigue_canvas.create_rectangle(
            0, 0, fill_width, 30,
            fill=color,
            outline=''
        )
        
        percentage = int(value * 100)
        self.fatigue_value_label.configure(text=f"{percentage}%")
    
    def _bind_events(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)
    
    def _start_camera(self):
        if self.is_running:
            return
        
        if not self.face_detector.initialize_camera():
            messagebox.showerror("错误", "无法开启摄像头！请检查摄像头连接。")
            return
        
        self.is_running = True
        self._stop_camera = False
        self.camera_button.configure(text="📷 关闭摄像头")
        
        self.camera_thread = threading.Thread(target=self._camera_loop, daemon=True)
        self.camera_thread.start()
        
        logger.info("Camera started")
    
    def _stop_camera(self):
        self._stop_camera = True
        self.is_running = False
        
        if self.camera_thread and self.camera_thread.is_alive():
            self.camera_thread.join(timeout=2.0)
        
        self.face_detector.release_camera()
        self.camera_button.configure(text="📷 开启摄像头")
        
        self.video_canvas.delete("all")
        
        logger.info("Camera stopped")
    
    def _toggle_camera(self):
        if self.is_running:
            self._stop_camera()
        else:
            self._start_camera()
    
    def _camera_loop(self):
        while not self._stop_camera:
            ret, frame = self.face_detector.read_frame()
            
            if not ret or frame is None:
                time.sleep(0.1)
                continue
            
            analysis_result = self.face_detector.analyze_frame(frame)
            
            if analysis_result.get('face_detected'):
                frame = self.face_detector.draw_face_detection(frame, analysis_result)
                
                if self.timer.state == TimerState.WORKING:
                    self.focus_evaluator.evaluate_frame(analysis_result)
                
                self._update_face_indicators(analysis_result)
            else:
                self._update_no_face()
            
            self._update_gui_stats()
            
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            canvas_width = self.video_canvas.winfo_width()
            canvas_height = self.video_canvas.winfo_height()
            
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
            
            self.video_canvas.delete("all")
            x_offset = (canvas_width - new_w) // 2
            y_offset = (canvas_height - new_h) // 2
            self.video_canvas.create_image(x_offset, y_offset, anchor=tk.NW, image=photo)
            self.video_canvas.image = photo
            
            time.sleep(1.0 / config.FPS)
    
    def _update_face_indicators(self, analysis_result: Dict):
        self.face_status_label.configure(
            text="面部: 已检测",
            foreground='#00ff88'
        )
        
        emotion_info = analysis_result.get('emotion_info', {})
        if emotion_info:
            dominant = emotion_info.get('dominant_emotion', 'neutral')
            emotion_map = {
                'neutral': '😐 平静',
                'happy': '😊 开心',
                'sad': '😢 难过',
                'angry': '😠 生气',
                'fear': '😨 害怕',
                'surprise': '😲 惊讶',
                'disgust': '😒 厌恶'
            }
            display_emotion = emotion_map.get(dominant, f"😐 {dominant}")
            self.emotion_label.configure(text=f"表情: {display_emotion}")
    
    def _update_no_face(self):
        self.face_status_label.configure(
            text="面部: 未检测到",
            foreground='#ff6b6b'
        )
        self.emotion_label.configure(text="表情: -")
    
    def _update_gui_stats(self):
        stats = self.focus_evaluator.get_session_statistics()
        
        focus_score = stats.get('current_focus_score', 1.0)
        fatigue_score = stats.get('current_fatigue_score', 0.0)
        
        self._update_focus_gauge(focus_score)
        self._update_fatigue_gauge(fatigue_score)
        
        if stats.get('is_in_flow', False):
            flow_duration = stats.get('flow_duration_minutes', 0)
            self.flow_indicator.configure(
                text=f"🌊 心流状态: 激活中 ({flow_duration}分钟)",
                foreground='#00ff88'
            )
        else:
            self.flow_indicator.configure(
                text="🌊 心流状态: 未激活",
                foreground='#666666'
            )
        
        self.yawn_indicator.configure(
            text=f"😴 打哈欠: {stats.get('total_yawns', 0)} 次"
        )
        self.frown_indicator.configure(
            text=f"😠 皱眉: {stats.get('total_frowns', 0)} 次"
        )
        
        timer_status = self.timer.get_status()
        self.extension_label.configure(
            text=f"⏱️ 时间延长: {timer_status.get('extension_count', 0)}/{timer_status.get('max_extensions', 3)} 次"
        )
    
    def _start_work(self):
        if not self.is_running:
            self._start_camera()
        
        self.timer.start_work()
        self.start_button.configure(state=tk.DISABLED)
        self.pause_button.configure(state=tk.NORMAL)
        self.skip_button.configure(state=tk.NORMAL)
        
        logger.info("Work started from UI")
    
    def _toggle_pause(self):
        if self.timer.state == TimerState.PAUSED:
            self.timer.resume()
            self.pause_button.configure(text="⏸️ 暂停")
        else:
            self.timer.pause()
            self.pause_button.configure(text="▶️ 继续")
    
    def _skip_phase(self):
        self.timer.skip_to_next_phase()
    
    def _reset_timer(self):
        if self.timer.state not in [TimerState.IDLE, TimerState.PAUSED]:
            self.timer.pause()
        
        self.timer.reset()
        self._update_timer_display(self.timer.work_minutes * 60, TimerState.IDLE)
        self.state_label.configure(text="状态: 待机中", foreground='#888888')
        self.pomodoro_count_label.configure(text="已完成: 0 个番茄钟")
        self.start_button.configure(state=tk.NORMAL)
        self.pause_button.configure(state=tk.DISABLED, text="⏸️ 暂停")
        self.skip_button.configure(state=tk.DISABLED)
        
        logger.info("Timer reset from UI")
    
    def _on_timer_state_change(self, old_state, new_state):
        state_display = {
            TimerState.IDLE: ("状态: 待机中", '#888888'),
            TimerState.WORKING: ("状态: 工作中", '#00ff88'),
            TimerState.SHORT_BREAK: ("状态: 短休息", '#00d4ff'),
            TimerState.LONG_BREAK: ("状态: 长休息", '#ffcc00'),
            TimerState.PAUSED: ("状态: 已暂停", '#ffcc00'),
            TimerState.FINISHED: ("状态: 已完成", '#00ff88')
        }
        
        text, color = state_display.get(new_state, ("状态: 未知", '#ffffff'))
        self.root.after(0, lambda: self.state_label.configure(text=text, foreground=color))
    
    def _on_timer_tick(self, remaining_seconds, state):
        self.root.after(0, lambda: self._update_timer_display(remaining_seconds, state))
    
    def _update_timer_display(self, remaining_seconds, state):
        minutes, seconds = divmod(remaining_seconds, 60)
        time_str = f"{minutes:02d}:{seconds:02d}"
        self.timer_label.configure(text=time_str)
    
    def _on_work_finished(self, completed_count):
        self.root.after(0, lambda: self._show_work_finished_notification(completed_count))
        logger.info(f"Work session finished. Count: {completed_count}")
    
    def _show_work_finished_notification(self, completed_count):
        self.pomodoro_count_label.configure(text=f"已完成: {completed_count} 个番茄钟")
        
        if self.notification_window:
            self.notification_window.destroy()
        
        self.notification_window = tk.Toplevel(self.root)
        self.notification_window.title("MindFlow 提醒")
        self.notification_window.geometry("400x200")
        self.notification_window.configure(bg='#1a1a2e')
        self.notification_window.attributes('-topmost', True)
        
        msg = f"🎉 太棒了！已完成 {completed_count} 个番茄钟！\n\n"
        if completed_count % self.timer.pomodoros_before_long_break == 0:
            msg += "现在开始长休息（15分钟），好好放松一下吧！"
        else:
            msg += "现在开始短休息（5分钟），休息一下眼睛！"
        
        label = tk.Label(
            self.notification_window,
            text=msg,
            font=('Microsoft YaHei UI', 12),
            bg='#1a1a2e',
            fg='#ffffff',
            wraplength=350
        )
        label.pack(pady=20)
        
        ok_button = ttk.Button(
            self.notification_window,
            text="知道了",
            command=self.notification_window.destroy
        )
        ok_button.pack(pady=10)
        
        self.notification_window.lift()
    
    def _on_break_finished(self, state):
        self.root.after(0, self._show_break_finished_notification)
        logger.info("Break finished")
    
    def _show_break_finished_notification(self):
        if self.notification_window:
            self.notification_window.destroy()
        
        self.notification_window = tk.Toplevel(self.root)
        self.notification_window.title("MindFlow 提醒")
        self.notification_window.geometry("400x200")
        self.notification_window.configure(bg='#1a1a2e')
        self.notification_window.attributes('-topmost', True)
        
        label = tk.Label(
            self.notification_window,
            text="⏰ 休息结束！\n\n准备好开始下一个番茄钟了吗？",
            font=('Microsoft YaHei UI', 14, 'bold'),
            bg='#1a1a2e',
            fg='#00d4ff'
        )
        label.pack(pady=20)
        
        start_button = ttk.Button(
            self.notification_window,
            text="开始工作",
            style='Green.TButton',
            command=lambda: (self.notification_window.destroy(), self._start_work())
        )
        start_button.pack(pady=10)
        
        self.notification_window.lift()
        
        self.start_button.configure(state=tk.NORMAL)
        self.pause_button.configure(state=tk.DISABLED)
        self.skip_button.configure(state=tk.DISABLED)
    
    def _on_extension(self, minutes, count):
        self.root.after(0, lambda: self._show_extension_notification(minutes, count))
        logger.info(f"Time extended by {minutes} minutes. Count: {count}")
    
    def _show_extension_notification(self, minutes, count):
        if self.notification_window:
            self.notification_window.destroy()
        
        self.notification_window = tk.Toplevel(self.root)
        self.notification_window.title("MindFlow 心流检测")
        self.notification_window.geometry("400x180")
        self.notification_window.configure(bg='#1a1a2e')
        self.notification_window.attributes('-topmost', True)
        
        label = tk.Label(
            self.notification_window,
            text=f"🌊 检测到心流状态！\n\n已自动延长工作时间 {minutes} 分钟\n（第 {count} 次延长）",
            font=('Microsoft YaHei UI', 12),
            bg='#1a1a2e',
            fg='#00ff88'
        )
        label.pack(pady=20)
        
        self.root.after(3000, self.notification_window.destroy)
        self.notification_window.lift()
    
    def _on_force_break(self):
        self.root.after(0, self._show_force_break_notification)
        logger.info("Force break triggered")
    
    def _show_force_break_notification(self):
        if self.notification_window:
            self.notification_window.destroy()
        
        self.notification_window = tk.Toplevel(self.root)
        self.notification_window.title("MindFlow 休息提醒")
        self.notification_window.geometry("450x220")
        self.notification_window.configure(bg='#1a1a2e')
        self.notification_window.attributes('-topmost', True)
        
        label = tk.Label(
            self.notification_window,
            text="😴 检测到疲劳征兆！\n\n"
                 "系统检测到您出现了以下疲劳信号：\n"
                 "• 频繁打哈欠\n"
                 "• 持续皱眉\n"
                 "• 注意力不集中\n\n"
                 "现在开始强制休息，请注意劳逸结合！",
            font=('Microsoft YaHei UI', 11),
            bg='#1a1a2e',
            fg='#e94560',
            wraplength=400,
            justify=tk.LEFT
        )
        label.pack(pady=15, padx=20)
        
        ok_button = ttk.Button(
            self.notification_window,
            text="开始休息",
            command=self.notification_window.destroy
        )
        ok_button.pack(pady=10)
        
        self.notification_window.lift()
    
    def _on_closing(self):
        self._stop_camera()
        self.timer.stop()
        self.root.destroy()
        logger.info("Application closed")
    
    def run(self):
        logger.info("Application starting")
        self.root.mainloop()
