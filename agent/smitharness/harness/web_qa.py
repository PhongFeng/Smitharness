from __future__ import annotations

import functools
import http.server
import json
import re
import socketserver
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


@dataclass
class WebQAResult:
    passed: bool
    load_time_ms: int = 0
    canvas_found: bool = False
    canvas_non_blank: bool = False
    pixel_stddev: float = 0.0
    frame_diffs: dict[str, float] = field(default_factory=dict)
    script_used: str = ""
    console_errors: list[str] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "load_time_ms": self.load_time_ms,
            "canvas_found": self.canvas_found,
            "canvas_non_blank": self.canvas_non_blank,
            "pixel_stddev": round(self.pixel_stddev, 2),
            "frame_diffs": {k: round(v, 2) for k, v in self.frame_diffs.items()},
            "script_used": self.script_used,
            "console_errors": self.console_errors[:20],
            "page_errors": self.page_errors[:20],
            "screenshots": self.screenshots,
        }


class _WasmHTTPHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".js": "text/javascript",
        ".pck": "application/octet-stream",
    }

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/favicon.ico":
            fav = Path(self.directory) / "favicon.ico"
            if not fav.exists():
                self.send_response(204)
                self.end_headers()
                return
        super().do_GET()

    def log_message(self, format: str, *args: Any) -> None:
        return


def _start_local_server(web_dir: Path) -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(_WasmHTTPHandler, directory=str(web_dir))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def _image_stddev(png_path: Path) -> float:
    with Image.open(png_path) as img:
        arr = np.asarray(img.convert("RGB"), dtype=np.float32)
        return float(np.std(arr))


def image_mean_abs_diff(png_a: Path, png_b: Path) -> float:
    with Image.open(png_a) as img_a, Image.open(png_b) as img_b:
        a = np.asarray(img_a.convert("RGB"), dtype=np.float32)
        b = np.asarray(img_b.convert("RGB").resize(img_a.size), dtype=np.float32)
        return float(np.mean(np.abs(a - b)))


def _safe_shot_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_")
    return cleaned or "shot"


def verify_web_build(
    web_dir: Path,
    screenshots_dir: Path,
    *,
    chrome_bin: str = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    timeout_sec: int = 45,
    qa_script_path: Path | None = None,
) -> WebQAResult:
    """Boot the exported Godot 3D Web build in real Chrome WebGL, run scripted or default inputs, and verify visuals."""
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    if not (web_dir / "index.html").exists():
        return WebQAResult(passed=False, page_errors=["index.html not found in web_dir"])

    script_cfg: dict[str, Any] | None = None
    script_used = ""
    if qa_script_path and qa_script_path.exists():
        try:
            parsed = json.loads(qa_script_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict) and isinstance(parsed.get("steps"), list) and parsed["steps"]:
                script_cfg = parsed
                script_used = qa_script_path.name
        except Exception as exc:
            return WebQAResult(passed=False, page_errors=[f"invalid qa_script.json: {exc}"])

    httpd, port = _start_local_server(web_dir)
    console_errors: list[str] = []
    page_errors: list[str] = []
    screenshots: list[str] = []
    frame_diffs: dict[str, float] = {}
    shots_by_name: dict[str, Path] = {}
    canvas_found = False
    canvas_non_blank = False
    pixel_stddev = 0.0
    load_time_ms = 0

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            launch_kwargs: dict[str, Any] = {
                "headless": True,
                "args": [
                    "--use-gl=angle",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--autoplay-policy=no-user-gesture-required",
                ],
            }
            if chrome_bin and Path(chrome_bin).exists():
                launch_kwargs["executable_path"] = chrome_bin

            browser = pw.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))

            t0 = time.monotonic()
            page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="domcontentloaded", timeout=timeout_sec * 1000)

            # Wait for Godot canvas to render past initial loader
            page.wait_for_selector("canvas", timeout=timeout_sec * 1000)
            canvas_found = True
            boot_wait_ms = int((script_cfg or {}).get("boot_wait_ms", 4000))
            page.wait_for_timeout(max(1000, min(boot_wait_ms, 15000)))
            load_time_ms = int((time.monotonic() - t0) * 1000)

            box = page.locator("canvas").bounding_box()

            if script_cfg is not None:
                # Focus canvas first
                if box:
                    page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
                    page.wait_for_timeout(250)
                for idx, step in enumerate(script_cfg["steps"]):
                    if not isinstance(step, dict):
                        continue
                    act = str(step.get("action") or "").strip().lower()
                    if act == "wait":
                        page.wait_for_timeout(max(50, min(int(step.get("ms", 500)), 15000)))
                    elif act == "click_rel" and box:
                        rx = max(0.0, min(1.0, float(step.get("x", 0.5))))
                        ry = max(0.0, min(1.0, float(step.get("y", 0.5))))
                        page.mouse.click(box["x"] + box["width"] * rx, box["y"] + box["height"] * ry)
                    elif act == "key_tap":
                        key = str(step.get("key") or "Space")
                        hold = max(40, min(int(step.get("hold_ms", 120)), 3000))
                        repeat = max(1, min(int(step.get("repeat", 1)), 20))
                        gap = max(30, min(int(step.get("gap_ms", 150)), 2000))
                        for _ in range(repeat):
                            page.keyboard.down(key)
                            page.wait_for_timeout(hold)
                            page.keyboard.up(key)
                            if repeat > 1:
                                page.wait_for_timeout(gap)
                    elif act == "key_hold":
                        keys = step.get("keys") or [str(step.get("key") or "KeyW")]
                        ms = max(50, min(int(step.get("ms", 500)), 8000))
                        for k in keys:
                            page.keyboard.down(str(k))
                        page.wait_for_timeout(ms)
                        for k in reversed(keys):
                            page.keyboard.up(str(k))
                    elif act == "screenshot":
                        sname = _safe_shot_name(str(step.get("name") or f"stage_{idx}"))
                        out_png = screenshots_dir / f"web_{sname}.png"
                        page.screenshot(path=str(out_png))
                        screenshots.append(str(out_png))
                        shots_by_name[sname] = out_png
                        pixel_stddev = max(pixel_stddev, _image_stddev(out_png))
                        diff_from = step.get("diff_from")
                        if diff_from:
                            ref_key = _safe_shot_name(str(diff_from))
                            ref_path = shots_by_name.get(ref_key)
                            if ref_path and ref_path.exists():
                                diff_val = image_mean_abs_diff(ref_path, out_png)
                                frame_diffs[f"{ref_key}->{sname}"] = diff_val
                                min_diff = float(step.get("min_diff", 0.8))
                                if diff_val < min_diff:
                                    page_errors.append(
                                        f"Canvas static between {ref_key} and {sname}: mean_abs_diff={diff_val:.2f} < {min_diff}"
                                    )
                if not screenshots:
                    fallback_png = screenshots_dir / "web_boot.png"
                    page.screenshot(path=str(fallback_png))
                    screenshots.append(str(fallback_png))
                    pixel_stddev = _image_stddev(fallback_png)
            else:
                boot_png = screenshots_dir / "web_boot.png"
                page.screenshot(path=str(boot_png))
                screenshots.append(str(boot_png))
                pixel_stddev = _image_stddev(boot_png)

                # Focus canvas & perform smoke input interactions (click center, press Enter/W/D/Space)
                if box:
                    page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
                page.wait_for_timeout(600)
                for key in ("Enter", "KeyW", "KeyD", "Space"):
                    page.keyboard.down(key)
                    page.wait_for_timeout(250)
                    page.keyboard.up(key)
                page.wait_for_timeout(1200)

                play_png = screenshots_dir / "web_gameplay.png"
                page.screenshot(path=str(play_png))
                screenshots.append(str(play_png))
                pixel_stddev = max(pixel_stddev, _image_stddev(play_png))
                frame_diffs["boot->gameplay"] = image_mean_abs_diff(boot_png, play_png)

            canvas_non_blank = pixel_stddev > 6.0
            browser.close()
    except Exception as exc:
        page_errors.append(f"web_qa_exception: {exc}")
    finally:
        httpd.shutdown()
        httpd.server_close()

    passed = canvas_found and canvas_non_blank and len(console_errors) == 0 and len(page_errors) == 0
    return WebQAResult(
        passed=passed,
        load_time_ms=load_time_ms,
        canvas_found=canvas_found,
        canvas_non_blank=canvas_non_blank,
        pixel_stddev=pixel_stddev,
        frame_diffs=frame_diffs,
        script_used=script_used,
        console_errors=console_errors,
        page_errors=page_errors,
        screenshots=screenshots,
    )
