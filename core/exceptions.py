class MindFlowError(Exception):
    def __init__(self, message: str = "MindFlow系统错误"):
        self.message = message
        super().__init__(self.message)


class CameraError(MindFlowError):
    def __init__(self, message: str = "摄像头错误", camera_index: int = 0):
        self.camera_index = camera_index
        super().__init__(f"{message} (摄像头索引: {camera_index})")


class CameraInitializationError(CameraError):
    def __init__(self, camera_index: int = 0, reason: str = "未知原因"):
        super().__init__(f"摄像头初始化失败: {reason}", camera_index)
        self.reason = reason


class CameraDisconnectedError(CameraError):
    def __init__(self, camera_index: int = 0):
        super().__init__("摄像头连接中断", camera_index)
        self.recoverable = True


class FrameReadError(CameraError):
    def __init__(self, camera_index: int = 0, consecutive_failures: int = 0):
        super().__init__(f"无法读取帧 (连续失败: {consecutive_failures}次)", camera_index)
        self.consecutive_failures = consecutive_failures


class ServiceError(MindFlowError):
    def __init__(self, service_name: str, message: str):
        self.service_name = service_name
        super().__init__(f"{service_name}服务错误: {message}")


class DependencyError(MindFlowError):
    def __init__(self, dependency: str, message: str = ""):
        self.dependency = dependency
        msg = f"缺少依赖: {dependency}"
        if message:
            msg += f" - {message}"
        super().__init__(msg)


class ConfigurationError(MindFlowError):
    def __init__(self, config_key: str, message: str = ""):
        self.config_key = config_key
        msg = f"配置错误: {config_key}"
        if message:
            msg += f" - {message}"
        super().__init__(msg)
