import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

from tests.support import REPO_ROOT


def _make_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TestScripts(unittest.TestCase):
    def _create_isolated_repo(self, tmpdir: Path) -> Path:
        repo = tmpdir / "repo"
        (repo / "scripts").mkdir(parents=True)
        (repo / "src").mkdir(parents=True)
        shutil.copy2(REPO_ROOT / "scripts" / "deploy", repo / "scripts" / "deploy")
        shutil.copy2(REPO_ROOT / "requirements.txt", repo / "requirements.txt")
        for py_file in (REPO_ROOT / "src").glob("*.py"):
            shutil.copy2(py_file, repo / "src" / py_file.name)
        return repo

    def test_deploy_preserves_settings_and_syncs_only_src(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            repo = self._create_isolated_repo(tmpdir)
            device = tmpdir / "CIRCUITPY"
            (device / "lib").mkdir(parents=True)
            (device / "lib" / "adafruit_scd4x.mpy").write_text("lib", encoding="utf-8")
            (device / "settings.toml").write_text(
                'MQTT_HOSTNAME = "device.example.com"\n', encoding="utf-8"
            )
            (device / "boot_out.txt").write_text("CircuitPython 11\n", encoding="utf-8")
            (device / "log.txt").write_text("existing log\n", encoding="utf-8")
            (device / "stale.py").write_text("# stale\n", encoding="utf-8")

            env = {**os.environ, "CIRCUITPY_DEVICE_PATH": str(device)}
            result = subprocess.run(
                [str(repo / "scripts" / "deploy")],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertIn("Preserving existing settings.toml", result.stdout)
            self.assertTrue((device / "code.py").is_file())
            self.assertTrue((device / "mqtt.py").is_file())
            self.assertTrue((device / "boot.py").is_file())
            self.assertTrue((device / "logging.py").is_file())
            self.assertFalse((device / "stale.py").exists())
            self.assertFalse((device / "tests").exists())
            self.assertEqual(
                (device / "settings.toml").read_text(encoding="utf-8"),
                'MQTT_HOSTNAME = "device.example.com"\n',
            )
            self.assertEqual(
                (device / "boot_out.txt").read_text(encoding="utf-8"),
                "CircuitPython 11\n",
            )
            self.assertEqual(
                (device / "log.txt").read_text(encoding="utf-8"),
                "existing log\n",
            )
            self.assertTrue((device / "lib" / "adafruit_scd4x.mpy").is_file())

            # When src/settings.toml exists, deploy overwrites the device copy
            (repo / "src" / "settings.toml").write_text(
                'MQTT_HOSTNAME = "repo.example.com"\n', encoding="utf-8"
            )
            result = subprocess.run(
                [str(repo / "scripts" / "deploy")],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertIn("Overwriting settings.toml", result.stdout)
            self.assertEqual(
                (device / "settings.toml").read_text(encoding="utf-8"),
                'MQTT_HOSTNAME = "repo.example.com"\n',
            )

    def test_deploy_flags_and_circup_integration(self) -> None:
        deploy_script = str(REPO_ROOT / "scripts" / "deploy")

        help_result = subprocess.run(
            [deploy_script, "--help"], capture_output=True, text=True, check=False
        )
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("CIRCUITPY_DEVICE_PATH", help_result.stdout)

        bad_flag = subprocess.run(
            [deploy_script, "-x"], capture_output=True, text=True, check=False
        )
        self.assertNotEqual(bad_flag.returncode, 0)
        self.assertIn("Unknown option", bad_flag.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            repo = self._create_isolated_repo(tmpdir)
            device = tmpdir / "CIRCUITPY"
            device.mkdir()

            # -d invokes circup with --path and requirements.txt
            fake_bin = tmpdir / "bin"
            fake_bin.mkdir()
            circup_log = tmpdir / "circup.log"
            _make_executable(
                fake_bin / "circup",
                f'#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "{circup_log}"\n',
            )
            env = {
                **os.environ,
                "PATH": f"{fake_bin}:{os.environ['PATH']}",
                "CIRCUITPY_DEVICE_PATH": str(device),
            }
            result = subprocess.run(
                [str(repo / "scripts" / "deploy"), "-d"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            args = circup_log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(args[:3], ["--path", str(device), "install"])
            self.assertEqual(args[3], "--requirement")
            self.assertEqual(Path(args[4]).resolve(), (repo / "requirements.txt").resolve())

            # Nonexistent CIRCUITPY_DEVICE_PATH exits with an error
            missing_device = subprocess.run(
                [deploy_script],
                env={**os.environ, "CIRCUITPY_DEVICE_PATH": str(tmpdir / "missing")},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(missing_device.returncode, 0)
            self.assertIn("CIRCUITPY_DEVICE_PATH", missing_device.stderr)

            # Missing circup reports the circup repository, never rshell
            no_circup_bin = tmpdir / "minimal-bin"
            no_circup_bin.mkdir()
            for tool in ("bash", "dirname", "ls", "rsync"):
                tool_path = shutil.which(tool)
                if tool_path:
                    os.symlink(tool_path, no_circup_bin / tool)
            missing_circup = subprocess.run(
                [shutil.which("bash"), str(repo / "scripts" / "deploy"), "-d"],
                env={
                    "PATH": str(no_circup_bin),
                    "CIRCUITPY_DEVICE_PATH": str(device),
                },
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(missing_circup.returncode, 0)
            self.assertIn("circup repository", missing_circup.stderr)
            self.assertNotIn("rshell", missing_circup.stderr)

    def test_repl_device_selection_and_error_handling(self) -> None:
        repl_script = str(REPO_ROOT / "scripts" / "repl")

        help_result = subprocess.run(
            [repl_script, "--help"], capture_output=True, text=True, check=False
        )
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("CIRCUITPY_SERIAL_DEVICE", help_result.stdout)

        too_many_args = subprocess.run(
            [repl_script, "/dev/null", "/dev/zero"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(too_many_args.returncode, 0)

        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            fake_bin = tmpdir / "bin"
            fake_bin.mkdir()
            screen_log = tmpdir / "screen.log"
            _make_executable(
                fake_bin / "screen",
                f'#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "{screen_log}"\n',
            )
            dev_env = tmpdir / "tty.usbmodem1"
            dev_cli = tmpdir / "tty.usbmodem2"
            dev_env.write_text("", encoding="utf-8")
            dev_cli.write_text("", encoding="utf-8")

            base_env = {
                **os.environ,
                "PATH": f"{fake_bin}:{os.environ['PATH']}",
                "CIRCUITPY_SERIAL_DEVICE": str(dev_env),
            }

            # Uses CIRCUITPY_SERIAL_DEVICE when no CLI argument is given
            result = subprocess.run(
                [repl_script], env=base_env, capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertEqual(
                screen_log.read_text(encoding="utf-8").splitlines(),
                ["-D", "-R", "-S", "circuitpython", str(dev_env), "115200"],
            )

            # CLI argument overrides CIRCUITPY_SERIAL_DEVICE
            result = subprocess.run(
                [repl_script, str(dev_cli)],
                env=base_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertEqual(
                screen_log.read_text(encoding="utf-8").splitlines(),
                ["-D", "-R", "-S", "circuitpython", str(dev_cli), "115200"],
            )

            # Nonexistent device exits with an error
            missing = subprocess.run(
                [repl_script, str(tmpdir / "does-not-exist")],
                env=base_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("Could not find serial device", missing.stderr)

            # Missing screen exits with an installation hint
            empty_bin = tmpdir / "empty-bin"
            empty_bin.mkdir()
            missing_screen = subprocess.run(
                [shutil.which("bash"), repl_script, str(dev_cli)],
                env={"PATH": str(empty_bin)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(missing_screen.returncode, 0)
            self.assertIn("screen is not installed", missing_screen.stderr)
