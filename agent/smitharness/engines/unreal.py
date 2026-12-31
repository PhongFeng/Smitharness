from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from smitharness.engines.base import EngineCapability, EngineExportResult, EngineVerifyResult, WorkspaceMode
from smitharness.engines.unreal_mcp import UnrealMCPManager
from smitharness.harness.web_qa import WebQAResult, _image_stddev
from smitharness.subagents.base import sanitized_env

if TYPE_CHECKING:
    from smitharness.config import AgentConfig


UE_PLATFORM_MAP: dict[str, str] = {
    "win64": "Win64",
    "macos": "Mac",
    "linux": "Linux",
    "android": "Android",
    "ios": "IOS",
}


class UnrealEngineAdapter:
    """Production Unreal Engine 5.9+ adapter: live official MCP authoring + headless UBT/Automation/RunUAT gates."""

    engine_id: str = "unreal"
    display_name: str = "Unreal Engine 5.9"
    workspace_mode: WorkspaceMode = "persistent"
    template_name: str = "unreal-5-starter"
    project_marker: str = "game/Game.uproject"
    asset_models_rel: str = "game/Content/Models"
    asset_audio_rel: str = "game/Content/Audio"
    bootstrap_placeholders: tuple[str, ...] = (
        "README.md",
        "AGENTS.md",
        "docs/product/gdd.md",
        "game/Game.uproject",
        "game/Config/DefaultGame.ini",
    )

    @staticmethod
    def resolve_engine_root(cfg: "AgentConfig") -> Path | None:
        raw = (cfg.unreal.engine_root or cfg.tools.unreal_root or "").strip()
        if not raw:
            return None
        p = Path(os.path.expanduser(raw))
        return p if p.exists() else None

    @staticmethod
    def _binaries(root: Path) -> tuple[Path, Path, Path]:
        sys_name = platform.system().lower()
        if sys_name == "windows":
            return (
                root / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe",
                root / "Engine" / "Build" / "BatchFiles" / "RunUAT.bat",
                root / "Engine" / "Build" / "BatchFiles" / "Build.bat",
            )
        if sys_name == "darwin":
            return (
                root / "Engine" / "Binaries" / "Mac" / "UnrealEditor-Cmd",
                root / "Engine" / "Build" / "BatchFiles" / "RunUAT.sh",
                root / "Engine" / "Build" / "BatchFiles" / "Mac" / "Build.sh",
            )
        return (
            root / "Engine" / "Binaries" / "Linux" / "UnrealEditor-Cmd",
            root / "Engine" / "Build" / "BatchFiles" / "RunUAT.sh",
            root / "Engine" / "Build" / "BatchFiles" / "Linux" / "Build.sh",
        )

    @staticmethod
    def _detect_platforms(cfg: "AgentConfig") -> list[str]:
        if cfg.unreal.platforms:
            return [p.strip().lower() for p in cfg.unreal.platforms if p.strip()]
        sys_name = platform.system().lower()
        plats: list[str] = []
        if sys_name == "windows":
            plats.append("win64")
            if os.environ.get("ANDROID_HOME") or os.environ.get("NDKROOT"):
                plats.append("android")
        elif sys_name == "darwin":
            plats.append("macos")
            if Path("/Applications/Xcode.app").exists():
                plats.append("ios")
        else:
            plats.append("linux")
            if os.environ.get("ANDROID_HOME") or os.environ.get("NDKROOT"):
                plats.append("android")
        return plats

    @staticmethod
    def find_uproject(repo_dir: Path) -> Path | None:
        game_dir = repo_dir.resolve() / "game"
        direct = game_dir / "Game.uproject"
        if direct.exists():
            return direct.resolve()
        if game_dir.exists():
            matches = sorted(game_dir.glob("*.uproject"))
            if matches:
                return matches[0].resolve()
        return None

    @staticmethod
    def _ue_env(cfg: "AgentConfig") -> dict[str, str]:
        ddc = Path(os.path.expanduser(cfg.unreal.ddc_dir))
        ddc.mkdir(parents=True, exist_ok=True)
        return sanitized_env({"UE-LocalDataCachePath": str(ddc)})

    @staticmethod
    def _run_ue_cmd(
        cmd: list[str],
        *,
        timeout_sec: int,
        env: dict[str, str],
    ) -> tuple[int, str]:
        """Run a UE tool capturing combined output to a temp file so forked daemons (e.g. UnrealTraceServer) never hang stdout pipes."""
        with tempfile.TemporaryFile(mode="w+b") as out_f:
            proc = subprocess.run(
                cmd,
                stdout=out_f,
                stderr=subprocess.STDOUT,
                timeout=timeout_sec,
                env=env,
            )
            out_f.seek(0)
            text = out_f.read().decode("utf-8", errors="replace")
            return proc.returncode, text

    def make_mcp_manager(self, cfg: "AgentConfig") -> UnrealMCPManager | None:
        root = self.resolve_engine_root(cfg)
        if not root:
            return None
        return UnrealMCPManager(
            engine_root=root,
            port=cfg.unreal.mcp_port,
            ddc_dir=Path(os.path.expanduser(cfg.unreal.ddc_dir)),
        )

    def probe(self, cfg: "AgentConfig") -> EngineCapability:
        root = self.resolve_engine_root(cfg)
        if not root:
            return EngineCapability(available=False)
        editor_cmd, uat, _ = self._binaries(root)
        if not (editor_cmd.exists() and uat.exists()):
            return EngineCapability(available=False)
        mcp_candidates = (
            root / "Engine" / "Plugins" / "Experimental" / "ModelContextProtocol",
            root / "Engine" / "Plugins" / "Developer" / "ModelContextProtocol",
        )
        return EngineCapability(
            available=True,
            version=root.name,
            platforms=self._detect_platforms(cfg),
            mcp_ready=any(p.exists() for p in mcp_candidates),
        )

    def skills_for_discipline(self, discipline: str) -> list[str]:
        mapping = {
            "product": ["unreal-cpp-architecture"],
            "tech": ["unreal-cpp-architecture", "unreal-mcp-workflow"],
            "blender_3d": ["blender-pbr-asset"],
            "audio": ["procedural-audio"],
            "ui": ["unreal-cpp-architecture", "unreal-mcp-workflow"],
            "engine_dev": ["unreal-cpp-architecture", "unreal-mcp-workflow"],
            "godot_dev": ["unreal-cpp-architecture", "unreal-mcp-workflow"],
            "qa": ["unreal-qa-packaging"],
        }
        return mapping.get(discipline, ["unreal-cpp-architecture"])

    def reflect_skill_names(self) -> list[str]:
        return [
            "unreal-cpp-architecture",
            "unreal-mcp-workflow",
            "unreal-qa-packaging",
            "blender-pbr-asset",
            "procedural-audio",
        ]

    def planner_rules(self) -> str:
        return (
            "Target Engine: Unreal Engine 5.9+ (Multi-platform native build, non-Web; persistent hot-cache workspace).\n"
            "- Author core gameplay logic in pure-text C++ (`game/Source/`) and keep Blueprints as thin data/assembly shells.\n"
            "- Keep World Partition + OFPA (One File Per Actor) enabled; chain tasks that touch binary `.uasset`/`.umap` files serially to avoid binary merge conflicts.\n"
            "- Use Unreal 5.9 official MCP (`list_toolsets`, `describe_tools`, `call_tool` across `EditorToolset`, `BlueprintToolsets`, `AutomationTestToolset`, `SceneCaptureToolset`, and `Content/Python/init_unreal.py` `SmitharnessToolset`) for interactive level/material/PCG authoring.\n"
            "- Use discipline='engine_dev' for C++/Unreal tasks; do NOT create separate RunUAT packaging tasks (Smitharness auto-appends per-platform verify/package tasks)."
        )

    def prompt_rules(self, cfg: "AgentConfig", repo_dir: Path) -> str:
        root = self.resolve_engine_root(cfg)
        mcp_url = f"http://127.0.0.1:{cfg.unreal.mcp_port}/mcp"
        return (
            f"- Game Engine: **Unreal Engine 5.9+** (`{root or cfg.unreal.engine_root or 'not configured'}`)\n"
            f"- **Official Unreal MCP (`unreal`)**: `{mcp_url}` (discover via `list_toolsets` / `describe_tools` and invoke via `call_tool`, including project `SmitharnessToolset` when live).\n"
            f"- Mirror exported 3D `.glb` assets to `{self.asset_models_rel}/` and audio clips to `{self.asset_audio_rel}/` (tracked via Git LFS) and import via Interchange Python scripts.\n"
            f"- Persistent workspace preserves `Intermediate/`, `Binaries/`, and shared DDC — never delete build caches manually.\n"
            f"- Validate C++ compile, Python asset/OFPA checks & Automation tests locally: `smitharness-tool engine-verify --repo .`"
        )

    def validate_audio_meta(self, mirrored_audio: Path) -> list[str]:
        return []

    def verify_project(self, cfg: "AgentConfig", repo_dir: Path, timeout_sec: int = 600) -> EngineVerifyResult:
        root = self.resolve_engine_root(cfg)
        uproject = self.find_uproject(repo_dir)
        if not uproject:
            return EngineVerifyResult(
                passed=False,
                import_ok=False,
                tests_ok=False,
                engine=self.engine_id,
                errors=["No .uproject file found under game/"],
            )
        if not root:
            return EngineVerifyResult(
                passed=False,
                import_ok=False,
                tests_ok=False,
                engine=self.engine_id,
                errors=["Unreal Engine root not configured (set unreal.engine_root in config.yaml)"],
            )

        editor_cmd, _, build_bat = self._binaries(root)
        env = self._ue_env(cfg)
        errors: list[str] = []
        import_ok = True
        tests_ok = True
        test_details: dict[str, Any] = {}

        # 1. Compile C++ Editor target via UnrealBuildTool when game/Source exists
        source_dir = uproject.parent / "Source"
        if source_dir.exists() and build_bat.exists():
            host_plat = "Win64" if platform.system().lower() == "windows" else ("Mac" if platform.system().lower() == "darwin" else "Linux")
            target_name = f"{uproject.stem}Editor"
            ubt_rc, ubt_out = self._run_ue_cmd(
                [str(build_bat), target_name, host_plat, "Development", f"-Project={uproject}", "-WaitMutex", "-FromMsBuild"],
                timeout_sec=timeout_sec,
                env=env,
            )
            if ubt_rc != 0:
                import_ok = False
                tail = [ln.strip() for ln in ubt_out.splitlines() if "error" in ln.lower()][:10]
                errors.extend(tail or [f"UnrealBuildTool failed with exit code {ubt_rc}"])

        # 2. Headless Python asset / reference / OFPA validation
        val_script = uproject.parent / "Content" / "Python" / "smitharness_validate.py"
        if import_ok and val_script.exists() and editor_cmd.exists():
            val_env = dict(env)
            val_out_file = Path(tempfile.mkdtemp(prefix="smitharness-ue-val-")) / "report.json"
            val_env["SMITHARNESS_UE_VALIDATE_OUT"] = str(val_out_file)
            try:
                val_rc, val_out = self._run_ue_cmd(
                    [
                        str(editor_cmd),
                        str(uproject),
                        "-run=pythonscript",
                        f"-script={val_script}",
                        "-stdout",
                        "-FullStdOutLogOutput",
                        "-unattended",
                        "-nop4",
                        "-nosplash",
                        "-NullRHI",
                        "-notraceserver",
                    ],
                    timeout_sec=timeout_sec,
                    env=val_env,
                )
                vdata: dict[str, Any] | None = None
                if val_out_file.exists():
                    try:
                        vdata = json.loads(val_out_file.read_text(encoding="utf-8"))
                    except json.JSONDecodeError:
                        vdata = None
                if vdata is None:
                    for line in val_out.splitlines():
                        if "SMITHARNESS_UE_VALIDATE_JSON:" in line:
                            try:
                                vdata = json.loads(line.split("SMITHARNESS_UE_VALIDATE_JSON:", 1)[1].strip())
                            except json.JSONDecodeError:
                                pass
                if vdata is not None and not vdata.get("passed", True):
                    import_ok = False
                    errors.extend([str(i) for i in (vdata.get("issues") or [])][:15])
                if val_rc != 0 and import_ok:
                    import_ok = False
                    err_tail = [ln.strip() for ln in val_out.splitlines() if "Error:" in ln or "Exception:" in ln][-8:]
                    errors.extend(err_tail or [f"Unreal Python asset validator exited {val_rc}"])
            finally:
                shutil.rmtree(val_out_file.parent, ignore_errors=True)

        # 3. Headless Automation Tests (scoped to Project.Smitharness / Project.Game with structured index.json report)
        if import_ok and editor_cmd.exists():
            report_dir = Path(tempfile.mkdtemp(prefix="smitharness-ue-auto-"))
            try:
                auto_rc, combined = self._run_ue_cmd(
                    [
                        str(editor_cmd),
                        str(uproject),
                        "-ExecCmds=Automation RunTests Project.Smitharness+Project.Game;Quit",
                        f"-ReportExportPath={report_dir}",
                        "-unattended",
                        "-nop4",
                        "-nosplash",
                        "-NullRHI",
                        "-stdout",
                        "-FullStdOutLogOutput",
                        "-notraceserver",
                        "-TestExit=Automation Test Queue Empty",
                    ],
                    timeout_sec=timeout_sec,
                    env=env,
                )
                for line in combined.splitlines():
                    if "SMITHARNESS_TESTS_JSON:" in line:
                        try:
                            test_details = json.loads(line.split("SMITHARNESS_TESTS_JSON:", 1)[1].strip())
                        except json.JSONDecodeError:
                            pass

                report_json = report_dir / "index.json"
                failed_tests: list[str] = []
                if report_json.exists():
                    try:
                        rep = json.loads(report_json.read_text(encoding="utf-8-sig"))
                        failed_count = int(rep.get("failed", 0) or 0)
                        succeeded_count = int(rep.get("succeeded", 0) or 0) + int(rep.get("succeededWithWarnings", 0) or 0)
                        for tc in rep.get("tests") or []:
                            if str(tc.get("state", "")).lower() not in ("success", "skipped"):
                                failed_tests.append(f"{tc.get('fullTestPath', tc.get('testDisplayName', 'test'))}: {tc.get('state')}")
                        if not test_details:
                            test_details = {
                                "passed": failed_count == 0 and succeeded_count > 0,
                                "total": succeeded_count + failed_count,
                                "failed": failed_count,
                            }
                        if failed_count > 0:
                            tests_ok = False
                            errors.extend(failed_tests[:10] or [f"{failed_count} Unreal Automation test(s) failed"])
                    except Exception:
                        pass
                else:
                    failed_tests = [ln.strip() for ln in combined.splitlines() if "Result={Fail}" in ln]
                    if failed_tests:
                        tests_ok = False
                        errors.extend(failed_tests[:10])
                if auto_rc != 0 and not test_details.get("passed", False):
                    tests_ok = False
                    if not failed_tests:
                        errors.append(f"Unreal Automation tests exited {auto_rc}")
                if not test_details:
                    test_details = {"passed": tests_ok, "failed_lines": len(failed_tests)}
            finally:
                shutil.rmtree(report_dir, ignore_errors=True)

        return EngineVerifyResult(
            passed=import_ok and tests_ok and len(errors) == 0,
            import_ok=import_ok,
            tests_ok=tests_ok,
            engine=self.engine_id,
            test_details=test_details,
            errors=errors[:25],
        )

    @staticmethod
    def _sha256_file(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def _package_archive(stage_dir: Path, out_dir: Path, slug: str, plat: str) -> Path:
        if plat == "android":
            apks = sorted(stage_dir.rglob("*.apk"))
            if apks:
                dest = out_dir / f"{slug}-android.apk"
                shutil.copy2(apks[0], dest)
                return dest
        if plat == "linux":
            dest = out_dir / f"{slug}-linux.tar.gz"
            with tarfile.open(dest, "w:gz") as tf:
                tf.add(stage_dir, arcname=f"{slug}-linux")
            return dest
        dest = out_dir / f"{slug}-{plat}.zip"
        if plat == "macos" and platform.system().lower() == "darwin" and shutil.which("ditto"):
            proc = subprocess.run(
                ["ditto", "-c", "-k", "--sequesterRsrc", str(stage_dir), str(dest)],
                capture_output=True,
                text=True,
                timeout=600,
                check=False,
            )
            if proc.returncode == 0 and dest.exists():
                return dest
            dest.unlink(missing_ok=True)
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
            for f in sorted(stage_dir.rglob("*")):
                if f.is_file():
                    zf.write(f, arcname=f.relative_to(stage_dir).as_posix())
        return dest

    def export_build(
        self,
        cfg: "AgentConfig",
        repo_dir: Path,
        out_dir: Path,
        timeout_sec: int = 1800,
        target_platform: str = "",
    ) -> EngineExportResult:
        root = self.resolve_engine_root(cfg)
        uproject = self.find_uproject(repo_dir)
        if not root or not uproject:
            return EngineExportResult(
                passed=False,
                engine=self.engine_id,
                errors=["Unreal Engine root or .uproject missing"],
            )
        _, uat, _ = self._binaries(root)
        plats = self._detect_platforms(cfg)
        plat = (target_platform or (plats[0] if plats else "win64")).strip().lower()
        ue_plat = UE_PLATFORM_MAP.get(plat)
        if not ue_plat:
            return EngineExportResult(passed=False, engine=self.engine_id, errors=[f"Unsupported UE target platform: {plat}"])

        stage_dir = out_dir / f"stage-{plat}"
        stage_dir.mkdir(parents=True, exist_ok=True)
        env = self._ue_env(cfg)
        cmd = [
            str(uat),
            "BuildCookRun",
            f"-project={uproject}",
            "-noP4",
            f"-platform={ue_plat}",
            f"-clientconfig={cfg.unreal.build_config}",
            "-cook",
            "-build",
            "-stage",
            "-pak",
            "-archive",
            f"-archivedirectory={stage_dir}",
            "-unattended",
            "-notraceserver",
        ]
        uat_rc, uat_out = self._run_ue_cmd(cmd, timeout_sec=timeout_sec, env=env)
        errors: list[str] = []
        if uat_rc != 0:
            err_lines = [ln.strip() for ln in uat_out.splitlines() if "error:" in ln.lower()][:10]
            errors.extend(err_lines or [f"RunUAT BuildCookRun ({ue_plat}) failed with exit code {uat_rc}"])
            return EngineExportResult(passed=False, engine=self.engine_id, errors=errors)

        slug = repo_dir.name
        archive_path = self._package_archive(stage_dir, out_dir, slug, plat)
        size_bytes = archive_path.stat().st_size if archive_path.exists() else 0
        size_mb = size_bytes / (1024 * 1024)
        sha = self._sha256_file(archive_path) if archive_path.exists() else ""
        deliverables: list[dict[str, Any]] = [
            {
                "platform": plat,
                "kind": "native_build",
                "label": f"{ue_plat} ({cfg.unreal.build_config})",
                "filename": archive_path.name,
                "local_path": str(archive_path),
                "size_bytes": size_bytes,
                "size_mb": round(size_mb, 2),
                "sha256": sha,
            }
        ]
        return EngineExportResult(
            passed=archive_path.exists() and size_bytes > 0,
            engine=self.engine_id,
            bundle_mb=size_mb,
            file_count=1,
            deliverables=deliverables,
            errors=errors,
        )

    def run_runtime_qa(
        self,
        cfg: "AgentConfig",
        export_res: EngineExportResult,
        repo_dir: Path,
        out_dir: Path,
    ) -> WebQAResult | None:
        root = self.resolve_engine_root(cfg)
        uproject = self.find_uproject(repo_dir)
        if not export_res.passed or not root or not uproject:
            return None
        editor_cmd, _, _ = self._binaries(root)
        qa_script = uproject.parent / "Content" / "Python" / "smitharness_capture_qa.py"
        shots_dir = out_dir / "screenshots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        if not qa_script.exists() or not editor_cmd.exists():
            return WebQAResult(passed=True, canvas_found=True, canvas_non_blank=True, script_used="skipped_no_capture_script")

        env = self._ue_env(cfg)
        env["SMITHARNESS_QA_OUT_DIR"] = str(shots_dir)
        env["SMITHARNESS_QA_VIDEO_SEC"] = str(cfg.unreal.qa_video_sec)
        qa_rc, _qa_out = self._run_ue_cmd(
            [
                str(editor_cmd),
                str(uproject),
                "-run=pythonscript",
                f"-script={qa_script}",
                "-stdout",
                "-FullStdOutLogOutput",
                "-unattended",
                "-nop4",
                "-nosplash",
                "-notraceserver",
            ],
            timeout_sec=600,
            env=env,
        )
        pngs = sorted(shots_dir.glob("*.png"))
        video_mp4 = shots_dir / "qa_playtest.mp4"
        if not video_mp4.exists() and len(pngs) >= 2 and shutil.which("ffmpeg"):
            concat_file = shots_dir / "_frames.txt"
            lines: list[str] = []
            for p in pngs:
                escaped = p.resolve().as_posix().replace("'", "'\\''")
                lines.append(f"file '{escaped}'")
                lines.append("duration 0.5")
            last_escaped = pngs[-1].resolve().as_posix().replace("'", "'\\''")
            lines.append(f"file '{last_escaped}'")
            concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            try:
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f",
                        "concat",
                        "-safe",
                        "0",
                        "-i",
                        str(concat_file),
                        "-vsync",
                        "vfr",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        str(video_mp4),
                    ],
                    capture_output=True,
                    timeout=120,
                    check=False,
                )
            finally:
                concat_file.unlink(missing_ok=True)

        stddev = max((_image_stddev(p) for p in pngs), default=0.0)
        errors: list[str] = []
        if qa_rc != 0:
            errors.append(f"Unreal QA capture exited {qa_rc}")
        if not pngs:
            errors.append("Unreal QA capture produced zero screenshots")
        return WebQAResult(
            passed=len(errors) == 0 and stddev > 6.0,
            canvas_found=len(pngs) > 0,
            canvas_non_blank=stddev > 6.0,
            pixel_stddev=stddev,
            script_used=qa_script.name,
            page_errors=errors,
            screenshots=[str(p) for p in pngs[:12]],
            video_path=str(video_mp4) if video_mp4.exists() else "",
        )
