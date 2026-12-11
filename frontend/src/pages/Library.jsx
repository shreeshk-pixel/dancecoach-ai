import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../api/client.js'
import ErrorBanner from '../components/ErrorBanner.jsx'
import { useAuth } from '../auth/AuthContext.jsx'

const DIFFS = ['beginner', 'intermediate', 'pro']

function UploadModal({ onClose, onDone }) {
  const [f, setF] = useState({ title: '', style: '', difficulty: 'beginner', bpm: '', description: '', source: 'self_recorded', attribution: '' })
  const [video, setVideo] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError(null)
    const form = new FormData()
    form.append('video', video)
    Object.entries(f).forEach(([k, v]) => v !== '' && form.append(k, v))
    try { onDone(await api.createRoutine(form)) } catch (err) {
      setError(err instanceof ApiError ? err : { code: 'INTERNAL_ERROR', message: 'Upload failed.' })
    } finally { setBusy(false) }
  }
  const input = 'w-full mt-1 px-3 py-2 rounded-[14px] bg-base border border-border-control'
  return (
    <div className="fixed inset-0 z-30 bg-black/60 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="up-title">
      <form onSubmit={submit} className="card p-6 w-full max-w-lg space-y-3 max-h-[90vh] overflow-y-auto">
        <div className="flex justify-between items-center"><h2 id="up-title" className="text-xl font-bold">Upload reference routine</h2>
          <button type="button" onClick={onClose} aria-label="Close">✕</button></div>
        <ErrorBanner error={error} onDismiss={() => setError(null)} />
        <label className="block text-sm">Reference video (MP4/MOV/AVI/WebM)
          <input required type="file" accept=".mp4,.mov,.avi,.webm" onChange={(e) => setVideo(e.target.files[0])} className={input} /></label>
        <label className="block text-sm">Title<input required maxLength={120} value={f.title} onChange={set('title')} className={input} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-sm">Style<input required maxLength={40} value={f.style} onChange={set('style')} placeholder="hip-hop" className={input} /></label>
          <label className="block text-sm">BPM (optional)<input type="number" min="40" max="240" value={f.bpm} onChange={set('bpm')} className={input} /></label>
        </div>
        <label className="block text-sm">Difficulty<select value={f.difficulty} onChange={set('difficulty')} className={input}>{DIFFS.map((d) => <option key={d}>{d}</option>)}</select></label>
        <label className="block text-sm">Description<textarea maxLength={1000} value={f.description} onChange={set('description')} className={input} rows={2} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-sm">Source<select value={f.source} onChange={set('source')} className={input}>
            {['self_recorded', 'licensed', 'aist_plus_plus', 'finedance', 'other'].map((s) => <option key={s}>{s}</option>)}</select></label>
          <label className="block text-sm">Attribution{['aist_plus_plus', 'finedance'].includes(f.source) && ' (required)'}
            <input value={f.attribution} onChange={set('attribution')} className={input} /></label>
        </div>
        <p className="text-xs text-muted">Pose is extracted on this computer; the raw video is deleted after extraction. Check dataset licences before uploading.</p>
        <button disabled={busy || !video} className="w-full py-3 rounded-[14px] bg-purple-600 text-white font-semibold disabled:opacity-40">
          {busy ? 'Extracting pose… (can take a while)' : 'Upload & extract pose'}</button>
      </form>
    </div>
  )
}

export default function Library() {
  const { isAdmin } = useAuth()
  const [items, setItems] = useState(null)
  const [style, setStyle] = useState('')
  const [difficulty, setDifficulty] = useState('')
  const [styles, setStyles] = useState([])
  const [error, setError] = useState(null)
  const [modal, setModal] = useState(false)
  const [notice, setNotice] = useState(null)

  const load = useCallback(() => {
    const p = {}
    if (style) p.style = style
    if (difficulty) p.difficulty = difficulty
    api.routines(p).then((r) => setItems(r.items)).catch((e) => setError(e instanceof ApiError ? e : { code: 'INTERNAL_ERROR', message: 'Cannot reach the backend.' }))
  }, [style, difficulty])
  useEffect(load, [load])
  useEffect(() => { api.routines().then((r) => setStyles([...new Set(r.items.map((i) => i.style))])).catch(() => {}) }, [notice])

  async function remove(r) {
    if (!window.confirm(`Remove “${r.title}”?`)) return
    try {
      const res = await api.deleteRoutine(r.id)
      setNotice(res.action === 'deactivated' ? `“${r.title}” was hidden (past sessions still use it).` : `“${r.title}” was deleted.`)
      load()
    } catch (e) { setError(e) }
  }
  const sel = 'px-3 py-2 rounded-[14px] bg-surface border border-border-control text-sm capitalize'
  return (
    <div className="space-y-6 rise">
      <header className="flex flex-wrap justify-between items-end gap-3">
        <div><h1 className="text-3xl font-bold">Reference library</h1><p className="text-muted text-sm">Pick a routine to practise against.</p></div>
        {isAdmin && <button onClick={() => setModal(true)} className="px-4 py-2 rounded-[14px] bg-pink-400 text-base font-semibold">＋ Upload routine (admin)</button>}
      </header>
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      {notice && <p role="status" className="rounded-[14px] border border-teal-400/60 bg-teal-400/10 p-3 text-sm">{notice}</p>}
      <div className="flex flex-wrap gap-3" aria-label="Filters">
        <select aria-label="Style" value={style} onChange={(e) => setStyle(e.target.value)} className={sel}>
          <option value="">All styles</option>{styles.map((s) => <option key={s} value={s}>{s}</option>)}</select>
        <select aria-label="Difficulty" value={difficulty} onChange={(e) => setDifficulty(e.target.value)} className={sel}>
          <option value="">All difficulties</option>{DIFFS.map((d) => <option key={d} value={d}>{d}</option>)}</select>
      </div>
      {!items && !error && <p className="text-muted animate-pulse">Loading routines…</p>}
      {items?.length === 0 && <p className="text-muted">No routines match these filters.</p>}
      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {items?.map((r) => (
          <article key={r.id} className="card p-5 flex flex-col hover:-translate-y-1">
            <div className="flex justify-between gap-2">
              <h2 className="font-semibold text-lg">{r.title}</h2>
              <span className={`text-xs rounded-full px-2 py-1 h-fit capitalize ${r.difficulty === 'pro' ? 'bg-bad/20 text-bad' : r.difficulty === 'intermediate' ? 'bg-warn/20 text-warn' : 'bg-ok/20 text-ok'}`}>{r.difficulty}</span>
            </div>
            <p className="text-muted text-sm capitalize mt-1">{r.style}</p>
            <p className="text-sm mt-3 num"><span className="text-pink-400">♪</span> {r.bpm ? `${r.bpm} BPM` : 'BPM –'} · <span className="text-teal-400">⏱</span> {r.duration_s?.toFixed(1)} s</p>
            {r.description && <p className="text-sm text-muted mt-2">{r.description}</p>}
            {r.attribution && <p className="text-xs text-muted mt-2">{r.attribution}</p>}
            <div className="mt-auto pt-4 flex gap-2">
              <Link to={`/analyse?routine=${r.id}`} className="flex-1 text-center px-4 py-2 rounded-[14px] bg-purple-600 text-white font-semibold hover:bg-purple-500">Practice this routine</Link>
              {isAdmin && <button onClick={() => remove(r)} className="px-3 py-2 rounded-[14px] border border-bad/60 text-bad" aria-label={`Remove ${r.title}`}>🗑</button>}
            </div>
          </article>
        ))}
      </div>
      {modal && <UploadModal onClose={() => setModal(false)} onDone={(r) => { setModal(false); setNotice(`“${r.title}” is ready.`); load() }} />}
    </div>
  )
}
