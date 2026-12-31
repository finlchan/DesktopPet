"""Three.js living ocean backdrop from AI+Three.js skills.

Serves ``hakoniwa/web/ocean_skill/`` over localhost and embeds it in Qt
WebEngine:

1. **Best path** — wolffe ``ocean-water`` WebGPU skill (``index.html``).
2. **Always-moving fallback** — Three.js WebGL Gerstner/foam host
   (``webgl-ocean.html``), skill techniques rewritten for WebGLRenderer so
   Qt WebEngine without WebGPU still animates margins (never a still PNG).

Static PNG/wash is only used when WebEngine itself is missing or both
WebGPU and WebGL skill pages fail to start.
"""

from __future__ import annotations

import http.server
import socketserver
import threading
from pathlib import Path
from typing import Optional
from urllib.parse import quote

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
        q = f"aerial={'1' if aerial else '0'}&preset={quote(preset)}"
        return f"{self.base_url}/index.html?{q}"

    def webgl_url(
        self,
        aerial: bool = True,
        preset: str = "Coastal breeze",
        oblique: float = 0.65,
    ) -> str:
        q = (
            f"aerial={'1' if aerial else '0'}"
            f"&preset={quote(preset)}"
            f"&oblique={oblique}"
        )
        return f"{self.base_url}/webgl-ocean.html?{q}"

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
    """QWebEngineView host for living Three.js ocean (WebGPU or WebGL).

    Emits ``frameReady(QImage)`` when a non-black grab succeeds (blit path).
    Emits ``statusChanged(str)`` with backend / load diagnostics.
    ``is_alive`` is True when either WebGPU skill or WebGL fallback is running.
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
        self.webgl_ok = False
        self.backend: Optional[str] = None
        self._status = "init"
        self._server = shared_skill_server()
        self._grab_timer = QTimer(self)
        self._grab_timer.setInterval(66)
        self._grab_timer.timeout.connect(self._grab_frame)
        self._probe_token = 0
        self._load_mode = "webgpu"  # or "webgl"
        self._black_grabs = 0
        self.passthrough_preferred = False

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
        self._set_status(f"loading WebGPU skill {url}")
        view.load(QUrl(url))

    @property
    def is_alive(self) -> bool:
        return bool(
            self._ready
            and not self._failed
            and (self.webgpu_ok or self.webgl_ok)
        )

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
            if self._load_mode == "webgpu":
                self._set_status("WebGPU skill page failed to load; trying WebGL…")
                self._start_webgl_fallback()
            else:
                self._failed = True
                self._ready = False
                self._set_status("WebGL ocean page failed to load")
            return
        delay = 1400 if self._load_mode == "webgpu" else 900
        token = self._probe_token
        if self._load_mode == "webgpu":
            QTimer.singleShot(delay, lambda: self._probe_webgpu(token))
        else:
            QTimer.singleShot(delay, lambda: self._probe_webgl(token))

    def _start_webgl_fallback(self) -> None:
        if self._view is None:
            return
        self._load_mode = "webgl"
        self._probe_token += 1
        self.webgpu_ok = False
        self.webgl_ok = False
        self.backend = None
        self._ready = False
        self._failed = False
        self._black_grabs = 0
        url = self._server.webgl_url(aerial=True, preset="Coastal breeze", oblique=0.65)
        self._set_status(f"loading WebGL fallback {url}")
        self._view.load(QUrl(url))

    def _mark_alive(self, backend: str, detail: str) -> None:
        self.backend = backend
        self.webgpu_ok = backend == "WebGPU"
        self.webgl_ok = backend == "WebGL"
        self._ready = True
        self._failed = False
        # WebGL usually composites under Qt; prefer see-through + blit.
        self.passthrough_preferred = backend == "WebGL"
        self._set_status(f"{backend} ocean OK · {detail}")
        self._grab_timer.start()

    def _probe_webgpu(self, token: int) -> None:
        if self._view is None or token != self._probe_token or self._load_mode != "webgpu":
            return
        page = self._view.page()

        def done(result) -> None:
            if token != self._probe_token or self._load_mode != "webgpu":
                return
            info = result if isinstance(result, dict) else {}
            gpu = bool(info.get("gpu"))
            skill = bool(info.get("skill"))
            backend = info.get("backend")
            err = info.get("err")
            # Require navigator.gpu + skill marker; frames may still be 0 early.
            if gpu and (skill or backend == "WebGPU") and not err:
                name = info.get("name") or "ocean-water"
                preset = info.get("preset") or "Coastal breeze"
                self._mark_alive("WebGPU", f"skill={name} · preset={preset}")
                return
            self._set_status(
                "WebGPU unavailable in Qt WebEngine "
                f"(gpu={gpu}, backend={backend}, err={err}); "
                "switching to Three.js WebGL fallback"
            )
            self._start_webgl_fallback()

        page.runJavaScript(
            """
            (async () => {
              const out = {
                gpu: !!navigator.gpu,
                skill: !!(window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.webgpu),
                name: window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.skill,
                preset: window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.preset,
                frames: window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.frames,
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
              if (window.__HAKONIWA_OCEAN__ && window.__HAKONIWA_OCEAN__.webgpu) {
                out.skill = true;
              }
              return out;
            })();
            """,
            done,
        )

    def _probe_webgl(self, token: int) -> None:
        if self._view is None or token != self._probe_token or self._load_mode != "webgl":
            return
        page = self._view.page()

        def done(result) -> None:
            if token != self._probe_token or self._load_mode != "webgl":
                return
            info = result if isinstance(result, dict) else {}
            webgl = bool(info.get("webgl"))
            frames = int(info.get("frames") or 0)
            err = info.get("err")
            t = info.get("time")
            if webgl and frames > 0 and not err:
                self._mark_alive(
                    "WebGL",
                    f"skill={info.get('name')} · frames={frames} · t={t}",
                )
                return
            # One short retry — module import / first frames can lag.
            if webgl and frames == 0 and not err:
                QTimer.singleShot(700, lambda: self._probe_webgl_retry(token))
                return
            self._ready = False
            self._failed = True
            self.webgl_ok = False
            self._set_status(
                f"WebGL ocean failed (webgl={webgl}, frames={frames}, err={err})"
            )

        page.runJavaScript(
            """
            (() => {
              const o = window.__HAKONIWA_OCEAN__ || {};
              return {
                webgl: !!o.webgl,
                frames: o.frames || 0,
                time: o.time || 0,
                name: o.skill || null,
                backend: o.backend || null,
                err: o.err || null
              };
            })();
            """,
            done,
        )

    def _probe_webgl_retry(self, token: int) -> None:
        if token != self._probe_token:
            return
        self._probe_webgl(token)

    def _grab_frame(self) -> None:
        if not self.is_alive or self._view is None:
            return
        try:
            pix = self._view.grab()
            if pix is None or pix.isNull():
                self._black_grabs += 1
                if self._black_grabs > 45:
                    self.passthrough_preferred = True
                    self.statusChanged.emit(self._status + " · grab black → passthrough")
                return
            img = pix.toImage()
            # Detect black / empty grabs (common when WebGPU isn't composited).
            c = img.pixelColor(img.width() // 2, img.height() // 2)
            if c.red() + c.green() + c.blue() < 12:
                self._black_grabs += 1
                if self._black_grabs > 45:
                    self.passthrough_preferred = True
                return
            self._black_grabs = 0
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
