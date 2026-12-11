import { useEffect, useRef, useState } from 'react'
import { tokenStore } from '../api/client.js'
import ScoreGauge from './ScoreGauge.jsx'

const JOINT = (j) => (j ? j.replace('_', ' ') : '–')
const MAX_FPS = 8

/**
 * Live Coach: webcam frames are drawn to an off-screen <canvas>, JPEG-encoded in memory and sent over a
 * WebSocket to the LOCAL backend (ws://<this host>/api/v1/live). The backend extracts the pose in memory,
 * discards the frame immediately and returns only numbers (score, worst joint, cue). Nothing is recorded.
 */
export default function LiveCoach({ routineId, difficulty, mirror }) {
  const video = useRef(null)
  const canvas = useRef(null)
  const ws = useRef(null)
  const stream = useRef(null)
  const timer = useRef(null)
  const inflight = useRef(false)
  const t0 = useRef(0)
  const [state, setState] = useState('idle') // idle | connecting | live | unsupported | denied | error
  const [msg, setMsg] = useState('')
  const [live, setLive] = useState(null)
  const [routine, setRoutine] = useState(null)

  useEffect(() => () => stop(), [])

  function stop() {
    clearInterval(timer.current)
    timer.current = null
    ws.current?.close()
    ws.current = null
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
    inflight.current = false
    setState((s) => (s === 'live' || s === 'connecting' ? 'idle' : s))
  }

  async function start() {
    if (!navigator.mediaDevices?.getUserMedia || typeof window.WebSocket === 'undefined') {
      setState('unsupported')
      return
    }
    if (!routineId) { setState('error'); setMsg('Pick a routine first.'); return }
    setState('connecting'); setLive(null); setMsg('')
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false })
      video.current.srcObject = stream.current
      await video.current.play()
    } catch {
      setState('denied')
      return
    }
    const q = new URLSearchParams({ routine_id: String(routineId), difficulty, mirror: String(!!mirror) })
    const tok = tokenStore.get()
    if (tok) q.set('token', tok)
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const apiOrigin = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')
    const wsBase = apiOrigin ? apiOrigin.replace(/^http/, 'ws') : `${proto}://${window.location.host}`
    const sock = new WebSocket(`${wsBase}/api/v1/live?${q}`)
    ws.current = sock
    sock.onmessage = (ev) => {
      const m = JSON.parse(ev.data)
      inflight.current = false
      if (m.type === 'ready') {
        setRoutine(m.routine); setState('live'); t0.current = performance.now()
        timer.current = setInterval(sendFrame, 1000 / MAX_FPS)
      } else if (m.type === 'score') setLive(m)
      else if (m.type === 'error') setMsg(m.message)
    }
    sock.onerror = () => { setState('error'); setMsg('Cannot reach the local backend live endpoint.') }
    sock.onclose = () => { clearInterval(timer.current); setState((s) => (s === 'live' || s === 'connecting' ? 'idle' : s)) }
  }

  function sendFrame() {
    const sock = ws.current
    const v = video.current
    if (!sock || sock.readyState !== 1 || inflight.current || !v?.videoWidth) return
    const c = canvas.current
    c.width = 320
    c.height = Math.round((320 * v.videoHeight) / v.videoWidth)
    c.getContext('2d').drawImage(v, 0, 0, c.width, c.height)
    inflight.current = true
    sock.send(JSON.stringify({ type: 'frame', image: c.toDataURL('image/jpeg', 0.7), t_ms: performance.now() - t0.current }))
  }

  if (state === 'unsupported') return <p className="text-warn text-sm">Live Coach needs a browser with camera and WebSocket support (Chrome or Edge recommended).</p>
  if (state === 'denied') return <p className="text-warn text-sm">No camera available or permission denied. Allow camera access in the browser bar and try again, or upload a file instead.</p>
  const score = live?.live_posture_score
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">🔒 Frames are scored in memory by the backend on this computer and discarded immediately; nothing is recorded or uploaded anywhere.</p>
      <div className="grid md:grid-cols-[1fr_auto] gap-4 items-start">
        <video ref={video} muted playsInline className="w-full rounded-[14px] bg-black aspect-video" style={{ transform: 'scaleX(-1)' }} aria-label="Webcam preview (mirrored like a mirror)" />
        <div className="flex flex-col items-center gap-2 min-w-[200px]" aria-live="polite">
          <ScoreGauge score={live?.smoothed_score ?? score} label="Live posture" size={160} />
          <p className="text-sm text-muted num">this frame: {score == null ? '–' : score.toFixed(0)}</p>
          {live?.worst_joint && <p className="text-sm">Worst joint: <span className="text-pink-400 capitalize">{JOINT(live.worst_joint)}</span> <span className="num text-muted">({live.error_deg?.toFixed(0)}°)</span></p>}
        </div>
      </div>
      <canvas ref={canvas} className="hidden" />
      {live?.cue && <p className="text-lg font-semibold text-teal-400" role="status">{live.cue}</p>}
      {routine && state === 'live' && <p className="text-xs text-muted">Following “{routine.title}” — the reference loops every {routine.duration_s} s; play the reference music and start on the first count.</p>}
      {msg && <p className="text-sm text-warn">{msg}</p>}
      <div className="flex gap-2">
        {state !== 'live' && state !== 'connecting'
          ? <button onClick={start} className="px-4 py-2 rounded-[14px] bg-purple-600 text-white font-semibold hover:bg-purple-500">▶ Start Live Coach</button>
          : <button onClick={stop} className="px-4 py-2 rounded-[14px] border border-border-control">■ Stop</button>}
        {state === 'connecting' && <span className="text-sm text-muted self-center animate-pulse">Connecting…</span>}
      </div>
    </div>
  )
}
