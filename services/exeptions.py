class AppError(Exception):
    def __init__(self, message: str, log_level: str = "INFO"):
        self.message = message
        self.log_level = log_level
        super().__init__(self.message)


class LLMServiceError(AppError):
    def __init__(self, message: str = "Нейросеть временно недоступна. Попробуйте позже"):
        super().__init__(message, log_level="ERROR")


class CodeValidationError(AppError):
    def __init__(self, message: str):
        super().__init__(message, log_level="WARNING")


class FileProcessingError(AppError):
    def __init__(self, message: str = "Не удалось прочитать файл. Возможно, он поврежден."):
        super().__init__(message, log_level="ERROR")


class RarNotSupportedError(AppError):
    def __init__(
        self,
        message: str = "RAR не поддерживается. Установите: pip install rarfile. Или отправьте архив в формате ZIP.",
    ):
        super().__init__(message, log_level="ERROR")
