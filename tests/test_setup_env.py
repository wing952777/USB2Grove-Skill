"""Offline installer tests. No test loads WCH libraries or accesses USB."""
from __future__ import annotations

import importlib.util
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile


SCRIPTS = Path(__file__).resolve().parents[1] / "usb2grove" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import setup_env
import sdk_import


def load_launcher():
    spec = importlib.util.spec_from_file_location("skill_launcher", SCRIPTS / "usb2grove.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InstallerTests(unittest.TestCase):
    def test_manifest_selects_wheel_filename_without_fixed_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            wheel = assets / "usb2grove_cli-9.8.7-py3-none-any.whl"
            wheel.write_bytes(b"release bytes")
            (assets / "manifest.json").write_text(json.dumps({"filename": wheel.name, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}))
            self.assertEqual(setup_env.wheel_from_manifest(root), wheel)

    def test_manifest_rejects_paths_and_invalid_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            for filename in ("../package.whl", "/absolute/package.whl", "..\\package.whl", "C:package.whl"):
                with self.subTest(filename=filename):
                    (assets / "manifest.json").write_text(json.dumps({"filename": filename, "sha256": "0" * 64}))
                    with self.assertRaisesRegex(setup_env.SetupError, "文件名"):
                        setup_env.wheel_from_manifest(root)
            (assets / "manifest.json").write_text(json.dumps({"filename": "package.whl", "sha256": "invalid"}))
            with self.assertRaisesRegex(setup_env.SetupError, "sha256"):
                setup_env.wheel_from_manifest(root)

    def test_corrupt_wheel_is_rejected_before_environment_creation_or_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            wheel = assets / "usb2grove_cli-0.1.0-py3-none-any.whl"
            original = b"original release"
            wheel.write_bytes(b"damaged release")
            (assets / "manifest.json").write_text(json.dumps({"filename": wheel.name, "sha256": hashlib.sha256(original).hexdigest()}))
            environment = root / "venv"
            for existing in (False, True):
                with self.subTest(existing=existing):
                    if existing:
                        environment.mkdir()
                        (environment / "existing-file").write_text("preserve")
                    with mock.patch.object(setup_env, "SKILL_ROOT", root), mock.patch.object(setup_env, "prepare_environment") as prepare, mock.patch("sys.stderr", new_callable=io.StringIO) as error:
                        result = setup_env.main(["--venv", str(environment)])
                    self.assertEqual(result, 2)
                    self.assertIn("SHA-256", error.getvalue())
                    prepare.assert_not_called()
                    if existing:
                        self.assertEqual((environment / "existing-file").read_text(), "preserve")
                        self.assertEqual(len(list(environment.iterdir())), 1)
                    else:
                        self.assertFalse(environment.exists())

    def test_child_environment_ignores_external_library_and_import_paths(self):
        with mock.patch.dict(os.environ, {"CH347_LIB": "/wrong/library", "PYTHONPATH": "/wrong/python", "PYTHONHOME": "/wrong/home"}):
            environment = setup_env.child_environment()
        self.assertNotIn("CH347_LIB", environment)
        self.assertNotIn("PYTHONPATH", environment)
        self.assertNotIn("PYTHONHOME", environment)

    def test_library_location_comes_from_installed_package(self):
        result = subprocess.CompletedProcess([], 0, json.dumps({"platform": "darwin", "machine": "arm64", "paths": ["/isolated env/native/libch347.dylib"]}), "")
        with mock.patch.object(setup_env.subprocess, "run", return_value=result) as run:
            information = setup_env.library_location(Path("/isolated env/bin/python"))
        self.assertEqual(information["paths"], ["/isolated env/native/libch347.dylib"])
        self.assertEqual(run.call_args.args[0][:5], [str(Path("/isolated env/bin/python")), "-I", "-X", "utf8", "-c"])

    def test_invalid_library_does_not_replace_previous_library(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, destination = root / "new.dll", root / "native" / "CH347DLLA64.DLL"
            source.write_bytes(b"wrong architecture")
            destination.parent.mkdir()
            destination.write_bytes(b"previous working library")
            with mock.patch.object(setup_env, "probe_library", return_value=(False, "wrong machine")):
                with self.assertRaisesRegex(setup_env.SetupError, "wrong machine"):
                    setup_env.install_library(Path(sys.executable), source, {"paths": [str(destination)]})
            self.assertEqual(destination.read_bytes(), b"previous working library")

    def test_sdk_selects_loadable_library_not_architecture_folder_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            wrong = root / "sdk" / "arm64" / "CH347DLLA64.DLL"
            correct = root / "sdk" / "x64" / "CH347DLLA64.DLL"
            for path, content in ((wrong, b"wrong"), (correct, b"correct")):
                path.parent.mkdir(parents=True)
                path.write_bytes(content)
            destination = root / "venv" / "CH347DLLA64.DLL"
            with mock.patch.object(setup_env, "probe_library", side_effect=lambda python, path: (path.read_bytes() == b"correct", "wrong machine")) as probe:
                actual = setup_env.install_sdk(Path(sys.executable), root / "sdk", {"platform": "windows", "paths": [str(destination)]})
            self.assertEqual(actual, destination)
            self.assertEqual(destination.read_bytes(), b"correct")
            self.assertEqual(probe.call_count, 2)

    def test_sdk_nested_zip_does_not_extract_paths_or_scripts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inner = io.BytesIO()
            with zipfile.ZipFile(inner, "w") as packed:
                packed.writestr("../../escape/libch347.dylib", b"library")
                packed.writestr("run-me.sh", b"should never execute")
            archive = root / "sdk.zip"
            with zipfile.ZipFile(archive, "w") as packed:
                packed.writestr("LIB/lib.zip", inner.getvalue())
            with sdk_import.sdk_candidates(archive, "darwin") as candidates:
                self.assertEqual(len(candidates), 1)
                path, kind, label = candidates[0]
                self.assertEqual(path.read_bytes(), b"library")
                self.assertEqual(kind, "dynamic")
                self.assertNotIn("..", path.parts)
                self.assertIn("LIB/lib.zip!", label)
                self.assertFalse((path.parent / "run-me.sh").exists())
            self.assertFalse((root / "escape").exists())
            self.assertFalse(path.exists())

    def test_sdk_expansion_limit(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "sdk.zip"
            with zipfile.ZipFile(archive, "w") as packed:
                packed.writestr("libch347.so", b"too large")
            with mock.patch.object(sdk_import, "_MAX_BYTES", 1):
                with self.assertRaisesRegex(sdk_import.SDKImportError, "256 MiB"):
                    with sdk_import.sdk_candidates(archive, "linux"):
                        self.fail("oversized archive accepted")

    def test_macos_static_link_uses_system_compiler_without_sdk_scripts(self):
        with mock.patch.object(sdk_import.shutil, "which", return_value="/usr/bin/clang"), mock.patch.object(sdk_import.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            sdk_import.build_macos_library(Path("/SDK with spaces/libch347.a"), Path("/output/libch347.dylib"), "arm64")
        command = run.call_args.args[0]
        self.assertEqual(command[0], "/usr/bin/clang")
        self.assertIn(str(Path("/SDK with spaces/libch347.a")), command)
        self.assertEqual(command[command.index("-arch") + 1], "arm64")
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_launcher_missing_environment_gives_exact_command(self):
        launcher = load_launcher()
        with tempfile.TemporaryDirectory(prefix="usb2grove test spaces ") as temporary:
            environment = Path(temporary) / "missing env"
            with mock.patch.dict(os.environ, {"USB2GROVE_VENV": str(environment)}), mock.patch("sys.stderr", new_callable=io.StringIO) as error:
                result = launcher.main(["list", "--json"])
            self.assertEqual(result, 2)
            self.assertIn(str(SCRIPTS / "setup_env.py"), error.getvalue())
            # Windows temporary paths may use an 8.3 alias (RUNNER~1), while
            # the launcher prints the canonical path for the setup command.
            self.assertIn(str(environment.resolve()), error.getvalue())

    @unittest.skipIf(os.name == "nt", "Creating directory symlinks may require Windows privileges")
    def test_launcher_missing_environment_resolves_directory_alias(self):
        launcher = load_launcher()
        with tempfile.TemporaryDirectory(prefix="usb2grove path alias ") as temporary:
            root = Path(temporary)
            target = root / "actual directory"
            target.mkdir()
            alias = root / "directory alias"
            alias.symlink_to(target, target_is_directory=True)
            environment = alias / "missing env"
            with mock.patch.dict(os.environ, {"USB2GROVE_VENV": str(environment)}), mock.patch("sys.stderr", new_callable=io.StringIO) as error:
                result = launcher.main(["list", "--json"])
            self.assertEqual(result, 2)
            self.assertIn(str((target / "missing env").resolve()), error.getvalue())
            self.assertNotIn(str(alias), error.getvalue())

    def test_launcher_preserves_arguments_and_exit_status(self):
        launcher = load_launcher()
        with tempfile.TemporaryDirectory() as temporary:
            environment = Path(temporary)
            python = setup_env.python_path(environment)
            python.parent.mkdir(parents=True)
            python.touch()
            (environment / "pyvenv.cfg").touch()
            with mock.patch.dict(os.environ, {"USB2GROVE_VENV": str(environment)}), mock.patch.object(launcher.subprocess, "call", return_value=7) as call:
                result = launcher.main(["uart", "send", "Hello world", "--json"])
            self.assertEqual(result, 7)
            self.assertEqual(call.call_args.args[0], [str(python.resolve()), "-I", "-X", "utf8", "-m", "usb2grove", "uart", "send", "Hello world", "--json"])


class StandaloneInstallationTests(unittest.TestCase):
    """Use a tiny fake wheel to test venv/pip/launcher without any real devices."""

    def test_chinese_help_and_missing_environment_error_with_cp1252_pipes(self):
        with tempfile.TemporaryDirectory(prefix="usb2grove console test ") as temporary:
            environment = os.environ.copy()
            environment["PYTHONIOENCODING"] = "cp1252"
            environment["USB2GROVE_VENV"] = str(Path(temporary) / "missing environment")
            # Intentionally do not pass -I/-X to these entry points: the process
            # must really start with CP1252 streams, as it can on Windows.
            help_result = subprocess.run(
                [sys.executable, str(SCRIPTS / "setup_env.py"), "--help"],
                cwd=temporary, env=environment, capture_output=True,
                encoding="utf-8", errors="replace",
            )
            self.assertEqual(help_result.returncode, 0, help_result.stderr)
            self.assertIn("离线安装", help_result.stdout)
            error_result = subprocess.run(
                [sys.executable, str(SCRIPTS / "usb2grove.py"), "list", "--json"],
                cwd=temporary, env=environment, capture_output=True,
                encoding="utf-8", errors="replace",
            )
            self.assertEqual(error_result.returncode, 2, error_result.stderr)
            self.assertIn("环境尚未安装", error_result.stderr)
            self.assertNotIn("UnicodeEncodeError", help_result.stderr + error_result.stderr)
            self.assertFalse(Path(environment["USB2GROVE_VENV"]).exists())

    def test_relocated_skill_offline_install_reuse_and_missing_library(self):
        with tempfile.TemporaryDirectory(prefix="usb2grove standalone spaces ") as temporary:
            root = Path(temporary)
            skill = root / "copied skill"
            scripts = skill / "scripts"
            shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
            assets = skill / "assets"
            assets.mkdir()
            wheel = assets / "usb2grove_cli-0.1.0-py3-none-any.whl"
            fake_cli = """import json, pathlib, sys
marker = pathlib.Path(__file__).parent / 'vendor-ready'
if sys.argv[1:] == ['doctor', '--no-device', '--json']:
    print(json.dumps({'ok': marker.exists(), 'test_fixture': True}))
    raise SystemExit(0 if marker.exists() else 2)
print(json.dumps({'args': sys.argv[1:], 'module': __file__}))
"""
            with zipfile.ZipFile(wheel, "w") as packed:
                packed.writestr("usb2grove/__init__.py", "")
                packed.writestr("usb2grove/__main__.py", fake_cli)
                packed.writestr("usb2grove_cli-0.1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: usb2grove-cli\nVersion: 0.1.0\n")
                packed.writestr("usb2grove_cli-0.1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
                packed.writestr("usb2grove_cli-0.1.0.dist-info/RECORD", "")
            (assets / "manifest.json").write_text(json.dumps({"filename": wheel.name, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}))
            outside = root / "unrelated working directory"
            outside.mkdir()
            environment = os.environ.copy()
            for name in ("PYTHONPATH", "PYTHONHOME", "CH347_LIB", "USB2GROVE_VENV"):
                environment.pop(name, None)
            command = [sys.executable, str(scripts / "setup_env.py")]
            help_result = subprocess.run([*command, "--help"], cwd=outside, env=environment, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(help_result.returncode, 0, help_result.stderr)
            self.assertFalse((skill / ".venv").exists())
            first = subprocess.run(command, cwd=outside, env=environment, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(first.returncode, 2, first.stdout + first.stderr)
            self.assertIn("--sdk", first.stderr)
            self.assertTrue((skill / ".venv" / "pyvenv.cfg").is_file())
            python = setup_env.python_path(skill / ".venv")
            mark_ready = subprocess.run([str(python), "-I", "-X", "utf8", "-c", "import pathlib,usb2grove; (pathlib.Path(usb2grove.__file__).parent / 'vendor-ready').touch()"], cwd=outside, env=environment, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(mark_ready.returncode, 0, mark_ready.stderr)
            configuration = (skill / ".venv" / "pyvenv.cfg").stat().st_mtime_ns
            second = subprocess.run(command, cwd=outside, env=environment, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            self.assertEqual((skill / ".venv" / "pyvenv.cfg").stat().st_mtime_ns, configuration)
            launched = subprocess.run([sys.executable, str(scripts / "usb2grove.py"), "uart", "send", "hello world"], cwd=outside, env=environment, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(launched.returncode, 0, launched.stderr)
            payload = json.loads(launched.stdout)
            self.assertEqual(payload["args"], ["uart", "send", "hello world"])
            self.assertTrue(Path(payload["module"]).resolve().is_relative_to((skill / ".venv").resolve()))


if __name__ == "__main__":
    unittest.main()
