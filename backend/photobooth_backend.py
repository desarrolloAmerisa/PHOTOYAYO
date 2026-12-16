"""
PHOTOBOOTH BACKEND  —  WebSocket Server
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ws://localhost:8765

Mensajes  →  cliente:
  init       estado inicial al conectar
  frame      JPEG base64 + gesto + palmProgress
  state      cambio de estado
  countdown  valor del contador (cuando cambia)
  flash      disparo de foto
  strip      tira completa base64

Mensajes  ←  cliente:
  toggle_debug
  start_session   { test?: bool }  — idle/mirror inicia; waiting (manual) reanuda
  set_capture_mode { mode: "auto"|"manual" }  — solo fuera de sesión
  cancel_session  — cancela sesión en curso y borra fotos/tira locales
  delete_photo    { index: int }  — solo manual + waiting; quita una foto (0-based)
  quit
"""

import asyncio
import websockets
import json
import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
import numpy as np
import base64
import time
import os
import sys
import re
import urllib.request
import concurrent.futures

# Imports locales (mismo directorio ejecutado directamente)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from events_manager import EventsManager
from templates_manager import TemplatesManager
from filters_manager import FiltersManager
from admin_api import start_admin_server
from cabin360_api import start_cabin360_server
from cabin360_manager import Cabin360Manager

# ── Configuración ─────────────────────────────────────────────────────────────
PHOTOS_DIR     = os.path.join(os.path.dirname(__file__), "..", "photos")
EVENTS_DIR     = os.path.join(os.path.dirname(__file__), "..", "events")
SETTINGS_FILE  = os.path.join(os.path.dirname(__file__), "..", "settings.json")
MODEL_PATH     = os.path.join(os.path.dirname(__file__), "..", "scripts", "hand_landmarker.task")
MODEL_URL      = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
)
WS_HOST        = "localhost"
WS_PORT        = 8765

BURST_COUNT    = 3
PHOTO_INTERVAL = 5.0
COUNTDOWN_SECS = 3
# Manual: cuenta fija (el timerSecs del evento solo aplica en automático)
MANUAL_COUNTDOWN_SECS = 3
PREVIEW_SECS   = 8
PALM_HOLD_SECS = 0.6
FLASH_SECS     = 0.25
STREAM_W       = 1280
JPEG_Q         = 85
DETECT_W       = 640   # ancho de la copia que revisa el detector de manos
STRIP_W        = 800
STRIP_BORDER   = 20

os.makedirs(EVENTS_DIR,    exist_ok=True)


# ── Persistencia de configuración hardware ───────────────────────────────────
_PRINT_CONFIG_DEFAULTS = {
    "paper_preset":     "4x6",
    "paper_w_in":       4.0,
    "paper_h_in":       6.0,
    "orientation":      "portrait",
    "margin_top_mm":    5,
    "margin_bottom_mm": 5,
    "margin_left_mm":   5,
    "margin_right_mm":  5,
    "copies":           1,
}

_SETTINGS_DEFAULTS = {
    "camera_index":  0,
    "printer_name":  None,
    "flip_horizontal": False,
    "flip_vertical": False,
    # Enfoque: AF ON por defecto (focus=0 rompe muchas webcams)
    "autofocus": True,
    "focus": 0,          # 0 = no forzar; >0 solo si AF off y el usuario lo elige
    "print_config":  _PRINT_CONFIG_DEFAULTS,
}

def load_settings() -> dict:
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        result = {**_SETTINGS_DEFAULTS, **data}
        # Sub-merge print_config para no perder claves nuevas
        result["print_config"] = {
            **_PRINT_CONFIG_DEFAULTS,
            **(data.get("print_config") or {}),
        }
        return result
    except Exception:
        import copy
        return copy.deepcopy(_SETTINGS_DEFAULTS)

def save_settings(settings: dict):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[SETTINGS] No se pudo guardar settings.json: {e}")


def configure_capture(cap, settings: dict) -> None:
    """Resolución, FPS y enfoque sobre un VideoCapture ya abierto (DirectShow)."""
    # MJPG primero: la cámara manda la imagen comprimida por USB (ligera)
    # y así puede dar 720p a 30/60 FPS en lugar de ir entrecortada.
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    # Pide 60 FPS; si la cámara no los soporta, el driver usa lo máximo que tenga (p. ej. 30)
    cap.set(cv2.CAP_PROP_FPS,          60)

    # Warm-up: algunos drivers DirectShow no aplican props hasta el primer grab
    cap.read()
    try:
        fcc = int(cap.get(cv2.CAP_PROP_FOURCC))
        fcc_txt = "".join(chr((fcc >> (8 * i)) & 0xFF) for i in range(4))
        print(f"[CAM] Formato={fcc_txt} "
              f"{int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))} "
              f"@ {cap.get(cv2.CAP_PROP_FPS):.0f} FPS")
    except Exception:
        pass

    autofocus = bool(settings.get("autofocus", True))
    if autofocus:
        ok_af = cap.set(cv2.CAP_PROP_AUTOFOCUS, 1.0)
        print(f"[CAM] Autofocus ON  (driver aceptó={ok_af})")
        return

    # Manual: apagar AF. NO forzar focus=0 (en muchas cams deja imagen negra o cuelga el driver).
    ok_af = cap.set(cv2.CAP_PROP_AUTOFOCUS, 0.0)
    focus = int(settings.get("focus", -1) if settings.get("focus") is not None else -1)
    # Solo aplicar foco manual si el usuario eligió un valor > 0
    if focus > 0:
        focus = max(1, min(255, focus))
        ok_f = cap.set(cv2.CAP_PROP_FOCUS, float(focus))
        cap.set(cv2.CAP_PROP_AUTOFOCUS, 0.0)
        print(f"[CAM] Autofocus OFF (aceptó={ok_af}), focus={focus} (aceptó={ok_f})")
    else:
        # Mantener el foco actual del driver; solo bloquear AF
        cur = cap.get(cv2.CAP_PROP_FOCUS)
        print(f"[CAM] Autofocus OFF (aceptó={ok_af}), focus driver={cur:.0f} (sin forzar 0)")



# ── Modelos ───────────────────────────────────────────────────────────────────
def _download_model(path, url, label):
    if os.path.exists(path):
        return
    print(f"Descargando modelo {label}...")
    try:
        def _prog(b, bs, t):
            pct = min(b * bs * 100 // t, 100) if t > 0 else 0
            print(f"\r  {pct}%", end="", flush=True)
        urllib.request.urlretrieve(url, path, reporthook=_prog)
        print(f"\nModelo {label} listo.")
    except Exception as e:
        print(f"\nError al descargar {label}: {e}")
        sys.exit(1)

def ensure_model():
    _download_model(MODEL_PATH, MODEL_URL, "manos (~8 MB)")


# ── Gestos ────────────────────────────────────────────────────────────────────
def is_open_palm(lm):
    tips, pips = [8, 12, 16, 20], [6, 10, 14, 18]
    return sum(1 for t, p in zip(tips, pips) if lm[t].y < lm[p].y) >= 4


def is_fist(lm):
    """Puño cerrado: todos los dedos recogidos."""
    tips = [8, 12, 16, 20]
    pips = [6, 10, 14, 18]
    return all(lm[t].y > lm[p].y for t, p in zip(tips, pips))


def is_peace(lm):
    """✌️ Amor y paz: índice y medio extendidos, anular y meñique recogidos."""
    return (lm[8].y  < lm[6].y  and   # índice extendido
            lm[12].y < lm[10].y and   # medio extendido
            lm[16].y > lm[14].y and   # anular recogido
            lm[20].y > lm[18].y)      # meñique recogido


# ── Tira ──────────────────────────────────────────────────────────────────────
def make_strip(photos):
    strips = []
    for p in photos:
        ph, pw = p.shape[:2]
        resized = cv2.resize(p, (STRIP_W, int(ph * STRIP_W / pw)))
        strips.append(resized)
    ph = strips[0].shape[0]
    total_h = STRIP_BORDER + (ph + STRIP_BORDER) * len(strips)
    canvas = np.full((total_h, STRIP_W + STRIP_BORDER * 2, 3), 255, dtype=np.uint8)
    for i, img in enumerate(strips):
        y = STRIP_BORDER + i * (ph + STRIP_BORDER)
        canvas[y:y + ph, STRIP_BORDER:STRIP_BORDER + STRIP_W] = img
    return canvas


def make_strip_with_template(photos: list, template: dict, bg_path) -> np.ndarray:
    """Compone fotos en los huecos y luego superpone la plantilla (marco) encima."""
    from PIL import Image as PILImage

    tw = template["width"]
    th = template["height"]
    # Capa base: fotos abajo
    canvas = PILImage.new("RGBA", (tw, th), (255, 255, 255, 255))

    for slot in template.get("slots", []):
        pi = int(slot.get("photoIndex", 1)) - 1   # 0-based
        if pi < 0 or pi >= len(photos):
            continue
        photo_bgr = photos[pi]
        photo_pil = PILImage.fromarray(cv2.cvtColor(photo_bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")

        sw = max(1, int(slot["w"]))
        sh = max(1, int(slot["h"]))
        iw, ih = photo_pil.size

        # Recortar al aspecto del hueco (center-crop)
        ratio_slot  = sw / sh
        ratio_photo = iw / ih
        if ratio_photo > ratio_slot:
            new_w = int(ih * ratio_slot)
            x_off = (iw - new_w) // 2
            photo_pil = photo_pil.crop((x_off, 0, x_off + new_w, ih))
        elif ratio_photo < ratio_slot:
            new_h = int(iw / ratio_slot)
            y_off = (ih - new_h) // 2
            photo_pil = photo_pil.crop((0, y_off, iw, y_off + new_h))

        photo_pil = photo_pil.resize((sw, sh), PILImage.LANCZOS)
        canvas.paste(photo_pil, (int(slot["x"]), int(slot["y"])))

    # Capa superior: plantilla/marco (transparencias dejan ver las fotos)
    if bg_path is not None:
        try:
            overlay = PILImage.open(str(bg_path)).convert("RGBA")
            if overlay.size != (tw, th):
                overlay = overlay.resize((tw, th), PILImage.LANCZOS)
            canvas = PILImage.alpha_composite(canvas, overlay)
        except Exception:
            pass

    return cv2.cvtColor(np.array(canvas.convert("RGB")), cv2.COLOR_RGB2BGR)


def to_b64(frame, quality=JPEG_Q):
    h, w = frame.shape[:2]
    if w > STREAM_W:
        frame = cv2.resize(frame, (STREAM_W, int(h * STREAM_W / w)))
    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return base64.b64encode(buf).decode()


_RE_FOTO = re.compile(r"^foto(\d+)_\d+\.jpg$", re.IGNORECASE)
_RE_TIRA = re.compile(r"^tira(\d+)\.jpg$", re.IGNORECASE)


def save_image(path: str, image, jpeg_quality: int = 95) -> None:
    """
    Guarda JPEG de forma segura en Windows.
    cv2.imwrite falla en silencio con rutas Unicode (Ñ, acentos, etc.);
    imencode + write_bytes sí funciona.
    """
    from pathlib import Path
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
    if not ok:
        raise RuntimeError(f"cv2.imencode falló para {path}")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(buf.tobytes())


def next_session_number(base_dir: str) -> int:
    """Siguiente índice de sesión en una carpeta plana (fotoN_K / tiraN)."""
    n = 0
    try:
        names = os.listdir(base_dir)
    except FileNotFoundError:
        return 1
    for name in names:
        m = _RE_FOTO.match(name) or _RE_TIRA.match(name)
        if m:
            n = max(n, int(m.group(1)))
    return n + 1


async def upload_to_eca360(ingest_url: str, file_path: str, broadcast=None):
    """
    POST multipart field 'file' a la URL de ingest ECA360.
    Nunca lanza: fallos solo se loguean / se notifican por WS.
    """
    url = (ingest_url or "").strip()
    if not url or not file_path or not os.path.isfile(file_path):
        return
    fname = os.path.basename(file_path)
    try:
        if broadcast:
            await broadcast({"type": "ingest_status", "phase": "uploading", "file": fname})
        from aiohttp import FormData, ClientSession, ClientTimeout
        raw = open(file_path, "rb").read()
        data = FormData()
        data.add_field("file", raw, filename=fname, content_type="image/jpeg")
        timeout = ClientTimeout(total=45, connect=10)
        async with ClientSession(timeout=timeout) as session:
            async with session.post(url, data=data) as resp:
                body = await resp.text()
                if resp.status >= 400:
                    print(f"[ECA360] HTTP {resp.status} al subir {fname}: {body[:200]}")
                    if broadcast:
                        await broadcast({
                            "type": "ingest_status", "phase": "err",
                            "file": fname, "msg": f"HTTP {resp.status}",
                        })
                    return
                print(f"[ECA360] OK {fname} → {body[:120]}")
                if broadcast:
                    await broadcast({
                        "type": "ingest_status", "phase": "ok", "file": fname,
                    })
    except Exception as exc:
        print(f"[ECA360] Falló upload de {fname}: {exc}")
        try:
            if broadcast:
                await broadcast({
                    "type": "ingest_status", "phase": "err",
                    "file": fname, "msg": str(exc),
                })
        except Exception:
            pass


# ── Backend ───────────────────────────────────────────────────────────────────
class PhotoboothBackend:
    def __init__(self):
        self.clients   = set()
        self.cap            = None
        self.detector       = None
        self.running        = True
        # Captura + encode live + MediaPipe + polaroid pueden coincidir
        self._executor      = concurrent.futures.ThreadPoolExecutor(max_workers=6)
        self._processing    = False
        # Vista en vivo fluida: el envío de cuadros va aparte del detector de manos
        self._sending        = False
        self._palm_progress  = 0.0
        self._last_gesture   = {"handDetected": False, "palm": False,
                                "fist": False, "peace": False}

        # Estado
        self.state           = "idle"
        self.debug_mode      = False

        # Sesión
        self.session_dir     = None   # carpeta plana (events/.../sessions o photos/)
        self.session_num     = 0      # N en fotoN_K.jpg / tiraN.jpg
        self.photo_count     = 0
        self.photos_taken    = []
        self.next_shot_at    = 0.0
        self.session_start   = 0.0
        self.preview_start   = 0.0
        self.flash_until     = 0.0
        self.test_session    = False  # P: preview only — sin disco, print ni ingest

        # Configuración hardware (persistida en settings.json)
        self.settings = load_settings()

        # Eventos — siempre arrancamos sin evento activo (el operador debe elegir)
        self.events_mgr      = EventsManager()
        self.events_mgr.deactivate()   # fuerza sin evento al iniciar
        self.templates_mgr   = TemplatesManager()
        self.filters_mgr     = FiltersManager()

        # Gestos
        self.peace_held_since = None
        self.palm_cooldown    = 0.0

        # Config de la sesión actual
        self.session_burst     = BURST_COUNT
        self.session_countdown = COUNTDOWN_SECS
        # auto = ráfaga con timer del evento; manual = Espacio → 3s → foto → espera
        self.capture_mode      = "auto"

        # Anti-spam de countdown
        self._last_cdown_val = -1

    # ── WebSocket ─────────────────────────────────────────────────────────────
    async def broadcast(self, msg):
        if not self.clients:
            return
        data = json.dumps(msg)
        dead = set()
        for ws in self.clients:
            try:
                await ws.send(data)
            except Exception:
                dead.add(ws)
        self.clients -= dead

    def _active_event_for_ui(self):
        """Evento activo + 'guideAspect' (ancho/alto del hueco) si la plantilla
        tiene huecos cuadrados (Polaroid 1:1). La vista en vivo usa ese dato para
        dibujar la guía de recorte. No modifica el evento guardado."""
        active = self.events_mgr.get_active()
        if not active:
            return active
        out = dict(active)
        try:
            tid = active.get("templateId")
            tmpl = self.templates_mgr.get_template(tid) if tid else None
            slots = (tmpl or {}).get("slots") or []
            if slots:
                ratio = slots[0]["w"] / slots[0]["h"]
                if 0.9 <= ratio <= 1.1:
                    out["guideAspect"] = round(ratio, 4)
        except Exception:
            pass
        return out

    async def polaroid_from_upload(self, data: bytes, event_id: str, crop: dict) -> dict:
        """Foto subida a mano (p. ej. de la Osmo): recorte -> plantilla del evento.
        Guarda fotoN_1.jpg y tiraN.jpg en la carpeta del evento (calidad 95) y las
        sube a ECA360 si el evento tiene ingestUrl. No toca la cámara ni las sesiones."""
        import io
        ev = self.events_mgr.get_event(event_id)
        if not ev:
            return {"error": "Evento no encontrado"}
        tid = ev.get("templateId")
        tmpl = self.templates_mgr.get_template(tid) if tid else None
        if not tmpl or not tmpl.get("slots"):
            return {"error": "Este evento no tiene una plantilla con huecos"}
        bg   = self.templates_mgr.get_background_path(tid)
        sdir = str(self.events_mgr.get_sessions_dir(event_id))

        def _work():
            from PIL import Image as PILImage, ImageOps
            im = ImageOps.exif_transpose(PILImage.open(io.BytesIO(data))).convert("RGB")
            W, H = im.size
            x = max(0, min(int(round(float(crop.get("x", 0)))), W - 1))
            y = max(0, min(int(round(float(crop.get("y", 0)))), H - 1))
            w = max(1, min(int(round(float(crop.get("w", W)))), W - x))
            h = max(1, min(int(round(float(crop.get("h", H)))), H - y))
            im = im.crop((x, y, x + w, y + h))
            photo = cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
            n = next_session_number(sdir)
            photo_path = os.path.join(sdir, f"foto{n}_1.jpg")
            save_image(photo_path, photo, jpeg_quality=95)
            count = max(int(sl.get("photoIndex", 1)) for sl in tmpl["slots"])
            strip = make_strip_with_template([photo] * max(1, count), tmpl, bg)
            strip_path = os.path.join(sdir, f"tira{n}.jpg")
            save_image(strip_path, strip, jpeg_quality=95)
            return n, photo_path, strip_path, strip.shape[1], strip.shape[0]

        loop = asyncio.get_running_loop()
        n, photo_path, strip_path, sw, sh = await loop.run_in_executor(self._executor, _work)
        print(f"  \U0001f5bc\ufe0f  Polaroid subida: foto{n}_1.jpg + tira{n}.jpg ({sw}x{sh}) → {sdir}")
        ingest_url = (ev.get("ingestUrl") or "").strip()
        if ingest_url:
            asyncio.create_task(upload_to_eca360(ingest_url, photo_path, self.broadcast))
            asyncio.create_task(upload_to_eca360(ingest_url, strip_path, self.broadcast))
        return {"ok": True, "session": n, "eventId": event_id, "width": sw, "height": sh}

    async def ws_handler(self, websocket):
        self.clients.add(websocket)
        print(f"[WS] Cliente conectado  ({len(self.clients)} total)")
        await websocket.send(json.dumps({
            "type":         "init",
            "state":        self.state,
            "debug":        self.debug_mode,
            "activeEvent":  self._active_event_for_ui(),
            "activeId":     self.events_mgr.active_id,
            "captureMode":  self.capture_mode,
            "test":         self.test_session,
            "photoCount":   self.photo_count,
            "totalPhotos":  self.session_burst,
        }))
        try:
            async for raw in websocket:
                try:
                    await self.handle_cmd(json.loads(raw))
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            self.clients.discard(websocket)
            print(f"[WS] Cliente desconectado  ({len(self.clients)} total)")

    async def handle_cmd(self, msg):
        t = msg.get("type")
        if t == "toggle_debug":
            self.debug_mode = not self.debug_mode
        elif t == "dismiss_mirror":
            if self.state == "mirror":
                self.state = "idle"
                self.palm_cooldown = time.time() + 1.0
                await self.broadcast({"type": "state", "state": "idle"})
        elif t == "set_capture_mode":
            mode = (msg.get("mode") or "").strip().lower()
            if mode not in ("auto", "manual"):
                return
            # Solo se puede cambiar fuera de sesión
            if self.state not in ("idle", "mirror"):
                await self.broadcast({
                    "type": "capture_mode",
                    "mode": self.capture_mode,
                    "locked": True,
                    "msg": "No se puede cambiar el modo durante la sesión",
                })
                return
            self.capture_mode = mode
            print(f"[MODE] Captura → {mode}")
            await self.broadcast({"type": "capture_mode", "mode": mode, "locked": False})
        elif t == "start_session":
            # Espacio = sesión real; P = prueba (solo preview)
            # En manual, Espacio también reanuda la siguiente foto
            if self.state in ("idle", "mirror"):
                await self._start_session(test=bool(msg.get("test")))
            elif self.state == "waiting" and self.capture_mode == "manual":
                await self._resume_manual_shot()
        elif t == "cancel_session":
            await self._cancel_session()
        elif t == "delete_photo":
            try:
                idx = int(msg.get("index", -1))
            except (TypeError, ValueError):
                idx = -1
            await self._delete_photo(idx)
        elif t == "quit":
            self.running = False

    # ── Procesamiento de frame ────────────────────────────────────────────────
    async def process_frame(self, frame):
        now  = time.time()
        loop = asyncio.get_running_loop()

        # El detector de manos revisa una copia chica (más rápido);
        # las fotos siguen usando el cuadro completo.
        h, w = frame.shape[:2]
        small = frame
        if w > DETECT_W:
            small = cv2.resize(frame, (DETECT_W, int(h * DETECT_W / w)),
                               interpolation=cv2.INTER_AREA)
        rgb    = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        detection = await loop.run_in_executor(self._executor, self.detector.detect, mp_img)

        palm_open     = False
        fist          = False
        peace         = False
        hand_detected = bool(detection.hand_landmarks)

        if hand_detected:
            lm        = detection.hand_landmarks[0]
            palm_open = is_open_palm(lm)
            fist      = is_fist(lm)
            peace     = is_peace(lm)

        # Palm progress
        palm_progress = 0.0

        # Estado idle
        if self.state == "idle":
            active_ev = self.events_mgr.get_active()
            if palm_open and now > self.palm_cooldown and active_ev:
                # Palma abierta → quitar overlay, mostrar espejo (solo si hay evento activo)
                self.state = "mirror"
                self.palm_cooldown    = now + 1.0
                self.peace_held_since = None
                await self.broadcast({"type": "state", "state": "mirror"})
            elif peace and now > self.palm_cooldown:
                if self.peace_held_since is None:
                    self.peace_held_since = now
                held          = now - self.peace_held_since
                palm_progress = min(held / PALM_HOLD_SECS, 1.0)
                if held >= PALM_HOLD_SECS:
                    await self._start_session()
            else:
                self.peace_held_since = None

        # Estado mirror: ✌️ con hold inicia sesión
        elif self.state == "mirror":
            if peace and now > self.palm_cooldown:
                if self.peace_held_since is None:
                    self.peace_held_since = now
                held          = now - self.peace_held_since
                palm_progress = min(held / PALM_HOLD_SECS, 1.0)
                if held >= PALM_HOLD_SECS:
                    await self._start_session()
            else:
                self.peace_held_since = None

        elif self.state == "countdown":
            elapsed   = now - self.session_start
            remaining = self.session_countdown - elapsed
            if remaining <= 0:
                self.state       = "taking"
                self.next_shot_at = now
                self._last_cdown_val = -1
                await self.broadcast({
                    "type": "state",
                    "state": "taking",
                    "photoCount": self.photo_count,
                    "totalPhotos": self.session_burst,
                    "captureMode": self.capture_mode,
                    "test": self.test_session,
                })
            else:
                val = int(remaining) + 1
                if val != self._last_cdown_val:
                    self._last_cdown_val = val
                    await self.broadcast({
                        "type": "countdown",
                        "value": val,
                        "photoNum": self.photo_count + 1,
                    })

        elif self.state == "taking":
            if now >= self.next_shot_at:
                await self._take_photo(frame)
            else:
                # Usar session_countdown (configurado del evento) para el intervalo entre fotos
                val = int(self.next_shot_at - now) + 1
                if val != self._last_cdown_val:
                    self._last_cdown_val = val
                    await self.broadcast({"type":     "countdown",
                                          "value":    val,
                                          "photoNum": self.photo_count + 1})

        elif self.state == "waiting":
            # Modo manual: esperando Espacio para la siguiente foto
            pass

        elif self.state == "preview":
            if now - self.preview_start >= PREVIEW_SECS:
                self.state = "idle"
                self.test_session = False
                await self.broadcast({"type": "state", "state": "idle", "test": False})

        # Guardar el último gesto; la vista en vivo se manda aparte (_send_frame)
        self._palm_progress = palm_progress
        self._last_gesture  = {
            "handDetected": hand_detected,
            "palm":         palm_open,
            "fist":         fist,
            "peace":        peace,
        }

    async def _send_frame(self, frame):
        """Manda el cuadro en vivo sin esperar al detector de manos."""
        try:
            loop = asyncio.get_running_loop()
            # Live: frame de cámara sin crop/resize del evento (eso solo al disparar).
            # Filtro en vivo: si el evento activo tiene filtro, se ve aquí con la
            # versión rápida del LUT; la foto final usa el LUT exacto.
            filter_id = (self.events_mgr.get_active() or {}).get("filterId") or None
            filters_mgr = self.filters_mgr

            def _encode():
                f = frame
                if filter_id:
                    try:
                        f = filters_mgr.apply_preview(f, filter_id)
                    except Exception as exc:
                        print(f"[send_frame] filtro en vivo falló: {exc}")
                return to_b64(f)

            frame_b64 = await loop.run_in_executor(self._executor, _encode)
            is_flash = time.time() < self.flash_until
            await self.broadcast({
                "type":         "frame",
                "data":         frame_b64,
                "flash":        is_flash,
                "palmProgress": self._palm_progress,
                "gesture":      dict(self._last_gesture),
                "debugMode":    self.debug_mode,
            })
        except Exception as e:
            print(f"[send_frame] error: {e}")
        finally:
            self._sending = False

    async def _start_session(self, test: bool = False):
        self.state         = "countdown"
        self.session_start = time.time()
        self.photo_count   = 0
        self.photos_taken  = []
        self.test_session  = bool(test)
        active = self.events_mgr.get_active()
        # Si el evento usa una plantilla interactiva, el número de fotos viene
        # del max(photoIndex) de los slots; si no, usa el campo del evento.
        template_id = active.get("templateId") if active else None
        if active and template_id:
            tmpl = self.templates_mgr.get_template(template_id)
            if tmpl and tmpl.get("slots"):
                self.session_burst = max(s["photoIndex"] for s in tmpl["slots"])
            else:
                self.session_burst = active.get("photoCount", BURST_COUNT)
        elif active:
            self.session_burst = active.get("photoCount", BURST_COUNT)
        else:
            self.session_burst = BURST_COUNT
        # Auto: timerSecs del evento. Manual: siempre 3 s.
        if self.capture_mode == "manual":
            self.session_countdown = MANUAL_COUNTDOWN_SECS
        else:
            self.session_countdown = (
                active.get("timerSecs", COUNTDOWN_SECS) if active else COUNTDOWN_SECS
            )
        if self.test_session:
            # Prueba: no toca carpetas del evento ni numera sesión real
            self.session_dir = None
            self.session_num = 0
        else:
            if active:
                base_dir = str(self.events_mgr.get_sessions_dir(active["id"]))
            else:
                base_dir = PHOTOS_DIR
            os.makedirs(base_dir, exist_ok=True)
            self.session_dir = base_dir
            self.session_num = next_session_number(base_dir)
        self.peace_held_since = None
        self._last_cdown_val  = -1
        await self.broadcast({
            "type": "state",
            "state": "countdown",
            "totalPhotos": self.session_burst,
            "photoCount": 0,
            "test": self.test_session,
            "captureMode": self.capture_mode,
        })
        mode_lbl = "MANUAL" if self.capture_mode == "manual" else "AUTO"
        if self.test_session:
            print(f"\n🧪  Sesión de PRUEBA [{mode_lbl}] ({self.session_burst} fotos, {self.session_countdown}s) — sin guardar / print / ingest")
        else:
            print(f"\n📸  Sesión {self.session_num} [{mode_lbl}] ({self.session_burst} fotos, {self.session_countdown}s) → {self.session_dir}")

    async def _resume_manual_shot(self):
        """Espacio en modo manual: cuenta atrás fija de 3 s (no usa timerSecs)."""
        if self.capture_mode != "manual" or self.state != "waiting":
            return
        if self.photo_count >= self.session_burst:
            return
        self.state = "countdown"
        self.session_start = time.time()
        self.session_countdown = MANUAL_COUNTDOWN_SECS
        self._last_cdown_val = -1
        await self.broadcast({
            "type": "state",
            "state": "countdown",
            "totalPhotos": self.session_burst,
            "photoCount": self.photo_count,
            "test": self.test_session,
            "captureMode": "manual",
        })
        print(f"  ▶️  Manual: foto {self.photo_count + 1}/{self.session_burst} en {self.session_countdown}s")

    async def _delete_photo(self, index: int):
        """Quita una foto ya tomada (solo modo manual, estado waiting)."""
        if self.capture_mode != "manual" or self.state != "waiting":
            print(f"[DELETE] ignorado — mode={self.capture_mode} state={self.state}")
            return
        if index < 0 or index >= len(self.photos_taken):
            print(f"[DELETE] índice inválido: {index}")
            return

        sdir = self.session_dir
        snum = self.session_num
        is_test = self.test_session
        old_n = len(self.photos_taken)

        def _renumber_files():
            if is_test or not sdir or not snum:
                return
            # fotoN_K.jpg → renumerar tras borrar K=index+1
            drop = os.path.join(sdir, f"foto{snum}_{index + 1}.jpg")
            try:
                if os.path.isfile(drop):
                    os.remove(drop)
            except OSError as exc:
                print(f"  [DELETE] no se pudo borrar {drop}: {exc}")
            # Renombrar de atrás hacia adelante para no pisar
            for k in range(index + 2, old_n + 1):
                src = os.path.join(sdir, f"foto{snum}_{k}.jpg")
                dst = os.path.join(sdir, f"foto{snum}_{k - 1}.jpg")
                if not os.path.isfile(src):
                    continue
                try:
                    if os.path.isfile(dst):
                        os.remove(dst)
                    os.rename(src, dst)
                except OSError as exc:
                    print(f"  [DELETE] rename {src} → {dst}: {exc}")

        def _thumbs(photos):
            out = []
            for photo in photos:
                th = 240
                tw = max(1, int(photo.shape[1] * th / max(1, photo.shape[0])))
                _, tbuf = cv2.imencode(
                    ".jpg", cv2.resize(photo, (tw, th)),
                    [cv2.IMWRITE_JPEG_QUALITY, 82],
                )
                out.append(base64.b64encode(tbuf).decode())
            return out

        del self.photos_taken[index]
        self.photo_count = len(self.photos_taken)

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._executor, _renumber_files)
        thumbs = await loop.run_in_executor(
            self._executor, lambda: _thumbs(list(self.photos_taken))
        )

        print(
            f"  🗑️  Manual: eliminada foto {index + 1} "
            f"→ quedan {self.photo_count}/{self.session_burst}"
        )
        await self.broadcast({
            "type": "photos_updated",
            "photos": thumbs,
            "photoCount": self.photo_count,
            "totalPhotos": self.session_burst,
            "deletedIndex": index,
            "test": is_test,
            "captureMode": "manual",
        })
        await self.broadcast({
            "type": "state",
            "state": "waiting",
            "photoCount": self.photo_count,
            "totalPhotos": self.session_burst,
            "test": is_test,
            "captureMode": "manual",
        })

    async def _cancel_session(self):
        """C: cancela la sesión en curso y borra fotos/tira guardadas."""
        # Cualquier estado de sesión activa (incluye waiting del modo manual)
        if self.state in ("idle", "mirror", "connecting"):
            print(f"[CANCEL] ignorado — estado actual: {self.state}")
            return

        was_test = self.test_session
        prev_state = self.state
        sdir = self.session_dir
        snum = self.session_num
        taken = self.photo_count
        deleted = []

        def _wipe():
            if was_test or not sdir or not snum:
                return []
            if not os.path.isdir(sdir):
                return []
            removed = []
            # fotos de la sesión + tira si existiera
            for name in os.listdir(sdir):
                low = name.lower()
                if low.startswith(f"foto{snum}_") or low == f"tira{snum}.jpg":
                    path = os.path.join(sdir, name)
                    try:
                        os.remove(path)
                        removed.append(name)
                    except OSError as exc:
                        print(f"  [CANCEL] no se pudo borrar {name}: {exc}")
            return removed

        loop = asyncio.get_running_loop()
        try:
            deleted = await loop.run_in_executor(self._executor, _wipe)
        except Exception as exc:
            print(f"  [CANCEL] error al borrar: {exc}")

        self.state = "idle"
        self.test_session = False
        self.photo_count = 0
        self.photos_taken = []
        self.session_dir = None
        self.session_num = 0
        self.session_start = 0.0
        self.preview_start = 0.0
        self.next_shot_at = 0.0
        self.peace_held_since = None
        self._last_cdown_val = -1
        self.palm_cooldown = time.time() + 1.0

        kind = "prueba" if was_test else f"#{snum}"
        print(
            f"\n⛔  Sesión {kind} cancelada desde '{prev_state}' "
            f"({taken} foto(s))"
            + (f" — borrados: {', '.join(deleted)}" if deleted else " — sin archivos en disco"),
            flush=True,
        )
        await self.broadcast({
            "type": "session_cancelled",
            "session": snum if not was_test else None,
            "test": was_test,
            "deleted": deleted,
            "photoCount": taken,
        })
        await self.broadcast({
            "type": "state",
            "state": "idle",
            "test": False,
            "photoCount": 0,
            "cancelled": True,
        })

    async def _take_photo(self, frame):
        loop        = asyncio.get_running_loop()
        active      = self.events_mgr.get_active()
        session_dir = self.session_dir
        session_num = self.session_num
        photo_num   = self.photo_count + 1
        is_test     = self.test_session
        evmgr       = self.events_mgr
        # Si el evento usa plantilla interactiva, omitir apply_to_photo (legacy overlay)
        has_interactive_tpl = bool(active and active.get("templateId"))
        filter_id = (active or {}).get("filterId") or None
        filters_mgr = self.filters_mgr

        def _process_and_save():
            photo = frame.copy()
            # 1) LUT sobre el frame del vídeo (misma medida; solo color).
            if filter_id:
                photo = filters_mgr.apply_to_bgr(photo, filter_id)
            # 2) Mismo pipeline que sin filtro: crop/resize a WxH del evento + overlay.
            if active and not has_interactive_tpl:
                photo = evmgr.apply_to_photo(photo, active["id"])
            # Miniatura solo para el flash/UI (no afecta el archivo guardado)
            th = 240
            tw = int(photo.shape[1] * th / photo.shape[0])
            _, tbuf = cv2.imencode(".jpg", cv2.resize(photo, (tw, th)),
                                   [cv2.IMWRITE_JPEG_QUALITY, 82])
            thumb_b64 = base64.b64encode(tbuf).decode()
            if is_test:
                return photo, thumb_b64, None
            path = os.path.join(session_dir, f"foto{session_num}_{photo_num}.jpg")
            save_image(path, photo, jpeg_quality=95)
            return photo, thumb_b64, path

        try:
            photo, photo_b64, photo_path = await loop.run_in_executor(
                self._executor, _process_and_save
            )
        except Exception as exc:
            label = f"foto{session_num}_{photo_num}.jpg" if not is_test else f"prueba_{photo_num}"
            print(f"  [SAVE] ERROR {label}: {exc}")
            raise
        self.photo_count += 1
        self.photos_taken.append(photo)
        self.flash_until = time.time() + FLASH_SECS
        filt_note = f" +filtro {filter_id}" if filter_id else ""
        if is_test:
            print(f"  \U0001f9ea  prueba foto {self.photo_count}/{self.session_burst} (sin guardar){filt_note}")
        else:
            print(f"  \U0001f4f7  foto{session_num}_{self.photo_count}.jpg → {photo_path}{filt_note}")
        await self.broadcast({
            "type": "flash",
            "photoNum": self.photo_count,
            "photo": photo_b64,
            "test": is_test,
        })

        # ECA360: subir foto en background (no en sesiones de prueba)
        ingest_url = (active or {}).get("ingestUrl") or ""
        if ingest_url and photo_path and not is_test:
            asyncio.create_task(upload_to_eca360(ingest_url, photo_path, self.broadcast))

        if self.photo_count >= self.session_burst:
            photos_snap      = list(self.photos_taken)
            _sdir            = self.session_dir
            _snum            = self.session_num
            _active_snap     = self.events_mgr.get_active()
            _templates_mgr   = self.templates_mgr
            _ingest          = (_active_snap or {}).get("ingestUrl") or ""
            _is_test         = is_test

            def _build_strip():
                tid = _active_snap.get("templateId") if _active_snap else None
                if tid:
                    tmpl = _templates_mgr.get_template(tid)
                    if tmpl and tmpl.get("slots"):
                        bg = _templates_mgr.get_background_path(tid)
                        strip = make_strip_with_template(photos_snap, tmpl, bg)
                    else:
                        strip = make_strip(photos_snap)
                else:
                    strip = make_strip(photos_snap)
                _, buf = cv2.imencode(".jpg", strip, [cv2.IMWRITE_JPEG_QUALITY, 88])
                b64 = base64.b64encode(buf).decode()
                if _is_test:
                    return b64, None
                strip_path = os.path.join(_sdir, f"tira{_snum}.jpg")
                save_image(strip_path, strip, jpeg_quality=88)
                return b64, strip_path

            strip_b64, strip_path = await loop.run_in_executor(self._executor, _build_strip)
            if _is_test:
                print("  \U0001f9ea  tira de prueba lista (solo preview)")
            else:
                print(f"  \U0001f39e\ufe0f  tira{_snum}.jpg → {strip_path}")
                if _ingest and strip_path:
                    asyncio.create_task(upload_to_eca360(_ingest, strip_path, self.broadcast))
            self.state         = "preview"
            self.preview_start = time.time()
            self.palm_cooldown = time.time() + 2.0
            await self.broadcast({
                "type": "strip",
                "data": strip_b64,
                "session": _snum if not _is_test else None,
                "test": _is_test,
            })
            await self.broadcast({
                "type": "state",
                "state": "preview",
                "session": _snum if not _is_test else None,
                "test": _is_test,
            })
        else:
            self._last_cdown_val = -1
            if self.capture_mode == "manual":
                # Esperar Espacio para la siguiente foto
                self.state = "waiting"
                await self.broadcast({
                    "type": "state",
                    "state": "waiting",
                    "photoCount": self.photo_count,
                    "totalPhotos": self.session_burst,
                    "test": is_test,
                    "captureMode": "manual",
                })
                print(f"  ⏸️  Manual: esperando Espacio ({self.photo_count}/{self.session_burst})")
            else:
                # Automático: intervalo del evento entre fotos
                self.next_shot_at = time.time() + self.session_countdown
                await self.broadcast({
                    "type": "state",
                    "state": "taking",
                    "photoCount": self.photo_count,
                    "totalPhotos": self.session_burst,
                    "test": is_test,
                    "captureMode": "auto",
                })

    @staticmethod
    def _camera_hw_hint() -> str:
        """Estado PnP de la webcam (tapa física / desconectado)."""
        if sys.platform != "win32":
            return ""
        try:
            import subprocess
            r = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "Get-PnpDevice -Class Camera -ErrorAction SilentlyContinue "
                    "| Select-Object -First 1 -ExpandProperty Status",
                ],
                capture_output=True, text=True, timeout=5,
            )
            status = (r.stdout or "").strip()
            if status and status.lower() not in ("ok",):
                return (
                    f" Windows reporta la cámara como «{status}». "
                    "Abre del todo la tapa física de la webcam, espera 2–3 s "
                    "y, si sigue igual, cierra/abre la tapa otra vez o reinicia la laptop."
                )
        except Exception:
            pass
        return ""

    def _open_capture(self, index: int):
        """Abre la cámara; devuelve VideoCapture o None."""
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            try:
                cap.release()
            except Exception:
                pass
            cap = cv2.VideoCapture(index, cv2.CAP_MSMF)
        if not cap.isOpened():
            try:
                cap.release()
            except Exception:
                pass
            hint = self._camera_hw_hint()
            print(f"[CAM] ERROR: no se pudo abrir cámara índice {index}.{hint}")
            return None
        configure_capture(cap, self.settings)
        # Warm-up: tras tapa física / cambio MJPG los primeros frames pueden ir vacíos
        ok, frame = False, None
        for _ in range(12):
            ok, frame = cap.read()
            if ok and frame is not None and float(frame.mean()) > 3.0:
                break
        if not ok or frame is None:
            print(f"[CAM] ERROR: cámara {index} abierta pero no entrega frames")
            try:
                cap.release()
            except Exception:
                pass
            return None
        if float(frame.mean()) <= 3.0:
            print(f"[CAM] ERROR: cámara {index} entrega imagen negra (tapa física?)")
            try:
                cap.release()
            except Exception:
                pass
            return None
        print(f"[CAM] Cámara {index} OK")
        return cap

    # ── Reinicio de cámara ───────────────────────────────────────────────────
    async def _reinit_camera(self, index: int):
        """Cambia la cámara en caliente sin detener el backend."""
        loop = asyncio.get_running_loop()
        def _swap():
            if self.cap is not None:
                try:
                    self.cap.release()
                except Exception:
                    pass
            return self._open_capture(index)
        self.cap = await loop.run_in_executor(self._executor, _swap)
        print(f"[CAM] Cámara cambiada → índice {index} (ok={self.cap is not None})")
        await self.broadcast({"type": "camera_changed", "index": index, "ok": self.cap is not None})

    async def _apply_focus_settings(self):
        """Reaplica autofocus/focus sobre la cámara abierta."""
        if self.cap is None:
            return
        loop = asyncio.get_running_loop()
        settings = self.settings
        def _apply():
            configure_capture(self.cap, settings)
        await loop.run_in_executor(self._executor, _apply)

    async def _open_camera_settings_dialog(self):
        """Abre el panel nativo DirectShow de la cámara (bloqueo hasta cerrar)."""
        if self.cap is None:
            return False
        loop = asyncio.get_running_loop()
        def _open():
            # CAP_PROP_SETTINGS = 37 — abre el diálogo del driver
            return bool(self.cap.set(cv2.CAP_PROP_SETTINGS, 1))
        return await loop.run_in_executor(self._executor, _open)

    # ── Loop principal ────────────────────────────────────────────────────────
    async def _safe_process(self, frame):
        """Wrapper que garantiza que _processing se libera aunque haya excepción."""
        try:
            await self.process_frame(frame)
        except Exception as e:
            print(f"[process_frame] error: {e}")
        finally:
            self._processing = False

    async def capture_loop(self):
        loop           = asyncio.get_running_loop()
        frame_interval = 1.0 / 60
        fail_streak    = 0
        last_reopen_at = 0.0
        while self.running:
            t0 = time.monotonic()

            if self.cap is None:
                now = time.time()
                if now - last_reopen_at > 3.0:
                    last_reopen_at = now
                    idx = self.settings.get("camera_index", 0)
                    print(f"[CAM] Reintentando abrir cámara {idx}…")
                    self.cap = await loop.run_in_executor(
                        self._executor, lambda: self._open_capture(idx)
                    )
                    if self.cap is None and self.clients:
                        hint = await loop.run_in_executor(
                            self._executor, self._camera_hw_hint
                        )
                        await self.broadcast({
                            "type": "camera_error",
                            "msg": (
                                "No se pudo abrir la cámara."
                                + (hint or (
                                    " Cierra otras apps (Chrome, Zoom, Cámara de Windows), "
                                    "abre la tapa física de la webcam y reintenta."
                                ))
                            ),
                        })
                await asyncio.sleep(0.5)
                continue

            ret, raw = await loop.run_in_executor(self._executor, self.cap.read)
            if not ret:
                fail_streak += 1
                if fail_streak >= 30:
                    print("[CAM] Demasiados fallos de lectura — liberando y reabriendo")
                    try:
                        self.cap.release()
                    except Exception:
                        pass
                    self.cap = None
                    fail_streak = 0
                await asyncio.sleep(0.033)
                continue
            fail_streak = 0
            frame = raw
            # Aplicar flip según configuración
            if self.settings.get("flip_horizontal"):
                frame = cv2.flip(frame, 1)
            if self.settings.get("flip_vertical"):
                frame = cv2.flip(frame, 0)
            if self.clients:
                # Vista en vivo: se manda cada cuadro que se alcance, sin esperar al detector
                if not self._sending:
                    self._sending = True
                    asyncio.create_task(self._send_frame(frame))
                if not self._processing:
                    # Lanzar como tarea independiente: el loop de captura
                    # no espera — sigue leyendo frames a ~60fps.
                    # Si el frame anterior sigue procesándose, se descarta éste.
                    self._processing = True
                    asyncio.create_task(self._safe_process(frame))
            elapsed    = time.monotonic() - t0
            sleep_time = max(0.0, frame_interval - elapsed)
            await asyncio.sleep(sleep_time)

    async def run(self):
        ensure_model()

        cam_idx  = self.settings.get("camera_index", 0)
        self.cap = self._open_capture(cam_idx)
        if self.cap is None:
            print("[CAM] Arranque sin cámara — se reintentará en el loop")

        base_opts   = mp_python.BaseOptions(model_asset_path=MODEL_PATH)
        opts        = mp_vision.HandLandmarkerOptions(
            base_options=base_opts,
            running_mode=mp_vision.RunningMode.IMAGE,
            num_hands=1,
            min_hand_detection_confidence=0.72,
            min_hand_presence_confidence=0.65,
            min_tracking_confidence=0.65,
        )
        self.detector = mp_vision.HandLandmarker.create_from_options(opts)

        print("═" * 48)
        print(f"  PHOTOBOOTH BACKEND")
        print(f"  WebSocket → ws://{WS_HOST}:{WS_PORT}")
        print("═" * 48)

        async with websockets.serve(self.ws_handler, WS_HOST, WS_PORT):
            admin_runner = await start_admin_server(
                self.events_mgr,
                self.templates_mgr,
                self.broadcast,
                self.settings,
                self._reinit_camera,
                lambda: save_settings(self.settings),
                self._apply_focus_settings,
                self._open_camera_settings_dialog,
                self.filters_mgr,
                self.polaroid_from_upload,
                self._active_event_for_ui,
            )
            cabin360_mgr = Cabin360Manager()
            cabin360_runner = await start_cabin360_server(cabin360_mgr)
            try:
                await self.capture_loop()
            finally:
                await cabin360_runner.cleanup()
                await admin_runner.cleanup()

        if self.cap is not None:
            self.cap.release()
        self.detector.close()
        self._executor.shutdown(wait=False)
        print("Backend cerrado.")


if __name__ == "__main__":
    backend = PhotoboothBackend()
    try:
        asyncio.run(backend.run())
    except KeyboardInterrupt:
        print("\nBackend detenido.")
