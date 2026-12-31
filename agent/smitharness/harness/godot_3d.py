from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from smitharness.subagents.base import sanitized_env


@dataclass
class GodotVerifyResult:
    passed: bool
    import_ok: bool
    tests_ok: bool
    test_details: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "import_ok": self.import_ok,
            "tests_ok": self.tests_ok,
            "test_details": self.test_details,
            "errors": self.errors,
        }


@dataclass
class GodotExportResult:
    passed: bool
    zip_path: str = ""
    web_dir: str = ""
    bundle_mb: float = 0.0
    file_count: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "zip_path": self.zip_path,
            "web_dir": self.web_dir,
            "bundle_mb": round(self.bundle_mb, 2),
            "file_count": self.file_count,
            "errors": self.errors,
        }


def _collect_godot_errors(output: str) -> list[str]:
    errs: list[str] = []
    for line in output.splitlines():
        s = line.strip()
        if s.startswith("SCRIPT ERROR:") or s.startswith("ERROR:") or "Parse Error:" in s:
            # Ignore harmless macOS headless display warnings if any
            if "DisplayServer" in s and "headless" in s.lower():
                continue
            errs.append(s)
    return errs[:25]


def _resolve_godot_bin(godot_bin: str) -> str:
    if not godot_bin:
        return ""
    expanded = os.path.expanduser(godot_bin)
    if Path(expanded).exists():
        return expanded
    return shutil.which(expanded) or ""


def _godot_verify_env() -> tuple[dict[str, str], tempfile.TemporaryDirectory[str] | None]:
    """Use an isolated writable HOME for Godot headless verify when running inside sandboxed CLIs."""
    env = sanitized_env()
    sys_name = platform.system().lower()
    if sys_name == "darwin":
        default_data = Path.home() / "Library" / "Application Support" / "Godot"
    elif sys_name == "windows":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        default_data = Path(appdata) / "Godot"
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        default_data = Path(xdg_data) / "godot"
    writable = False
    try:
        default_data.mkdir(parents=True, exist_ok=True)
        probe = default_data / ".smitharness_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        writable = True
    except OSError:
        writable = False
    if writable:
        return env, None
    tmp = tempfile.TemporaryDirectory(prefix="sh-godot-home-")
    # Symlink host export_templates (read-only) so sandboxed web exports need zero template copying
    host_tpls = default_data / "export_templates"
    if host_tpls.exists():
        if sys_name == "darwin":
            dst_parent = Path(tmp.name) / "Library" / "Application Support" / "Godot"
        else:
            dst_parent = Path(tmp.name) / "godot"
        dst_parent.mkdir(parents=True, exist_ok=True)
        try:
            (dst_parent / "export_templates").symlink_to(host_tpls)
        except OSError:
            pass
    env["HOME"] = tmp.name
    env["CFFIXED_USER_HOME"] = tmp.name
    env["XDG_DATA_HOME"] = tmp.name
    env["XDG_CONFIG_HOME"] = tmp.name
    return env, tmp


def verify_godot_project(godot_bin: str, repo_dir: Path, timeout_sec: int = 180) -> GodotVerifyResult:
    game_dir = repo_dir / "game"
    if not (game_dir / "project.godot").exists():
        return GodotVerifyResult(passed=False, import_ok=False, tests_ok=False, errors=["game/project.godot missing"])
    exe = _resolve_godot_bin(godot_bin)
    if not exe:
        return GodotVerifyResult(passed=False, import_ok=False, tests_ok=False, errors=[f"Godot binary not found: {godot_bin}"])

    errors: list[str] = []
    env, tmp_home = _godot_verify_env()
    try:
        # 1. Headless asset/resource import check
        imp = subprocess.run(
            [exe, "--headless", "--path", str(game_dir), "--import", "--quit"],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
        )
        imp_errs = _collect_godot_errors(imp.stdout + "\n" + imp.stderr)
        import_ok = imp.returncode == 0 and len(imp_errs) == 0
        errors.extend(imp_errs)

        # 2. Run game/tests/test_runner.tscn (loads autoloads) or fallback to run_tests.gd
        tests_ok = True
        test_details: dict[str, Any] = {}
        test_scene = game_dir / "tests" / "test_runner.tscn"
        test_script = game_dir / "tests" / "run_tests.gd"
        cmd: list[str] | None = None
        if test_scene.exists():
            cmd = [exe, "--headless", "--path", str(game_dir), "res://tests/test_runner.tscn"]
        elif test_script.exists():
            cmd = [exe, "--headless", "--path", str(game_dir), "--script", "res://tests/run_tests.gd"]

        if cmd is not None:
            tst = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                env=env,
            )
            tst_errs = _collect_godot_errors(tst.stdout + "\n" + tst.stderr)
            errors.extend(tst_errs)
            for line in tst.stdout.splitlines():
                if line.startswith("SMITHARNESS_TESTS_JSON:"):
                    try:
                        test_details = json.loads(line.split("SMITHARNESS_TESTS_JSON:", 1)[1].strip())
                    except json.JSONDecodeError:
                        pass
            tests_ok = tst.returncode == 0 and len(tst_errs) == 0 and bool(test_details.get("passed", True))
            if tst.returncode != 0 and not tst_errs:
                errors.append(f"Godot test runner exited {tst.returncode}")
    finally:
        if tmp_home is not None:
            tmp_home.cleanup()

    return GodotVerifyResult(
        passed=import_ok and tests_ok and len(errors) == 0,
        import_ok=import_ok,
        tests_ok=tests_ok,
        test_details=test_details,
        errors=errors,
    )


def export_godot_web(
    godot_bin: str,
    repo_dir: Path,
    out_dir: Path,
    *,
    preset_name: str = "Web",
    max_bundle_mb: float = 35.0,
    timeout_sec: int = 300,
) -> GodotExportResult:
    """Export Godot 4 3D project to WebGL (Compatibility) and package web-build.zip."""
    game_dir = repo_dir / "game"
    exe = _resolve_godot_bin(godot_bin)
    if not exe:
        return GodotExportResult(passed=False, errors=[f"Godot binary not found: {godot_bin}"])
    web_dir = out_dir / "web"
    web_dir.mkdir(parents=True, exist_ok=True)
    index_html = web_dir / "index.html"

    # Ensure resources are imported before export
    env, tmp_home = _godot_verify_env()
    try:
        subprocess.run(
            [exe, "--headless", "--path", str(game_dir), "--import", "--quit"],
            capture_output=True,
            text=True,
            timeout=180,
            env=env,
        )

        exp = subprocess.run(
            [exe, "--headless", "--path", str(game_dir), "--export-release", preset_name, str(index_html)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
        )
    finally:
        if tmp_home is not None:
            tmp_home.cleanup()
    errors = _collect_godot_errors(exp.stdout + "\n" + exp.stderr)
    if exp.returncode != 0:
        errors.append(f"Godot web export exited {exp.returncode}: {exp.stderr.strip()[:400]}")

    files = [p for p in web_dir.rglob("*") if p.is_file()]
    has_index = index_html.exists()
    has_wasm = any(p.suffix == ".wasm" for p in files)
    has_pck = any(p.suffix == ".pck" for p in files)
    if not has_index:
        errors.append("Exported Web build missing index.html")
    if not has_wasm:
        errors.append("Exported Web build missing .wasm binary")
    if not has_pck:
        errors.append("Exported Web build missing .pck data pack")

    zip_path = out_dir / "web-build.zip"
    if files:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for f in files:
                zf.write(f, arcname=f.relative_to(web_dir).as_posix())

    bundle_mb = (zip_path.stat().st_size / (1024 * 1024)) if zip_path.exists() else 0.0
    if bundle_mb > max_bundle_mb:
        errors.append(f"Web bundle size {bundle_mb:.2f} MB exceeds budget {max_bundle_mb:.1f} MB")

    return GodotExportResult(
        passed=exp.returncode == 0 and has_index and has_wasm and has_pck and bundle_mb <= max_bundle_mb and len(errors) == 0,
        zip_path=str(zip_path) if zip_path.exists() else "",
        web_dir=str(web_dir),
        bundle_mb=bundle_mb,
        file_count=len(files),
        errors=errors,
    )
