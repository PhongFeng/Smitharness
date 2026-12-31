from __future__ import annotations

import json
import math
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from smitharness.config import AgentConfig, BrainConfig, GitHubConfig, MediaConfig, ToolsConfig
from smitharness.evolution.critic import parse_aesthetic_review
from smitharness.evolution.scorecard import compute_scorecard
from smitharness.evolution.skills import SkillManager
from smitharness.harness.audio_dsp import verify_audio_directory, verify_audio_file, verify_wav_file
from smitharness.harness.blender_pbr import verify_art_directory, verify_glb_file
from smitharness.harness.godot_3d import GodotExportResult, GodotVerifyResult
from smitharness.harness.media_lock import acquire_media_lock, probe_media_engines
from smitharness.harness.motion_retarget import search_motion_library
from smitharness.harness.web_qa import WebQAResult, image_mean_abs_diff
from smitharness.kernel.brain import extract_json_object
from smitharness.kernel.loop import SmitharnessAgent
from smitharness.subagents import AntigravityAdapter, ClaudeCodeAdapter, QoderCNAdapter
from smitharness.subagents.base import AgentRunResult, AgentStatus, EventCallback


def _write_synthetic_glb(
    path: Path,
    *,
    include_uv: bool = True,
    include_pbr: bool = True,
    include_skin: bool = False,
    include_skin_attrs: bool = True,
) -> None:
    attrs: dict[str, int] = {"POSITION": 0}
    if include_uv:
        attrs["TEXCOORD_0"] = 1
    if include_skin and include_skin_attrs:
        attrs["JOINTS_0"] = 3
        attrs["WEIGHTS_0"] = 4
    gltf: dict[str, Any] = {
        "asset": {"version": "2.0"},
        "accessors": [
            {"componentType": 5126, "count": 3, "type": "VEC3", "min": [0.0, 0.0, 0.0], "max": [1.0, 2.0, 1.0]},
            {"componentType": 5126, "count": 3, "type": "VEC2"},
            {"componentType": 5123, "count": 3, "type": "SCALAR"},
            {"componentType": 5121, "count": 3, "type": "VEC4"},
            {"componentType": 5126, "count": 3, "type": "VEC4"},
        ],
        "meshes": [{"name": "Cube", "primitives": [{"attributes": attrs, "indices": 2, "mode": 4}]}],
        "materials": [{"name": "Mat", "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.8, 0.7, 1.0]}}] if include_pbr else [{"name": "NoPBR"}],
        "animations": [{"name": "Spin"}],
    }
    if include_skin:
        gltf["skins"] = [{"joints": [0]}]
    jbytes = json.dumps(gltf).encode("utf-8")
    pad = (4 - (len(jbytes) % 4)) % 4
    jbytes += b" " * pad
    total_len = 12 + 8 + len(jbytes)
    blob = struct.pack("<4sIIII", b"glTF", 2, total_len, len(jbytes), 0x4E4F534A) + jbytes
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)


def _write_wav(path: Path, amplitude: float, duration_sec: float = 0.25, sr: int = 44100) -> None:
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False)
    sig = np.clip(amplitude * np.sin(2.0 * math.pi * 440.0 * t), -1.0, 1.0)
    pcm = (sig * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


class FakeAdapter:
    def __init__(self, agent_id: str = "codex") -> None:
        self.agent_id = agent_id
        self.display_name = f"Fake {agent_id}"

    def probe(self) -> AgentStatus:
        return AgentStatus(installed=True, account="available", version="fake-1.0")

    def run(
        self,
        cwd: Path,
        prompt: str,
        *,
        read_only: bool = False,
        timeout_sec: int = 3600,
        emit: EventCallback | None = None,
    ) -> AgentRunResult:
        if emit:
            emit("agent", f"fake {self.agent_id} invoked (read_only={read_only})")
        if read_only and "Milestone Plan" in prompt:
            plan = {
                "summary": "Build glowing 3D crystal collectible prototype",
                "tasks": [
                    {
                        "key": "crystal-3d",
                        "title": "Create glowing PBR crystal GLB",
                        "kind": "execute",
                        "discipline": "blender_3d",
                        "agent": "codex",
                        "instructions": "Export art/exports/crystal.glb",
                        "acceptance_criteria": ["Valid PBR GLB"],
                        "depends_on": [],
                    },
                    {
                        "key": "pickup-sfx",
                        "title": "Synthesize crystal pickup WAV",
                        "kind": "execute",
                        "discipline": "audio",
                        "agent": "qoder-cn",
                        "instructions": "Export audio/exports/pickup.wav",
                        "acceptance_criteria": ["Zero clipping WAV"],
                        "depends_on": [],
                    },
                ],
            }
            return AgentRunResult(exit_code=0, final_text=f"```json\n{json.dumps(plan)}\n```", duration_ms=10, tool_calls=1)

        if read_only and "reflection and continuous evolution" in prompt:
            refl = {
                "memory_md": "# Project Memory\n- Crystal collectible uses PBR emission.\n- Pickup SFX peaked at -4 dBFS.",
                "lessons": [
                    {
                        "discipline": "blender_3d",
                        "agent": "codex",
                        "symptom": "Initial crystal pivot was centered instead of grounded",
                        "root_cause": "Origin not shifted to Z=0",
                        "resolution": "Offset mesh vertices by +height/2 before export",
                        "check_rule": "Verify bounding box min Z >= 0",
                    }
                ],
                "skill_proposals": [
                    {
                        "skill_name": "blender-pbr-asset",
                        "rationale": "Prevent floating or sunken 3D props on Godot ground planes",
                        "diff_patch": "- Always check and verify mesh origin sits cleanly at Z=0 before exporting GLB.",
                    }
                ],
            }
            return AgentRunResult(exit_code=0, final_text=f"```json\n{json.dumps(refl)}\n```", duration_ms=12, tool_calls=1)

        # Write real valid artifacts in worktree for execute tasks (synced to game/assets/)
        if "Discipline: blender_3d" in prompt:
            _write_synthetic_glb(cwd / "art/exports/crystal.glb", include_uv=True, include_pbr=True)
            _write_synthetic_glb(cwd / "game/assets/models/crystal.glb", include_uv=True, include_pbr=True)
            return AgentRunResult(exit_code=0, final_text="Exported crystal.glb", duration_ms=20, tool_calls=2)

        if "Discipline: audio" in prompt:
            _write_wav(cwd / "audio/exports/pickup.wav", amplitude=0.6)
            _write_wav(cwd / "game/assets/audio/pickup.wav", amplitude=0.6)
            return AgentRunResult(exit_code=0, final_text="Exported pickup.wav", duration_ms=15, tool_calls=2)

        return AgentRunResult(exit_code=0, final_text="ok", duration_ms=5)


def test_glb_pbr_validator(tmp_path: Path) -> None:
    good = tmp_path / "good.glb"
    _write_synthetic_glb(good, include_uv=True, include_pbr=True)
    res_good = verify_glb_file(good)
    assert res_good.passed, res_good.issues
    assert res_good.triangles == 1
    assert res_good.animations == ["Spin"]

    bad = tmp_path / "bad.glb"
    _write_synthetic_glb(bad, include_uv=False, include_pbr=False)
    res_bad = verify_glb_file(bad)
    assert not res_bad.passed
    assert any("UV" in i for i in res_bad.issues)
    assert any("PBR" in i for i in res_bad.issues)

    rig_ok = tmp_path / "rig_ok.glb"
    _write_synthetic_glb(rig_ok, include_skin=True, include_skin_attrs=True)
    res_rig_ok = verify_glb_file(rig_ok)
    assert res_rig_ok.passed and res_rig_ok.has_skinning

    rig_broken = tmp_path / "rig_broken.glb"
    _write_synthetic_glb(rig_broken, include_skin=True, include_skin_attrs=False)
    res_rig_broken = verify_glb_file(rig_broken)
    assert not res_rig_broken.passed
    assert any("JOINTS_0" in i for i in res_rig_broken.issues)


def test_asset_and_audio_game_sync_gate(tmp_path: Path) -> None:
    (tmp_path / "game").mkdir(parents=True)
    (tmp_path / "game" / "project.godot").write_text("config_version=5\n", encoding="utf-8")

    _write_synthetic_glb(tmp_path / "art/exports/hero.glb")
    art_unsynced = verify_art_directory(tmp_path, render_previews=False)
    assert len(art_unsynced) == 1 and not art_unsynced[0].passed
    assert art_unsynced[0].game_synced is False

    _write_synthetic_glb(tmp_path / "game/assets/models/hero.glb")
    art_synced = verify_art_directory(tmp_path, render_previews=False)
    assert len(art_synced) == 1 and art_synced[0].passed and art_synced[0].game_synced is True

    _write_wav(tmp_path / "audio/exports/horn.wav", amplitude=0.5)
    aud_unsynced = verify_audio_directory(tmp_path)
    assert len(aud_unsynced) == 1 and not aud_unsynced[0].passed and aud_unsynced[0].game_synced is False

    _write_wav(tmp_path / "game/assets/audio/horn.wav", amplitude=0.5)
    aud_synced = verify_audio_directory(tmp_path)
    assert len(aud_synced) == 1 and aud_synced[0].passed and aud_synced[0].game_synced is True


def test_image_frame_diff_helper(tmp_path: Path) -> None:
    from PIL import Image

    img1 = tmp_path / "a.png"
    img2 = tmp_path / "b.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(img1)
    Image.new("RGB", (64, 64), (10, 20, 30)).save(img2)
    assert image_mean_abs_diff(img1, img2) == 0.0
    Image.new("RGB", (64, 64), (110, 120, 130)).save(img2)
    assert image_mean_abs_diff(img1, img2) == 100.0


def test_sanitized_env_strips_secrets_and_propagates_system_proxy(monkeypatch: Any) -> None:
    import urllib.request
    from smitharness.subagents.base import sanitized_env

    monkeypatch.setenv("SMITHARNESS_NODE_TOKEN", "super-secret")
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"http": "http://127.0.0.1:1082", "https": "http://127.0.0.1:1082"})

    env = sanitized_env()
    assert "SMITHARNESS_NODE_TOKEN" not in env
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:1082"
    assert "localhost" in env["NO_PROXY"] and "127.0.0.1" in env["NO_PROXY"]


def test_wav_dsp_validator(tmp_path: Path) -> None:
    good = tmp_path / "good.wav"
    _write_wav(good, amplitude=0.55)
    r_good = verify_wav_file(good)
    assert r_good.passed, r_good.issues

    clipped = tmp_path / "clipped.wav"
    _write_wav(clipped, amplitude=1.0)
    r_clip = verify_wav_file(clipped)
    assert not r_clip.passed
    assert any("clipping" in i for i in r_clip.issues)

    silent = tmp_path / "silent.wav"
    _write_wav(silent, amplitude=0.0001)
    r_sil = verify_wav_file(silent)
    assert not r_sil.passed
    assert any("silent" in i for i in r_sil.issues)


def test_extract_json_object() -> None:
    obj = extract_json_object('Here is the plan:\n```json\n{"a": 1, "b": [2, 3]}\n```\nDone.')
    assert obj == {"a": 1, "b": [2, 3]}


def test_skill_manager_apply_and_rollback(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    mgr = SkillManager(repo_root / "skills", tmp_path / "knowledge")
    game_repo = tmp_path / "game"
    game_repo.mkdir()

    ver1, txt1 = mgr.current_text("blender-pbr-asset", game_repo)
    assert ver1 == 1 and "Blender" in txt1

    smoke = mgr.evaluate_proposal_smoke("blender-pbr-asset", "- Must verify Z=0 origin before GLB export.")
    assert smoke["smoke_passed"] is True

    mgr.apply_project_skill_update(game_repo, "blender-pbr-asset", 2, "- Always verify Z=0 origin.", "evo_1")
    ver2, txt2 = mgr.current_text("blender-pbr-asset", game_repo)
    assert ver2 == 2 and "Always verify Z=0 origin" in txt2

    assert mgr.rollback_project_skill(game_repo, "blender-pbr-asset", 1)
    ver_rb, txt_rb = mgr.current_text("blender-pbr-asset", game_repo)
    assert ver_rb == 1 and "Always verify Z=0 origin" not in txt_rb


def test_scorecard_computation() -> None:
    sc = compute_scorecard(
        godot=GodotVerifyResult(passed=True, import_ok=True, tests_ok=True),
        export=GodotExportResult(passed=True, zip_path="web-build.zip", bundle_mb=12.4, file_count=5),
        web_qa=WebQAResult(passed=True, load_time_ms=2100, canvas_found=True, canvas_non_blank=True, pixel_stddev=28.5),
        art_checks=[],
        audio_checks=[],
    )
    assert sc.passed is True
    assert sc.overall_score == 100.0


def test_scorecard_v2_aesthetic_critic_and_media_helpers(tmp_path: Path) -> None:
    review = parse_aesthetic_review(
        {
            "summary": "Crisp coastal lighting and fluid running stride.",
            "dimensions": {
                "visual_world": {"score": 22, "max": 25, "notes": "Rich PBR textures"},
                "character_motion": {"score": 21, "max": 25, "notes": "Natural arm swing"},
                "audio_quality": {"score": 23, "max": 25, "notes": "Warm AI BGM"},
                "ui_clarity": {"score": 22, "max": 25, "notes": "Clean HUD"},
            },
            "defects": [{"discipline": "ui", "severity": "low", "asset": "title", "issue": "minor margin"}],
        }
    )
    assert review.enabled and review.passed and review.overall_score == 88.0
    sc = compute_scorecard(
        godot=GodotVerifyResult(passed=True, import_ok=True, tests_ok=True),
        export=GodotExportResult(passed=True, zip_path="web-build.zip", bundle_mb=12.0, file_count=5),
        web_qa=WebQAResult(passed=True, load_time_ms=1900, canvas_found=True, canvas_non_blank=True, pixel_stddev=34.0),
        art_checks=[],
        audio_checks=[],
        aesthetic_review=review,
    )
    d = sc.to_dict()
    assert d["aesthetic_review"]["overall_score"] == 88.0

    # Audio spectrogram preview + dynamic range metrics
    wav_path = tmp_path / "audio/exports/test_tone.wav"
    _write_wav(wav_path, amplitude=0.5, duration_sec=0.5)
    spec_png = tmp_path / "audio/previews/test_tone.png"
    res = verify_audio_file(wav_path, preview_out=spec_png)
    assert res.passed and spec_png.exists() and res.spectral_centroid_hz > 200.0

    # Audio .import loop-mode gate rejects looping one-shot SFX WAVs
    imp_repo = tmp_path / "imp_repo"
    (imp_repo / "game").mkdir(parents=True)
    (imp_repo / "game/project.godot").write_text("config_version=5\n", encoding="utf-8")
    _write_wav(imp_repo / "audio/exports/sfx_click.wav", amplitude=0.4, duration_sec=0.3)
    _write_wav(imp_repo / "game/assets/audio/sfx_click.wav", amplitude=0.4, duration_sec=0.3)
    (imp_repo / "game/assets/audio/sfx_click.wav.import").write_text("[params]\nedit/loop_mode=2\n", encoding="utf-8")
    bad_loop = verify_audio_directory(imp_repo, render_previews=False)
    assert len(bad_loop) == 1 and not bad_loop[0].passed and any("looping enabled" in x for x in bad_loop[0].issues)
    (imp_repo / "game/assets/audio/sfx_click.wav.import").write_text("[params]\nedit/loop_mode=1\n", encoding="utf-8")
    good_loop = verify_audio_directory(imp_repo, render_previews=False)
    assert len(good_loop) == 1 and good_loop[0].passed

    # Media lock & motion search
    lock_file = tmp_path / "media.lock"
    with acquire_media_lock(lock_file):
        assert lock_file.exists()

    lib = tmp_path / "motion_lib"
    lib.mkdir()
    (lib / "index.json").write_text(
        json.dumps({"clips": [{"id": "run_sprint", "title": "Athletic Sprint", "tags": ["run", "sprint"], "file": "run_sprint.bvh"}]}),
        encoding="utf-8",
    )
    hits = search_motion_library(lib, "sprint")
    assert len(hits) == 1 and hits[0]["id"] == "run_sprint"

    cfg = AgentConfig(state_dir=str(tmp_path), media=MediaConfig(motion_library_dir=str(lib)))
    engines = probe_media_engines(cfg)
    assert engines["motion_library"] is True


def test_full_mock_agent_lifecycle_with_git_merge_queue(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    bare_remote = tmp_path / "remote-crystal-quest.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(bare_remote)], check=True, capture_output=True)

    cfg = AgentConfig(
        state_dir=str(tmp_path / "state"),
        repo_root=str(repo_root),
        brain=BrainConfig(provider="cli", default_cli_agent="codex"),
        tools=ToolsConfig(godot="/nonexistent/godot", blender="/nonexistent/blender", chrome="/nonexistent/chrome"),
        github=GitHubConfig(owner="TestOwner"),
    )
    adapters = {"codex": FakeAdapter("codex"), "qoder-cn": FakeAdapter("qoder-cn")}
    agent = SmitharnessAgent(cfg, client=None, adapters=adapters)

    project = {
        "id": "proj_1",
        "slug": "crystal-quest",
        "name": "Crystal Quest 3D",
        "description": "Collect glowing crystals in a 3D arena.",
        "repo_url": str(bare_remote),
        "default_branch": "main",
        "phase": "prototype",
        "auto_create_repo": False,
    }

    # 1. Bootstrap from Godot 3D starter template & push to remote
    boot_res = agent.execute_job({"run": {"id": "run_boot"}, "task": {"kind": "bootstrap", "title": "Bootstrap", "discipline": "tech", "agent": "codex", "instructions": ""}, "project": project})
    assert boot_res["status"] == "succeeded"
    assert (cfg.projects_dir / "crystal-quest" / "game" / "project.godot").exists()

    # 2. Plan milestone
    plan_res = agent.execute_job({
        "run": {"id": "run_plan"},
        "task": {"kind": "plan", "title": "Plan M1", "discipline": "product", "agent": "codex", "instructions": "Add glowing crystal and pickup sfx"},
        "project": project,
        "milestone": {"title": "M1 Core Loop", "phase": "prototype", "goal": "Add glowing 3D crystal & pickup SFX"},
    })
    assert plan_res["status"] == "succeeded"
    assert len(plan_res["plan_draft"]["tasks"]) == 2

    # 3. Execute Blender 3D task (codex) -> PBR gate -> Merge Queue -> push remote
    art_res = agent.execute_job({
        "run": {"id": "run_art"},
        "task": {"kind": "execute", "title": "Create crystal GLB", "discipline": "blender_3d", "agent": "codex", "instructions": "Make crystal.glb"},
        "project": project,
    })
    assert art_res["status"] == "succeeded", art_res
    assert art_res["metrics"]["pushed"] is True
    assert (cfg.projects_dir / "crystal-quest" / "art/exports/crystal.glb").exists()

    # 4. Execute Audio task (qoder-cn) -> DSP gate -> Merge Queue -> push remote
    aud_res = agent.execute_job({
        "run": {"id": "run_aud"},
        "task": {"kind": "execute", "title": "Create pickup WAV", "discipline": "audio", "agent": "qoder-cn", "instructions": "Make pickup.wav"},
        "project": project,
    })
    assert aud_res["status"] == "succeeded", aud_res
    assert (cfg.projects_dir / "crystal-quest" / "audio/exports/pickup.wav").exists()

    # 5. Reflect -> distill memory.md, lessons.jsonl & skill proposal -> push remote
    refl_res = agent.execute_job({
        "run": {"id": "run_refl"},
        "task": {"kind": "reflect", "title": "Reflect M1", "discipline": "product", "agent": "codex", "instructions": "Rating 4/5: great glow, ground crystal pivot"},
        "project": project,
    })
    assert refl_res["status"] == "succeeded"
    assert len(refl_res["lessons"]) == 1
    assert len(refl_res["proposals"]) == 1
    assert "PBR emission" in (cfg.projects_dir / "crystal-quest" / ".smitharness/memory.md").read_text(encoding="utf-8")

    # Verify bare remote has accumulated all 4 commits cleanly on main
    log_out = subprocess.run(["git", "--git-dir", str(bare_remote), "rev-list", "--count", "main"], capture_output=True, text=True, check=True)
    assert int(log_out.stdout.strip()) == 4


def test_antigravity_adapter_probe_and_stream_json(tmp_path: Path, monkeypatch: Any) -> None:
    fake_exe = tmp_path / "agy"
    fake_exe.write_text("#!/bin/sh\n", encoding="utf-8")

    def fake_run(cmd: list[str], **kwargs: Any) -> Any:
        class _R:
            def __init__(self, rc: int, out: str) -> None:
                self.returncode = rc
                self.stdout = out
                self.stderr = ""

        if cmd[1:] == ["--version"]:
            return _R(0, "1.6.4\n")
        if cmd[1:] == ["login", "--status"]:
            return _R(0, "Signed in\n")
        if cmd[1:] == ["usage", "--json"]:
            return _R(
                0,
                json.dumps(
                    {
                        "status": "SUCCESS",
                        "command": {
                            "name": "usage",
                            "data": {
                                "groups": [
                                    {
                                        "name": "Gemini Models",
                                        "buckets": [
                                            {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.9894, "reset_time": "2026-12-30T16:04:47Z"},
                                            {"id": "gemini-5h", "window": "5h", "remaining_fraction": 1.0, "reset_time": "2026-12-25T10:49:20Z"},
                                        ],
                                    }
                                ]
                            },
                        },
                    }
                ),
            )
        return _R(1, "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ad = AntigravityAdapter(str(fake_exe))
    st = ad.probe()
    assert st.installed is True
    assert st.version == "1.6.4"
    assert st.account == "signed_in"
    assert st.quotas == []

    captured: dict[str, Any] = {}
    events: list[tuple[str, str]] = []

    def fake_streaming(cmd: list[str], *, cwd: Path, stdin_text: str, timeout_sec: int, parse_stdout_line: Any, emit: Any = None, env: Any = None) -> int:
        captured["cmd"] = cmd
        captured["stdin"] = stdin_text
        for line in (
            json.dumps({"event": "init", "conversation_id": "c1", "init": {"cwd": str(cwd)}}),
            json.dumps({"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "tool", "tool_name": "read_file", "tool_info": {"name": "read_file", "parameters": {"Path": "game/project.godot"}}}}),
            json.dumps({"event": "step_update", "step_update": {"step_index": 2, "state": "ACTIVE", "step_type": "agent_response", "text_delta": "PO"}}),
            json.dumps({"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", "step_type": "agent_response", "text_delta": "NG"}}),
            json.dumps({"event": "result", "result": {"conversation_id": "c1", "status": "SUCCESS", "response": "PONG\n"}}),
        ):
            parse_stdout_line(line)
        return 0

    monkeypatch.setattr("smitharness.subagents.antigravity.run_streaming_cli", fake_streaming)
    res = ad.run(tmp_path, "Reply with PONG", read_only=True, emit=lambda k, m: events.append((k, m)))
    assert res.exit_code == 0
    assert res.final_text == "PONG"
    assert res.tool_calls == 1
    assert "--input-format" in captured["cmd"] and "--no-server" in captured["cmd"]
    assert "--dangerously-skip-permissions" not in captured["cmd"]
    assert json.loads(captured["stdin"]) == {"event": "user", "message": {"content": "Reply with PONG"}}
    assert any(k == "agent" and m == "PONG" for k, m in events)
    assert any(k == "tool" and "read_file" in m for k, m in events)


def test_claude_code_adapter_probe_and_stream_json(tmp_path: Path, monkeypatch: Any) -> None:
    fake_exe = tmp_path / "claude"
    fake_exe.write_text("#!/bin/sh\n", encoding="utf-8")

    def fake_run(cmd: list[str], **kwargs: Any) -> Any:
        class _R:
            def __init__(self, rc: int, out: str) -> None:
                self.returncode = rc
                self.stdout = out
                self.stderr = ""

        if cmd[1:] == ["--version"]:
            return _R(0, "2.1.0 (Claude Code)\n")
        if cmd[1:] == ["auth", "status"]:
            return _R(0, json.dumps({"loggedIn": True, "authMethod": "claude.ai"}))
        return _R(1, "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ad = ClaudeCodeAdapter(str(fake_exe))
    st = ad.probe()
    assert st.installed is True
    assert st.version == "2.1.0 (Claude Code)"
    assert st.account == "signed_in"

    captured: dict[str, Any] = {}
    events: list[tuple[str, str]] = []

    def fake_streaming(cmd: list[str], *, cwd: Path, stdin_text: str, timeout_sec: int, parse_stdout_line: Any, emit: Any = None, env: Any = None) -> int:
        captured["cmd"] = cmd
        captured["stdin"] = stdin_text
        for line in (
            json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "README.md"}}, {"type": "text", "text": "PONG"}]}}),
            json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "PONG"}),
        ):
            parse_stdout_line(line)
        return 0

    monkeypatch.setattr("smitharness.subagents.claude_code.run_streaming_cli", fake_streaming)
    res = ad.run(tmp_path, "Reply with PONG", read_only=True, emit=lambda k, m: events.append((k, m)))
    assert res.exit_code == 0
    assert res.final_text == "PONG"
    assert res.tool_calls == 1
    assert "--verbose" in captured["cmd"] and "--no-session-persistence" in captured["cmd"]
    assert "--permission-mode" in captured["cmd"] and "dontAsk" in captured["cmd"]
    assert any(k == "tool" and "Read: README.md" in m for k, m in events)

    # Error list extraction + automatic model detection in qoder-cn (e.g. Qwen Token Plan)
    def fake_qoder_run(cmd: list[str], **kwargs: Any) -> Any:
        class _R:
            def __init__(self, rc: int, out: str) -> None:
                self.returncode = rc
                self.stdout = out
                self.stderr = ""

        if cmd[1:] == ["--list-models"]:
            return _R(0, "MODEL\nQwen-4.0-Max\n")
        return _R(1, "")

    monkeypatch.setattr(subprocess, "run", fake_qoder_run)
    qoder_captured: dict[str, Any] = {}

    def fake_err_streaming(cmd: list[str], *, cwd: Path, stdin_text: str, timeout_sec: int, parse_stdout_line: Any, emit: Any = None, env: Any = None) -> int:
        qoder_captured["cmd"] = cmd
        parse_stdout_line(json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True, "errors": ["quota exceeded"]}))
        return 0

    monkeypatch.setattr("smitharness.subagents.qoder_cn.run_streaming_cli", fake_err_streaming)
    qad = QoderCNAdapter(str(fake_exe))
    qres = qad.run(tmp_path, "hi", read_only=True)
    assert qres.exit_code == 1
    assert qres.errors == ["quota exceeded"]
    assert "-m" in qoder_captured["cmd"] and "Qwen-4.0-Max" in qoder_captured["cmd"]


def test_default_agent_registers_all_four_subagents(tmp_path: Path) -> None:
    cfg = AgentConfig(
        state_dir=str(tmp_path / "state"),
        brain=BrainConfig(provider="cli", default_cli_agent="antigravity"),
        tools=ToolsConfig(
            codex="/nonexistent/codex",
            qoder_cn="/nonexistent/qoderclicn",
            antigravity="/nonexistent/agy",
            claude_code="/nonexistent/claude",
        ),
    )
    agent = SmitharnessAgent(cfg)
    assert set(agent.adapters.keys()) == {"codex", "qoder-cn", "antigravity", "claude-code"}

    cfg_claude = AgentConfig(state_dir=str(tmp_path / "state2"), brain=BrainConfig(provider="cli", default_cli_agent="claude-code"))
    assert cfg_claude.brain.default_cli_agent == "claude-code"


def test_multi_engine_registry_and_smitharness_engine_lifecycle(tmp_path: Path) -> None:
    from smitharness.engines import (
        EngineExportResult,
        EngineVerifyResult,
        all_engine_adapters,
        detect_repo_engine,
        get_engine_adapter,
    )
    from smitharness.harness.web_qa import _evaluate_snapshot_assertion

    adapters = all_engine_adapters()
    assert set(adapters.keys()) == {"godot", "smitharness", "unreal"}
    assert get_engine_adapter("unreal").workspace_mode == "persistent"
    assert get_engine_adapter("smitharness").workspace_mode == "worktree"

    repo_root = Path(__file__).resolve().parents[2]
    cfg = AgentConfig(
        state_dir=str(tmp_path / "state"),
        repo_root=str(repo_root),
        brain=BrainConfig(provider="cli", default_cli_agent="codex"),
        tools=ToolsConfig(godot="/nonexistent/godot", blender="/nonexistent/blender", chrome="/nonexistent/chrome"),
        github=GitHubConfig(owner="TestOwner"),
    )
    agent = SmitharnessAgent(cfg, client=None, adapters={"codex": FakeAdapter("codex"), "qoder-cn": FakeAdapter("qoder-cn")})

    project = {
        "id": "proj_se_1",
        "slug": "neon-hop",
        "name": "Neon Hop 2D",
        "description": "AI-native 2D platformer.",
        "engine": "smitharness",
        "engine_config": {"space": "2d"},
        "target_platforms": ["web"],
        "repo_url": "",
        "default_branch": "main",
        "phase": "prototype",
        "auto_create_repo": False,
    }

    boot_res = agent.execute_job({
        "run": {"id": "run_boot_se"},
        "task": {"kind": "bootstrap", "title": "Bootstrap", "discipline": "tech", "agent": "codex", "instructions": ""},
        "project": project,
    })
    assert boot_res["status"] == "succeeded"
    proj_dir = cfg.projects_dir / "neon-hop"
    assert detect_repo_engine(proj_dir) == "smitharness"
    ecfg = json.loads((proj_dir / "game/engine.config.json").read_text(encoding="utf-8"))
    assert ecfg["space"] == "2d"

    # Smitharness Engine ignores Godot .import loop checks
    _write_wav(proj_dir / "audio/exports/sfx_jump.wav", amplitude=0.5, duration_sec=0.3)
    _write_wav(proj_dir / "game/assets/audio/sfx_jump.wav", amplitude=0.5, duration_sec=0.3)
    (proj_dir / "game/assets/audio/sfx_jump.wav.import").write_text("[params]\nedit/loop_mode=2\n", encoding="utf-8")
    aud = verify_audio_directory(proj_dir, render_previews=False)
    assert len(aud) == 1 and aud[0].passed

    # Generic scorecard & semantic QA snapshot assertion
    sc = compute_scorecard(
        engine_verify=EngineVerifyResult(passed=True, import_ok=True, tests_ok=True, engine="smitharness"),
        engine_export=EngineExportResult(passed=True, engine="smitharness", zip_path="web-build.zip", bundle_mb=2.1, file_count=4),
        web_qa=WebQAResult(passed=True, load_time_ms=800, canvas_found=True, canvas_non_blank=True, pixel_stddev=31.0),
        art_checks=[],
        audio_checks=[],
        engine_id="smitharness",
    )
    assert sc.passed and sc.overall_score == 100.0 and sc.engine == "smitharness"
    assert "smitharness_engine" in sc.dimensions

    snap = {"tick": 60, "gameState": {"score": 15}, "entities": [{"id": "player", "pos": [2.5, 1.0, 0], "state": {"hp": 90}}]}
    ok1, _ = _evaluate_snapshot_assertion(snap, {"field": "score", "op": "gte", "value": 10})
    ok2, _ = _evaluate_snapshot_assertion(snap, {"entityId": "player", "field": "hp", "op": "eq", "value": 90})
    ok3, _ = _evaluate_snapshot_assertion(snap, {"entityId": "player", "field": "pos.0", "op": "gt", "value": 2.0})
    assert ok1 and ok2 and ok3


def test_persistent_merge_queue_preserves_ue_caches_on_merge_and_rollback(tmp_path: Path) -> None:
    from smitharness.gitops.merge_queue import MergeQueue

    repo = tmp_path / "ue-game"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
    (repo / ".gitignore").write_text("game/Intermediate/\ngame/DerivedDataCache/\n", encoding="utf-8")
    (repo / "README.md").write_text("init\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)

    # Simulate warm UE build & DDC caches that must survive resets/rollbacks
    inter_file = repo / "game/Intermediate/BuildCache.obj"
    ddc_file = repo / "game/DerivedDataCache/Boot.ddc"
    inter_file.parent.mkdir(parents=True, exist_ok=True)
    ddc_file.parent.mkdir(parents=True, exist_ok=True)
    inter_file.write_bytes(b"warm-obj-cache")
    ddc_file.write_bytes(b"warm-ddc-cache")

    mq = MergeQueue(tmp_path / "worktrees")

    # 1. Successful persistent branch merge
    wt1, _ = mq.prepare_workspace(repo, "ue-game", "run_1", mode="persistent")
    assert wt1 == repo
    (wt1 / "feature.cpp").write_text("// ok\n", encoding="utf-8")
    res = mq.commit_and_merge(repo, wt1, "ue-game", "run_1", "feat: add cpp", mode="persistent")
    mq.cleanup_worktree(repo, wt1, "ue-game", "run_1", mode="persistent")
    assert res.merged_sha and (repo / "feature.cpp").exists()
    assert inter_file.exists() and ddc_file.exists()

    # 2. Failed run -> WIP saved, source cleaned, UE build caches preserved!
    wt2, _ = mq.prepare_workspace(repo, "ue-game", "run_2", mode="persistent")
    (wt2 / "broken.cpp").write_text("// broken\n", encoding="utf-8")
    wip_ref = mq.save_wip_branch(repo, wt2, "ue-game", "task_ue_2", "run_2")
    assert wip_ref and wip_ref.startswith("wip/task_ue_2@")
    mq.cleanup_worktree(repo, wt2, "ue-game", "run_2", mode="persistent")
    assert not (repo / "broken.cpp").exists()
    assert inter_file.exists() and ddc_file.exists()


def test_unreal_5_9_adapter_probe_mcp_bootstrap_and_scorecard(tmp_path: Path) -> None:
    import platform as _plat
    from smitharness.config import UnrealConfig
    from smitharness.engines import (
        EngineExportResult,
        EngineVerifyResult,
        UnrealEngineAdapter,
        UnrealMCPManager,
        detect_repo_engine,
    )

    # Create synthetic UE 5.9 install tree matching host OS binaries
    ue_root = tmp_path / "UE_5.9"
    sys_name = _plat.system().lower()
    if sys_name == "windows":
        (ue_root / "Engine/Binaries/Win64").mkdir(parents=True)
        (ue_root / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe").write_text("", encoding="utf-8")
        (ue_root / "Engine/Build/BatchFiles").mkdir(parents=True)
        (ue_root / "Engine/Build/BatchFiles/RunUAT.bat").write_text("", encoding="utf-8")
    elif sys_name == "darwin":
        (ue_root / "Engine/Binaries/Mac").mkdir(parents=True)
        (ue_root / "Engine/Binaries/Mac/UnrealEditor-Cmd").write_text("", encoding="utf-8")
        (ue_root / "Engine/Build/BatchFiles").mkdir(parents=True)
        (ue_root / "Engine/Build/BatchFiles/RunUAT.sh").write_text("", encoding="utf-8")
    else:
        (ue_root / "Engine/Binaries/Linux").mkdir(parents=True)
        (ue_root / "Engine/Binaries/Linux/UnrealEditor-Cmd").write_text("", encoding="utf-8")
        (ue_root / "Engine/Build/BatchFiles").mkdir(parents=True)
        (ue_root / "Engine/Build/BatchFiles/RunUAT.sh").write_text("", encoding="utf-8")
    (ue_root / "Engine/Plugins/Experimental/ModelContextProtocol").mkdir(parents=True)

    repo_root = Path(__file__).resolve().parents[2]
    cfg = AgentConfig(
        state_dir=str(tmp_path / "state"),
        repo_root=str(repo_root),
        unreal=UnrealConfig(engine_root=str(ue_root), ddc_dir=str(tmp_path / "ddc"), platforms=["win64", "macos"]),
    )
    adapter = UnrealEngineAdapter()
    cap = adapter.probe(cfg)
    assert cap.available is True
    assert cap.mcp_ready is True
    assert cap.version == "UE_5.9"
    assert cap.platforms == ["win64", "macos"]

    # MCP config writer for subagents
    mcp_mgr = UnrealMCPManager(ue_root, port=8000)
    mcp_file = mcp_mgr.write_project_mcp_config(tmp_path)
    mcp_data = json.loads(mcp_file.read_text(encoding="utf-8"))
    assert mcp_data["mcpServers"]["unreal"]["url"] == "http://127.0.0.1:8000/mcp"

    # Bootstrap unreal-5-starter project
    agent = SmitharnessAgent(cfg, client=None, adapters={"codex": FakeAdapter("codex")})
    boot = agent.execute_job({
        "run": {"id": "run_boot_ue"},
        "task": {"kind": "bootstrap", "title": "Bootstrap UE", "discipline": "tech", "agent": "codex", "instructions": ""},
        "project": {
            "id": "proj_ue",
            "slug": "titan-valkyrie",
            "name": "Titan Valkyrie",
            "description": "High-fidelity UE 5.9 action game.",
            "engine": "unreal",
            "target_platforms": ["win64", "macos"],
            "repo_url": "",
            "default_branch": "main",
            "phase": "concept",
            "auto_create_repo": False,
        },
    })
    assert boot["status"] == "succeeded"
    ue_proj_dir = cfg.projects_dir / "titan-valkyrie"
    assert detect_repo_engine(ue_proj_dir) == "unreal"
    assert (ue_proj_dir / "game/Game.uproject").exists()
    assert (ue_proj_dir / ".gitattributes").exists()
    assert (ue_proj_dir / "game/Content/Python/init_unreal.py").exists()

    # UE Scorecard dimensions (native_package & runtime_qa)
    sc = compute_scorecard(
        engine_verify=EngineVerifyResult(passed=True, import_ok=True, tests_ok=True, engine="unreal"),
        engine_export=EngineExportResult(
            passed=True,
            engine="unreal",
            bundle_mb=620.5,
            file_count=1,
            deliverables=[{"platform": "win64", "kind": "native_build", "label": "Win64 (Development)", "size_mb": 620.5}],
        ),
        web_qa=WebQAResult(passed=True, canvas_found=True, canvas_non_blank=True, pixel_stddev=42.0, video_path="qa_playtest.mp4"),
        art_checks=[],
        audio_checks=[],
        engine_id="unreal",
    )
    assert sc.passed and sc.overall_score == 100.0
    assert "unreal_engine" in sc.dimensions and "native_package" in sc.dimensions and "runtime_qa" in sc.dimensions


def test_blender_mcp_manager_on_demand_lifecycle_and_execute_hook(tmp_path: Path, monkeypatch: Any) -> None:
    import os
    from smitharness.harness.blender_mcp import BlenderMCPManager

    fake_blender = tmp_path / "Blender"
    fake_blender.write_text("#!/bin/sh\n", encoding="utf-8")

    # 1. On-demand start launches Blender with temp bootstrap script, stops cleanly, and deletes script
    state = {"alive_checks": 0, "terminated": False, "script_path": None}

    class _FakeProc:
        def __init__(self, cmd: list[str], **kwargs: Any) -> None:
            self.cmd = cmd
            self.returncode: int | None = None
            state["script_path"] = Path(cmd[2])
            assert state["script_path"].exists()
            assert "scene.blendermcp_port = 19876" in state["script_path"].read_text(encoding="utf-8")

        def poll(self) -> int | None:
            return self.returncode

        def terminate(self) -> None:
            state["terminated"] = True
            self.returncode = 0

        def wait(self, timeout: int | None = None) -> int:
            self.returncode = 0
            return 0

        def kill(self) -> None:
            self.returncode = -9

    mgr = BlenderMCPManager(fake_blender, port=19876)

    def fake_alive(timeout_sec: float = 1.5) -> bool:
        state["alive_checks"] += 1
        return state["alive_checks"] >= 2  # False before launch, True after launch

    monkeypatch.setattr(mgr, "is_mcp_alive", fake_alive)
    with monkeypatch.context() as mp:
        mp.setattr("smitharness.harness.blender_mcp.subprocess.Popen", _FakeProc)
        assert mgr.start(timeout_sec=5) is True
        assert state["script_path"] is not None and state["script_path"].exists()
        mgr.stop_gracefully()
    assert state["terminated"] is True
    assert not state["script_path"].exists()

    # 2. If Blender MCP is already listening externally, start() reuses it and stop_gracefully() does not kill it
    ext_mgr = BlenderMCPManager(fake_blender, port=19877)
    monkeypatch.setattr(ext_mgr, "is_mcp_alive", lambda timeout_sec=1.5: True)
    assert ext_mgr.start(timeout_sec=5) is True
    ext_mgr.stop_gracefully()  # no-op, no exception

    # 3. ClaudeCodeAdapter only injects blender MCP when BLENDER_MCP_PORT is set by on-demand execute loop
    monkeypatch.delenv("BLENDER_MCP_PORT", raising=False)
    monkeypatch.delenv("UNREAL_MCP_URL", raising=False)
    assert ClaudeCodeAdapter._live_mcp_config() is None
    monkeypatch.setenv("BLENDER_MCP_PORT", "19876")
    monkeypatch.setattr("smitharness.subagents.claude_code.shutil.which", lambda name: "/usr/local/bin/mcp-for-blender" if name == "mcp-for-blender" else None)
    cfg_str = ClaudeCodeAdapter._live_mcp_config()
    assert cfg_str is not None
    parsed_mcp = json.loads(cfg_str)
    assert parsed_mcp["mcpServers"]["blender"]["env"]["BLENDER_PORT"] == "19876"
    monkeypatch.delenv("BLENDER_MCP_PORT", raising=False)

    # 4. SmitharnessAgent._handle_execute starts BlenderMCPManager ONLY for blender_3d and always stops it afterward
    calls: list[str] = []

    class _SpyBlenderMgr:
        def __init__(self, blender_bin: Any, port: int = 9876) -> None:
            self.port = port

        def start(self, *, timeout_sec: int = 45, emit: Any = None) -> bool:
            calls.append(f"start:{self.port}")
            return True

        def stop_gracefully(self, timeout_sec: int = 10) -> None:
            calls.append("stop")

    class _SpyAdapter(FakeAdapter):
        def run(self, cwd: Path, prompt: str, *, read_only: bool = False, timeout_sec: int = 3600, emit: Any = None) -> AgentRunResult:
            if "Discipline: blender_3d" in prompt:
                assert os.environ.get("BLENDER_MCP_PORT") == "19876"
                assert "localhost:19876" in prompt
            elif "Discipline: audio" in prompt:
                assert os.environ.get("BLENDER_MCP_PORT") is None
            return super().run(cwd, prompt, read_only=read_only, timeout_sec=timeout_sec, emit=emit)

    monkeypatch.setattr("smitharness.kernel.loop.BlenderMCPManager", _SpyBlenderMgr)
    repo_root = Path(__file__).resolve().parents[2]
    agent_cfg = AgentConfig(
        state_dir=str(tmp_path / "state_bmcp"),
        repo_root=str(repo_root),
        tools=ToolsConfig(
            godot="/nonexistent/godot",
            blender="/nonexistent/blender",
            blender_mcp_port=19876,
            enable_blender_live_mcp=True,
            chrome="/nonexistent/chrome",
        ),
    )
    agent = SmitharnessAgent(agent_cfg, client=None, adapters={"codex": _SpyAdapter("codex")})
    proj = {
        "id": "proj_bmcp",
        "slug": "bmcp-demo",
        "name": "BMCP Demo",
        "description": "Test on-demand Blender MCP",
        "repo_url": "",
        "default_branch": "main",
        "phase": "prototype",
        "auto_create_repo": False,
    }
    agent.execute_job({"run": {"id": "r_boot"}, "task": {"kind": "bootstrap", "title": "Boot", "discipline": "tech", "agent": "codex", "instructions": ""}, "project": proj})
    res_aud = agent.execute_job({"run": {"id": "r_aud"}, "task": {"kind": "execute", "title": "Audio", "discipline": "audio", "agent": "codex", "instructions": "make wav"}, "project": proj})
    assert res_aud["status"] == "succeeded"
    assert calls == []  # audio task never launches Blender

    res_art = agent.execute_job({"run": {"id": "r_art"}, "task": {"kind": "execute", "title": "Art", "discipline": "blender_3d", "agent": "codex", "instructions": "make glb"}, "project": proj})
    assert res_art["status"] == "succeeded"
    assert calls[0] == "start:19876" and "stop" in calls
    assert os.environ.get("BLENDER_MCP_PORT") is None  # cleaned up after execute
    assert not (agent_cfg.projects_dir / "bmcp-demo" / ".mcp.json").exists()


def test_streaming_cli_watchdog_kills_hanging_process(tmp_path: Path) -> None:
    import sys
    import time
    from smitharness.subagents.base import run_streaming_cli

    events: list[tuple[str, str]] = []
    t0 = time.monotonic()
    rc = run_streaming_cli(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        cwd=tmp_path,
        stdin_text="",
        timeout_sec=1,
        parse_stdout_line=lambda _ln: None,
        emit=lambda k, m: events.append((k, m)),
    )
    elapsed = time.monotonic() - t0
    assert rc == 124
    assert elapsed < 8.0
    assert any(k == "error" and "timed out" in m for k, m in events)


def test_skill_manager_idempotent_proposals_and_merge_queue_push_rollback(tmp_path: Path) -> None:
    from smitharness.gitops.merge_queue import MergeQueue

    # 1. Idempotent proposal apply + rollback by proposal_id
    repo_root = Path(__file__).resolve().parents[2]
    mgr = SkillManager(repo_root / "skills", tmp_path / "knowledge")
    game_repo = tmp_path / "skill_game"
    game_repo.mkdir()
    mgr.apply_project_skill_update(game_repo, "blender-pbr-asset", 2, "- Rule A", "prop_1")
    mgr.apply_project_skill_update(game_repo, "blender-pbr-asset", 2, "- Rule A", "prop_1")
    _, txt = mgr.current_text("blender-pbr-asset", game_repo)
    assert txt.count("- Rule A") == 1
    assert mgr.rollback_project_skill(game_repo, "blender-pbr-asset", 1, proposal_id="prop_1") is True
    assert mgr.rollback_project_skill(game_repo, "blender-pbr-asset", 1, proposal_id="prop_1") is False

    # 2. MergeQueue rolls back local branch when push to origin fails
    bad_remote = tmp_path / "missing-remote.git"
    repo = tmp_path / "push_fail_repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
    (repo / "README.md").write_text("v1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", str(bad_remote)], cwd=str(repo), check=True)
    orig_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True, check=True).stdout.strip()

    mq = MergeQueue(tmp_path / "wt")
    wt, _ = mq.prepare_workspace(repo, "push-fail", "run_pf", default_branch="main", mode="worktree")
    (wt / "new.txt").write_text("hello\n", encoding="utf-8")
    failed = False
    try:
        mq.commit_and_merge(repo, wt, "push-fail", "run_pf", "feat: new", default_branch="main", mode="worktree")
    except RuntimeError:
        failed = True
    finally:
        mq.cleanup_worktree(repo, wt, "push-fail", "run_pf", default_branch="main", mode="worktree")
    assert failed is True
    after_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True, check=True).stdout.strip()
    assert after_sha == orig_sha


