"""Animated Gerstner ocean backdrop for the Hakoniwa island map.

Inspired by popular 2025–2026 Three.js / WebGPU Gerstner+Fresnel demos
(Vault 80 TSL foam, iodiot FFT, AI-assisted Gerstner patterns), but run as a
lightweight QOpenGLWidget so the Qt desktop pet does not need WebEngine /
WebGPU. Aerial / look-down composition matching the oblique tile grid
(H/W≈0.65) — not a shoreline horizon. Calm swell; deep teal–cyan HUD palette.
"""

from __future__ import annotations

import array
import time
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QSurfaceFormat, QVector2D, QVector3D
from PySide6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget


VERT_SRC = """
#version 330 core
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main() {
    vUv = aPos * 0.5 + 0.5;
    gl_Position = vec4(aPos, 0.0, 1.0);
}
"""

# Aerial oblique look-down (same language as the tile grid H/W≈0.65).
# Full-viewport water plane — NO shoreline horizon / sky half-screen.
FRAG_SRC = """
#version 330 core
in vec2 vUv;
out vec4 fragColor;

uniform float uTime;
uniform vec2  uRes;
uniform vec3  uDeep;
uniform vec3  uShallow;
uniform vec3  uSkyLow;
uniform vec3  uSkyHigh;
uniform vec3  uSunDir;

const float PI = 3.14159265;
// Match hakoniwa.grid.OBLIQUE_Y_SCALE — foreshorten world Z on screen.
const float OBLIQUE_Y = 0.65;

struct Wave {
    vec2  dir;
    float amp;
    float len;
    float steep;
    float phase;
};

float gerstnerH(vec2 xz, Wave w, float t, out vec3 N) {
    float k = 2.0 * PI / w.len;
    float c = sqrt(9.81 / k);
    float d = dot(w.dir, xz) * k + c * t + w.phase;
    float sinD = sin(d);
    float cosD = cos(d);
    float wa = w.amp * k;
    N = normalize(vec3(
        -w.dir.x * wa * cosD,
        1.0 - w.steep * wa * sinD,
        -w.dir.y * wa * cosD
    ));
    return w.amp * sinD;
}

void main() {
    vec2 uv = vUv;
    float aspect = max(uRes.x, 1.0) / max(uRes.y, 1.0);

    // Orthographic map of the screen onto the water XZ plane, with the same
    // oblique foreshortening as the diamond grid (screen Y is compressed).
    // Camera is high above; view direction is nearly straight down with a
    // slight SE tilt — never a standing shoreline looking at the horizon.
    // Scale so swell wavelength sits near a few DEFAULT_CELL diamonds, not
    // a cloudy continent-sized blotch under the island.
    float worldScale = 28.0;
    vec2 xz = vec2(
        (uv.x - 0.5) * aspect * worldScale,
        (uv.y - 0.5) * worldScale / OBLIQUE_Y
    );

    // High altitude eye; slight offset so specular isn't dead-center.
    vec3 ro = vec3(xz.x * 0.05, 32.0, xz.y * 0.05 - 4.0);
    vec3 pos = vec3(xz.x, 0.0, xz.y);

    Wave waves[5];
    // Dominant directions ≈ diamond edges (NE–SW / NW–SE). Amps/speeds
    // kept readable in the map margins (in-grid tiles cover the center).
    waves[0] = Wave(normalize(vec2(1.0, 1.0)), 0.55, 8.0, 0.42, 0.1);
    waves[1] = Wave(normalize(vec2(1.0, -1.0)), 0.40, 5.5, 0.38, 1.7);
    waves[2] = Wave(normalize(vec2(0.2, 1.0)), 0.22, 3.2, 0.32, 0.9);
    waves[3] = Wave(normalize(vec2(-0.85, 0.4)), 0.14, 2.0, 0.28, 2.4);
    waves[4] = Wave(normalize(vec2(0.7, -0.3)), 0.09, 1.2, 0.24, 0.4);

    float h = 0.0;
    vec3 N = vec3(0.0, 1.0, 0.0);
    for (int i = 0; i < 5; ++i) {
        vec3 nI;
        h += gerstnerH(pos.xz, waves[i], uTime, nI);
        N += nI - vec3(0.0, 1.0, 0.0);
    }
    N = normalize(N);
    pos.y = h;

    // View from above — Fresnel stays low; water body dominates (not sky).
    vec3 V = normalize(ro - pos);
    float ndotv = max(dot(N, V), 0.0);
    float fres = pow(1.0 - ndotv, 5.0);
    fres = mix(0.04, 0.35, fres);  // capped — aerial, not horizon mirror

    // Top-down depth cue: troughs darker teal, crests a touch cyan.
    float depthHint = clamp(0.45 + h * 0.35 + N.y * 0.25, 0.0, 1.0);
    vec3 water = mix(uDeep, uShallow, depthHint);

    // Soft sky tint in the reflection only (no sky band drawn on screen).
    vec3 R = reflect(-V, N);
    float skyT = clamp(R.y * 0.5 + 0.55, 0.0, 1.0);
    vec3 skyCol = mix(uSkyLow, uSkyHigh, skyT);
    float sun = pow(max(dot(normalize(R), normalize(uSunDir)), 0.0), 96.0);
    skyCol += vec3(0.65, 0.82, 0.92) * sun * 0.4;

    vec3 col = mix(water, skyCol, fres);

    // Subtle crest highlight (cheap aerial foam).
    float crest = smoothstep(0.35, 0.85, h * 1.4 + (1.0 - N.y) * 1.2);
    col = mix(col, vec3(0.55, 0.78, 0.82), crest * 0.14);

    // Soft vignette for HUD contrast — still all water, no horizon fade.
    float vig = smoothstep(1.25, 0.4, length((uv - 0.5) * vec2(1.05, 1.0)));
    col *= mix(0.82, 1.0, vig);

    fragColor = vec4(col, 1.0);
}
"""


def configure_gl_format() -> None:
    """Prefer a 3.3 core context for the Gerstner shaders."""
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setDepthBufferSize(16)
    fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    QSurfaceFormat.setDefaultFormat(fmt)


def ocean_gl_supported() -> bool:
    """True when a real windowing GL surface is available (not Qt offscreen)."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return False
    name = (app.platformName() or "").lower()
    # Smoke / CI use offscreen — keep static PNG there.
    if name in ("offscreen", "minimal", "null", "vnc"):
        return False
    return True


class OceanGLWidget(QOpenGLWidget):
    """Gerstner sea renderer; emits frames for the map to blit as backdrop.

    Mouse-transparent. Kept stacked under the map (or tiny) — Qt often fails to
    composite translucent QWidget siblings over QOpenGLWidget, so the map paints
    ``frameReady`` images instead of relying on see-through stacking.
    """

    frameReady = Signal(object)  # QImage

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, False)
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.NoPartialUpdate)
        self._program: Optional[QOpenGLShaderProgram] = None
        self._vbo: Optional[QOpenGLBuffer] = None
        self._vao: Optional[QOpenGLVertexArrayObject] = None
        self._ready = False
        self._failed = False
        self._t0 = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 fps
        # repaint() forces a synchronous GL frame even when stacked under the map.
        self._timer.timeout.connect(self._tick)
        self.frameSwapped.connect(self._emit_frame)
        self._locs: dict[str, int] = {}

    @property
    def is_alive(self) -> bool:
        return bool(self._ready and not self._failed)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        """Drive animation; stacked-under widgets may skip paintEvent(update)."""
        if self._ready and not self._failed and self.isVisible():
            self.repaint()

    def initializeGL(self) -> None:
        try:
            prog = QOpenGLShaderProgram(self)
            if not prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, VERT_SRC):
                raise RuntimeError(prog.log())
            if not prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, FRAG_SRC):
                raise RuntimeError(prog.log())
            if not prog.link():
                raise RuntimeError(prog.log())
            self._program = prog
            self._locs = {
                "uTime": prog.uniformLocation("uTime"),
                "uRes": prog.uniformLocation("uRes"),
                "uDeep": prog.uniformLocation("uDeep"),
                "uShallow": prog.uniformLocation("uShallow"),
                "uSkyLow": prog.uniformLocation("uSkyLow"),
                "uSkyHigh": prog.uniformLocation("uSkyHigh"),
                "uSunDir": prog.uniformLocation("uSunDir"),
            }

            verts = array.array(
                "f",
                [
                    -1.0, -1.0,
                    1.0, -1.0,
                    -1.0, 1.0,
                    -1.0, 1.0,
                    1.0, -1.0,
                    1.0, 1.0,
                ],
            )
            # Core profile requires a bound VAO before attribute setup / draws.
            vao = QOpenGLVertexArrayObject(self)
            if not vao.create():
                raise RuntimeError("VAO create failed")
            vao.bind()

            vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            if not vbo.create():
                raise RuntimeError("VBO create failed")
            vbo.bind()
            raw = verts.tobytes()
            vbo.allocate(raw, len(raw))
            prog.bind()
            prog.enableAttributeArray(0)
            prog.setAttributeBuffer(0, 0x1406, 0, 2)  # GL_FLOAT
            prog.release()
            vbo.release()
            vao.release()

            self._vao = vao
            self._vbo = vbo
            self._ready = True
            self.start()
        except Exception:
            self._failed = True
            self._ready = False
            self._program = None
            self._vbo = None
            self._vao = None

    def paintGL(self) -> None:
        fn = self.context().functions() if self.context() else None
        if fn is None:
            return
        fn.glClearColor(0.05, 0.12, 0.16, 1.0)
        fn.glClear(0x00004000)  # GL_COLOR_BUFFER_BIT
        if (
            not self._ready
            or self._failed
            or self._program is None
            or self._vbo is None
            or self._vao is None
        ):
            return

        prog = self._program
        prog.bind()
        t = time.perf_counter() - self._t0
        # PySide6: setUniformValue(int, float) does NOT upload floats reliably —
        # use setUniformValue1f or waves freeze on the first frame (uTime stuck).
        prog.setUniformValue1f(self._locs["uTime"], float(t * 1.35))
        prog.setUniformValue(
            self._locs["uRes"],
            QVector2D(float(max(self.width(), 1)), float(max(self.height(), 1))),
        )
        # Deep teal glass / cyan HUD palette (dialog overlays).
        prog.setUniformValue(self._locs["uDeep"], QVector3D(0.05, 0.14, 0.18))
        prog.setUniformValue(self._locs["uShallow"], QVector3D(0.14, 0.48, 0.54))
        prog.setUniformValue(self._locs["uSkyLow"], QVector3D(0.22, 0.38, 0.44))
        prog.setUniformValue(self._locs["uSkyHigh"], QVector3D(0.55, 0.72, 0.78))
        prog.setUniformValue(self._locs["uSunDir"], QVector3D(-0.35, 0.55, 0.75))

        self._vao.bind()
        fn.glDrawArrays(0x0004, 0, 6)  # GL_TRIANGLES
        self._vao.release()
        prog.release()

    def _emit_frame(self) -> None:
        """After swap: hand a *copy* of the FBO to the map blit path."""
        if not self._ready or self._failed:
            return
        try:
            img = self.grabFramebuffer()
            if img is not None and not img.isNull():
                # Detach from GL backing store so later frames cannot alias.
                self.frameReady.emit(img.copy())
        except Exception:
            pass

    def hideEvent(self, event) -> None:
        self.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._ready:
            self.start()
