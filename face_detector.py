import cv2
import numpy as np
from deepface import DeepFace
from typing import Dict, Optional, Tuple
import logging
import time
from collections import deque
import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class FaceDetector:
    def __init__(self):
        self.camera_index = config.CAMERA_INDEX
        self.cap = None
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
        
    def initialize_camera(self) -> bool:
        try:
            self.cap = cv2.VideoCapture(self.camera_index)
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
            self.cap.set(cv2.CAP_PROP_FPS, config.FPS)
            
            if self.cap.isOpened():
                self.is_initialized = True
                logger.info("Camera initialized successfully")
                return True
            else:
                logger.error("Failed to open camera")
                return False
        except Exception as e:
            logger.error(f"Error initializing camera: {e}")
            return False
    
    def release_camera(self):
        if self.cap is not None and self.cap.isOpened():
            self.cap.release()
            cv2.destroyAllWindows()
            self.is_initialized = False
            logger.info("Camera released")
    
    def detect_face(self, frame: np.ndarray) -> Optional[Tuple[np.ndarray, Tuple[int, int, int, int]]]:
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
    
    def detect_eyes(self, face_roi: np.ndarray, x: int, y: int) -> Dict:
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
                
                if white_pixels / total_pixels < 0.15:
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
    
    def detect_mouth_state(self, face_roi: np.ndarray) -> Dict:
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
            
            openness_ratio = dark_pixels / total_pixels
            mouth_status['mouth_openness'] = min(1.0, openness_ratio * 5)
            
            if mouth_status['mouth_openness'] > 0.4:
                mouth_status['is_yawning'] = True
        
        return mouth_status
    
    def analyze_emotion(self, face_roi: np.ndarray) -> Dict:
        try:
            analysis = DeepFace.analyze(
                face_roi,
                actions=['emotion'],
                enforce_detection=False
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
            logger.error(f"Error analyzing emotion: {e}")
            return {
                'emotions': {},
                'dominant_emotion': 'neutral',
                'is_smiling': False,
                'is_frowning': False,
                'is_surprised': False
            }
    
    def analyze_frame(self, frame: np.ndarray) -> Dict:
        result = {
            'face_detected': False,
            'timestamp': time.time(),
            'face_info': None,
            'eye_info': None,
            'mouth_info': None,
            'emotion_info': None
        }
        
        face_data = self.detect_face(frame)
        
        if face_data:
            face_roi, (x, y, w, h) = face_data
            result['face_detected'] = True
            result['face_info'] = {
                'x': x, 'y': y, 'width': w, 'height': h
            }
            
            result['eye_info'] = self.detect_eyes(face_roi, x, y)
            result['mouth_info'] = self.detect_mouth_state(face_roi)
            result['emotion_info'] = self.analyze_emotion(face_roi)
            
            self.face_history.append(result)
            
            if result['emotion_info']:
                self.emotion_history.append(result['emotion_info'])
        
        return result
    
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
        
        most_common = max(emotion_counts, key=emotion_counts.get)
        total = len(self.emotion_history)
        
        return {
            'dominant_emotion': most_common,
            'is_frowning': frowning_count / total > 0.4,
            'is_smiling': smiling_count / total > 0.3
        }
    
    def read_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self.is_initialized or self.cap is None:
            return False, None
        
        ret, frame = self.cap.read()
        return ret, frame
    
    def draw_face_detection(self, frame: np.ndarray, analysis_result: Dict) -> np.ndarray:
        if not analysis_result.get('face_detected'):
            return frame
        
        face_info = analysis_result.get('face_info', {})
        x = face_info.get('x', 0)
        y = face_info.get('y', 0)
        w = face_info.get('width', 0)
        h = face_info.get('height', 0)
        
        cv2.rectangle(frame, (x, y), (x + w, y + h), (255, 0, 0), 2)
        
        eye_info = analysis_result.get('eye_info', {})
        if eye_info.get('eyes_closed'):
            cv2.putText(
                frame, "Eyes Closed", (x, y - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2
            )
        
        mouth_info = analysis_result.get('mouth_info', {})
        if mouth_info.get('is_yawning'):
            cv2.putText(
                frame, "Yawning", (x, y - 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2
            )
        
        emotion_info = analysis_result.get('emotion_info', {})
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
