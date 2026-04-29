import cv2
import numpy as np
from deepface import DeepFace
from typing import Dict, Optional, Tuple, Callable, List
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from threading import RLock

import config
from core.events import (
    EventType, FaceDetectedEvent, FaceLostEvent,
    CameraErrorEvent, CameraRecoveredEvent
)
from core.exceptions import (
    CameraError, CameraInitializationError,
    CameraDisconnectedError, FrameReadError
)

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


@dataclass
class FaceAnalysisResult:
    face_detected: bool = False
    timestamp: float = field(default_factory=time.time)
    face_info: Dict[str, int] = field(default_factory=dict)
    eye_info: Dict = field(default_factory=dict)
    mouth_info: Dict = field(default_factory=dict)
    emotion_info: Dict = field(default_factory=dict)
    raw_frame: Optional[np.ndarray] = None
    annotated_frame: Optional[np.ndarray] = None


class FaceService:
    MAX_RECOVERY_ATTEMPTS = 5
    RECOVERY_DELAY_SECONDS = 2
    CONSECUTIVE_FAILURE_THRESHOLD = 10
    
    def __init__(self, camera_index: int = None):
        self.camera_index = camera_index if camera_index is not None else config.CAMERA_INDEX
        
        self.cap: Optional[cv2.VideoCapture] = None
        self._lock = RLock()
        
        self.face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
        )
        self.eye_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + 'haarcascade_eye.xml'
        )
        self.mouth_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + 'haarcascade_smile.xml'
        )
        
        self.face_history = deque(maxlen=config.EMOTION_SMOOTHING_WINDOW)
        self.emotion_history = deque(maxlen=config.EMOTION_SMOOTHING_WINDOW)
        
        self.is_initialized = False
        self._is_running = False
        
        self.consecutive_failures = 0
        self.total_recovery_attempts = 0
        
        self._event_listeners: Dict[EventType, List[Callable]] = {}
        self._last_face_detected_time = 0.0
        self._face_lost_notified = False
    
    def add_event_listener(self, event_type: EventType, callback: Callable):
        if event_type not in self._event_listeners:
            self._event_listeners[event_type] = []
        self._event_listeners[event_type].append(callback)
    
    def _emit_event(self, event):
        event_type = event.event_type
        if event_type in self._event_listeners:
            for callback in self._event_listeners[event_type]:
                try:
                    callback(event)
                except Exception as e:
                    logger.error(f"Error in event listener for {event_type}: {e}")
    
    def initialize(self) -> bool:
        with self._lock:
            return self._initialize_camera()
    
    def _initialize_camera(self) -> bool:
        try:
            self.cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
            
            if not self.cap.isOpened():
                self.cap = cv2.VideoCapture(self.camera_index)
            
            if not self.cap.isOpened():
                raise CameraInitializationError(
                    self.camera_index, 
                    "无法打开摄像头设备"
                )
            
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
            self.cap.set(cv2.CAP_PROP_FPS, config.FPS)
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            
            ret, test_frame = self.cap.read()
            if not ret or test_frame is None:
                raise CameraInitializationError(
                    self.camera_index,
                    "摄像头已打开但无法读取帧"
                )
            
            self.is_initialized = True
            self.consecutive_failures = 0
            logger.info(f"摄像头初始化成功 (索引: {self.camera_index})")
            return True
            
        except CameraInitializationError:
            self._emit_event(CameraErrorEvent(
                error_message="摄像头初始化失败",
                error_type="initialization",
                recoverable=False
            ))
            raise
        except Exception as e:
            logger.error(f"摄像头初始化期间发生未知错误: {e}")
            raise CameraInitializationError(
                self.camera_index,
                str(e)
            )
    
    def release(self):
        with self._lock:
            self._is_running = False
            if self.cap is not None:
                try:
                    if self.cap.isOpened():
                        self.cap.release()
                    self.cap = None
                except Exception as e:
                    logger.error(f"释放摄像头时出错: {e}")
            
            self.is_initialized = False
            self._face_lost_notified = False
            logger.info("摄像头已释放")
    
    def try_recover(self) -> bool:
        logger.warning(f"开始尝试恢复摄像头连接")
        
        for attempt in range(self.MAX_RECOVERY_ATTEMPTS):
            attempt_num = attempt + 1
            logger.info(f"恢复尝试 {attempt_num}/{self.MAX_RECOVERY_ATTEMPTS}")
            
            self.release()
            time.sleep(self.RECOVERY_DELAY_SECONDS)
            
            try:
                if self._initialize_camera():
                    self.total_recovery_attempts = attempt_num
                    self._emit_event(CameraRecoveredEvent(
                        recovery_attempts=attempt_num
                    ))
                    logger.info(f"摄像头恢复成功 (第 {attempt_num} 次尝试)")
                    return True
            except Exception as e:
                logger.error(f"恢复尝试 {attempt_num} 失败: {e}")
                continue
        
        self.total_recovery_attempts = self.MAX_RECOVERY_ATTEMPTS
        error_msg = f"已达到最大恢复尝试次数 ({self.MAX_RECOVERY_ATTEMPTS})，无法恢复摄像头连接"
        logger.error(error_msg)
        
        self._emit_event(CameraErrorEvent(
            error_message=error_msg,
            error_type="recovery_failed",
            recoverable=False
        ))
        
        raise CameraDisconnectedError(
            camera_index=self.camera_index
        )
    
    def read_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        with self._lock:
            if not self.is_initialized or self.cap is None:
                return False, None
            
            try:
                ret, frame = self.cap.read()
                
                if not ret or frame is None:
                    self.consecutive_failures += 1
                    logger.debug(
                        f"读取帧失败 (连续失败: {self.consecutive_failures}次)"
                    )
                    
                    if self.consecutive_failures >= self.CONSECUTIVE_FAILURE_THRESHOLD:
                        self._emit_event(CameraErrorEvent(
                            error_message=f"连续{self.consecutive_failures}次读取帧失败，开始尝试恢复...",
                            error_type="frame_read",
                            recoverable=True
                        ))
                        
                        self.try_recover()
                    
                    return False, None
                
                self.consecutive_failures = 0
                return True, frame
                
            except cv2.error as e:
                logger.error(f"OpenCV错误: {e}")
                self.consecutive_failures += 1
                
                if self.consecutive_failures >= self.CONSECUTIVE_FAILURE_THRESHOLD:
                    self._emit_event(CameraErrorEvent(
                        error_message=f"OpenCV错误: {e}",
                        error_type="opencv_error",
                        recoverable=True
                    ))
                    self.try_recover()
                
                return False, None
            except Exception as e:
                logger.error(f"读取帧时发生未知错误: {e}")
                self.consecutive_failures += 1
                
                if self.consecutive_failures >= self.CONSECUTIVE_FAILURE_THRESHOLD:
                    self._emit_event(CameraErrorEvent(
                        error_message=f"读取帧错误: {e}",
                        error_type="read_error",
                        recoverable=True
                    ))
                    self.try_recover()
                
                return False, None
    
    def detect_face(self, frame: np.ndarray) -> Optional[Tuple[np.ndarray, Tuple[int, int, int, int]]]:
        try:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            
            faces = self.face_cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=5,
                minSize=(config.MINIMUM_FACE_SIZE, config.MINIMUM_FACE_SIZE)
            )
            
            if len(faces) > 0:
                x, y, w, h = faces[0]
                face_roi = frame[y:y+h, x:x+w]
                return (face_roi, (x, y, w, h))
            
            return None
        except Exception as e:
            logger.debug(f"人脸检测错误: {e}")
            return None
    
    def detect_eyes(self, face_roi: np.ndarray) -> Dict:
        try:
            gray_face = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
            
            eyes = self.eye_cascade.detectMultiScale(
                gray_face,
                scaleFactor=1.1,
                minNeighbors=3,
                minSize=(20, 20)
            )
            
            eye_status = {
                'eyes_detected': len(eyes) >= 2,
                'eyes_count': len(eyes),
                'eyes_closed': False,
                'gaze_direction': 'center'
            }
            
            if len(eyes) >= 2:
                eye_positions = []
                for (ex, ey, ew, eh) in eyes:
                    eye_roi = gray_face[ey:ey+eh, ex:ex+ew]
                    eye_positions.append((ex, ey))
                    
                    _, eye_thresh = cv2.threshold(
                        eye_roi, 30, 255, cv2.THRESH_BINARY_INV
                    )
                    white_pixels = cv2.countNonZero(eye_thresh)
                    total_pixels = eye_roi.size
                    
                    if total_pixels > 0 and white_pixels / total_pixels < 0.15:
                        eye_status['eyes_closed'] = True
                
                if len(eye_positions) >= 2:
                    face_center_x = face_roi.shape[1] // 2
                    eyes_center_x = (eye_positions[0][0] + eye_positions[1][0]) // 2
                    
                    if eyes_center_x < face_center_x - 20:
                        eye_status['gaze_direction'] = 'left'
                    elif eyes_center_x > face_center_x + 20:
                        eye_status['gaze_direction'] = 'right'
                    else:
                        eye_status['gaze_direction'] = 'center'
            
            return eye_status
        except Exception as e:
            logger.debug(f"眼睛检测错误: {e}")
            return {'eyes_detected': False, 'eyes_count': 0, 'eyes_closed': False, 'gaze_direction': 'center'}
    
    def detect_mouth_state(self, face_roi: np.ndarray) -> Dict:
        try:
            gray_face = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
            
            mouth_status = {
                'mouth_detected': False,
                'mouth_openness': 0.0,
                'is_yawning': False
            }
            
            h, w = gray_face.shape[:2]
            mouth_roi = gray_face[int(h * 0.6):h, :]
            
            mouths = self.mouth_cascade.detectMultiScale(
                mouth_roi,
                scaleFactor=1.1,
                minNeighbors=3,
                minSize=(25, 15)
            )
            
            if len(mouths) > 0:
                mouth_status['mouth_detected'] = True
                mx, my, mw, mh = mouths[0]
                
                actual_my = int(h * 0.6) + my
                mouth_area = gray_face[actual_my:actual_my+mh, mx:mx+mw]
                
                _, mouth_thresh = cv2.threshold(
                    mouth_area, 50, 255, cv2.THRESH_BINARY_INV
                )
                dark_pixels = cv2.countNonZero(mouth_thresh)
                total_pixels = mouth_area.size
                
                if total_pixels > 0:
                    openness_ratio = dark_pixels / total_pixels
                    mouth_status['mouth_openness'] = min(1.0, openness_ratio * 5)
                    
                    if mouth_status['mouth_openness'] > 0.4:
                        mouth_status['is_yawning'] = True
            
            return mouth_status
        except Exception as e:
            logger.debug(f"嘴巴检测错误: {e}")
            return {'mouth_detected': False, 'mouth_openness': 0.0, 'is_yawning': False}
    
    def analyze_emotion(self, face_roi: np.ndarray) -> Dict:
        try:
            analysis = DeepFace.analyze(
                face_roi,
                actions=['emotion'],
                enforce_detection=False,
                silent=True
            )
            
            if isinstance(analysis, list) and len(analysis) > 0:
                analysis = analysis[0]
            
            emotions = analysis.get('emotion', {})
            dominant_emotion = analysis.get('dominant_emotion', 'neutral')
            
            return {
                'emotions': emotions,
                'dominant_emotion': dominant_emotion,
                'is_smiling': emotions.get('happy', 0) > 30,
                'is_frowning': (
                    emotions.get('angry', 0) > 20 or
                    emotions.get('sad', 0) > 20 or
                    emotions.get('disgust', 0) > 10
                ),
                'is_surprised': emotions.get('surprise', 0) > 30
            }
        except Exception as e:
            logger.debug(f"表情分析错误: {e}")
            return {
                'emotions': {},
                'dominant_emotion': 'neutral',
                'is_smiling': False,
                'is_frowning': False,
                'is_surprised': False
            }
    
    def analyze_frame(self, frame: np.ndarray) -> FaceAnalysisResult:
        result = FaceAnalysisResult(
            face_detected=False,
            raw_frame=frame.copy() if frame is not None else None
        )
        
        if frame is None:
            return result
        
        try:
            face_data = self.detect_face(frame)
            
            if face_data:
                face_roi, (x, y, w, h) = face_data
                result.face_detected = True
                result.face_info = {'x': x, 'y': y, 'width': w, 'height': h}
                
                result.eye_info = self.detect_eyes(face_roi)
                result.mouth_info = self.detect_mouth_state(face_roi)
                result.emotion_info = self.analyze_emotion(face_roi)
                
                annotated_frame = frame.copy()
                result.annotated_frame = self._draw_detection(annotated_frame, result)
                
                self.face_history.append(result)
                if result.emotion_info:
                    self.emotion_history.append(result.emotion_info)
                
                self._last_face_detected_time = time.time()
                self._face_lost_notified = False
                
                self._emit_event(FaceDetectedEvent(
                    face_info=result.face_info,
                    eye_info=result.eye_info,
                    mouth_info=result.mouth_info,
                    emotion_info=result.emotion_info,
                    frame=result.annotated_frame
                ))
            else:
                time_since_last_detection = time.time() - self._last_face_detected_time
                
                if time_since_last_detection > 2.0 and not self._face_lost_notified:
                    self._face_lost_notified = True
                    self._emit_event(FaceLostEvent())
            
            return result
            
        except Exception as e:
            logger.error(f"帧分析错误: {e}")
            return result
    
    def _draw_detection(self, frame: np.ndarray, result: FaceAnalysisResult) -> np.ndarray:
        if not result.face_detected:
            return frame
        
        face_info = result.face_info
        x = face_info.get('x', 0)
        y = face_info.get('y', 0)
        w = face_info.get('width', 0)
        h = face_info.get('height', 0)
        
        cv2.rectangle(frame, (x, y), (x + w, y + h), (255, 0, 0), 2)
        
        eye_info = result.eye_info
        if eye_info.get('eyes_closed'):
            cv2.putText(
                frame, "Eyes Closed", (x, y - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2
            )
        
        mouth_info = result.mouth_info
        if mouth_info.get('is_yawning'):
            cv2.putText(
                frame, "Yawning", (x, y - 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2
            )
        
        emotion_info = result.emotion_info
        if emotion_info:
            dominant = emotion_info.get('dominant_emotion', 'neutral')
            cv2.putText(
                frame, f"Emotion: {dominant}", (x, y + h + 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 2
            )
            
            if emotion_info.get('is_frowning'):
                cv2.putText(
                    frame, "Frowning", (x, y + h + 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 165, 255), 2
                )
        
        return frame
    
    def get_smoothed_emotion(self) -> Dict:
        if len(self.emotion_history) == 0:
            return {
                'dominant_emotion': 'neutral',
                'is_frowning': False,
                'is_smiling': False
            }
        
        emotion_counts = {}
        frowning_count = 0
        smiling_count = 0
        
        for emotion_info in self.emotion_history:
            dom = emotion_info.get('dominant_emotion', 'neutral')
            emotion_counts[dom] = emotion_counts.get(dom, 0) + 1
            
            if emotion_info.get('is_frowning', False):
                frowning_count += 1
            if emotion_info.get('is_smiling', False):
                smiling_count += 1
        
        if not emotion_counts:
            return {
                'dominant_emotion': 'neutral',
                'is_frowning': False,
                'is_smiling': False
            }
        
        most_common = max(emotion_counts, key=emotion_counts.get)
        total = len(self.emotion_history)
        
        return {
            'dominant_emotion': most_common,
            'is_frowning': frowning_count / total > 0.4,
            'is_smiling': smiling_count / total > 0.3
        }
    
    @property
    def is_camera_ready(self) -> bool:
        return self.is_initialized and self.cap is not None and self.cap.isOpened()
    
    @property
    def health_status(self) -> Dict:
        return {
            'is_initialized': self.is_initialized,
            'consecutive_failures': self.consecutive_failures,
            'total_recovery_attempts': self.total_recovery_attempts,
            'is_camera_ready': self.is_camera_ready
        }
