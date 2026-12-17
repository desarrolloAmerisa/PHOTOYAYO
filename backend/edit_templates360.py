"""
Plantillas de edición para la Cabina 360 (ECA MID).

Una plantilla es una "receta" guardada en templates360.json + una carpeta con
sus archivos (música, logo, marco, intro, cierre, adorno animado, LUT, fuente).
Se arma desde la interfaz sin programar; aquí se convierte en comandos ffmpeg.

Proceso de render (2 fases, una sola compresión final de calidad):
  Fase A  → cada tramo del video del invitado (y la intro / el cierre) se
            recorta, se ajusta al formato de salida, se le cambia la velocidad,
            reversa, zoom, sacudida, congelado y color. Se guarda casi sin
            pérdida (crf 12) en una carpeta de trabajo.
  Fase B  → se unen los tramos con transiciones (xfade / acrossfade) y encima
            van marco, logo, adorno animado, textos, glitch y música.
            Aquí se codifica una sola vez en calidad alta (NVIDIA si hay).
"""

from __future__ import annotations

import copy
import json
import math
import re
import shutil
import subprocess
import threading
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_ROOT = ROOT / "templates360"
TEMPLATES_FILE = ROOT / "templates360.json"
FILTERS_ROOT = ROOT / "filters"
FILTERS_FILE = ROOT / "filters.json"

# ── Catálogos que usa la interfaz ────────────────────────────────────────────

TRANSITIONS = {
    "corte":       "Corte directo",
    "fade":        "Desvanecido",
    "fadewhite":   "Destello blanco",
    "fadeblack":   "Fundido a negro",
    "dissolve":    "Disolución",
    "zoomin":      "Zoom",
    "circleopen":  "Círculo que abre",
    "circleclose": "Círculo que cierra",
    "radial":      "Radial (reloj)",
    "slideleft":   "Deslizar a la izquierda",
    "slideright":  "Deslizar a la derecha",
    "slideup":     "Deslizar hacia arriba",
    "slidedown":   "Deslizar hacia abajo",
    "smoothleft":  "Barrido suave izquierda",
    "smoothright": "Barrido suave derecha",
    "smoothup":    "Barrido suave arriba",
    "smoothdown":  "Barrido suave abajo",
    "wipeleft":    "Cortina izquierda",
    "wiperight":   "Cortina derecha",
    "wipeup":      "Cortina arriba",
    "wipedown":    "Cortina abajo",
    "pixelize":    "Pixelado",
    "hblur":       "Desenfoque horizontal",
    "distance":    "Distancia",
    "diagtl":      "Diagonal",
    "hlslice":     "Rebanadas horizontales",
    "vuslice":     "Rebanadas verticales",
    "squeezeh":    "Apretar horizontal",
    "squeezev":    "Apretar vertical",
    "rectcrop":    "Rectángulo",
    "circlecrop":  "Círculo",
    "horzopen":    "Abrir horizontal",
    "vertopen":    "Abrir vertical",
    "coverleft":   "Cubrir izquierda",
    "revealright": "Revelar derecha",
}

FORMATS = {
    "9:16":     (1080, 1920),
    "1:1":      (1080, 1080),
    "4:5":      (1080, 1350),
    "16:9":     (1920, 1080),
    "original": None,
}

ASSET_KINDS = {
    "music":   {"label": "Música",          "exts": [".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac"]},
    "logo":    {"label": "Logo",            "exts": [".png", ".webp"]},
    "frame":   {"label": "Marco",           "exts": [".png", ".webp"]},
    "intro":   {"label": "Intro",           "exts": [".mp4", ".mov", ".m4v", ".webm"]},
    "outro":   {"label": "Cierre",          "exts": [".mp4", ".mov", ".m4v", ".webm"]},
    "overlay": {"label": "Adorno animado",  "exts": [".mp4", ".mov", ".webm", ".m4v"]},
    "lut":     {"label": "LUT propio",      "exts": [".cube"]},
    "font":    {"label": "Tipografía",      "exts": [".ttf", ".otf"]},
}

DEFAULT_TEMPLATE = {
    "name": "Nueva plantilla",
    "segments": [
        {"from": 0, "to": 2, "speed": 1.0, "reverse": False, "boomerang": False,
         "freeze": 0, "zoom": "none", "zoomAmount": 15, "shake": False, "transition": None},
        {"from": 2, "to": 5, "speed": 0.5, "reverse": False, "boomerang": False,
         "freeze": 0, "zoom": "in", "zoomAmount": 12, "shake": False, "transition": None},
        {"from": 2, "to": 5, "speed": 1.5, "reverse": True, "boomerang": False,
         "freeze": 0, "zoom": "none", "zoomAmount": 15, "shake": False, "transition": None},
    ],
    "transition": {"type": "fadewhite", "duration": 0.35},
    "color": {"lut": "none", "lutStrength": 100, "brightness": 0, "contrast": 100,
              "saturation": 100, "vignette": 0, "sharpen": 0, "grain": 0},
    "frame": {"source": "event"},
    "logo": {"position": "bottom-right", "size": 18, "opacity": 90, "margin": 4},
    "audio": {"musicVolume": 100, "originalVolume": 0, "fadeIn": 0.3, "fadeOut": 1.0,
              "musicStart": 0},
    "texts": [],
    "intro": {"transition": "fade", "duration": 0.4},
    "outro": {"transition": "fade", "duration": 0.4},
    "decorOnIntroOutro": False,
    "overlay": {"mode": "greenscreen", "keyColor": "#00FF00", "similarity": 30,
                "opacity": 100},
    "smoothSlowmo": False,
    "beats": {"enabled": False, "times": [], "bpm": None},
    "glitch": {"enabled": False, "intensity": 50, "duration": 0.3},
    "output": {"format": "9:16", "extra": "none", "fps": 60, "maxDuration": 0,
               "fadeOutEnd": True, "gpu": True},
}

DEFAULT_TEXT = {
    "text": "{evento}", "size": 80, "color": "#FFFFFF", "position": "bottom",
    "offset": 0, "start": 0, "end": 0, "animation": "fade", "shadow": True,
    "box": False, "boxColor": "#000000", "boxOpacity": 40,
}


def _merge(defaults, data):
    """Rellena con valores por defecto lo que falte (sin borrar nada)."""
    if isinstance(defaults, dict) and isinstance(data, dict):
        out = {k: _merge(v, data.get(k)) if k in data else copy.deepcopy(v)
               for k, v in defaults.items()}
        for k, v in data.items():
            if k not in out:
                out[k] = v
        return out
    return copy.deepcopy(defaults) if data is None else data


def _num(v, default, lo=None, hi=None):
    try:
        x = float(v)
        if math.isnan(x) or math.isinf(x):
            raise ValueError
    except (TypeError, ValueError):
        x = float(default)
    if lo is not None:
        x = max(lo, x)
    if hi is not None:
        x = min(hi, x)
    return x


def _hex(color: str, default="FFFFFF") -> str:
    c = (color or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        c = default
    return c.upper()


# ══════════════════════════════════════════════════════════════════════════════
#  Almacén de plantillas
# ══════════════════════════════════════════════════════════════════════════════

class TemplateStore:
    def __init__(self):
        self.templates: dict[str, dict] = {}
        self._lock = threading.Lock()
        TEMPLATES_ROOT.mkdir(exist_ok=True)
        self._load()

    def _load(self):
        if TEMPLATES_FILE.exists():
            try:
                data = json.loads(TEMPLATES_FILE.read_text(encoding="utf-8"))
                self.templates = {t["id"]: t for t in data.get("templates", [])}
            except Exception:
                self.templates = {}

    def _save(self):
        with self._lock:
            TEMPLATES_FILE.write_text(
                json.dumps({"templates": list(self.templates.values())},
                           indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def dir(self, tid: str) -> Path:
        return TEMPLATES_ROOT / tid

    def list(self) -> list[dict]:
        return sorted((self.public(t) for t in self.templates.values()),
                      key=lambda t: t.get("createdAt", ""))

    def get(self, tid: str) -> dict | None:
        t = self.templates.get(tid)
        return _merge(DEFAULT_TEMPLATE, t) if t else None

    def public(self, t: dict) -> dict:
        full = _merge(DEFAULT_TEMPLATE, t)
        full["assets"] = {k: bool(self.asset_path(t["id"], k)) for k in ASSET_KINDS}
        return full

    def create(self, data: dict | None = None) -> dict:
        tid = uuid.uuid4().hex[:8]
        t = _merge(DEFAULT_TEMPLATE, data or {})
        t["id"] = tid
        t["createdAt"] = datetime.now().isoformat(timespec="seconds")
        t["name"] = (str(t.get("name") or "").strip() or "Nueva plantilla")[:80]
        t.pop("assets", None)
        self.dir(tid).mkdir(parents=True, exist_ok=True)
        self.templates[tid] = t
        self._save()
        return self.public(t)

    def update(self, tid: str, data: dict) -> dict | None:
        if tid not in self.templates:
            return None
        cur = self.templates[tid]
        data = dict(data or {})
        for k in ("id", "createdAt", "assets"):
            data.pop(k, None)
        cur.update(data)
        cur["name"] = (str(cur.get("name") or "").strip() or "Sin nombre")[:80]
        cur["updatedAt"] = datetime.now().isoformat(timespec="seconds")
        self._save()
        return self.public(cur)

    def duplicate(self, tid: str) -> dict | None:
        src = self.templates.get(tid)
        if not src:
            return None
        data = copy.deepcopy(src)
        data["name"] = f"{src.get('name', 'Plantilla')} (copia)"
        new = self.create(data)
        for k in ASSET_KINDS:
            p = self.asset_path(tid, k)
            if p:
                shutil.copy2(p, self.dir(new["id"]) / p.name)
        return self.public(self.templates[new["id"]])

    def delete(self, tid: str) -> bool:
        if tid not in self.templates:
            return False
        shutil.rmtree(self.dir(tid), ignore_errors=True)
        del self.templates[tid]
        self._save()
        return True

    # ── Archivos de la plantilla ─────────────────────────────────────────────

    def asset_path(self, tid: str, kind: str) -> Path | None:
        d = self.dir(tid)
        if kind not in ASSET_KINDS or not d.is_dir():
            return None
        for p in d.glob(f"{kind}.*"):
            if p.is_file():
                return p
        return None

    def set_asset(self, tid: str, kind: str, filename: str, data: bytes) -> tuple[dict | None, str | None]:
        if tid not in self.templates:
            return None, "Plantilla no encontrada"
        if kind not in ASSET_KINDS:
            return None, "Tipo de archivo no válido"
        ext = Path(filename or "").suffix.lower()
        if ext not in ASSET_KINDS[kind]["exts"]:
            return None, f"{ASSET_KINDS[kind]['label']}: usa {', '.join(ASSET_KINDS[kind]['exts'])}"
        self.remove_asset(tid, kind)
        d = self.dir(tid)
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{kind}{ext}").write_bytes(data)
        if kind == "music":
            # el ritmo detectado era de la canción anterior
            b = self.templates[tid].setdefault("beats", {})
            b["times"], b["bpm"] = [], None
            self._save()
        return self.public(self.templates[tid]), None

    def remove_asset(self, tid: str, kind: str) -> bool:
        d = self.dir(tid)
        ok = False
        for p in d.glob(f"{kind}.*") if d.is_dir() else []:
            p.unlink(missing_ok=True)
            ok = True
        return ok


def list_lut_filters() -> list[dict]:
    """LUTs que ya existen en la cabina de fotos (filters.json)."""
    try:
        data = json.loads(FILTERS_FILE.read_text(encoding="utf-8"))
        return [{"id": f["id"], "name": f.get("name") or f["id"]}
                for f in data.get("filters", [])
                if (FILTERS_ROOT / f["id"] / "lut.cube").is_file()]
    except Exception:
        return []


# ══════════════════════════════════════════════════════════════════════════════
#  Utilidades ffmpeg
# ══════════════════════════════════════════════════════════════════════════════

class RenderError(RuntimeError):
    pass


def probe(ffprobe: str, path: Path) -> dict:
    r = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,avg_frame_rate,duration:stream_tags=rotate"
         ":stream_side_data=rotation",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace",
    )
    try:
        info = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        info = {}
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = _num((info.get("format") or {}).get("duration"), 0)
    if not dur and v:
        dur = _num(v.get("duration"), 0)
    w, h = (int(v.get("width") or 0), int(v.get("height") or 0)) if v else (0, 0)
    rot = 0
    if v:
        rot = int(_num((v.get("tags") or {}).get("rotate"), 0))
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(_num(sd.get("rotation"), 0))
    if abs(rot) % 180 == 90:  # video de celular grabado "de lado"
        w, h = h, w
    fps = 30.0
    if v and v.get("avg_frame_rate") and "/" in v["avg_frame_rate"]:
        n, d = v["avg_frame_rate"].split("/")
        if _num(d, 0) > 0:
            fps = _num(n, 30) / _num(d, 1)
    return {"duration": dur, "width": w, "height": h, "fps": fps or 30.0,
            "hasVideo": v is not None, "hasAudio": a is not None}


def atempo_chain(speed: float) -> list[str]:
    """atempo solo acepta 0.5–2 por paso: se encadena."""
    parts = []
    s = speed
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        parts.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 1e-3:
        parts.append(f"atempo={s:.5f}")
    return parts


def _xfade_name(t: str) -> str:
    return t if t in TRANSITIONS else "fade"


# ══════════════════════════════════════════════════════════════════════════════
#  Detección de ritmo (para cortes al ritmo de la música)
# ══════════════════════════════════════════════════════════════════════════════

def detect_beats(ffmpeg: str, music: Path, max_seconds: float = 90) -> dict:
    import numpy as np

    sr, hop, win = 22050, 256, 1024
    r = subprocess.run(
        [ffmpeg, "-v", "error", "-t", str(max_seconds), "-i", str(music),
         "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        capture_output=True, timeout=120,
    )
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    if x.size < sr * 2:
        raise RenderError("La canción es muy corta o no se pudo leer")
    n = 1 + (x.size - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(win)[None, :].astype(np.float32)
    mag = np.log1p(np.abs(np.fft.rfft(frames, axis=1)))
    flux = np.maximum(0, np.diff(mag, axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    flux = flux - np.convolve(flux, np.ones(16) / 16, mode="same")
    flux = np.maximum(flux, 0)
    flux /= (flux.max() or 1)
    fr = sr / hop

    # Tempo y fase: se prueba una rejilla de BPM (con decimales) y desfases,
    # y se queda la que junta más energía de golpes (preferencia suave por ~120).
    m = flux.size
    best_score, bpm, best_off = -1.0, 120.0, 0.0
    for cand in np.arange(70.0, 180.01, 0.25):
        period = fr * 60.0 / cand
        k = np.arange(0, m / period - 1)
        offs = np.arange(0, period, 0.5)
        pos = np.rint(offs[:, None] + k[None, :] * period).astype(int)
        pos = np.clip(pos, 0, m - 1)
        sc = flux[pos].mean(axis=1)
        j = int(np.argmax(sc))
        score = sc[j] * np.exp(-0.5 * (np.log2(cand / 120.0) / 1.2) ** 2)
        if score > best_score:
            best_score, bpm, best_off = score, float(cand), float(offs[j])
    period = fr * 60.0 / bpm
    times = [round((best_off + i * period) / fr, 3) for i in range(int((m - best_off) / period))]
    return {"bpm": round(bpm, 1), "times": times}


# ══════════════════════════════════════════════════════════════════════════════
#  Render
# ══════════════════════════════════════════════════════════════════════════════

class Renderer:
    def __init__(self, ffmpeg: str, ffprobe: str, log=None):
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.log = log or (lambda msg: print(f"[plantilla] {msg}"))
        self._nvenc_ok: bool | None = None

    # ── ejecución ────────────────────────────────────────────────────────────
    def _run(self, cmd: list[str], cwd: Path, out: Path | None = None, timeout=900):
        self.log(" ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd[:6])) + " …")
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            tail = (r.stderr or "").strip().splitlines()[-6:]
            raise RenderError("ffmpeg: " + " | ".join(tail)[-700:])
        if out is not None and (not out.is_file() or out.stat().st_size < 2048):
            raise RenderError(f"ffmpeg no generó {out.name}")
        return r

    def nvenc_available(self, cwd: Path) -> bool:
        if self._nvenc_ok is None:
            try:
                r = subprocess.run(
                    [self.ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                     "color=black:s=256x256:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-"],
                    cwd=str(cwd), capture_output=True, text=True, timeout=30,
                    encoding="utf-8", errors="replace")
                self._nvenc_ok = r.returncode == 0
            except Exception:
                self._nvenc_ok = False
            self.log(f"Tarjeta NVIDIA para codificar: {'sí' if self._nvenc_ok else 'no (se usa CPU)'}")
        return self._nvenc_ok

    # ── geometría de salida ──────────────────────────────────────────────────
    @staticmethod
    def output_size(fmt: str, src_w: int, src_h: int, preview: bool) -> tuple[int, int]:
        size = FORMATS.get(fmt)
        if size is None:  # original
            if src_w <= 0 or src_h <= 0:
                size = (1080, 1920)
            elif src_h >= src_w:
                size = (1080, int(round(1080 * src_h / src_w / 2)) * 2)
            else:
                size = (int(round(1080 * src_w / src_h / 2)) * 2, 1080)
        w, h = size
        if preview:
            w, h = int(w // 2 // 2) * 2, int(h // 2 // 2) * 2
        return w, h

    # ── plan de tramos ───────────────────────────────────────────────────────
    def plan_segments(self, tpl: dict, src_dur: float) -> list[dict]:
        segs = []
        for s in tpl.get("segments") or []:
            a = _num(s.get("from"), 0, 0)
            to_raw = s.get("to")
            b = src_dur if to_raw in (None, "", "fin", "end") else _num(to_raw, src_dur, 0)
            if b <= 0 or b > src_dur:
                b = src_dur
            a = min(a, max(0.0, src_dur - 0.2))
            if b - a < 0.15:
                continue
            seg = dict(s)
            seg["from"], seg["to"] = round(a, 3), round(b, 3)
            seg["speed"] = _num(s.get("speed"), 1, 0.1, 4)
            seg["freeze"] = _num(s.get("freeze"), 0, 0, 5)
            segs.append(seg)
        if not segs:  # plantilla vacía: todo el video a velocidad normal
            segs = [{"from": 0, "to": round(src_dur, 3), "speed": 1.0, "freeze": 0}]
        return segs

    @staticmethod
    def seg_out_len(seg: dict) -> float:
        base = (seg["to"] - seg["from"]) / seg["speed"]
        if seg.get("boomerang"):
            base *= 2
        return base + seg.get("freeze", 0)

    def transitions_between(self, tpl: dict, segs: list[dict]) -> list[dict]:
        """Transición de entrada de cada tramo (la del primero no se usa)."""
        default = tpl.get("transition") or {}
        out = []
        for s in segs:
            t = s.get("transition") or default
            typ = t.get("type") or default.get("type") or "fade"
            dur = 0.0 if typ == "corte" else _num(t.get("duration", default.get("duration", 0.35)), 0.35, 0.05, 2)
            out.append({"type": typ, "duration": dur})
        return out

    def snap_to_beats(self, tpl: dict, segs: list[dict], trans: list[dict],
                      intro_len: float, beats: list[float]) -> None:
        """Ajusta la velocidad de cada tramo para que los cambios caigan en el ritmo."""
        beats = sorted(b for b in beats if b > 0.2)
        if not beats:
            return
        t_end = intro_len  # fin del tramo anterior en la línea de tiempo
        if intro_len > 0:
            t_end -= trans[0]["duration"] * 0  # la intro tiene su propia transición
        for i, seg in enumerate(segs):
            if i == len(segs) - 1:
                break
            nxt = trans[i + 1]["duration"]
            start = t_end
            natural_end = start + self.seg_out_len(seg)
            cut = natural_end - nxt / 2
            cands = [b for b in beats if b > start + 0.4]
            if not cands:
                break
            target = min(cands, key=lambda b: abs(b - cut))
            want_len = (target + nxt / 2) - start - seg.get("freeze", 0)
            src_len = seg["to"] - seg["from"]
            factor = 2 if seg.get("boomerang") else 1
            if want_len > 0.15:
                seg["speed"] = round(_num(src_len * factor / want_len, seg["speed"], 0.1, 4), 4)
            t_end = start + self.seg_out_len(seg) - nxt

    # ── Fase A: un tramo / intro / cierre normalizado ────────────────────────
    def _fit(self, w: int, h: int, fmt_original: bool) -> str:
        if fmt_original:
            return f"scale={w}:{h}:flags=lanczos,setsar=1"
        return (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={w}:{h},setsar=1")

    def _color_filters(self, tpl: dict, lut_rel: str | None) -> list[str]:
        c = tpl.get("color") or {}
        f = []
        b = _num(c.get("brightness"), 0, -100, 100) / 100 * 0.25
        ct = _num(c.get("contrast"), 100, 50, 150) / 100
        sat = _num(c.get("saturation"), 100, 0, 200) / 100
        if abs(b) > 1e-3 or abs(ct - 1) > 1e-3 or abs(sat - 1) > 1e-3:
            f.append(f"eq=brightness={b:.3f}:contrast={ct:.3f}:saturation={sat:.3f}")
        sh = _num(c.get("sharpen"), 0, 0, 100)
        if sh > 0:
            f.append(f"unsharp=5:5:{sh / 100 * 1.2:.2f}:5:5:0")
        vig = _num(c.get("vignette"), 0, 0, 100)
        if vig > 0:
            f.append(f"vignette=angle={0.15 + vig / 100 * 0.55:.3f}")
        gr = _num(c.get("grain"), 0, 0, 100)
        if gr > 0:
            f.append(f"noise=alls={int(3 + gr / 100 * 22)}:allf=t")
        return f

    def build_clip(self, src: Path, info: dict, seg: dict | None, out: Path, cwd: Path,
                   w: int, h: int, fps: int, fmt_original: bool, tpl: dict,
                   lut_rel: str | None, smooth: bool, is_extra_clip: bool):
        """seg=None → clip completo (intro / cierre) sin efectos de color."""
        has_audio = info["hasAudio"]
        vf: list[str] = []
        af: list[str] = []
        pre: list[str] = []
        if seg is not None:
            a, b = seg["from"], seg["to"]
            pre = ["-ss", f"{max(0, a - 0.0):.3f}", "-t", f"{b - a:.3f}"]
        vf.append(self._fit(w, h, fmt_original))

        if seg is not None:
            speed = seg["speed"]
            if seg.get("reverse"):
                vf.append("reverse")
                af.append("areverse")
            if abs(speed - 1) > 1e-3:
                vf.append(f"setpts=PTS/{speed:.5f}")
                af += atempo_chain(speed)
            if smooth and speed < 0.95:
                vf.append(f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
            else:
                vf.append(f"fps={fps}")
            seg_len = (b - a) / speed
            zoom = seg.get("zoom") or "none"
            za = _num(seg.get("zoomAmount"), 15, 2, 60) / 100
            if zoom in ("in", "out"):
                prog = f"(t/{max(seg_len, 0.1):.3f})" if zoom == "in" else f"(1-t/{max(seg_len, 0.1):.3f})"
                vf.append(
                    f"scale=w='trunc({w}*(1+{za:.3f}*min(1,max(0,{prog})))/2)*2':h=-2:eval=frame:flags=bicubic,"
                    f"crop={w}:{h}")
            if seg.get("shake"):
                amp = max(6, int(w * 0.02))
                vf.append(f"scale={int(w * 1.06 // 2 * 2)}:-2,"
                          f"crop={w}:{h}:x='(iw-ow)/2+{amp}*sin(t*55)*exp(-t*3)':"
                          f"y='(ih-oh)/2+{amp}*cos(t*47)*exp(-t*3)'")
            # color (LUT + ajustes) solo al video del invitado
            if lut_rel:
                strength = _num((tpl.get("color") or {}).get("lutStrength"), 100, 0, 100) / 100
                if strength >= 0.99:
                    vf.append(f"lut3d=file='{lut_rel}'")
                else:
                    vf.append(f"split[c0][c1];[c1]lut3d=file='{lut_rel}'[c2];"
                              f"[c2][c0]blend=all_opacity={strength:.2f}")
            vf += self._color_filters(tpl, lut_rel)
            if seg.get("boomerang"):
                vf.append("split[bf][br];[br]reverse[brr];[bf][brr]concat=n=2:v=1:a=0")
                af.append("asplit[af][ar];[ar]areverse[arr];[af][arr]concat=n=2:v=0:a=1")
            fr = seg.get("freeze", 0)
            if fr > 0:
                vf.append(f"tpad=stop_mode=clone:stop_duration={fr:.3f}")
                af.append(f"apad=pad_dur={fr:.3f}")
        else:
            vf.append(f"fps={fps}")

        vf.append("format=yuv420p")
        af.append("aformat=sample_rates=48000:channel_layouts=stereo")

        cmd = [self.ffmpeg, "-y", "-v", "error", *pre, "-i", str(src)]
        if not has_audio:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        vgraph = "[0:v]" + ",".join(vf) + "[v]"
        if has_audio:
            agraph = "[0:a]" + ",".join(af) + "[a]"
            graph = vgraph + ";" + agraph
            maps = ["-map", "[v]", "-map", "[a]"]
        else:
            graph = vgraph
            maps = ["-map", "[v]", "-map", "1:a", "-shortest"]
        cmd += ["-filter_complex", graph, *maps,
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
                "-c:a", "pcm_s16le", str(out)]
        self._run(cmd, cwd, out)

    @staticmethod
    def _fit_text(font: Path, content: str, size: int, max_w: int) -> int:
        """Reduce el tamaño si el texto no cabe a lo ancho."""
        try:
            from PIL import ImageFont
            longest = max(content.splitlines() or [content], key=len)
            f = ImageFont.truetype(str(font), size)
            tw = f.getlength(longest)
            if tw > max_w:
                size = max(10, int(size * max_w / tw))
        except Exception:
            pass
        return size

    # ── Render completo ──────────────────────────────────────────────────────
    def render(self, tpl: dict, store: TemplateStore, src: Path, out: Path, workdir: Path,
               *, event_name: str = "", event_frame: Path | None = None,
               fmt: str | None = None, preview: bool = False, progress=None) -> dict:
        progress = progress or (lambda p, m: None)
        src, out, workdir = Path(src).resolve(), Path(out).resolve(), Path(workdir).resolve()
        if event_frame:
            event_frame = Path(event_frame).resolve()
        tpl = _merge(DEFAULT_TEMPLATE, tpl)
        tid = tpl.get("id", "")
        o = tpl["output"]
        fmt = fmt or o.get("format") or "9:16"
        fps = int(_num(o.get("fps"), 60, 24, 60))
        if preview:
            fps = min(fps, 30)
        shutil.rmtree(workdir, ignore_errors=True)
        workdir.mkdir(parents=True, exist_ok=True)

        info = probe(self.ffprobe, src)
        if not info["hasVideo"] or info["duration"] <= 0.2:
            raise RenderError("El video está vacío o no se pudo leer")
        w, h = self.output_size(fmt, info["width"], info["height"], preview)
        fmt_original = fmt == "original"

        def asset(kind):
            return store.asset_path(tid, kind) if tid else None

        # LUT: de la plantilla o de los filtros de la cabina
        lut_rel = None
        lut_choice = (tpl.get("color") or {}).get("lut") or "none"
        lut_src = None
        if lut_choice == "file":
            lut_src = asset("lut")
        elif lut_choice.startswith("filter:"):
            p = FILTERS_ROOT / lut_choice.split(":", 1)[1] / "lut.cube"
            lut_src = p if p.is_file() else None
        if lut_src:
            shutil.copy2(lut_src, workdir / "lut.cube")
            lut_rel = "lut.cube"

        segs = self.plan_segments(tpl, info["duration"])
        trans = self.transitions_between(tpl, segs)

        intro, outro = asset("intro"), asset("outro")
        intro_info = probe(self.ffprobe, intro) if intro else None
        outro_info = probe(self.ffprobe, outro) if outro else None
        if intro_info and intro_info["duration"] < 0.2:
            intro, intro_info = None, None
        if outro_info and outro_info["duration"] < 0.2:
            outro, outro_info = None, None

        music = asset("music")
        beats_cfg = tpl.get("beats") or {}
        if music and beats_cfg.get("enabled"):
            times = beats_cfg.get("times") or []
            if not times:
                try:
                    times = detect_beats(self.ffmpeg, music)["times"]
                except Exception as exc:
                    self.log(f"No se pudo detectar el ritmo: {exc}")
                    times = []
            mstart = _num((tpl.get("audio") or {}).get("musicStart"), 0, 0)
            beat_line = [t - mstart for t in times if t - mstart > 0]
            intro_len = 0.0
            if intro_info:
                intro_len = intro_info["duration"] - _num(tpl["intro"].get("duration"), 0.4, 0, 2)
            self.snap_to_beats(tpl, segs, trans, intro_len, beat_line)
            self.log("Tramos ajustados al ritmo: " + ", ".join(f"{s['speed']:.2f}x" for s in segs))

        # ── Fase A ────────────────────────────────────────────────────────────
        clips: list[dict] = []
        total_steps = len(segs) + (1 if intro else 0) + (1 if outro else 0) + 1
        step = 0

        def tick(msg):
            nonlocal step
            step += 1
            progress(min(90, int(step / total_steps * 90)), msg)

        if intro:
            p = workdir / "c_intro.mkv"
            self.build_clip(intro, intro_info, None, p, workdir, w, h, fps, fmt_original,
                            tpl, None, False, True)
            itr = tpl.get("intro") or {}
            clips.append({"path": p, "kind": "intro",
                          "tin": {"type": "corte", "duration": 0}})
            tick("Intro lista")
            first_in = {"type": itr.get("transition") or "fade",
                        "duration": 0 if itr.get("transition") == "corte"
                        else _num(itr.get("duration"), 0.4, 0.05, 2)}
        else:
            first_in = {"type": "corte", "duration": 0}

        smooth = bool(tpl.get("smoothSlowmo")) and not preview
        for i, seg in enumerate(segs):
            p = workdir / f"c_{i:02d}.mkv"
            self.build_clip(src, info, seg, p, workdir, w, h, fps, fmt_original, tpl,
                            lut_rel, smooth, False)
            clips.append({"path": p, "kind": "seg",
                          "tin": first_in if i == 0 else trans[i]})
            tick(f"Tramo {i + 1} de {len(segs)} listo")

        if outro:
            p = workdir / "c_outro.mkv"
            self.build_clip(outro, outro_info, None, p, workdir, w, h, fps, fmt_original,
                            tpl, None, False, True)
            otr = tpl.get("outro") or {}
            clips.append({"path": p, "kind": "outro",
                          "tin": {"type": otr.get("transition") or "fade",
                                  "duration": 0 if otr.get("transition") == "corte"
                                  else _num(otr.get("duration"), 0.4, 0.05, 2)}})
            tick("Cierre listo")

        for c in clips:
            c["dur"] = probe(self.ffprobe, c["path"])["duration"]

        # ── Fase B: unir con transiciones ─────────────────────────────────────
        inputs: list[str] = []
        for c in clips:
            inputs += ["-i", c["path"].name]
        n = len(clips)
        parts: list[str] = []
        timeline = 0.0
        cut_times: list[float] = []
        guest_start = guest_end = 0.0
        # misma base de tiempo en todos (xfade la exige igual tras un concat)
        for i in range(n):
            parts.append(f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[sv{i}]")
            parts.append(f"[{i}:a]asetpts=PTS-STARTPTS[sa{i}]")
        vlabel, alabel = "[sv0]", "[sa0]"
        timeline = clips[0]["dur"]
        if clips[0]["kind"] == "seg":
            guest_start = 0.0
        for i in range(1, n):
            c = clips[i]
            td = min(c["tin"]["duration"], clips[i - 1]["dur"] * 0.45, c["dur"] * 0.45)
            if c["tin"]["type"] == "corte" or td < 0.05:
                parts.append(f"{vlabel}[sv{i}]concat=n=2:v=1:a=0[v{i}]")
                parts.append(f"{alabel}[sa{i}]concat=n=2:v=0:a=1[a{i}]")
                start_i = timeline
                timeline += c["dur"]
            else:
                off = max(0.0, timeline - td)
                parts.append(f"{vlabel}[sv{i}]xfade=transition={_xfade_name(c['tin']['type'])}:"
                             f"duration={td:.3f}:offset={off:.3f}[v{i}]")
                parts.append(f"{alabel}[sa{i}]acrossfade=d={td:.3f}:c1=tri:c2=tri[a{i}]")
                start_i = off
                timeline = off + c["dur"]
            cut_times.append(start_i + (td if c["tin"]["type"] != "corte" else 0) / 2)
            if c["kind"] == "seg" and clips[i - 1]["kind"] == "intro":
                guest_start = start_i
            vlabel, alabel = f"[v{i}]", f"[a{i}]"
        # fin de la parte del invitado
        guest_end = timeline
        if clips[-1]["kind"] == "outro":
            guest_end = timeline - clips[-1]["dur"] + min(
                clips[-1]["tin"]["duration"], clips[-1]["dur"] * 0.45)
        if not intro:
            guest_start = 0.0
        total = timeline
        maxd = _num(o.get("maxDuration"), 0, 0, 600)
        if maxd > 1 and total > maxd:
            total = maxd
            guest_end = min(guest_end, total)
        # cortes entre tramos del invitado (para glitch)
        seg_cuts = [t for t in cut_times if guest_start + 0.1 < t < guest_end - 0.1]

        decor_all = bool(tpl.get("decorOnIntroOutro"))
        en = "" if decor_all else f":enable='between(t,{guest_start:.3f},{guest_end:.3f})'"
        en_txt_base = (0.0, total) if decor_all else (guest_start, guest_end)

        v = vlabel
        idx = n  # siguiente índice de entrada

        # Glitch en los cambios de tramo
        g = tpl.get("glitch") or {}
        if g.get("enabled") and seg_cuts:
            inten = _num(g.get("intensity"), 50, 5, 100) / 100
            gd = _num(g.get("duration"), 0.3, 0.1, 1.5)
            sh = max(4, int(w * 0.035 * inten))
            win = "+".join(f"between(t,{t - gd / 2:.3f},{t + gd / 2:.3f})" for t in seg_cuts)
            parts.append(f"{v}rgbashift=rh={sh}:bh=-{sh}:gv={sh // 2}:enable='{win}',"
                         f"noise=alls={int(10 + 40 * inten)}:allf=t:enable='{win}'[vg]")
            v = "[vg]"

        # Adorno animado (fondo verde o con transparencia)
        overlay = asset("overlay")
        if overlay:
            ov = tpl.get("overlay") or {}
            if overlay.suffix.lower() == ".webm":
                inputs += ["-c:v", "libvpx-vp9"]
            inputs += ["-stream_loop", "-1", "-i", str(overlay)]
            op = _num(ov.get("opacity"), 100, 0, 100) / 100
            chain = f"[{idx}:v]scale={w}:{h},fps={fps},"
            if (ov.get("mode") or "greenscreen") == "greenscreen":
                sim = _num(ov.get("similarity"), 30, 1, 100) / 100 * 0.5
                chain += f"chromakey=0x{_hex(ov.get('keyColor'), '00FF00')}:{sim:.3f}:0.08,"
            chain += f"format=yuva420p,colorchannelmixer=aa={op:.2f}[ovl]"
            parts.append(chain)
            parts.append(f"{v}[ovl]overlay=0:0:shortest=1{en}[vo]")
            v = "[vo]"
            idx += 1

        # Marco
        fsrc = (tpl.get("frame") or {}).get("source") or "event"
        frame = None
        if fsrc == "event" and event_frame and Path(event_frame).is_file():
            frame = Path(event_frame)
        elif fsrc == "template":
            frame = asset("frame")
        if frame:
            inputs += ["-loop", "1", "-i", str(frame)]
            parts.append(f"[{idx}:v]scale={w}:{h},format=rgba[frm]")
            parts.append(f"{v}[frm]overlay=0:0:shortest=1{en}[vf]")
            v = "[vf]"
            idx += 1

        # Logo
        logo = asset("logo")
        if logo:
            lg = tpl.get("logo") or {}
            lw = int(w * _num(lg.get("size"), 18, 3, 80) / 100) // 2 * 2
            op = _num(lg.get("opacity"), 90, 5, 100) / 100
            m = int(w * _num(lg.get("margin"), 4, 0, 20) / 100)
            pos = lg.get("position") or "bottom-right"
            x = {"left": f"{m}", "center": "(W-w)/2", "right": f"W-w-{m}"}
            y = {"top": f"{m}", "middle": "(H-h)/2", "bottom": f"H-h-{m}"}
            vy, hx = (pos.split("-") + ["center"])[:2] if "-" in pos else (pos, "center")
            if pos == "center":
                vy, hx = "middle", "center"
            inputs += ["-loop", "1", "-i", str(logo)]
            parts.append(f"[{idx}:v]scale={lw}:-2,format=rgba,colorchannelmixer=aa={op:.2f}[lgo]")
            parts.append(f"{v}[lgo]overlay=x={x.get(hx, x['right'])}:y={y.get(vy, y['bottom'])}:"
                         f"shortest=1{en}[vl]")
            v = "[vl]"
            idx += 1

        # Textos
        texts = [t for t in (tpl.get("texts") or []) if str(t.get("text") or "").strip()]
        if texts:
            font = asset("font")
            fdst = workdir / ("font" + (font.suffix if font else ".ttf"))
            if font:
                shutil.copy2(font, fdst)
            else:
                for cand in (Path("C:/Windows/Fonts/arialbd.ttf"), Path("C:/Windows/Fonts/arial.ttf"),
                             Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
                    if cand.is_file():
                        shutil.copy2(cand, fdst)
                        break
            fecha = datetime.now().strftime("%d/%m/%Y")
            chain = []
            for k, tx in enumerate(texts):
                tx = _merge(DEFAULT_TEXT, tx)
                content = (str(tx["text"]).replace("{evento}", event_name or "")
                           .replace("{fecha}", fecha))
                (workdir / f"texto_{k}.txt").write_text(content, encoding="utf-8")
                s = _num(tx.get("start"), 0, 0) + en_txt_base[0]
                e_rel = _num(tx.get("end"), 0, 0)
                e = (en_txt_base[0] + e_rel) if e_rel > 0 else en_txt_base[1]
                e = min(e, total)
                if e - s < 0.2:
                    continue
                size = int(_num(tx.get("size"), 80, 10, 400) * (w / 1080))
                size = self._fit_text(fdst, content, size, int(w * 0.9))
                off = int(_num(tx.get("offset"), 0, -50, 50) / 100 * h)
                pos = tx.get("position") or "bottom"
                ybase = {"top": f"h*0.08+{off}", "center": f"(h-text_h)/2+{off}",
                         "bottom": f"h*0.88-text_h+{off}"}.get(pos, f"h*0.88-text_h+{off}")
                anim = tx.get("animation") or "fade"
                fade = 0.5
                alpha = (f"if(lt(t,{s:.3f}),0,if(lt(t,{s + fade:.3f}),(t-{s:.3f})/{fade},"
                         f"if(lt(t,{e - fade:.3f}),1,max(0,({e:.3f}-t)/{fade}))))")
                yexpr = ybase
                if anim == "slide-up":
                    yexpr = f"{ybase}+{int(h * 0.05)}*(1-min(1,max(0,(t-{s:.3f})/0.6)))"
                elif anim == "slide-down":
                    yexpr = f"{ybase}-{int(h * 0.05)}*(1-min(1,max(0,(t-{s:.3f})/0.6)))"
                opts = [f"fontfile='{fdst.name}'", f"textfile='texto_{k}.txt'", "expansion=none",
                        f"fontsize={size}", f"fontcolor=0x{_hex(tx.get('color'))}",
                        "x=(w-text_w)/2", f"y='{yexpr}'",
                        f"enable='between(t,{s:.3f},{e:.3f})'"]
                if anim != "none":
                    opts.append(f"alpha='{alpha}'")
                if tx.get("shadow"):
                    opts += [f"shadowx={max(2, size // 22)}", f"shadowy={max(2, size // 22)}",
                             "shadowcolor=black@0.55"]
                if tx.get("box"):
                    bo = _num(tx.get("boxOpacity"), 40, 0, 100) / 100
                    opts += ["box=1", f"boxcolor=0x{_hex(tx.get('boxColor'), '000000')}@{bo:.2f}",
                             f"boxborderw={max(8, size // 3)}"]
                chain.append("drawtext=" + ":".join(opts))
            if chain:
                parts.append(f"{v}" + ",".join(chain) + "[vt]")
                v = "[vt]"

        # Duración máxima y cierre a negro
        vend = []
        if total < timeline - 0.01:
            vend.append(f"trim=duration={total:.3f},setpts=PTS-STARTPTS")
        if o.get("fadeOutEnd"):
            vend.append(f"fade=t=out:st={max(0, total - 0.5):.3f}:d=0.5")
        vend.append("format=yuv420p")
        parts.append(f"{v}" + ",".join(vend) + "[vout]")

        # Audio: original de los tramos + música
        au = tpl.get("audio") or {}
        orig_vol = _num(au.get("originalVolume"), 0, 0, 200) / 100
        a_parts = []
        a_cur = alabel
        if total < timeline - 0.01:
            a_parts.append(f"{a_cur}atrim=duration={total:.3f},asetpts=PTS-STARTPTS[at]")
            a_cur = "[at]"
        if music:
            mv = _num(au.get("musicVolume"), 100, 0, 200) / 100
            ms = _num(au.get("musicStart"), 0, 0)
            fi = _num(au.get("fadeIn"), 0.3, 0, 10)
            fo = min(_num(au.get("fadeOut"), 1.0, 0, 10), total)
            inputs += ["-stream_loop", "-1", "-ss", f"{ms:.3f}", "-i", str(music)]
            mchain = (f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                      f"atrim=duration={total:.3f},asetpts=PTS-STARTPTS,volume={mv:.2f}")
            if fi > 0:
                mchain += f",afade=t=in:st=0:d={fi:.2f}"
            if fo > 0:
                mchain += f",afade=t=out:st={max(0, total - fo):.3f}:d={fo:.2f}"
            a_parts.append(mchain + "[mus]")
            idx += 1
            if orig_vol > 0.001:
                a_parts.append(f"{a_cur}volume={orig_vol:.2f}[ao]")
                a_parts.append("[mus][ao]amix=inputs=2:duration=first:normalize=0[aout]")
            else:
                a_parts.append(f"{a_cur}anullsink")
                a_parts.append("[mus]anull[aout]")
        else:
            vol = orig_vol if au.get("originalVolume") is not None else 1.0
            if "originalVolume" in au and orig_vol <= 0.001:
                vol = 1.0  # sin música: se deja el audio original para no sacar video mudo
            a_parts.append(f"{a_cur}volume={vol:.2f}[aout]")
        parts += a_parts

        graph = ";".join(parts) if parts else ""
        # Encoder
        use_gpu = bool(o.get("gpu")) and self.nvenc_available(workdir)
        if preview:
            venc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
        elif use_gpu:
            venc = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "19",
                    "-b:v", "0", "-profile:v", "high"]
        else:
            venc = ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-profile:v", "high"]

        progress(92, "Uniendo tramos y aplicando diseño…")
        tmp_out = workdir / "final.mp4"
        cmd = [self.ffmpeg, "-y", "-v", "error", *inputs, "-filter_complex", graph,
               "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.3f}",
               *venc, "-pix_fmt", "yuv420p", "-r", str(fps),
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp_out.name]
        try:
            self._run(cmd, workdir, tmp_out, timeout=1800)
        except RenderError:
            if use_gpu:
                self.log("NVIDIA falló; se reintenta con CPU")
                self._nvenc_ok = False
                i = cmd.index("-c:v")
                j = cmd.index("-pix_fmt")
                cmd[i:j] = ["-c:v", "libx264", "-preset", "fast", "-crf", "18", "-profile:v", "high"]
                self._run(cmd, workdir, tmp_out, timeout=1800)
            else:
                raise
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp_out), str(out))
        progress(100, "Edición lista")
        return {"duration": round(total, 2), "width": w, "height": h, "fps": fps,
                "segments": [round(s["speed"], 3) for s in segs]}
