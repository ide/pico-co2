import importlib.util
from pathlib import Path
import sys
import types


REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"


def load_src_module(test_case, filename: str, *, module_name: str, stubs: dict | None = None):
    """Load a module from src/ with temporary sys.modules stubs restored on test cleanup."""
    stubs = stubs or {}
    saved = {}
    for name, module in stubs.items():
        saved[name] = sys.modules.get(name)
        sys.modules[name] = module

    saved[module_name] = sys.modules.get(module_name)

    def _restore() -> None:
        for name, original in saved.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original

    test_case.addCleanup(_restore)

    spec = importlib.util.spec_from_file_location(module_name, SRC_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def make_adafruit_logging_stub():
    stub = types.ModuleType("adafruit_logging")
    stub.DEBUG = 10
    stub.INFO = 20
    stub.WARNING = 30
    stub.ERROR = 40
    stub.CRITICAL = 50

    class Handler:
        def __init__(self) -> None:
            self.level = None

        def setLevel(self, level: int) -> None:
            self.level = level

    class StreamHandler(Handler):
        pass

    class NullHandler(Handler):
        pass

    class FileHandler(Handler):
        def __init__(self, filename: str, mode: str = "a") -> None:
            super().__init__()
            self.filename = filename
            self.mode = mode

    class Logger:
        def __init__(self) -> None:
            self.level = None
            self.handlers = []
            self.records = []

        def setLevel(self, level: int) -> None:
            self.level = level

        def addHandler(self, handler) -> None:
            self.handlers.append(handler)

        def _record(self, level: str, message: str, *args) -> None:
            formatted = message % args if args else message
            self.records.append((level, formatted))

        def info(self, message: str, *args) -> None:
            self._record("INFO", message, *args)

        def warning(self, message: str, *args) -> None:
            self._record("WARNING", message, *args)

        def error(self, message: str, *args) -> None:
            self._record("ERROR", message, *args)

        def critical(self, message: str, *args) -> None:
            self._record("CRITICAL", message, *args)

    loggers = {}

    def get_logger(name: str = "") -> Logger:
        if name not in loggers:
            loggers[name] = Logger()
        return loggers[name]

    stub.Handler = Handler
    stub.StreamHandler = StreamHandler
    stub.NullHandler = NullHandler
    stub.FileHandler = FileHandler
    stub.Logger = Logger
    stub.getLogger = get_logger
    return stub
