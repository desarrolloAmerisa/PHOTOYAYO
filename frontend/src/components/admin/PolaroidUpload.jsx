import { useState, useEffect, useRef, useCallback } from 'react'
import { useTheme } from '../../ThemeContext'

const API    = 'http://localhost:8766'
const VIEW_MAX = 560   // lado mayor del recuadro de encuadre (px en pantalla)

/**
 * Pestaña Polaroid: sube una foto (p. ej. la original de la Osmo), la encuadras
 * moviéndola y con zoom, y el programa la mete en el hueco de la plantilla del
 * evento. Después puedes imprimirla. No usa la cámara en vivo.
 */
export default function PolaroidUpload() {
  const { t } = useTheme()

  const [events,    setEvents]    = useState([])
  const [templates, setTemplates] = useState([])
  const [eventId,   setEventId]   = useState('')

  const [file,   setFile]   = useState(null)
  const [imgUrl, setImgUrl] = useState(null)
  const [nat,    setNat]    = useState({ w: 0, h: 0 })
  const [zoom,   setZoom]   = useState(1)
  const [off,    setOff]    = useState({ x: 0, y: 0 })

  const [busy,     setBusy]     = useState(false)
  const [printing, setPrinting] = useState(false)
  const [msg,      setMsg]      = useState(null)    // { ok, text }
  const [result,   setResult]   = useState(null)    // { session, eventId, stamp }

  const drag    = useRef(null)
  const viewRef = useRef(null)
  const fileRef = useRef(null)

  // ── Eventos y plantillas ────────────────────────────────────────────────────
  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const [re, rt] = await Promise.all([
          fetch(`${API}/api/events`).then(r => r.json()),
          fetch(`${API}/api/templates`).then(r => r.json()),
        ])
        if (!alive) return
        setEvents(re.events || [])
        setTemplates(rt.templates || [])
        setEventId(prev => prev || re.activeId || (re.events?.[0]?.id ?? ''))
      } catch {
        if (alive) setMsg({ ok: false, text: 'Sin conexión con el backend' })
      }
    })()
    return () => { alive = false }
  }, [])

  const ev   = events.find(e => e.id === eventId)
  const tpl  = templates.find(x => x.id === ev?.templateId)
  const slot = tpl?.slots?.[0]
  const aspect = slot ? slot.w / slot.h : 1
  const hasTpl = !!(tpl && tpl.slots && tpl.slots.length)

  // Tamaño del recuadro de encuadre según la forma del hueco
  const vw = aspect >= 1 ? VIEW_MAX : Math.round(VIEW_MAX * aspect)
  const vh = aspect >= 1 ? Math.round(VIEW_MAX / aspect) : VIEW_MAX

  // Escala base = "cubrir" el recuadro; zoom la multiplica
  const s0 = nat.w ? Math.max(vw / nat.w, vh / nat.h) : 1
  const s  = s0 * zoom

  const clampOff = useCallback((ox, oy, scale) => ({
    x: Math.min(0, Math.max(vw - nat.w * scale, ox)),
    y: Math.min(0, Math.max(vh - nat.h * scale, oy)),
  }), [vw, vh, nat.w, nat.h])

  const centerImage = useCallback((w, h) => {
    const base = Math.max(vw / w, vh / h)
    setZoom(1)
    setOff({ x: (vw - w * base) / 2, y: (vh - h * base) / 2 })
  }, [vw, vh])

  // ── Elegir foto ─────────────────────────────────────────────────────────────
  const pickFile = (f) => {
    if (!f) return
    if (!/^image\//.test(f.type)) { setMsg({ ok: false, text: 'Ese archivo no es una imagen' }); return }
    if (imgUrl) URL.revokeObjectURL(imgUrl)
    setFile(f)
    setImgUrl(URL.createObjectURL(f))
    setNat({ w: 0, h: 0 })
    setResult(null)
    setMsg(null)
  }

  const onImgLoad = (e) => {
    const w = e.currentTarget.naturalWidth
    const h = e.currentTarget.naturalHeight
    setNat({ w, h })
    centerImage(w, h)
  }

  // Si cambia la forma del hueco (otro evento), recentra
  useEffect(() => {
    if (nat.w) centerImage(nat.w, nat.h)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vw, vh])

  // ── Zoom / arrastre ─────────────────────────────────────────────────────────
  const applyZoom = useCallback((newZoom, px, py) => {
    if (!nat.w) return
    const z  = Math.min(6, Math.max(1, newZoom))
    const ns = s0 * z
    // punto de la imagen que está bajo (px, py)
    const ix = (px - off.x) / s
    const iy = (py - off.y) / s
    setZoom(z)
    setOff(clampOff(px - ix * ns, py - iy * ns, ns))
  }, [nat.w, s0, s, off, clampOff])

  // wheel con listener nativo (para poder evitar el scroll de la página)
  useEffect(() => {
    const el = viewRef.current
    if (!el) return
    const onWheel = (e) => {
      if (!nat.w) return
      e.preventDefault()
      const r = el.getBoundingClientRect()
      applyZoom(zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12), e.clientX - r.left, e.clientY - r.top)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [nat.w, zoom, applyZoom])

  const onPointerDown = (e) => {
    if (!nat.w) return
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { sx: e.clientX, sy: e.clientY, ox: off.x, oy: off.y }
  }
  const onPointerMove = (e) => {
    const d = drag.current
    if (!d) return
    setOff(clampOff(d.ox + (e.clientX - d.sx), d.oy + (e.clientY - d.sy), s))
  }
  const onPointerUp = () => { drag.current = null }

  // ── Aplicar plantilla ───────────────────────────────────────────────────────
  const handleApply = async () => {
    if (!file || !nat.w || !eventId || busy) return
    setBusy(true); setMsg(null); setResult(null)
    try {
      const crop = {
        x: -off.x / s,
        y: -off.y / s,
        w: vw / s,
        h: vh / s,
      }
      const fd = new FormData()
      fd.append('eventId', eventId)
      fd.append('crop', JSON.stringify(crop))
      fd.append('file', file)
      const r = await fetch(`${API}/api/polaroid`, { method: 'POST', body: fd })
      const j = await r.json()
      if (!r.ok || j.error) throw new Error(j.error || 'Error al procesar la foto')
      setResult({ session: j.session, eventId, stamp: Date.now() })
      setMsg({ ok: true, text: `Listo: tira ${j.session} guardada (${j.width}×${j.height})` })
    } catch (e) {
      setMsg({ ok: false, text: e.message || 'No se pudo procesar la foto' })
    } finally {
      setBusy(false)
    }
  }

  // ── Imprimir ────────────────────────────────────────────────────────────────
  const handlePrint = async () => {
    if (!result || printing) return
    setPrinting(true)
    try {
      const r = await fetch(`${API}/api/print`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ eventId: result.eventId, session: result.session }),
      })
      const j = await r.json()
      if (j.cancelled)   setMsg({ ok: false, text: 'Impresión cancelada' })
      else if (j.ok)     setMsg({ ok: true,  text: 'Enviada a imprimir' })
      else               setMsg({ ok: false, text: j.error || j.msg || 'Error al imprimir' })
    } catch {
      setMsg({ ok: false, text: 'Sin conexión con el backend' })
    } finally {
      setPrinting(false)
    }
  }

  const canApply = !!file && nat.w > 0 && hasTpl && !busy

  return (
    <div className="max-w-5xl mx-auto">
      <h2 className={`${t.text} font-black text-2xl mb-1`}>Foto Polaroid</h2>
      <p className={`${t.textFaint} text-sm mb-5`}>
        Sube la foto original, muévela y haz zoom hasta encuadrarla, y se pone en la plantilla del evento.
      </p>

      <div className="flex flex-wrap gap-8 items-start">
        {/* ── Columna izquierda: encuadre ── */}
        <div>
          <div
            ref={viewRef}
            className="relative overflow-hidden rounded-xl border border-white/15 bg-black select-none"
            style={{ width: vw, height: vh, cursor: nat.w ? 'grab' : 'default', touchAction: 'none' }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => { e.preventDefault(); pickFile(e.dataTransfer.files?.[0]) }}
          >
            {imgUrl ? (
              <img
                src={imgUrl}
                alt="foto"
                draggable={false}
                onLoad={onImgLoad}
                style={{
                  position: 'absolute', left: 0, top: 0,
                  width: nat.w || 'auto', height: nat.h || 'auto',
                  maxWidth: 'none', maxHeight: 'none',
                  transform: `translate(${off.x}px, ${off.y}px) scale(${s})`,
                  transformOrigin: '0 0',
                  visibility: nat.w ? 'visible' : 'hidden',
                  pointerEvents: 'none', userSelect: 'none',
                }}
              />
            ) : (
              <button
                onClick={() => fileRef.current?.click()}
                className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-white/60 hover:text-white/90 transition"
              >
                <span className="text-4xl">🖼️</span>
                <span className="text-sm font-semibold">Elige o arrastra una foto</span>
              </button>
            )}
          </div>

          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(e) => { pickFile(e.target.files?.[0]); e.target.value = '' }}
          />

          <div className="mt-3 flex items-center gap-3" style={{ width: vw }}>
            <button
              onClick={() => fileRef.current?.click()}
              className="px-4 py-2 rounded-lg text-sm font-semibold bg-white/10 hover:bg-white/15 text-white transition"
            >
              {file ? 'Cambiar foto' : 'Elegir foto'}
            </button>
            <span className={`${t.textFaint} text-xs`}>🔍</span>
            <input
              type="range" min="1" max="6" step="0.01"
              value={zoom}
              disabled={!nat.w}
              onChange={(e) => applyZoom(parseFloat(e.target.value), vw / 2, vh / 2)}
              className="flex-1 accent-pink-500"
            />
          </div>
          {nat.w > 0 && (
            <p className={`${t.textFaint} text-xs mt-2`}>
              Foto original: {nat.w}×{nat.h} px · arrastra para mover, rueda o barra para zoom
            </p>
          )}
        </div>

        {/* ── Columna derecha: evento, acciones y resultado ── */}
        <div className="flex-1 min-w-[260px] max-w-sm">
          <label className={`${t.textFaint} text-xs font-bold uppercase tracking-wider`}>Evento</label>
          <select
            value={eventId}
            onChange={(e) => { setEventId(e.target.value); setResult(null); setMsg(null) }}
            className="w-full mt-1 mb-2 px-3 py-2 rounded-lg bg-white/10 text-white text-sm border border-white/10 outline-none"
          >
            {events.map(e => (
              <option key={e.id} value={e.id} className="text-black">{e.name}</option>
            ))}
          </select>

          {!hasTpl && eventId && (
            <p className="text-amber-400 text-xs mb-3">
              Este evento no tiene una plantilla con huecos. Asígnale una en la pestaña Eventos.
            </p>
          )}
          {hasTpl && (
            <p className={`${t.textFaint} text-xs mb-3`}>
              Plantilla: {tpl.name} · {tpl.width}×{tpl.height} px
            </p>
          )}

          <button
            onClick={handleApply}
            disabled={!canApply}
            className={`w-full py-3 rounded-xl font-bold text-sm transition
              ${canApply
                ? 'bg-gradient-to-r from-pink-600 to-red-600 text-white hover:brightness-110'
                : 'bg-white/10 text-white/40 cursor-not-allowed'}`}
          >
            {busy ? 'Aplicando plantilla…' : '✨ Aplicar plantilla'}
          </button>

          {msg && (
            <p className={`mt-3 text-sm font-semibold ${msg.ok ? 'text-emerald-400' : 'text-red-400'}`}>
              {msg.text}
            </p>
          )}

          {result && (
            <div className="mt-4">
              <img
                src={`${API}/api/events/${encodeURIComponent(result.eventId)}/strips/${result.session}?thumb=1&t=${result.stamp}`}
                alt="resultado"
                className="w-full max-w-[220px] rounded-lg border border-white/15 bg-white"
              />
              <button
                onClick={handlePrint}
                disabled={printing}
                className={`mt-3 w-full py-3 rounded-xl font-bold text-sm transition
                  ${printing
                    ? 'bg-white/10 text-white/40 cursor-not-allowed'
                    : 'bg-emerald-600 text-white hover:brightness-110'}`}
              >
                {printing ? 'Enviando…' : '🖨️ Imprimir'}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
