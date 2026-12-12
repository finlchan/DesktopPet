"""Three.js WebGPU ocean backdrop from AI+Three.js skills (not GLSL).

Serves ``hakoniwa/web/ocean_skill/`` (wolffe ``ocean-water`` skill + Vault80
ocean-foam HTML) over localhost and optionally embeds it in Qt WebEngine.

Vault80 / wolffe skills require WebGPU with no WebGL fallback. If Qt WebEngine
cannot create a WebGPU device (common when Vulkan fails), this module reports
that clearly and callers should open a Chrome skill preview instead of faking
the look in GLSL.
"""

from __future__ import annotations

import http.server
import socketserver
import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QTimer, QUrl, Signal, Qt
from PySide6.QtWidgets import QWidget

WEB_ROOT = Path(__file__).resolve().parent / "web" / "ocean_skill"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, directory: str | None = None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return


class OceanSkillServer:
    """Background HTTP server for the skill HTML (import maps need http://)."""

    def __init__(self, root: Path = WEB_ROOT, port: int = 0):
        self.root = root
        self._port = port
        self._httpd: Optional[socketserver.TCPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def port(self) -> int:
        return int(self._port)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    def skill_url(self, aerial: bool = True, preset: str = "Coastal breeze") -> str:
        q = f"aerial={'1' if aerial else '0'}&preset={preset.replace(' ', '%20')}"
        return f"{self.base_url}/index.html?{q}"

    def vault80_foam_url(self) -> str:
        return f"{self.base_url}/vault80-ocean-foam.html"

    def start(self) -> str:
        if self._httpd is not None:
            return self.base_url
        root = str(self.root)

        class Handler(_QuietHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=root, **kwargs)

        httpd = socketserver.ThreadingTCPServer(("127.0.0.1", self._port), Handler)
        httpd.daemon_threads = True
        self._httpd = httpd
        self._port = int(httpd.server_address[1])
        self._thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None


_shared_server: Optional[OceanSkillServer] = None


def shared_skill_server() -> OceanSkillServer:
    global _shared_server
    if _shared_server is None:
        _shared_server = OceanSkillServer()
        _shared_server.start()
    return _shared_server


def webengine_available() -> bool:
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401

        return True
    except Exception:
        return False


def apply_webgpu_chromium_flags() -> None:
    """Best-effort flags before the first QWebEngineView is created."""
    import os

    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    needed = [
        "--enable-unsafe-webgpu",
        "--enable-features=Vulkan,WebGPU",
        "--ignore-gpu-blocklist",
    ]
    for f in needed:
        if f not in flags:
            flags = (flags + " " + f).strip()
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = flags


class OceanWebWidget(QWidget):
    """QWebEngineView host for the ocean-water skill page.

    Emits ``frameReady(QImage)`` when a non-black grab succeeds (blit path).
    Emits ``statusChanged(str)`` with WebGPU / load diagnostics.
    ``webgpu_ok`` is False when the skill cannot run inside Qt WebEngine.
    """

    frameReady = Signal(object)
    statusChanged = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._view = None
        self._failed = False
        self._ready = False
        self.webgpu_ok = False
        self._status = "init"
        self._server = shared_skill_server()
        self._grab_timer = QTimer(self)
        self._grab_timer.setInterval(66)
        self._grab_timer.timeout.connect(self._grab_frame)
        self._probe_done = False

        if not webengine_available():
            self._failed = True
            self._set_status("Qt WebEngine not installed")
            return

        apply_webgpu_chromium_flags()
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import QWebEngineSettings

        view = QWebEngineView(self)
        view.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        s = view.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        s.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True
        )
        self._view = view
        view.loadFinished.connect(self._on_load)
        url = self._server.skill_url(aerial=True, preset="Coastal breeze")
        self._set_status(f"loading {url}")
        view.load(QUrl(url))

    @property
    def is_alive(self) -> bool:
        return bool(self._ready and self.webgpu_ok and not self._failed)

    def _set_status(self, msg: str) -> None:
        self._status = msg
        self.statusChanged.emit(msg)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._view is not None:
            self._view.setGeometry(self.rect())

    def _on_load(self, ok: bool) -> None:
        if self._view is None:
            return
        if not ok:
            self._failed = True
            self._set_status("skill page failed to load")
            return
        # Probe WebGPU after scripts may have run.
        QTimer.singleShot(1200, self._probe_webgpu)

    def _probe_webgpu(self) -> None:
        if self._view is None or self._probe_done:
            return
        self._probe_done = True
        page = self._view.page()

        def done(result) -> None:
            info = result if isinstance(result, dict) else {}
            gpu = bool(info.get("gpu"))
            skill = bool(info.get("skill"))
            backend = info.get("backend")
            err = info.get("err")
            self.webgpu_ok = bool(gpu and (skill or backend == "WebGPU"))
            if self.webgpu_ok:
                self._ready = True
                self._failed = False
                self._set_status(
                    f"WebGPU OK · skill={info.get('name', 'ocean-water')} · preset={info.get('preset')}"
                )
                self._grab_timer.start()
            else:
                self._ready = False
                self._failed = True
                self.webgpu_ok = False
                self._set_status(
                    "WebGPU unavailable in Qt WebEngine "
                    f"(gpu={gpu}, backend={backend}, err={err}). "
                    "Open Chrome skill preview — do not use GLSL fake."
                )

        page.runJavaScript(
            """
            (async () => {
              const out = {
                gpu: !!navigator.gpu,
                skill: !!(window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.webgpu),
                name: window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.skill,
                preset: window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.preset,
                backend: null,
                err: null
              };
              try {
                if (!navigator.gpu) return out;
                const a = await navigator.gpu.requestAdapter();
                out.adapter = !!a;
                if (a) {
                  const d = await a.requestDevice();
                  out.device = !!d;
                  out.backend = 'WebGPU';
                }
              } catch (e) { out.err = String(e); }
              // skill page sets this after successful renderer.init()
              if (window.__HAKONIWA_OCEAN__) out.skill = true;
              return out;
            })();
            """,
            done,
        )

    def _grab_frame(self) -> None:
        if not self.is_alive or self._view is None:
            return
        try:
            pix = self._view.grab()
            if pix is None or pix.isNull():
                return
            img = pix.toImage()
            # Detect black / empty grabs (common when WebGPU isn't composited).
            c = img.pixelColor(img.width() // 2, img.height() // 2)
            if c.red() + c.green() + c.blue() < 12:
                return
            self.frameReady.emit(img.copy())
        except Exception:
            pass

    def start(self) -> None:
        if self.is_alive and not self._grab_timer.isActive():
            self._grab_timer.start()

    def stop(self) -> None:
        self._grab_timer.stop()

    @property
    def status(self) -> str:
        return self._status


def open_chrome_skill_preview(
    display: str = ":1",
    aerial: bool = True,
    preset: str = "Coastal breeze",
) -> tuple[int, str]:
    """Launch Google Chrome against the local skill page (real WebGPU path)."""
    import os
    import subprocess

    server = shared_skill_server()
    url = server.skill_url(aerial=aerial, preset=preset)
    env = os.environ.copy()
    env["DISPLAY"] = display
    cmd = [
        "google-chrome",
        "--enable-unsafe-webgpu",
        "--ignore-gpu-blocklist",
        "--disable-session-crashed-bubble",
        "--no-first-run",
        f"--app={url}",
        "--window-size=1100,800",
        "--window-position=40,40",
    ]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return proc.pid, url
