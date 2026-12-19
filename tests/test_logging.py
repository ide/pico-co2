import errno
import os
import tempfile
import traceback
import types
import unittest
from unittest import mock

from tests.support import load_src_module, make_adafruit_logging_stub


class TestLogging(unittest.TestCase):
    def _load_logging(self, *, usb_connected: bool, readonly: bool):
        adafruit_logging = make_adafruit_logging_stub()

        storage = types.ModuleType("storage")
        mount = types.SimpleNamespace(readonly=readonly)
        storage.getmount = lambda path: mount

        supervisor = types.ModuleType("supervisor")
        supervisor.runtime = types.SimpleNamespace(usb_connected=usb_connected)

        module = load_src_module(
            self,
            "logging.py",
            module_name="pico_co2_logging",
            stubs={
                "adafruit_logging": adafruit_logging,
                "storage": storage,
                "supervisor": supervisor,
            },
        )
        return module, adafruit_logging

    def test_stream_vs_null_handler_and_readonly_filesystem_fallback(self) -> None:
        module, adafruit_logging = self._load_logging(usb_connected=True, readonly=True)
        with mock.patch.dict(os.environ, {"LOG_FILE": "log.txt"}, clear=False):
            usb_logger = module.create_logger()
        self.assertEqual(len(usb_logger.handlers), 1)
        self.assertIsInstance(usb_logger.handlers[0], adafruit_logging.StreamHandler)

        module, adafruit_logging = self._load_logging(
            usb_connected=False, readonly=True
        )
        with mock.patch.dict(os.environ, {"LOG_FILE": "log.txt"}, clear=False):
            headless_logger = module.create_logger()
        self.assertEqual(len(headless_logger.handlers), 1)
        self.assertIsInstance(
            headless_logger.handlers[0], adafruit_logging.NullHandler
        )

    def test_file_handler_modes_and_log_level(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_log = os.path.join(tmpdir, "missing.log")
            small_log = os.path.join(tmpdir, "small.log")
            large_log = os.path.join(tmpdir, "large.log")

            with open(small_log, "wb") as f:
                f.write(b"x" * 100)
            with open(large_log, "wb") as f:
                f.write(b"x" * (100 * 1024))

            cases = [
                (missing_log, "WARNING", "w", "WARNING"),
                (small_log, None, "a", "ERROR"),
                (large_log, None, "w", "ERROR"),
            ]
            for log_path, log_level, expected_mode, expected_level_name in cases:
                module, adafruit_logging = self._load_logging(
                    usb_connected=False, readonly=False
                )
                env_updates = {"LOG_FILE": log_path}
                if log_level is not None:
                    env_updates["LOG_LEVEL"] = log_level
                with mock.patch.dict(os.environ, env_updates, clear=False):
                    if log_level is None:
                        os.environ.pop("LOG_LEVEL", None)
                    logger = module.create_logger()
                self.assertEqual(len(logger.handlers), 2)
                file_handler = logger.handlers[1]
                self.assertEqual(file_handler.mode, expected_mode)
                self.assertEqual(
                    file_handler.level, getattr(adafruit_logging, expected_level_name)
                )

    def test_unexpected_oserror_reraises_with_original_traceback(self) -> None:
        module, _ = self._load_logging(usb_connected=False, readonly=False)

        def fail_stat(_path: str):
            raise OSError(errno.EIO, "I/O error")

        caught = None
        frames = []
        with (
            mock.patch.dict(os.environ, {"LOG_FILE": "/bad/log.txt"}, clear=False),
            mock.patch.object(module.os, "stat", side_effect=fail_stat),
        ):
            try:
                module.create_logger()
            except OSError as error:
                caught = error
                frames = traceback.extract_tb(error.__traceback__)

        self.assertIsNotNone(caught)
        self.assertEqual(caught.errno, errno.EIO)
        self.assertEqual(frames[-1].name, "fail_stat")
        file_handler_frames = [f for f in frames if f.name == "_file_handler"]
        self.assertEqual(len(file_handler_frames), 1)
        self.assertIn("os.stat", file_handler_frames[0].line)
