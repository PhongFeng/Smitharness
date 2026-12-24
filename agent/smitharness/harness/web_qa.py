from __future__ import annotations

import functools
import http.server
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


def verify_web_build(
    web_dir: Path,
    screenshots_dir: Path,
    *,
    chrome_bin: str = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    timeout_sec: int = 45,
) -> WebQAResult:
    """Boot the exported Godot 3D Web build in real Chrome WebGL, send inputs, and verify visual output."""
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    if not (web_dir / "index.html").exists():
        return WebQAResult(passed=False, page_errors=["index.html not found in web_dir"])

    httpd, port = _start_local_server(web_dir)
    console_errors: list[str] = []
    page_errors: list[str] = []
    screenshots: list[str] = []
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
            # Give Godot WebGL engine time to finish loading .pck & render first 3D frames
            page.wait_for_timeout(4000)
            load_time_ms = int((time.monotonic() - t0) * 1000)

            boot_png = screenshots_dir / "web_boot.png"
            page.screenshot(path=str(boot_png))
            screenshots.append(str(boot_png))
            pixel_stddev = _image_stddev(boot_png)

            # Focus canvas & perform smoke input interactions (click center, press Enter/W/D/Space)
            box = page.locator("canvas").bounding_box()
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
        console_errors=console_errors,
        page_errors=page_errors,
        screenshots=screenshots,
    )
