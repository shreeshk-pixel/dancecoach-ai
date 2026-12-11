import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError, pollStatus } from '../api/client.js'
import ErrorBanner from '../components/ErrorBanner.jsx'
import WebcamRecorder from '../components/WebcamRecorder.jsx'
import LiveCoach from '../components/LiveCoach.jsx'
import { useAuth } from '../auth/AuthContext.jsx'

const DIFFS = [
  { key: 'beginner', label: 'Beginner', note: 'widest tolerance' },
  { key: 'intermediate', label: 'Intermediate', note: 'default' },
  { key: 'pro', label: 'Pro', note: 'strictest' },
]
const STAGE_LABEL = {
  queued: 'Waiting in queue', validating: 'Checking video', pose_extraction: 'Tracking your body',
  preprocessing: 'Normalising pose', alignment: 'Finding beats & aligning timing (DTW)', metrics: 'Scoring all five metrics', rendering: 'Rendering skeleton & ghost videos', finished: 'Done',
}

export default function Analyse() {
  const nav = useNavigate()
  const [params] = useSearchParams()
  const { user } = useAuth()
  const [mode, setMode] = useState('upload')
  const [meta, setMeta] = useState(null)
  const [routines, setRoutines] = useState(null)
  const [routineId, setRoutineId] = useState(null)
  const [file, setFile] = useState(null)
  const [music, setMusic] = useState(null)
  const [difficulty, setDifficulty] = useState('intermediate')
  const [retain, setRetain] = useState(false)
  const [mirror, setMirror] = useState(false)
  const [consent, setConsent] = useState(false)
  const [error, setError] = useState(null)
  const [job, setJob] = useState(null)
  const abort = useRef(null)
  const errorRef = useRef(null)

  // On mobile the error banner sits above the fold while the user is looking at the
  // "Start analysis" button, so bring it into view whenever an error appears.
  useEffect(() => {
    if (error && errorRef.current) {
      errorRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
      errorRef.current.focus({ preventScroll: true })
    }
  }, [error])

  useEffect(() => {
    Promise.all([api.meta(), api.routines()])
      .then(([m, r]) => {
        setMeta(m); setRoutines(r.items)
        const want = Number(params.get('routine'))
        setRoutineId(r.items.find((x) => x.id === want)?.id ?? r.items[0]?.id ?? null)
      })
      .catch((e) => setError(e instanceof ApiError ? e : { code: 'INTERNAL_ERROR', message: 'Cannot reach the local backend. Is it running on port 8000?' }))
    return () => abort.current?.abort()
  }, [params])

  useEffect(() => {
    if (user) { setDifficulty(user.preferred_difficulty || 'intermediate'); setRetain(!!user.default_retain_video) }
  }, [user])

  const exts = meta?.allowed_video_extensions ?? ['.mp4', '.mov', '.avi', '.webm']
  const maxMb = meta?.limits.max_upload_mb ?? 200

  function pickFile(f) {
    setError(null)
    if (!f) return setFile(null)
    const ext = '.' + f.name.split('.').pop().toLowerCase()
    if (!exts.includes(ext)) return setError({ code: 'UNSUPPORTED_FORMAT', message: "This file type isn't supported.", hint: `Upload ${exts.join(', ')}.` })
    if (f.size > maxMb * 1024 * 1024) return setError({ code: 'FILE_TOO_LARGE', message: `That file is larger than the ${maxMb} MB limit.`, hint: 'Trim the clip or export at 720p.' })
    setFile(f)
  }

  async function start() {
    setError(null)
    const form = new FormData()
    form.append('video', file)
    form.append('routine_id', String(routineId))
    form.append('difficulty', difficulty)
    form.append('retain_video', String(retain))
    form.append('mirror', String(mirror))
    form.append('consent_confirmed', String(consent))
    if (music) { form.append('music', music); form.append('music_source', 'upload') }
    try {
      setJob({ status: 'uploading', stage: 'queued', progress_pct: 0 })
      const sub = await api.submit(form)
      abort.current = new AbortController()
      const final = await pollStatus(sub.session_id, setJob, abort.current.signal)
      if (final?.status === 'done') nav(`/results/${sub.session_id}`)
      else if (final?.status === 'failed') { setError(final.error); setJob(null) }
    } catch (e) {
      setJob(null)
      setError(e instanceof ApiError ? e : { code: 'INTERNAL_ERROR', message: 'Upload failed. Is the backend running?' })
    }
  }

  const busy = job !== null
  const ready = file && routineId && consent && !busy

  return (
    <div className="grid lg:grid-cols-[1fr_300px] gap-6 rise">
      <div className="space-y-6">
        <h1 className="text-3xl font-bold">Analyse your dance</h1>
        {error && (
          <div ref={errorRef} tabIndex={-1} className="outline-none scroll-mt-20">
            <ErrorBanner error={error} onDismiss={() => setError(null)} />
          </div>
        )}

        <section className="card p-5" aria-labelledby="s1">
          <h2 id="s1" className="font-semibold mb-3"><span className="text-pink-400">1</span> Choose a routine</h2>
          {!routines && !error && <p className="text-muted animate-pulse">Loading routines…</p>}
          {routines?.length === 0 && <p className="text-muted">No routines yet. Run <code>python scripts/build_reference_library.py --demo</code>.</p>}
          <div role="radiogroup" className="grid sm:grid-cols-3 gap-3">
            {routines?.map((r) => (
              <button key={r.id} role="radio" aria-checked={routineId === r.id} onClick={() => setRoutineId(r.id)} disabled={busy}
                className={`text-left p-4 rounded-[14px] border transition-all ${routineId === r.id ? 'border-pink-400 bg-raised' : 'border-border-control hover:bg-raised'}`}>
                <p className="font-semibold">{r.title}</p>
                <p className="text-muted text-xs mt-1 capitalize">{r.style} · {r.bpm ? `${r.bpm} BPM` : '–'} · {r.difficulty}</p>
                <p className="text-muted text-xs num">{r.duration_s?.toFixed(1)} s</p>
              </button>
            ))}
          </div>
        </section>

        <section className="card p-5" aria-labelledby="s2">
          <h2 id="s2" className="font-semibold mb-3"><span className="text-pink-400">2</span> Your video</h2>
          <div role="tablist" aria-label="Video source" className="flex gap-2 mb-3">
            {[['upload', '⬆ Upload a file'], ['webcam', '📷 Record with webcam'], ['live', '🎯 Live Coach']].map(([k, l]) => (
              <button key={k} role="tab" aria-selected={mode === k} onClick={() => setMode(k)} disabled={busy}
                className={`px-4 py-2 rounded-[14px] text-sm border ${mode === k ? 'border-pink-400 bg-raised' : 'border-border-control'}`}>{l}</button>
            ))}
          </div>
          {mode === 'upload' ? (
          <label onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pickFile(e.dataTransfer.files[0]) }}
            className="block border-2 border-dashed border-border-control rounded-[14px] p-8 text-center cursor-pointer hover:bg-raised transition-colors">
            <input type="file" accept={exts.join(',')} className="sr-only" disabled={busy} onChange={(e) => pickFile(e.target.files[0])} />
            <span className="text-muted">⬆ Drop a video here, or <span className="text-purple-300 underline">browse files</span></span>
          </label>
          ) : mode === 'webcam' ? (
            <WebcamRecorder disabled={busy} onClip={(f) => pickFile(f)} />
          ) : (
            <LiveCoach routineId={routineId} difficulty={difficulty} mirror={mirror} />
          )}
          {file && (
            <p className="mt-3 inline-flex gap-3 items-center bg-raised rounded-full px-4 py-1 text-sm">
              <span className="num">{(file.size / 1024 / 1024).toFixed(1)} MB</span>
              <span>video selected</span>
              <button onClick={() => setFile(null)} aria-label="Remove video" disabled={busy}>✕</button>
            </p>
          )}
        </section>

        <section className="card p-5 space-y-4" aria-labelledby="s3">
          <h2 id="s3" className="font-semibold"><span className="text-pink-400">3</span> Options</h2>
          <fieldset>
            <legend className="text-sm text-muted mb-2">Difficulty</legend>
            <div className="flex flex-wrap gap-2">
              {DIFFS.map((d) => (
                <label key={d.key} className={`px-4 py-2 rounded-[14px] border cursor-pointer ${difficulty === d.key ? 'border-teal-400 bg-raised' : 'border-border-control'}`}>
                  <input type="radio" name="difficulty" value={d.key} checked={difficulty === d.key} onChange={() => setDifficulty(d.key)} className="sr-only" disabled={busy} />
                  {d.label} <span className="text-muted text-xs">({d.note})</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div>
            <label htmlFor="music" className="text-sm text-muted block mb-2">Music (optional, used for the Rhythm score)</label>
            <input id="music" type="file" accept=".mp3,.wav,.m4a,.ogg" disabled={busy}
              onChange={(e) => setMusic(e.target.files[0] || null)}
              className="block text-sm file:mr-3 file:px-4 file:py-2 file:rounded-[14px] file:border-0 file:bg-raised file:text-text hover:file:bg-purple-600" />
            <p className="text-muted text-xs mt-1">
              {music ? <>Using <span className="text-teal-400">your music file</span> for beats. <button className="underline" onClick={() => setMusic(null)} disabled={busy}>Remove</button></>
                : "No file: beats come from your video's own audio; if it has none, the routine's BPM is used (approximate)."}
            </p>
          </div>
          <label className="flex gap-3 items-start">
            <input type="checkbox" checked={mirror} onChange={(e) => setMirror(e.target.checked)} disabled={busy} className="mt-1 accent-teal-400" />
            <span>Mirror my video <span className="text-muted text-sm">(if you faced the screen like a mirror)</span></span>
          </label>
          <label className="flex gap-3 items-start">
            <input type="checkbox" checked={retain} onChange={(e) => setRetain(e.target.checked)} disabled={busy} className="mt-1 accent-pink-400" />
            <span>Keep my video after analysis <span className="text-muted text-sm">(off by default)</span>
              <span className="block text-muted text-sm">ⓘ Without this, your video is deleted as soon as analysis ends. Result videos show skeletons only, never your camera image.</span>
            </span>
          </label>
          <label className="flex gap-3 items-start">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} disabled={busy} className="mt-1 accent-purple-500" />
            <span>I have permission from everyone in the video. <span className="text-muted text-sm">(required)</span></span>
          </label>
        </section>

        {job ? (
          <div className="card p-5" role="status" aria-live="polite">
            <div className="flex justify-between text-sm mb-2">
              <span>{job.status === 'uploading' ? 'Uploading…' : STAGE_LABEL[job.stage] || job.stage}</span>
              <span className="num">{job.progress_pct}%</span>
            </div>
            <div className="h-3 rounded-full bg-raised overflow-hidden">
              <div className="h-full brand-gradient transition-all duration-500" style={{ width: `${Math.max(3, job.progress_pct)}%` }} />
            </div>
          </div>
        ) : (
          <button onClick={start} disabled={!ready}
            className="w-full py-3 rounded-[14px] bg-purple-600 text-white font-semibold disabled:opacity-40 disabled:cursor-not-allowed hover:bg-purple-500 transition-colors">
            Start analysis
          </button>
        )}
      </div>

      <aside className="card p-5 h-fit text-sm space-y-2">
        <h2 className="font-semibold mb-2">Before you film</h2>
        {['Whole body in frame', 'Face the camera', 'Camera does not move', 'Light in front of you', 'Only one person'].map((t) => (
          <p key={t}><span className="text-ok">✓</span> {t}</p>
        ))}
        <p className="text-muted pt-2 border-t border-border-subtle">
          Limits: {exts.join(' ').toUpperCase()}, {meta?.limits.min_duration_s ?? 3}–{meta?.limits.max_duration_s ?? 120} s, up to {maxMb} MB.
        </p>
      </aside>
    </div>
  )
}
