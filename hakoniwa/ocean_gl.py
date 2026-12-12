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
# Multi-direction Gerstner + crest foam (Vault 80–style fold / dissolve).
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
const float OBLIQUE_Y = 0.65;  // hakoniwa.grid.OBLIQUE_Y_SCALE
const int WAVE_COUNT = 12;

struct Wave {
    vec2  dir;
    float amp;
    float len;
    float steep;
    float phase;
};

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

// Cheap Worley (squared dist) for foam raft dissolve.
float worley(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    float d = 1.0;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            vec2 g = vec2(float(x), float(y));
            vec2 o = vec2(hash21(i + g), hash21(i + g + 19.7));
            vec2 r = g + o - f;
            d = min(d, dot(r, r));
        }
    }
    return d;
}

float valueNoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; ++i) {
        v += a * valueNoise(p);
        a *= 0.5;
        p = p * 2.07 + vec2(17.1, 9.3);
    }
    return v;
}

// Classic Gerstner: height A*sin, chop Q*A*dir*cos, fold Q*A*k*sin.
void gerstner(
    vec2 xz, Wave w, float t,
    inout float h,
    inout vec3 tangent, inout vec3 binormal,
    inout float foldSum, inout float foldMax
) {
    float k = 2.0 * PI / max(w.len, 0.01);
    float c = sqrt(9.81 / k);
    float theta = dot(w.dir, xz) * k - c * t + w.phase;
    float s = sin(theta);
    float co = cos(theta);
    float Q = w.steep;
    float A = w.amp;
    float QA = Q * A;

    h += A * s;
    tangent += vec3(
        -w.dir.x * w.dir.x * QA * k * s,
        w.dir.x * A * k * co,
        -w.dir.x * w.dir.y * QA * k * s
    );
    binormal += vec3(
        -w.dir.x * w.dir.y * QA * k * s,
        w.dir.y * A * k * co,
        -w.dir.y * w.dir.y * QA * k * s
    );
    foldSum += QA * k * s;
    foldMax += A * k;  // normalize later; chop inside foldSum
}

void buildSpectrum(inout Wave waves[WAVE_COUNT]) {
    // Randomized multi-direction spectrum — full 360°, no preferred march axis.
    float Lmax = 8.5;
    float Lmin = 0.85;
    for (int i = 0; i < WAVE_COUNT; ++i) {
        float fi = float(i) + 0.5;
        float tL = fi / float(WAVE_COUNT);
        float L = Lmax * pow(Lmin / Lmax, tL);
        float h0 = hash21(vec2(0.17, fi * 2.3));
        float h1 = hash21(vec2(fi * 4.1, 0.91));
        float h2 = hash21(vec2(1.3, fi * 0.77));
        float h3 = hash21(vec2(fi * 1.9, 3.7));
        // Golden-angle spacing + jitter → even coverage around the circle.
        float ang = fi * 2.399963 + h0 * 1.7 + (h1 - 0.5) * mix(0.4, 1.8, tL);
        vec2 dir = normalize(vec2(cos(ang), sin(ang)));
        float amp = 0.48 * pow(L / Lmax, 0.8) * mix(0.8, 1.25, h3);
        float steep = mix(0.8, 0.32, tL) * mix(0.9, 1.15, h2);
        float phase = h1 * 6.28318;
        waves[i] = Wave(dir, amp, L, clamp(steep, 0.2, 0.92), phase);
    }
}

void main() {
    vec2 uv = vUv;
    float aspect = max(uRes.x, 1.0) / max(uRes.y, 1.0);

    float worldScale = 22.0;
    vec2 xz0 = vec2(
        (uv.x - 0.5) * aspect * worldScale,
        (uv.y - 0.5) * worldScale / OBLIQUE_Y
    );

    Wave waves[WAVE_COUNT];
    buildSpectrum(waves);

    // Gerstner also shifts XZ (choppy); iterate once from xz0.
    vec2 xz = xz0;
    float h = 0.0;
    vec3 tangent = vec3(1.0, 0.0, 0.0);
    vec3 binormal = vec3(0.0, 0.0, 1.0);
    float foldSum = 0.0;
    float foldMax = 0.0;
    for (int i = 0; i < WAVE_COUNT; ++i) {
        Wave w = waves[i];
        float k = 2.0 * PI / max(w.len, 0.01);
        float c = sqrt(9.81 / k);
        float theta = dot(w.dir, xz0) * k - c * uTime + w.phase;
        float co = cos(theta);
        xz += w.dir * (w.steep * w.amp * co);
    }
    for (int i = 0; i < WAVE_COUNT; ++i) {
        gerstner(xz0, waves[i], uTime, h, tangent, binormal, foldSum, foldMax);
    }
    vec3 N = normalize(cross(binormal, tangent));
    vec3 pos = vec3(xz.x, h, xz.y);
    vec3 ro = vec3(xz0.x * 0.03, 26.0, xz0.y * 0.03 - 2.5);

    vec3 V = normalize(ro - pos);
    float ndotv = max(dot(N, V), 0.0);
    float fres = mix(0.06, 0.42, pow(1.0 - ndotv, 4.0));

    // Higher contrast trough → crest for aerial readability.
    float depthHint = clamp(0.35 + h * 0.55 + N.y * 0.2, 0.0, 1.0);
    vec3 water = mix(uDeep, uShallow, depthHint);

    vec2 nUv = xz0 * 0.7 + vec2(uTime * 0.15, -uTime * 0.11);
    N = normalize(N + vec3((fbm(nUv) - 0.5) * 0.22, 0.0, (fbm(nUv + 9.0) - 0.5) * 0.22));

    vec3 R = reflect(-V, N);
    float skyT = clamp(R.y * 0.5 + 0.55, 0.0, 1.0);
    vec3 skyCol = mix(uSkyLow, uSkyHigh, skyT);
    float sun = pow(max(dot(normalize(R), normalize(uSunDir)), 0.0), 64.0);
    skyCol += vec3(0.75, 0.88, 0.96) * sun * 0.5;

    vec3 col = mix(water, skyCol, fres);

    // Crest foam: fold + height peaks, Worley dissolve into whitecap rafts.
    float foldN = foldSum / max(foldMax * 0.55, 1e-4);
    float crest = clamp(
        smoothstep(0.18, 0.55, foldN) * 0.85
        + smoothstep(0.12, 0.5, h) * 0.55
        + smoothstep(0.95, 0.7, N.y) * 0.35,
        0.0, 1.0);

    vec2 foamUv = xz0 * vec2(1.25, 1.4)
                + vec2(uTime * 0.5, -uTime * 0.22)
                + vec2(-uTime * 0.18, uTime * 0.4);
    float cells = 1.0 - worley(foamUv * 2.2);
    float cells2 = 1.0 - worley(foamUv * 4.8 + 4.1);
    float grain = fbm(foamUv * 3.8 + uTime * 0.16);
    float cover = crest * mix(0.45, 1.0, grain);
    float soft = 0.15;
    float centre = (1.0 - cover) * (1.0 + soft * 2.0) - soft;
    float foam = smoothstep(centre - soft, centre + soft, cells);
    foam *= mix(0.55, 1.0, cells2);
    foam *= crest;

    vec3 foamCol = vec3(0.94, 0.97, 0.99);
    col = mix(col, foamCol, clamp(foam * 0.9, 0.0, 0.88));

    float vig = smoothstep(1.25, 0.4, length((uv - 0.5) * vec2(1.05, 1.0)));
    col *= mix(0.86, 1.0, vig);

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
        prog.setUniformValue1f(self._locs["uTime"], float(t * 1.55))
        prog.setUniformValue(
            self._locs["uRes"],
            QVector2D(float(max(self.width(), 1)), float(max(self.height(), 1))),
        )
        # Deep teal glass / cyan HUD palette (dialog overlays).
        prog.setUniformValue(self._locs["uDeep"], QVector3D(0.04, 0.12, 0.16))
        prog.setUniformValue(self._locs["uShallow"], QVector3D(0.16, 0.52, 0.58))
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
