// Plantillas de edición — Cabina 360 (ECA MID)
// Se arman sin programar: tramos de velocidad, transiciones, color, marco, logo,
// música, textos, intro / cierre, adornos animados y efectos avanzados.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

const SPEEDS = [0.25, 0.33, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4]
const POSITIONS = [
  ['top-left', 'Arriba izquierda'], ['top-center', 'Arriba centro'], ['top-right', 'Arriba derecha'],
  ['middle-left', 'Centro izquierda'], ['center', 'Centro'], ['middle-right', 'Centro derecha'],
  ['bottom-left', 'Abajo izquierda'], ['bottom-center', 'Abajo centro'], ['bottom-right', 'Abajo derecha'],
]
const FORMAT_LABEL = {
  '9:16': 'Vertical 9:16 (Reels / TikTok)',
  '1:1': 'Cuadrado 1:1',
  '4:5': 'Vertical 4:5 (feed de Instagram)',
  '16:9': 'Horizontal 16:9',
  original: 'Igual que el video original',
}

const NEW_SEGMENT = {
  from: 0, to: 2, speed: 1, reverse: false, boomerang: false, freeze: 0,
  zoom: 'none', zoomAmount: 15, shake: false, transition: null,
}
const NEW_TEXT = {
  text: '{evento}', size: 80, color: '#FFFFFF', position: 'bottom', offset: 0,
  start: 0, end: 0, animation: 'fade', shadow: true, box: false, boxColor: '#000000', boxOpacity: 40,
}

const PRESETS = {
  clasico: {
    label: 'Clásico 360',
    hint: 'Normal → cámara lenta → reversa rápida',
    segments: [
      { ...NEW_SEGMENT, from: 0, to: 2, speed: 1 },
      { ...NEW_SEGMENT, from: 2, to: 5, speed: 0.5, zoom: 'in', zoomAmount: 12 },
      { ...NEW_SEGMENT, from: 2, to: 5, speed: 1.5, reverse: true },
    ],
    transition: { type: 'fadewhite', duration: 0.35 },
  },
  boomerang: {
    label: 'Boomerang',
    hint: 'Ida y vuelta, ideal para videos cortos',
    segments: [
      { ...NEW_SEGMENT, from: 0, to: 3, speed: 1, boomerang: true },
      { ...NEW_SEGMENT, from: 3, to: 'fin', speed: 0.5, boomerang: true },
    ],
    transition: { type: 'fade', duration: 0.3 },
  },
  elegante: {
    label: 'Lento elegante',
    hint: 'Todo en cámara lenta con transiciones suaves',
    segments: [
      { ...NEW_SEGMENT, from: 0, to: 3, speed: 0.5, zoom: 'in', zoomAmount: 8 },
      { ...NEW_SEGMENT, from: 3, to: 6, speed: 0.4, zoom: 'out', zoomAmount: 8 },
      { ...NEW_SEGMENT, from: 6, to: 'fin', speed: 0.5 },
    ],
    transition: { type: 'dissolve', duration: 0.6 },
  },
  fiesta: {
    label: 'Fiesta rápida',
    hint: 'Cortes rápidos, sacudidas y reversa',
    segments: [
      { ...NEW_SEGMENT, from: 0, to: 2, speed: 1.5, shake: true },
      { ...NEW_SEGMENT, from: 2, to: 3.5, speed: 0.5, freeze: 0.4 },
      { ...NEW_SEGMENT, from: 3.5, to: 6, speed: 2, reverse: true, shake: true },
      { ...NEW_SEGMENT, from: 6, to: 'fin', speed: 1 },
    ],
    transition: { type: 'zoomin', duration: 0.25 },
  },
}

const num = (v, d = 0) => {
  const n = parseFloat(v)
  return Number.isFinite(n) ? n : d
}

// ── Piezas de interfaz ───────────────────────────────────────────────────────

function Section({ t, title, badge, subtitle, children, open: openProp = true }) {
  const [open, setOpen] = useState(openProp)
  return (
    <div className={`rounded-2xl border ${t.borderMed} ${t.bgCard}`}>
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between gap-3 px-4 py-3 text-left"
      >
        <div className="min-w-0">
          <p className={`text-sm font-black ${t.text}`}>
            {title}
            {badge && (
              <span className="ml-2 align-middle text-[9px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded-full bg-pink-500/15 text-pink-400">
                {badge}
              </span>
            )}
          </p>
          {subtitle && <p className={`text-[11px] mt-0.5 ${t.textFaint}`}>{subtitle}</p>}
        </div>
        <span className={`text-xs ${t.textFaint}`}>{open ? '▾' : '▸'}</span>
      </button>
      {open && <div className="px-4 pb-4 space-y-3">{children}</div>}
    </div>
  )
}

function Label({ t, children }) {
  return <label className={`block text-[10px] font-bold uppercase tracking-wider mb-1 ${t.textFaint}`}>{children}</label>
}

function Slider({ t, label, value, onChange, min, max, step = 1, suffix = '', hint }) {
  return (
    <div>
      <div className="flex items-center justify-between">
        <Label t={t}>{label}</Label>
        <span className={`text-[11px] font-mono ${t.textMuted}`}>{value}{suffix}</span>
      </div>
      <input
        type="range" min={min} max={max} step={step} value={value}
        onChange={e => onChange(num(e.target.value, min))}
        className="w-full accent-pink-500"
      />
      {hint && <p className={`text-[10px] ${t.textUltra}`}>{hint}</p>}
    </div>
  )
}

function NumberField({ t, label, value, onChange, step = 0.1, min, max, placeholder, suffix }) {
  return (
    <div>
      <Label t={t}>{label}</Label>
      <div className="flex items-center gap-1">
        <input
          type="number" step={step} min={min} max={max} value={value ?? ''} placeholder={placeholder}
          onChange={e => onChange(e.target.value === '' ? '' : num(e.target.value))}
          className={`w-full rounded-lg px-2 py-1.5 text-sm outline-none ${t.input}`}
        />
        {suffix && <span className={`text-[11px] ${t.textFaint}`}>{suffix}</span>}
      </div>
    </div>
  )
}

function Select({ t, label, value, onChange, options }) {
  return (
    <div>
      {label && <Label t={t}>{label}</Label>}
      <select
        value={value ?? ''}
        onChange={e => onChange(e.target.value)}
        className={`w-full rounded-lg px-2 py-1.5 text-sm outline-none ${t.input}`}
      >
        {options.map(([v, l]) => <option key={v} value={v} className="text-black">{l}</option>)}
      </select>
    </div>
  )
}

function Toggle({ t, label, checked, onChange, hint }) {
  return (
    <label className="flex items-start gap-2 cursor-pointer select-none">
      <input type="checkbox" checked={!!checked} onChange={e => onChange(e.target.checked)}
        className="mt-0.5 accent-pink-500" />
      <span>
        <span className={`text-xs font-semibold ${t.text}`}>{label}</span>
        {hint && <span className={`block text-[10px] ${t.textUltra}`}>{hint}</span>}
      </span>
    </label>
  )
}

function AssetBox({ t, isDark, API, tpl, kind, label, accept, kindInfo, onChanged, setError, preview = 'none', hint }) {
  const ref = useRef(null)
  const [busy, setBusy] = useState(false)
  const has = !!tpl?.assets?.[kind]
  const [stamp, setStamp] = useState(Date.now())
  const url = `${API}/api/360/templates/${tpl.id}/assets/${kind}?t=${stamp}`

  const upload = async (file) => {
    if (!file) return
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const r = await fetch(`${API}/api/360/templates/${tpl.id}/assets/${kind}`, { method: 'POST', body: fd })
      const j = await r.json()
      if (j.error) throw new Error(j.error)
      setStamp(Date.now())
      onChanged(j)
    } catch (e) {
      setError(e.message || 'No se pudo subir el archivo')
    } finally {
      setBusy(false)
      if (ref.current) ref.current.value = ''
    }
  }
  const remove = async () => {
    setBusy(true)
    try {
      const r = await fetch(`${API}/api/360/templates/${tpl.id}/assets/${kind}`, { method: 'DELETE' })
      const j = await r.json()
      if (j.error) throw new Error(j.error)
      onChanged(j)
    } catch (e) {
      setError(e.message || 'No se pudo quitar')
    } finally {
      setBusy(false)
    }
  }
  const exts = kindInfo?.exts?.join(', ') || accept

  return (
    <div className={`rounded-xl border ${t.borderMed} p-3 space-y-2`}>
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <p className={`text-xs font-bold ${t.text}`}>{label}</p>
          <p className={`text-[10px] ${t.textUltra}`}>{has ? 'Cargado' : `Sin archivo · ${exts}`}</p>
        </div>
        <div className="flex gap-1.5 flex-shrink-0">
          <button
            disabled={busy}
            onClick={() => ref.current?.click()}
            className={`px-2.5 py-1 rounded-lg text-[11px] font-bold bg-sky-500/10 border border-sky-500/20
                        ${isDark ? 'text-sky-300' : 'text-sky-700'} disabled:opacity-40`}
          >
            {busy ? '…' : has ? 'Cambiar' : 'Subir'}
          </button>
          {has && (
            <button disabled={busy} onClick={remove}
              className="px-2 py-1 rounded-lg text-[11px] font-bold text-red-400/80 border border-red-500/20">
              Quitar
            </button>
          )}
        </div>
      </div>
      {has && preview === 'image' && (
        <img src={url} alt="" className="max-h-28 rounded-lg bg-[repeating-conic-gradient(#8882_0_25%,transparent_0_50%)] bg-[length:16px_16px]" />
      )}
      {has && preview === 'audio' && <audio src={url} controls className="w-full h-8" />}
      {has && preview === 'video' && <video src={url} controls muted className="max-h-40 rounded-lg bg-black" />}
      {hint && <p className={`text-[10px] leading-snug ${t.textUltra}`}>{hint}</p>}
      <input ref={ref} type="file" accept={accept} className="hidden" onChange={e => upload(e.target.files?.[0])} />
    </div>
  )
}

// ── Línea de tiempo estimada ─────────────────────────────────────────────────

function estimate(tpl, sampleDur = 8) {
  const segs = (tpl.segments || []).map(s => {
    const a = Math.max(0, num(s.from))
    const b = (s.to === 'fin' || s.to === '' || s.to == null) ? sampleDur : Math.min(sampleDur, num(s.to, sampleDur))
    const src = Math.max(0, b - a)
    let out = src / Math.max(0.1, num(s.speed, 1))
    if (s.boomerang) out *= 2
    out += num(s.freeze)
    return { ...s, out }
  })
  const total = segs.reduce((acc, s) => acc + s.out, 0)
  return { segs, total }
}

const SEG_COLORS = ['bg-pink-500', 'bg-sky-500', 'bg-amber-400', 'bg-emerald-500', 'bg-violet-500', 'bg-rose-400', 'bg-cyan-400']

// ══════════════════════════════════════════════════════════════════════════════

export default function Templates360Panel({ t, isDark, API, events, selectedEventId, onTemplatesChanged }) {
  const [list, setList] = useState([])
  const [catalog, setCatalog] = useState({ transitions: [], formats: [], assetKinds: {}, luts: [], sample: {} })
  const [selId, setSelId] = useState(null)
  const [draft, setDraft] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)
  const [preview, setPreview] = useState({ state: 'idle' })
  const [previewStamp, setPreviewStamp] = useState(Date.now())
  const [sampleBusy, setSampleBusy] = useState(false)
  const [beatsBusy, setBeatsBusy] = useState(false)
  const [previewEvent, setPreviewEvent] = useState(selectedEventId || '')
  const sampleRef = useRef(null)

  const transOptions = useMemo(
    () => catalog.transitions.map(x => [x.id, x.label]),
    [catalog.transitions],
  )

  const load = useCallback(async (keepId) => {
    try {
      const r = await fetch(`${API}/api/360/templates`)
      const j = await r.json()
      setList(j.templates || [])
      setCatalog({
        transitions: j.transitions || [], formats: j.formats || [],
        assetKinds: j.assetKinds || {}, luts: j.luts || [], sample: j.sample || {},
      })
      const id = keepId ?? selId ?? (j.templates?.[0]?.id || null)
      if (id) {
        const found = (j.templates || []).find(x => x.id === id)
        if (found) {
          setSelId(found.id)
          setDraft(found)
          setDirty(false)
        }
      }
    } catch {
      setError('No se pudo cargar las plantillas (¿está el backend en el puerto 8767?)')
    }
  }, [API, selId])

  useEffect(() => { load() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { onTemplatesChanged?.(list) }, [list]) // eslint-disable-line react-hooks/exhaustive-deps

  // estado de la vista previa
  useEffect(() => {
    if (!selId) return
    let stop = false
    const poll = async () => {
      try {
        const r = await fetch(`${API}/api/360/templates/${selId}/preview/status`)
        const j = await r.json()
        if (stop) return
        setPreview(prev => {
          if (prev.state === 'running' && j.state === 'done') setPreviewStamp(Date.now())
          return j
        })
      } catch { /* ignore */ }
    }
    poll()
    const id = setInterval(poll, preview.state === 'running' ? 1000 : 4000)
    return () => { stop = true; clearInterval(id) }
  }, [selId, preview.state, API])

  const select = (id) => {
    if (dirty && !window.confirm('Hay cambios sin guardar. ¿Descartarlos?')) return
    const found = list.find(x => x.id === id)
    setSelId(id)
    setDraft(found || null)
    setDirty(false)
    setPreview({ state: 'idle' })
  }

  const set = (path, value) => {
    setDraft(prev => {
      const next = structuredClone(prev)
      const keys = path.split('.')
      let o = next
      for (let i = 0; i < keys.length - 1; i++) {
        if (o[keys[i]] == null || typeof o[keys[i]] !== 'object') o[keys[i]] = {}
        o = o[keys[i]]
      }
      o[keys[keys.length - 1]] = value
      return next
    })
    setDirty(true)
  }

  const setSeg = (i, key, value) => {
    setDraft(prev => {
      const next = structuredClone(prev)
      next.segments[i][key] = value
      return next
    })
    setDirty(true)
  }
  const moveSeg = (i, d) => {
    setDraft(prev => {
      const next = structuredClone(prev)
      const j = i + d
      if (j < 0 || j >= next.segments.length) return prev
      ;[next.segments[i], next.segments[j]] = [next.segments[j], next.segments[i]]
      return next
    })
    setDirty(true)
  }
  const removeSeg = (i) => {
    setDraft(prev => {
      const next = structuredClone(prev)
      next.segments.splice(i, 1)
      return next
    })
    setDirty(true)
  }
  const addSeg = (copyFrom) => {
    setDraft(prev => {
      const next = structuredClone(prev)
      const last = next.segments[next.segments.length - 1]
      const base = copyFrom != null ? next.segments[copyFrom] : null
      const seg = base ? structuredClone(base) : {
        ...NEW_SEGMENT,
        from: last && last.to !== 'fin' ? num(last.to) : 0,
        to: last && last.to !== 'fin' ? num(last.to) + 2 : 2,
      }
      if (copyFrom != null) next.segments.splice(copyFrom + 1, 0, seg)
      else next.segments.push(seg)
      return next
    })
    setDirty(true)
  }
  const applyPreset = (key) => {
    if ((draft.segments || []).length && !window.confirm(`¿Reemplazar los tramos por «${PRESETS[key].label}»?`)) return
    setDraft(prev => ({
      ...prev,
      segments: structuredClone(PRESETS[key].segments),
      transition: { ...PRESETS[key].transition },
    }))
    setDirty(true)
  }

  const setText = (i, key, value) => {
    setDraft(prev => {
      const next = structuredClone(prev)
      next.texts[i][key] = value
      return next
    })
    setDirty(true)
  }

  const save = async (d = draft) => {
    if (!d) return null
    setSaving(true)
    try {
      const r = await fetch(`${API}/api/360/templates/${d.id}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d),
      })
      const j = await r.json()
      if (j.error) throw new Error(j.error)
      setDraft(j)
      setList(prev => prev.map(x => x.id === j.id ? j : x))
      setDirty(false)
      return j
    } catch (e) {
      setError(e.message || 'No se pudo guardar')
      return null
    } finally {
      setSaving(false)
    }
  }

  const create = async () => {
    if (dirty && !window.confirm('Hay cambios sin guardar. ¿Descartarlos?')) return
    const r = await fetch(`${API}/api/360/templates`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: `Plantilla ${list.length + 1}` }),
    })
    const j = await r.json()
    if (j.error) { setError(j.error); return }
    setDirty(false)
    await load(j.id)
  }

  const duplicate = async () => {
    if (!draft) return
    if (dirty) await save()
    const r = await fetch(`${API}/api/360/templates/${draft.id}/duplicate`, { method: 'POST' })
    const j = await r.json()
    if (j.error) { setError(j.error); return }
    await load(j.id)
  }

  const remove = async () => {
    if (!draft) return
    const used = events.filter(e => e.templateId === draft.id).map(e => e.name)
    const extra = used.length ? `\n\nLa usan estos eventos (se quedarán sin plantilla): ${used.join(', ')}` : ''
    if (!window.confirm(`¿Eliminar la plantilla «${draft.name}» y sus archivos?${extra}`)) return
    await fetch(`${API}/api/360/templates/${draft.id}`, { method: 'DELETE' })
    setSelId(null)
    setDraft(null)
    setDirty(false)
    await load(null)
  }

  // El servidor devuelve la plantilla al subir archivos: conservar lo que se está editando
  const onAssetChanged = (fresh) => {
    setDraft(prev => ({ ...prev, assets: fresh.assets, beats: fresh.beats }))
    setList(prev => prev.map(x => x.id === fresh.id ? { ...x, assets: fresh.assets } : x))
  }

  const uploadSample = async (file) => {
    if (!file) return
    setSampleBusy(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const r = await fetch(`${API}/api/360/sample`, { method: 'POST', body: fd })
      const j = await r.json()
      if (j.error) throw new Error(j.error)
      setCatalog(c => ({ ...c, sample: { exists: true, name: j.name } }))
    } catch (e) {
      setError(e.message || 'No se pudo subir el video de muestra')
    } finally {
      setSampleBusy(false)
      if (sampleRef.current) sampleRef.current.value = ''
    }
  }

  const runPreview = async (quick) => {
    if (!draft) return
    const saved = dirty ? await save() : draft
    if (!saved) return
    try {
      const q = new URLSearchParams({ quick: quick ? '1' : '0' })
      if (previewEvent) q.set('eventId', previewEvent)
      const r = await fetch(`${API}/api/360/templates/${draft.id}/preview?${q}`, { method: 'POST' })
      const j = await r.json()
      if (j.error) throw new Error(j.error)
      setPreview(j)
    } catch (e) {
      setError(e.message || 'No se pudo iniciar la vista previa')
    }
  }

  const detectBeats = async () => {
    if (!draft) return
    if (dirty) await save()
    setBeatsBusy(true)
    try {
      const r = await fetch(`${API}/api/360/templates/${draft.id}/beats`, { method: 'POST' })
      const j = await r.json()
      if (j.error) throw new Error(j.error)
      setDraft(prev => ({ ...prev, beats: j.template.beats }))
    } catch (e) {
      setError(e.message || 'No se pudo detectar el ritmo')
    } finally {
      setBeatsBusy(false)
    }
  }

  const est = useMemo(() => (draft ? estimate(draft) : { segs: [], total: 0 }), [draft])
  const btnGhost = `px-3 py-1.5 rounded-lg text-xs font-bold ${t.bgCard} ${t.textMuted} ${t.bgHover}`
  const lutOptions = [
    ['none', 'Sin filtro'],
    ...catalog.luts.map(l => [`filter:${l.id}`, `Filtro de la cabina: ${l.name}`]),
    ['file', 'LUT propio de esta plantilla (.cube)'],
  ]

  return (
    <div className="flex flex-1 min-h-0 overflow-hidden">
      {/* Lista de plantillas */}
      <aside className={`w-56 flex flex-col border-r ${t.border} ${t.bgSidebar}`}>
        <div className={`px-3 py-3 border-b ${t.border}`}>
          <button onClick={create}
            className="w-full py-2 rounded-xl text-sm font-bold text-white bg-gradient-to-r from-pink-600 to-[#CC0000]">
            + Nueva plantilla
          </button>
        </div>
        <div className="flex-1 overflow-y-auto py-2 px-2 flex flex-col gap-0.5">
          {list.length === 0 ? (
            <p className={`text-xs text-center py-8 px-2 ${t.textUltra}`}>
              Crea tu primera plantilla de edición
            </p>
          ) : list.map(tp => {
            const usedBy = events.filter(e => e.templateId === tp.id).length
            return (
              <button key={tp.id} onClick={() => select(tp.id)}
                className={`w-full text-left rounded-lg px-3 py-2.5 transition-colors
                  ${selId === tp.id ? `bg-pink-500/15 ${t.text}` : `${t.textMuted} ${t.bgHover}`}`}>
                <p className="text-sm font-semibold truncate">{tp.name}</p>
                <p className={`text-[10px] mt-0.5 ${t.textUltra}`}>
                  {(tp.segments || []).length} tramos{usedBy ? ` · en ${usedBy} evento${usedBy > 1 ? 's' : ''}` : ''}
                </p>
              </button>
            )
          })}
        </div>
      </aside>

      {!draft ? (
        <div className="flex-1 flex flex-col items-center justify-center gap-2 p-8 text-center">
          <p className={`font-bold text-lg ${t.text}`}>Plantillas de edición</p>
          <p className={`text-sm max-w-md ${t.textMuted}`}>
            Arma una receta de edición (ritmo, transiciones, música, filtro, marco, textos…) y asígnala a un
            evento: todos los videos saldrán editados igual, automáticamente.
          </p>
          <button onClick={create}
            className="mt-2 px-5 py-2.5 rounded-xl text-sm font-bold text-white bg-gradient-to-r from-pink-600 to-[#CC0000]">
            Crear plantilla
          </button>
        </div>
      ) : (
        <>
          {/* Editor */}
          <main className="flex-1 min-w-0 flex flex-col overflow-hidden">
            <div className={`px-5 py-3 border-b ${t.border} flex items-center gap-2 flex-shrink-0`}>
              <input
                value={draft.name}
                onChange={e => set('name', e.target.value)}
                className={`flex-1 min-w-0 rounded-xl px-3 py-2 text-base font-black outline-none ${t.input}`}
              />
              <button onClick={() => save()} disabled={saving || !dirty}
                className="px-4 py-2 rounded-xl text-xs font-bold text-white bg-gradient-to-r from-pink-600 to-[#CC0000] disabled:opacity-40">
                {saving ? 'Guardando…' : dirty ? 'Guardar' : 'Guardado'}
              </button>
              <button onClick={duplicate} className={btnGhost}>Duplicar</button>
              <button onClick={remove} className="px-3 py-1.5 rounded-lg text-xs font-bold text-red-400/80 hover:text-red-400">
                Eliminar
              </button>
            </div>

            {error && (
              <div className="mx-5 mt-3 px-3 py-2 rounded-xl bg-red-500/10 border border-red-500/30 text-red-300 text-xs flex justify-between gap-3">
                <span className="whitespace-pre-wrap">{error}</span>
                <button onClick={() => setError(null)} className="underline">Cerrar</button>
              </div>
            )}

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              {/* ── 1. Ritmo ─────────────────────────────────────────────── */}
              <Section t={t} title="Ritmo del video" badge="Nivel 1"
                subtitle="Divide el video del invitado en tramos. Cada tramo toma un pedazo (desde–hasta, en segundos) y le aplica velocidad, reversa, zoom…">
                <div className="flex flex-wrap gap-2">
                  {Object.entries(PRESETS).map(([k, p]) => (
                    <button key={k} onClick={() => applyPreset(k)} title={p.hint}
                      className={`px-3 py-1.5 rounded-lg text-[11px] font-bold border ${t.borderMed} ${t.textMuted} ${t.bgHover}`}>
                      {p.label}
                    </button>
                  ))}
                </div>

                {/* barra de tiempo estimada */}
                <div>
                  <div className="flex h-6 rounded-lg overflow-hidden">
                    {est.segs.map((s, i) => (
                      <div key={i} className={`${SEG_COLORS[i % SEG_COLORS.length]} flex items-center justify-center text-[10px] font-bold text-white/90 border-r border-black/30`}
                        style={{ width: `${est.total ? (s.out / est.total) * 100 : 0}%` }}>
                        {i + 1}
                      </div>
                    ))}
                  </div>
                  <p className={`text-[10px] mt-1 ${t.textUltra}`}>
                    Duración aproximada con un video de 8 s: {est.total.toFixed(1)} s (sin contar intro, cierre ni transiciones)
                  </p>
                </div>

                {(draft.segments || []).map((s, i) => (
                  <div key={i} className={`rounded-xl border ${t.borderMed} p-3 space-y-2`}>
                    <div className="flex items-center gap-2">
                      <span className={`w-5 h-5 rounded-md ${SEG_COLORS[i % SEG_COLORS.length]} text-[10px] font-black text-white flex items-center justify-center`}>{i + 1}</span>
                      <p className={`text-xs font-bold flex-1 ${t.text}`}>Tramo {i + 1}</p>
                      <button onClick={() => moveSeg(i, -1)} className={`text-xs px-1.5 ${t.textMuted}`} title="Subir">↑</button>
                      <button onClick={() => moveSeg(i, 1)} className={`text-xs px-1.5 ${t.textMuted}`} title="Bajar">↓</button>
                      <button onClick={() => addSeg(i)} className={`text-[11px] px-1.5 ${t.textMuted}`}>Duplicar</button>
                      <button onClick={() => removeSeg(i)} className="text-[11px] px-1.5 text-red-400/80">Quitar</button>
                    </div>
                    <div className="grid grid-cols-4 gap-2">
                      <NumberField t={t} label="Desde (s)" value={s.from} min={0} onChange={v => setSeg(i, 'from', v)} />
                      <div>
                        <Label t={t}>Hasta (s)</Label>
                        <div className="flex items-center gap-1">
                          <input type="number" step={0.1} min={0}
                            disabled={s.to === 'fin'}
                            value={s.to === 'fin' ? '' : (s.to ?? '')}
                            placeholder="fin"
                            onChange={e => setSeg(i, 'to', e.target.value === '' ? '' : num(e.target.value))}
                            className={`w-full rounded-lg px-2 py-1.5 text-sm outline-none ${t.input} disabled:opacity-40`} />
                        </div>
                        <label className={`flex items-center gap-1 mt-1 text-[10px] ${t.textFaint}`}>
                          <input type="checkbox" className="accent-pink-500" checked={s.to === 'fin'}
                            onChange={e => setSeg(i, 'to', e.target.checked ? 'fin' : num(s.from) + 2)} />
                          hasta el final
                        </label>
                      </div>
                      <Select t={t} label="Velocidad" value={String(s.speed)}
                        onChange={v => setSeg(i, 'speed', num(v, 1))}
                        options={[
                          ...SPEEDS.map(x => [String(x), x < 1 ? `${x}x (lento)` : x > 1 ? `${x}x (rápido)` : '1x (normal)']),
                          ...(SPEEDS.includes(num(s.speed)) ? [] : [[String(s.speed), `${s.speed}x`]]),
                        ]} />
                      <NumberField t={t} label="Congelar al final" value={s.freeze} min={0} max={5} suffix="s"
                        onChange={v => setSeg(i, 'freeze', v === '' ? 0 : v)} />
                    </div>
                    <div className="grid grid-cols-4 gap-2 items-end">
                      <Select t={t} label="Zoom" value={s.zoom || 'none'} onChange={v => setSeg(i, 'zoom', v)}
                        options={[['none', 'Sin zoom'], ['in', 'Acercar poco a poco'], ['out', 'Alejar poco a poco']]} />
                      {s.zoom && s.zoom !== 'none' ? (
                        <Slider t={t} label="Intensidad zoom" value={s.zoomAmount ?? 15} min={2} max={60} suffix="%"
                          onChange={v => setSeg(i, 'zoomAmount', v)} />
                      ) : <div />}
                      <div className="col-span-2 flex flex-wrap gap-x-4 gap-y-1 pb-1">
                        <Toggle t={t} label="Reversa" checked={s.reverse} onChange={v => setSeg(i, 'reverse', v)} />
                        <Toggle t={t} label="Boomerang" checked={s.boomerang} onChange={v => setSeg(i, 'boomerang', v)} />
                        <Toggle t={t} label="Sacudida" checked={s.shake} onChange={v => setSeg(i, 'shake', v)} />
                      </div>
                    </div>
                    {i > 0 && (
                      <div className="grid grid-cols-4 gap-2 items-end">
                        <div className="col-span-2">
                          <Select t={t} label="Transición para entrar a este tramo"
                            value={s.transition ? s.transition.type : '__general'}
                            onChange={v => setSeg(i, 'transition', v === '__general' ? null
                              : { type: v, duration: s.transition?.duration ?? draft.transition?.duration ?? 0.35 })}
                            options={[['__general', `Usar la general (${(catalog.transitions.find(x => x.id === draft.transition?.type) || {}).label || '—'})`], ...transOptions]} />
                        </div>
                        {s.transition && s.transition.type !== 'corte' && (
                          <Slider t={t} label="Duración" value={s.transition.duration ?? 0.35} min={0.1} max={1.5} step={0.05} suffix=" s"
                            onChange={v => setSeg(i, 'transition', { ...s.transition, duration: v })} />
                        )}
                      </div>
                    )}
                  </div>
                ))}
                <button onClick={() => addSeg(null)} className={`w-full py-2 rounded-xl text-xs font-bold border border-dashed ${t.borderMed} ${t.textMuted} ${t.bgHover}`}>
                  + Agregar tramo
                </button>
                <p className={`text-[10px] ${t.textUltra}`}>
                  Si el video del invitado es más corto que un tramo, el tramo se ajusta solo. Un mismo pedazo puede usarse en varios tramos (por ejemplo, primero lento y luego en reversa).
                </p>
              </Section>

              {/* ── 2. Transición general ─────────────────────────────────── */}
              <Section t={t} title="Transición entre tramos" badge="Nivel 1"
                subtitle="Se usa en todos los tramos, salvo los que tengan una propia">
                <div className="grid grid-cols-2 gap-3">
                  <Select t={t} label="Tipo" value={draft.transition?.type || 'fade'}
                    onChange={v => set('transition.type', v)} options={transOptions} />
                  {draft.transition?.type !== 'corte' && (
                    <Slider t={t} label="Duración" value={draft.transition?.duration ?? 0.35}
                      min={0.1} max={1.5} step={0.05} suffix=" s" onChange={v => set('transition.duration', v)} />
                  )}
                </div>
              </Section>

              {/* ── 3. Color ──────────────────────────────────────────────── */}
              <Section t={t} title="Color y look" badge="Nivel 1" subtitle="Se aplica solo al video del invitado (no a la intro ni al cierre)">
                <div className="grid grid-cols-2 gap-3">
                  <Select t={t} label="Filtro (LUT)" value={draft.color?.lut || 'none'}
                    onChange={v => set('color.lut', v)} options={lutOptions} />
                  {draft.color?.lut && draft.color.lut !== 'none' && (
                    <Slider t={t} label="Intensidad del filtro" value={draft.color?.lutStrength ?? 100} min={0} max={100} suffix="%"
                      onChange={v => set('color.lutStrength', v)} />
                  )}
                </div>
                {draft.color?.lut === 'file' && (
                  <AssetBox t={t} isDark={isDark} API={API} tpl={draft} kind="lut" label="LUT propio (.cube)" accept=".cube"
                    kindInfo={catalog.assetKinds.lut} onChanged={onAssetChanged} setError={setError}
                    hint="Puedes usar los de tu carpeta de LUTs." />
                )}
                <div className="grid grid-cols-3 gap-3">
                  <Slider t={t} label="Brillo" value={draft.color?.brightness ?? 0} min={-50} max={50} onChange={v => set('color.brightness', v)} />
                  <Slider t={t} label="Contraste" value={draft.color?.contrast ?? 100} min={50} max={150} suffix="%" onChange={v => set('color.contrast', v)} />
                  <Slider t={t} label="Saturación" value={draft.color?.saturation ?? 100} min={0} max={200} suffix="%" onChange={v => set('color.saturation', v)} />
                  <Slider t={t} label="Viñeta" value={draft.color?.vignette ?? 0} min={0} max={100} onChange={v => set('color.vignette', v)} />
                  <Slider t={t} label="Nitidez" value={draft.color?.sharpen ?? 0} min={0} max={100} onChange={v => set('color.sharpen', v)} />
                  <Slider t={t} label="Grano de película" value={draft.color?.grain ?? 0} min={0} max={100} onChange={v => set('color.grain', v)} />
                </div>
              </Section>

              {/* ── 4. Marco y logo ───────────────────────────────────────── */}
              <Section t={t} title="Marco y logo" badge="Nivel 1">
                <Select t={t} label="Marco" value={draft.frame?.source || 'event'} onChange={v => set('frame.source', v)}
                  options={[['event', 'Usar el marco del evento'], ['template', 'Usar un marco propio de esta plantilla'], ['none', 'Sin marco']]} />
                {draft.frame?.source === 'template' && (
                  <AssetBox t={t} isDark={isDark} API={API} tpl={draft} kind="frame" label="Marco de la plantilla (PNG con transparencia)"
                    accept="image/png,image/webp" kindInfo={catalog.assetKinds.frame} onChanged={onAssetChanged} setError={setError} preview="image"
                    hint="Del mismo tamaño que el video de salida (por ejemplo 1080 × 1920 para vertical)." />
                )}
                <AssetBox t={t} isDark={isDark} API={API} tpl={draft} kind="logo" label="Logo (PNG)" accept="image/png,image/webp"
                  kindInfo={catalog.assetKinds.logo} onChanged={onAssetChanged} setError={setError} preview="image" />
                {draft.assets?.logo && (
                  <div className="grid grid-cols-2 gap-3">
                    <Select t={t} label="Posición del logo" value={draft.logo?.position || 'bottom-right'}
                      onChange={v => set('logo.position', v)} options={POSITIONS} />
                    <Slider t={t} label="Tamaño" value={draft.logo?.size ?? 18} min={3} max={80} suffix="% del ancho" onChange={v => set('logo.size', v)} />
                    <Slider t={t} label="Opacidad" value={draft.logo?.opacity ?? 90} min={5} max={100} suffix="%" onChange={v => set('logo.opacity', v)} />
                    <Slider t={t} label="Margen" value={draft.logo?.margin ?? 4} min={0} max={20} suffix="%" onChange={v => set('logo.margin', v)} />
                  </div>
                )}
              </Section>

              {/* ── 5. Música ─────────────────────────────────────────────── */}
              <Section t={t} title="Música y audio" badge="Nivel 1">
                <AssetBox t={t} isDark={isDark} API={API} tpl={draft} kind="music" label="Canción" accept="audio/*"
                  kindInfo={catalog.assetKinds.music} onChanged={onAssetChanged} setError={setError} preview="audio" />
                <div className="grid grid-cols-2 gap-3">
                  {draft.assets?.music && (
                    <>
                      <Slider t={t} label="Volumen de la música" value={draft.audio?.musicVolume ?? 100} min={0} max={200} suffix="%" onChange={v => set('audio.musicVolume', v)} />
                      <NumberField t={t} label="Empezar la canción en el segundo" value={draft.audio?.musicStart ?? 0} min={0} step={0.5}
                        onChange={v => set('audio.musicStart', v === '' ? 0 : v)} suffix="s" />
                      <Slider t={t} label="Entrada suave" value={draft.audio?.fadeIn ?? 0.3} min={0} max={5} step={0.1} suffix=" s" onChange={v => set('audio.fadeIn', v)} />
                      <Slider t={t} label="Salida suave" value={draft.audio?.fadeOut ?? 1} min={0} max={5} step={0.1} suffix=" s" onChange={v => set('audio.fadeOut', v)} />
                    </>
                  )}
                  <Slider t={t} label="Volumen del audio original" value={draft.audio?.originalVolume ?? 0} min={0} max={200} suffix="%"
                    hint={draft.assets?.music ? '0 % = solo música' : 'Sin canción se conserva el audio del video'}
                    onChange={v => set('audio.originalVolume', v)} />
                </div>
              </Section>

              {/* ── 6. Textos ─────────────────────────────────────────────── */}
              <Section t={t} title="Textos animados" badge="Nivel 2"
                subtitle="Escribe {evento} para el nombre del evento y {fecha} para la fecha del día" open={(draft.texts || []).length > 0}>
                {(draft.texts || []).map((tx, i) => (
                  <div key={i} className={`rounded-xl border ${t.borderMed} p-3 space-y-2`}>
                    <div className="flex items-center gap-2">
                      <input value={tx.text} onChange={e => setText(i, 'text', e.target.value)}
                        className={`flex-1 rounded-lg px-2 py-1.5 text-sm outline-none ${t.input}`} placeholder="{evento}" />
                      <input type="color" value={tx.color || '#FFFFFF'} onChange={e => setText(i, 'color', e.target.value)}
                        className="w-9 h-8 rounded-lg bg-transparent" title="Color" />
                      <button onClick={() => { setDraft(p => { const n = structuredClone(p); n.texts.splice(i, 1); return n }); setDirty(true) }}
                        className="text-[11px] px-1.5 text-red-400/80">Quitar</button>
                    </div>
                    <div className="grid grid-cols-4 gap-2">
                      <Select t={t} label="Posición" value={tx.position || 'bottom'} onChange={v => setText(i, 'position', v)}
                        options={[['top', 'Arriba'], ['center', 'Centro'], ['bottom', 'Abajo']]} />
                      <Select t={t} label="Animación" value={tx.animation || 'fade'} onChange={v => setText(i, 'animation', v)}
                        options={[['fade', 'Aparecer'], ['slide-up', 'Subir'], ['slide-down', 'Bajar'], ['none', 'Sin animación']]} />
                      <NumberField t={t} label="Aparece en" value={tx.start ?? 0} min={0} step={0.5} suffix="s" onChange={v => setText(i, 'start', v === '' ? 0 : v)} />
                      <NumberField t={t} label="Desaparece en" value={tx.end ?? 0} min={0} step={0.5} suffix="s" placeholder="0 = final"
                        onChange={v => setText(i, 'end', v === '' ? 0 : v)} />
                    </div>
                    <div className="grid grid-cols-4 gap-2 items-end">
                      <Slider t={t} label="Tamaño" value={tx.size ?? 80} min={20} max={250} onChange={v => setText(i, 'size', v)} />
                      <Slider t={t} label="Subir / bajar" value={tx.offset ?? 0} min={-40} max={40} suffix="%" onChange={v => setText(i, 'offset', v)} />
                      <div className="col-span-2 flex flex-wrap gap-x-4 gap-y-1 pb-1 items-center">
                        <Toggle t={t} label="Sombra" checked={tx.shadow} onChange={v => setText(i, 'shadow', v)} />
                        <Toggle t={t} label="Fondo detrás" checked={tx.box} onChange={v => setText(i, 'box', v)} />
                        {tx.box && (
                          <>
                            <input type="color" value={tx.boxColor || '#000000'} onChange={e => setText(i, 'boxColor', e.target.value)}
                              className="w-8 h-7 rounded bg-transparent" />
                            <input type="range" min={0} max={100} value={tx.boxOpacity ?? 40}
                              onChange={e => setText(i, 'boxOpacity', num(e.target.value))} className="w-20 accent-pink-500" title="Opacidad del fondo" />
                          </>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
                <button onClick={() => { setDraft(p => ({ ...p, texts: [...(p.texts || []), { ...NEW_TEXT }] })); setDirty(true) }}
                  className={`w-full py-2 rounded-xl text-xs font-bold border border-dashed ${t.borderMed} ${t.textMuted} ${t.bgHover}`}>
                  + Agregar texto
                </button>
                <AssetBox t={t} isDark={isDark} API={API} tpl={draft} kind="font" label="Tipografía (opcional)" accept=".ttf,.otf"
                  kindInfo={catalog.assetKinds.font} onChanged={onAssetChanged} setError={setError}
                  hint="Si no subes una, se usa Arial negrita. La misma tipografía se usa en todos los textos." />
              </Section>

              {/* ── 7. Intro y cierre ─────────────────────────────────────── */}
              <Section t={t} title="Intro y cierre" badge="Nivel 2"
                subtitle="Clips que haces en CapCut (logo, nombre de los festejados…) que van al inicio y al final" open={!!(draft.assets?.intro || draft.assets?.outro)}>
                <div className="grid grid-cols-2 gap-3">
                  {['intro', 'outro'].map(k => (
                    <div key={k} className="space-y-2">
                      <AssetBox t={t} isDark={isDark} API={API} tpl={draft} kind={k} label={k === 'intro' ? 'Intro' : 'Cierre'}
                        accept="video/*" kindInfo={catalog.assetKinds[k]} onChanged={onAssetChanged} setError={setError} preview="video" />
                      {draft.assets?.[k] && (
                        <div className="grid grid-cols-2 gap-2">
                          <Select t={t} label="Transición" value={draft[k]?.transition || 'fade'} onChange={v => set(`${k}.transition`, v)} options={transOptions} />
                          {draft[k]?.transition !== 'corte' && (
                            <Slider t={t} label="Duración" value={draft[k]?.duration ?? 0.4} min={0.1} max={1.5} step={0.05} suffix=" s"
                              onChange={v => set(`${k}.duration`, v)} />
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
                <Toggle t={t} label="Poner marco, logo, textos y adornos también en la intro y el cierre"
                  checked={draft.decorOnIntroOutro} onChange={v => set('decorOnIntroOutro', v)}
                  hint="Apagado: solo van sobre el video del invitado." />
              </Section>

              {/* ── 8. Adorno animado ─────────────────────────────────────── */}
              <Section t={t} title="Adorno animado encima" badge="Nivel 3"
                subtitle="Confeti, chispas, corazones… Se repite durante todo el video" open={!!draft.assets?.overlay}>
                <AssetBox t={t} isDark={isDark} API={API} tpl={draft} kind="overlay" label="Video del adorno" accept="video/*"
                  kindInfo={catalog.assetKinds.overlay} onChanged={onAssetChanged} setError={setError} preview="video"
                  hint="CapCut no exporta transparencia: hazlo sobre fondo verde liso y el programa quita el verde. Si tienes un .mov o .webm con transparencia, elige ese modo." />
                {draft.assets?.overlay && (
                  <div className="grid grid-cols-2 gap-3 items-end">
                    <Select t={t} label="Tipo de fondo" value={draft.overlay?.mode || 'greenscreen'} onChange={v => set('overlay.mode', v)}
                      options={[['greenscreen', 'Fondo de color (pantalla verde)'], ['alpha', 'Ya tiene transparencia (.mov / .webm)']]} />
                    <Slider t={t} label="Opacidad" value={draft.overlay?.opacity ?? 100} min={5} max={100} suffix="%" onChange={v => set('overlay.opacity', v)} />
                    {(draft.overlay?.mode || 'greenscreen') === 'greenscreen' && (
                      <>
                        <div>
                          <Label t={t}>Color a quitar</Label>
                          <input type="color" value={draft.overlay?.keyColor || '#00FF00'} onChange={e => set('overlay.keyColor', e.target.value)}
                            className="w-full h-8 rounded-lg bg-transparent" />
                        </div>
                        <Slider t={t} label="Tolerancia" value={draft.overlay?.similarity ?? 30} min={1} max={100}
                          hint="Súbela si queda borde verde; bájala si se borra parte del adorno" onChange={v => set('overlay.similarity', v)} />
                      </>
                    )}
                  </div>
                )}
              </Section>

              {/* ── 9. Avanzado ──────────────────────────────────────────── */}
              <Section t={t} title="Efectos avanzados" badge="Nivel 3"
                open={!!(draft.smoothSlowmo || draft.glitch?.enabled || draft.beats?.enabled)}>
                <Toggle t={t} label="Cámara lenta suavizada"
                  checked={draft.smoothSlowmo} onChange={v => set('smoothSlowmo', v)}
                  hint="Inventa cuadros intermedios para que la cámara lenta se vea fluida en videos de 30 FPS. Tarda bastante más por video; con videos de 60 FPS normalmente no hace falta. No se aplica en la vista previa rápida." />
                <div className={`border-t ${t.border} pt-3 space-y-2`}>
                  <Toggle t={t} label="Glitch en los cambios de tramo" checked={draft.glitch?.enabled}
                    onChange={v => set('glitch.enabled', v)} hint="Separación de colores RGB y ruido justo en cada cambio" />
                  {draft.glitch?.enabled && (
                    <div className="grid grid-cols-2 gap-3">
                      <Slider t={t} label="Intensidad" value={draft.glitch?.intensity ?? 50} min={5} max={100} onChange={v => set('glitch.intensity', v)} />
                      <Slider t={t} label="Duración" value={draft.glitch?.duration ?? 0.3} min={0.1} max={1.5} step={0.05} suffix=" s" onChange={v => set('glitch.duration', v)} />
                    </div>
                  )}
                </div>
                <div className={`border-t ${t.border} pt-3 space-y-2`}>
                  <Toggle t={t} label="Cortes al ritmo de la música" checked={draft.beats?.enabled}
                    onChange={v => set('beats.enabled', v)}
                    hint="Ajusta un poco la velocidad de cada tramo para que los cambios caigan en los golpes de la canción" />
                  {draft.beats?.enabled && (
                    !draft.assets?.music ? (
                      <p className="text-[11px] text-amber-400">Primero sube una canción en «Música y audio».</p>
                    ) : (
                      <div className="space-y-2">
                        <div className="flex items-center gap-2">
                          <button onClick={detectBeats} disabled={beatsBusy}
                            className={`px-3 py-1.5 rounded-lg text-[11px] font-bold bg-sky-500/10 border border-sky-500/20 ${isDark ? 'text-sky-300' : 'text-sky-700'} disabled:opacity-40`}>
                            {beatsBusy ? 'Escuchando…' : 'Detectar ritmo automáticamente'}
                          </button>
                          <span className={`text-[11px] ${t.textMuted}`}>
                            {draft.beats?.bpm ? `${draft.beats.bpm} BPM · ${draft.beats.times?.length || 0} golpes` : 'Sin detectar (se detecta solo al editar)'}
                          </span>
                        </div>
                        <div>
                          <Label t={t}>O escribe los golpes a mano (segundos de la canción, separados por comas)</Label>
                          <input
                            defaultValue={(draft.beats?.times || []).slice(0, 40).join(', ')}
                            key={`${draft.id}-${draft.beats?.bpm}-${(draft.beats?.times || []).length}`}
                            onBlur={e => {
                              const times = e.target.value.split(/[,;\s]+/).map(x => parseFloat(x)).filter(Number.isFinite).sort((a, b) => a - b)
                              set('beats', { ...(draft.beats || {}), times, bpm: times.length ? null : draft.beats?.bpm })
                            }}
                            placeholder="0.5, 1.0, 1.5, 2.0…"
                            className={`w-full rounded-lg px-2 py-1.5 text-xs font-mono outline-none ${t.input}`} />
                        </div>
                      </div>
                    )
                  )}
                </div>
              </Section>

              {/* ── 10. Salida ───────────────────────────────────────────── */}
              <Section t={t} title="Formato de salida" badge="Nivel 2">
                <div className="grid grid-cols-2 gap-3">
                  <Select t={t} label="Formato principal (el que se sube)" value={draft.output?.format || '9:16'}
                    onChange={v => set('output.format', v)}
                    options={(catalog.formats.length ? catalog.formats : Object.keys(FORMAT_LABEL)).map(f => [f, FORMAT_LABEL[f] || f])} />
                  <Select t={t} label="Versión extra (se guarda en la computadora)" value={draft.output?.extra || 'none'}
                    onChange={v => set('output.extra', v)}
                    options={[['none', 'Ninguna'], ...(catalog.formats.length ? catalog.formats : Object.keys(FORMAT_LABEL)).map(f => [f, FORMAT_LABEL[f] || f])]} />
                  <Select t={t} label="Cuadros por segundo" value={String(draft.output?.fps ?? 60)}
                    onChange={v => set('output.fps', num(v, 60))} options={[['60', '60 FPS'], ['30', '30 FPS']]} />
                  <NumberField t={t} label="Duración máxima (0 = sin límite)" value={draft.output?.maxDuration ?? 0} min={0} step={1} suffix="s"
                    onChange={v => set('output.maxDuration', v === '' ? 0 : v)} />
                </div>
                <div className="flex flex-wrap gap-x-6 gap-y-2">
                  <Toggle t={t} label="Cerrar con fundido a negro" checked={draft.output?.fadeOutEnd} onChange={v => set('output.fadeOutEnd', v)} />
                  <Toggle t={t} label="Usar la tarjeta NVIDIA (más rápido)" checked={draft.output?.gpu} onChange={v => set('output.gpu', v)}
                    hint="Si la computadora no tiene, usa el procesador automáticamente" />
                </div>
              </Section>
              <div className="h-6" />
            </div>
          </main>

          {/* Vista previa */}
          <aside className={`w-80 flex-shrink-0 border-l ${t.border} ${t.bgSidebar} flex flex-col overflow-y-auto`}>
            <div className="p-4 space-y-3">
              <p className={`text-[10px] font-bold uppercase tracking-widest ${t.textFaint}`}>Vista previa</p>
              <div className={`rounded-xl border ${t.borderMed} p-3 space-y-2`}>
                <p className={`text-xs font-bold ${t.text}`}>Video de muestra</p>
                <p className={`text-[10px] ${t.textUltra}`}>
                  {catalog.sample?.exists ? 'Cargado (se usa en todas las plantillas)' : 'Sube un video 360 de prueba'}
                </p>
                <button disabled={sampleBusy} onClick={() => sampleRef.current?.click()}
                  className={`w-full py-1.5 rounded-lg text-[11px] font-bold bg-sky-500/10 border border-sky-500/20 ${isDark ? 'text-sky-300' : 'text-sky-700'} disabled:opacity-40`}>
                  {sampleBusy ? 'Subiendo…' : catalog.sample?.exists ? 'Cambiar video de muestra' : 'Subir video de muestra'}
                </button>
                <input ref={sampleRef} type="file" accept="video/*" className="hidden" onChange={e => uploadSample(e.target.files?.[0])} />
              </div>

              <Select t={t} label="Probar con el marco y nombre del evento" value={previewEvent}
                onChange={setPreviewEvent}
                options={[['', 'Evento activo / de prueba'], ...events.map(e => [e.id, e.name])]} />

              <div className="grid grid-cols-2 gap-2">
                <button onClick={() => runPreview(true)} disabled={!catalog.sample?.exists || preview.state === 'running'}
                  className="py-2 rounded-xl text-xs font-bold text-white bg-gradient-to-r from-pink-600 to-[#CC0000] disabled:opacity-40">
                  Vista rápida
                </button>
                <button onClick={() => runPreview(false)} disabled={!catalog.sample?.exists || preview.state === 'running'}
                  className={`py-2 rounded-xl text-xs font-bold border ${t.borderMed} ${t.text} ${t.bgHover} disabled:opacity-40`}>
                  Calidad final
                </button>
              </div>
              <p className={`text-[10px] ${t.textUltra}`}>
                La rápida sale a media resolución para revisar el ritmo; la de calidad final tarda lo mismo que un video real.
              </p>

              {preview.state === 'running' && (
                <div>
                  <p className={`text-[11px] ${t.textMuted}`}>{preview.msg || 'Procesando…'}</p>
                  <div className={`mt-1.5 h-1.5 rounded-full overflow-hidden ${isDark ? 'bg-white/10' : 'bg-black/10'}`}>
                    <div className="h-full rounded-full bg-gradient-to-r from-pink-500 to-sky-500 transition-all duration-500"
                      style={{ width: `${preview.progress || 0}%` }} />
                  </div>
                </div>
              )}
              {preview.state === 'error' && (
                <div className="rounded-lg bg-red-500/10 border border-red-500/30 p-2">
                  <p className="text-[11px] font-bold text-red-300">{preview.msg}</p>
                  <p className="text-[10px] text-red-300/80 break-words mt-1 max-h-32 overflow-y-auto">{preview.error}</p>
                </div>
              )}
              {preview.state === 'done' && <p className="text-[11px] text-emerald-400">{preview.msg}</p>}
              {preview.hasVideo && (
                <video key={previewStamp} src={`${API}/api/360/templates/${draft.id}/preview/video?t=${previewStamp}`}
                  controls autoPlay loop playsInline className="w-full rounded-xl bg-black max-h-[60vh]" />
              )}
              {dirty && (
                <p className="text-[10px] text-amber-400">Tienes cambios sin guardar: se guardan al pedir la vista previa.</p>
              )}
            </div>
          </aside>
        </>
      )}
    </div>
  )
}
