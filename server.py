"""Serve the traffic camera page and proxy the fixed fog snapshot endpoint."""

from __future__ import annotations

import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8765
FOG_SNAPSHOT_URL = "https://cctv-ss04.thb.gov.tw/T14A-31K+500/snapshot"
MAX_SNAPSHOT_BYTES = 4_000_000
CACHE_SECONDS = 8

_cache_lock = threading.Lock()
_cached_snapshot: bytes | None = None
_cached_at = 0.0


class TrafficPageHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self) -> None:
        if urlsplit(self.path).path == "/api/fog-snapshot":
            self._send_fog_snapshot()
            return
        super().do_GET()

    def _send_fog_snapshot(self) -> None:
        global _cached_snapshot, _cached_at

        with _cache_lock:
            now = time.monotonic()
            if _cached_snapshot is not None and now - _cached_at < CACHE_SECONDS:
                image = _cached_snapshot
            else:
                try:
                    result = subprocess.run(
                        [
                            "curl.exe",
                            "--fail",
                            "--silent",
                            "--show-error",
                            "--location",
                            "--max-time",
                            "15",
                            "--max-filesize",
                            str(MAX_SNAPSHOT_BYTES),
                            "--output",
                            "-",
                            FOG_SNAPSHOT_URL,
                        ],
                        check=False,
                        capture_output=True,
                        timeout=18,
                    )
                    if result.returncode != 0:
                        message = result.stderr.decode("utf-8", errors="replace").strip()
                        raise RuntimeError(message or f"curl exited with code {result.returncode}")
                    image = result.stdout
                    if not image.startswith(b"\xff\xd8\xff"):
                        raise RuntimeError("snapshot source did not return a JPEG image")
                    if len(image) > MAX_SNAPSHOT_BYTES:
                        raise RuntimeError("snapshot image exceeded the size limit")
                    _cached_snapshot = image
                    _cached_at = now
                except (OSError, subprocess.SubprocessError, RuntimeError) as error:
                    self.send_error(502, f"無法取得公路局快照：{error}")
                    return

        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(image)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(image)

    def log_message(self, format: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {format % args}")


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), TrafficPageHandler)
    print(f"交通影像頁面已啟動：http://{HOST}:{PORT}")
    print("按 Ctrl+C 可停止服務。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止服務…")
    finally:
        server.server_close()
