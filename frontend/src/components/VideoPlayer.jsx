import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { resolveApiUrl } from '../api/client'

const SPEEDS = [0.25, 0.5, 0.75, 1]

/**
 * Result video player: Ghost overlay / Side-by-side toggle, speed buttons and an A-B loop.
 * Parent calls ref.loopAt(a, b, rate) when a problem moment is clicked.
 */
const VideoPlayer = forwardRef(function VideoPlayer({ media, onTime }, ref) {
  const v = useRef(null)
  const kinds = ['ghost_overlay', 'side_by_side'].filter((k) => media[k]?.available)
  const [kind, setKind] = useState(kinds[0])
  const [rate, setRate] = useState(1)
  const [loop, setLoop] = useState(null) // {a, b}
  const [mark, setMark] = useState(null)

  useImperativeHandle(ref, () => ({
    loopAt(a, b, r = 0.5) {
      setLoop({ a: Math.max(0, a), b })
      setRate(r)
      if (v.current) { v.current.currentTime = Math.max(0, a); v.current.playbackRate = r; v.current.play().catch(() => {}) }
    },
  }))

  useEffect(() => { if (v.current) v.current.playbackRate = rate }, [rate, kind])

  function onTimeUpdate() {
    const el = v.current
    if (!el) return
    if (loop && el.currentTime >= loop.b) el.currentTime = loop.a
    onTime?.(el.currentTime)
  }
  function switchKind(k) {
    const t = v.current?.currentTime || 0
    setKind(k)
    requestAnimationFrame(() => { if (v.current) { v.current.currentTime = t; v.current.playbackRate = rate } })
  }
  function setPoint() {
    const t = v.current?.currentTime || 0
    if (mark == null) setMark(t)
    else { setLoop({ a: Math.min(mark, t), b: Math.max(mark, t) + 0.05 }); setMark(null) }
  }
  if (!kind) return <p className="text-muted">Video not available.</p>
  const btn = (on) => `px-3 py-1.5 rounded-[14px] text-sm border transition-colors ${on ? 'border-teal-400 bg-raised text-text' : 'border-border-control text-muted hover:text-text'}`

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 items-center" role="toolbar" aria-label="Video controls">
        <div role="radiogroup" aria-label="Video view" className="flex gap-2">
          {kinds.map((k) => (
            <button key={k} role="radio" aria-checked={kind === k} className={btn(kind === k)} onClick={() => switchKind(k)}>
              {k === 'ghost_overlay' ? 'Ghost overlay' : 'Side-by-side'}
            </button>
          ))}
        </div>
        <span className="mx-2 h-5 w-px bg-border-subtle" aria-hidden="true" />
        <div role="radiogroup" aria-label="Playback speed" className="flex gap-1">
          {SPEEDS.map((s) => (
            <button key={s} role="radio" aria-checked={rate === s} className={btn(rate === s)} onClick={() => setRate(s)}>{s}x</button>
          ))}
        </div>
        <span className="mx-2 h-5 w-px bg-border-subtle" aria-hidden="true" />
        <button className={btn(mark != null)} onClick={setPoint}>{mark == null ? 'Set A' : 'Set B'}</button>
        {loop && (
          <button className={btn(true)} onClick={() => setLoop(null)} aria-label="Clear A-B loop">
            ⟲ {loop.a.toFixed(1)}–{loop.b.toFixed(1)} s ✕
          </button>
        )}
      </div>
      <video key={kind} ref={v} src={resolveApiUrl(media[kind].url)} controls playsInline onTimeUpdate={onTimeUpdate}
        className="w-full max-h-[560px] rounded-[14px] bg-base"
        aria-label={kind === 'ghost_overlay' ? 'Your skeleton with the reference as a teal ghost' : 'You on the left, reference on the right'} />
      <p className="text-xs text-muted">
        {kind === 'ghost_overlay'
          ? <>Pink: you (joints <span className="text-ok">● on track</span>, <span className="text-warn">▲ check</span>, <span className="text-bad">■ fix</span>). Teal ghost: reference, DTW-aligned to your timing.</>
          : <>Left: you (joints coloured by error). Right: reference (teal), DTW-aligned.</>} Skeleton only, no camera image.
      </p>
    </div>
  )
})
export default VideoPlayer
