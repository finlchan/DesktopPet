"""Animated Gerstner ocean backdrop for the Hakoniwa island map.

Recipe follows Vault80 ocean-foam (Three.js WebGPU/TSL SKILL): 16-component
Gerstner spectrum, analytic normals, fold/FOLD_SUM crest coverage, crestDrift
slip + phase skew, inverted Worley rafts + dissolve(). Ported to Qt GLSL for
an aerial look-down fullscreen blit (no WebEngine / WebGPU). Study notes:
project store docs/threejs-ocean-skills-study.md
"""

from __future__ import annotations

import array
import math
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

# ---------------------------------------------------------------------------
# Spectrum (Vault80 buildWaveSet, scaled for aerial margin backdrop)
# ---------------------------------------------------------------------------

WAVE_COUNT = 16
TOTAL_AMP = 2.35
# Spatial scale: Vault80 uses L=140→5.5 on a huge mesh. Aerial map margins need
# shorter wavelengths so several crests fit in the HUD. Same geometric ratio.
_SCALE = 140.0 / 14.0  # → Lmax≈14, Lmin≈0.55


def _build_wave_set(
    count: int = WAVE_COUNT,
    wind_deg: float = 210.0,
    spread_deg: float = 90.0,
    seed: int = 0x5EED,
) -> tuple[list[dict], float]:
    """Match Vault80 `buildWaveSet` (seeded LCG, TOTAL_AMP normalize)."""
    s = seed & 0xFFFFFFFF

    def rnd() -> float:
        nonlocal s
        s = ((s * 1664525) + 1013904223) & 0xFFFFFFFF
        return s / 4294967296.0

    base = math.radians(wind_deg)
    spread = math.radians(spread_deg)
    lmax, lmin = 140.0 / _SCALE, 5.5 / _SCALE
    out: list[dict] = []
    total = 0.0
    for i in range(count):
        t = i / (count - 1) if count > 1 else 0.0
        L = lmax * (lmin / lmax) ** t
        amp = (L / lmax) ** 0.85 * (0.65 + 0.7 * rnd())
        ang = base + (rnd() * 2.0 - 1.0) * spread * (0.35 + 0.85 * t)
        k = (2.0 * math.pi) / L
        out.append(
            {
                "dx": math.cos(ang),
                "dz": math.sin(ang),
                "L": L,
                "amp": amp,
                "phase": rnd() * math.pi * 2.0,
                "k": k,
                "c": math.sqrt(9.81 / k),
            }
        )
        total += amp
    norm = TOTAL_AMP / max(total, 1e-6)
    for w in out:
        w["amp"] *= norm
    fold_sum = sum(w["amp"] * w["k"] for w in out)
    return out, fold_sum


_WAVES, _FOLD_SUM = _build_wave_set()
_WAVE0 = _WAVES[0]
_OMEGA0 = _WAVE0["k"] * _WAVE0["c"]
_WAVE0_C = _WAVE0["c"]


def _glsl_wave_tables() -> str:
    """Bake spectrum as GLSL const arrays (compiled constants like Vault80)."""
    dx = ", ".join(f"{w['dx']:.8f}" for w in _WAVES)
    dz = ", ".join(f"{w['dz']:.8f}" for w in _WAVES)
    amp = ", ".join(f"{w['amp']:.8f}" for w in _WAVES)
    k = ", ".join(f"{w['k']:.8f}" for w in _WAVES)
    c = ", ".join(f"{w['c']:.8f}" for w in _WAVES)
    ph = ", ".join(f"{w['phase']:.8f}" for w in _WAVES)
    return f"""
const float W_DX[{WAVE_COUNT}] = float[]({dx});
const float W_DZ[{WAVE_COUNT}] = float[]({dz});
const float W_AMP[{WAVE_COUNT}] = float[]({amp});
const float W_K[{WAVE_COUNT}] = float[]({k});
const float W_C[{WAVE_COUNT}] = float[]({c});
const float W_PH[{WAVE_COUNT}] = float[]({ph});
const float FOLD_SUM = {_FOLD_SUM:.8f};
const float WAVE0_C = {_WAVE0_C:.8f};
const float OMEGA0 = {_OMEGA0:.8f};
const float W0_DX = {_WAVE0['dx']:.8f};
const float W0_DZ = {_WAVE0['dz']:.8f};
const float W0_PH = {_WAVE0['phase']:.8f};
const float W0_K = {_WAVE0['k']:.8f};
"""


VERT_SRC = """
#version 330 core
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main() {
    vUv = aPos * 0.5 + 0.5;
    gl_Position = vec4(aPos, 0.0, 1.0);
}
"""

# Coastal-breeze–ish defaults (Vault80 presets), aerial-adapted.
FRAG_SRC = (
    """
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
uniform vec3  uFoamCol;

const float PI = 3.14159265;
const float OBLIQUE_Y = 0.65;
const int WAVE_COUNT = 16;

// Sea-state knobs (Coastal breeze / Open ocean blend, aerial).
const float uAmp = 0.62;          // scales TOTAL_AMP spectrum
const float uChop = 0.72;
const float uAbsorb = 0.13;
const float uCrest = 1.35;
const float uCrestThresh = 0.11;
const float uCrestSkew = 2.0;
const float uCrestDrift = 0.80;
const float uCrestCell = 1.05;
const float uCrestBreakup = 0.85;
const float uFoamTight = 1.0;
const float uFoamSoft = 0.48;
const float uBubbleScale = 4.2;
const float uBubbleDensity = 0.22;
const float uBubbleContrast = 0.36;
const float uRipple = 0.32;
const float uRippleSc = 0.09;
const float uReflect = 0.55;
const float uSpec = 1.4;
const float uSss = 0.85;

"""
    + _glsl_wave_tables()
    + """

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

// Squared-distance Worley (Vault80 mx_worley metric 1) — 0 at cell centres.
float worleySq(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    float d = 1e6;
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

// Inverted Worley → bubble rafts (not cell walls).
float cells(vec2 xz, float scale, float tight) {
    return 1.0 - clamp(worleySq(xz * scale) * tight, 0.0, 1.0);
}

// Coverage → foam area. Zero cover sits above pattern max (no ocean speckles).
float dissolve(float pattern, float cover, float soft) {
    float span = 1.0 + soft * 2.0;
    float centre = (1.0 - cover) * span - soft;
    return clamp(smoothstep(centre - soft, centre + soft, pattern), 0.0, 1.0);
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
        p = p * 2.02 + vec2(17.1, 9.3);
    }
    return v;
}

// Fractal noise with time on a third axis (Vault80 ripple / grain).
float fbm3(vec3 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; ++i) {
        v += a * valueNoise(p.xy + p.z * 1.7 + float(i) * 13.1);
        a *= 0.5;
        p *= 2.05;
    }
    return v;
}

struct WaveField {
    float h;
    vec3  N;
    vec3  T;
    vec3  B;
    float fold;
};

WaveField gerstner(vec2 xz, float t) {
    float dx = 0.0, dy = 0.0, dz = 0.0;
    float tx = 1.0, ty = 0.0, tz = 0.0;
    float bx = 0.0, by = 0.0, bz = 1.0;
    float fold = 0.0;
    float ampScale = uAmp;
    float Q = uChop;

    for (int i = 0; i < WAVE_COUNT; ++i) {
        float A = ampScale * W_AMP[i];
        float k = W_K[i];
        float WA = A * k;
        vec2 dir = vec2(W_DX[i], W_DZ[i]);
        float f = dot(xz, dir) * k - t * k * W_C[i] + W_PH[i];
        float sf = sin(f);
        float cf = cos(f);
        float QWAs = Q * WA * sf;

        dx += Q * A * dir.x * cf;
        dy += A * sf;
        dz += Q * A * dir.y * cf;

        tx -= QWAs * dir.x * dir.x;
        ty += WA * dir.x * cf;
        tz -= QWAs * dir.x * dir.y;

        bx -= QWAs * dir.x * dir.y;
        by += WA * dir.y * cf;
        bz -= QWAs * dir.y * dir.y;

        fold += QWAs;
    }

    WaveField w;
    w.h = dy;
    w.T = normalize(vec3(tx, ty, tz));
    w.B = normalize(vec3(bx, by, bz));
    w.N = normalize(cross(w.B, w.T));
    w.fold = fold;
    return w;
}

void main() {
    vec2 uv = vUv;
    float aspect = max(uRes.x, 1.0) / max(uRes.y, 1.0);

    // Aerial look-down world map matching oblique tile foreshortening.
    float worldScale = 22.0;
    vec2 xz = vec2(
        (uv.x - 0.5) * aspect * worldScale,
        (uv.y - 0.5) * worldScale / OBLIQUE_Y
    );

    WaveField w = gerstner(xz, uTime);
    vec3 N = w.N;
    vec3 T = w.T;
    vec3 B = w.B;

    // Ripples: time on 3rd axis, finite-diff into tangent space (Vault80).
    vec3 np = vec3(xz * uRippleSc, uTime * 0.35);
    float e = 0.09;
    float h0 = fbm3(np);
    float hx = fbm3(np + vec3(e, 0.0, 0.0));
    float hz = fbm3(np + vec3(0.0, e, 0.0));
    vec3 nRip = normalize(vec3((h0 - hx) / e, 1.0, (h0 - hz) / e));
    // Map ripple from tangent frame ≈ (T, N, B) loosely onto world.
    N = normalize(N + (T * nRip.x + B * nRip.z) * uRipple);
    N.y = max(N.y, 0.06);
    N = normalize(N);

    // Aerial camera above the patch.
    vec3 pos = vec3(xz.x, w.h, xz.y);
    vec3 ro = vec3(xz.x * 0.02, 18.0, xz.y * 0.02 - 1.5);
    vec3 V = normalize(ro - pos);
    float NoV = max(dot(N, V), 0.0);
    float F = 0.02 + 0.98 * pow(1.0 - NoV, 5.0);

    // Fake water column (no baked seabed): troughs thicker, faces thinner.
    float column = max(1.35 - w.h * 0.55, 0.18);
    float thick = column / max(V.y, 0.22);

    // Beer-Lambert — red dies first (Vault80 absorb * vec3(1, 0.42, 0.28)).
    vec3 absorb = vec3(1.0, 0.42, 0.28) * uAbsorb;
    vec3 trans = exp(-thick * absorb);
    float inScatter = 1.0 - exp(-thick * uAbsorb * 0.55);
    vec3 body = mix(uDeep, uShallow, exp(-thick * uAbsorb * 0.65));
    // Aerial: no refracted bed — body + in-scatter stands in for refrCol.
    vec3 water = body * (0.55 + 0.45 * inScatter) + uShallow * trans * 0.35;

    // SSS through peaks.
    float lift = clamp(w.h * 0.35, 0.0, 1.0);
    vec3 L = normalize(uSunDir);
    float backLit = pow(clamp(dot(V, -L) * 0.5 + 0.5, 0.0, 1.0), 3.0);
    water += uShallow * lift * backLit * uSss * 0.55;

    // Sky Fresnel (stand-in for planar reflection).
    vec3 R = reflect(-V, N);
    float skyT = clamp(R.y * 0.5 + 0.55, 0.0, 1.0);
    vec3 skyCol = mix(uSkyLow, uSkyHigh, skyT);
    float sun = pow(max(dot(normalize(R), L), 0.0), 64.0);
    skyCol += vec3(0.9, 0.95, 1.0) * sun * 0.45;
    vec3 col = mix(water, skyCol, F * uReflect);

    float NoL = max(dot(N, L), 0.0);
    // Cheap GGX-ish glint.
    vec3 H = normalize(L + V);
    float a = 0.11;
    float a2 = a * a * a * a;
    float NoH = clamp(dot(N, H), 0.0, 1.0);
    float den = NoH * NoH * (a2 - 1.0) + 1.0;
    float ggx = a2 / (den * den * PI + 1e-5);
    float spec = min(ggx * F * NoL * uSpec, 8.0);

    // ----- Crest foam (Vault80): drift + phase skew + fold/FOLD_SUM + dissolve -----
    vec2 w0dir = vec2(W0_DX, W0_DZ);
    float phi0 = dot(xz, w0dir) * W0_K - uTime * OMEGA0 + W0_PH;

    // Drift < 1 → foam slips backwards down the face.
    vec2 crestUV = xz - w0dir * (uTime * uCrestDrift * WAVE0_C);

    float grain = fbm3(vec3(crestUV * 0.5, uTime * 0.08)) * 0.5 + 0.5;

    // Peak of dominant component at π/2; skew parks foam on the back.
    float sinceCrest = fract((PI * 0.5 - phi0) / (PI * 2.0));
    float skew = exp(-sinceCrest * uCrestSkew);

    float foldNorm = (w.fold / max(FOLD_SUM, 1e-4)) * uCrest;
    float crestCover = smoothstep(uCrestThresh, uCrestThresh + 0.12, foldNorm)
                     * skew
                     * (grain * 0.55 + 0.6);
    crestCover = clamp(crestCover, 0.0, 1.0);

    float clump = cells(crestUV, uCrestCell, uFoamTight);
    float crestLace = dissolve(clump, crestCover, uFoamSoft);
    float crest = mix(crestCover, crestLace, uCrestBreakup);

    // Secondary multi-dir foam from residual fold (other components) — light.
    float foldExtra = clamp(foldNorm * 0.45, 0.0, 1.0);
    vec2 crestUV2 = xz - vec2(W_DX[3], W_DZ[3]) * (uTime * 0.72 * W_C[3]);
    float clump2 = cells(crestUV2 * 1.15 + 3.7, uCrestCell * 1.25, uFoamTight);
    float lace2 = dissolve(clump2, foldExtra * skew * 0.7, uFoamSoft);
    float foam = clamp(max(crest, lace2 * 0.55), 0.0, 1.0);

    // Bubble tone modulates foam (dark gaps), not additive white.
    float speck = cells(crestUV + vec2(11.3, 5.7), uBubbleScale, 1.6);
    float froth = dissolve(speck, uBubbleDensity, 0.3);
    float bubbleTone = 1.0 + (froth * 2.0 - 1.0) * uBubbleContrast;

    col += vec3(0.85, 0.92, 0.98) * spec * (1.0 - foam * 0.75);
    vec3 foamLit = uFoamCol * (max(NoL, 0.25) * 0.85 + 0.55) * bubbleTone;
    col = mix(col, foamLit, foam);

    float vig = smoothstep(1.25, 0.4, length((uv - 0.5) * vec2(1.05, 1.0)));
    col *= mix(0.9, 1.0, vig);

    fragColor = vec4(col, 1.0);
}
"""
)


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
        self._timer.timeout.connect(self._tick)
        self.frameSwapped.connect(self._emit_frame)
        self._locs: dict[str, int] = {}
        self._fail_log = ""

    @property
    def is_alive(self) -> bool:
        return bool(self._ready and not self._failed)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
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
                "uFoamCol": prog.uniformLocation("uFoamCol"),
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
        except Exception as exc:
            self._failed = True
            self._ready = False
            self._fail_log = str(exc)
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
        # PySide6: setUniformValue(int, float) does NOT upload floats reliably.
        prog.setUniformValue1f(self._locs["uTime"], float(t * 1.35))
        prog.setUniformValue(
            self._locs["uRes"],
            QVector2D(float(max(self.width(), 1)), float(max(self.height(), 1))),
        )
        # Coastal-breeze / HUD teal–cyan (Vault80 deep/shallow range).
        prog.setUniformValue(self._locs["uDeep"], QVector3D(0.02, 0.165, 0.227))  # #052a3a
        prog.setUniformValue(self._locs["uShallow"], QVector3D(0.12, 0.56, 0.60))  # #1f8f9a-ish
        prog.setUniformValue(self._locs["uSkyLow"], QVector3D(0.25, 0.42, 0.48))
        prog.setUniformValue(self._locs["uSkyHigh"], QVector3D(0.62, 0.76, 0.81))
        prog.setUniformValue(self._locs["uSunDir"], QVector3D(-0.35, 0.55, 0.75))
        prog.setUniformValue(self._locs["uFoamCol"], QVector3D(0.92, 0.96, 0.98))

        self._vao.bind()
        fn.glDrawArrays(0x0004, 0, 6)  # GL_TRIANGLES
        self._vao.release()
        prog.release()

    def _emit_frame(self) -> None:
        if not self._ready or self._failed:
            return
        try:
            img = self.grabFramebuffer()
            if img is not None and not img.isNull():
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
