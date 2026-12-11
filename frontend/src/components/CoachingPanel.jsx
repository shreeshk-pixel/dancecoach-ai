import { useEffect, useState } from 'react'

/** Coaching panel: summary, mistake tags, ranked cues (click to jump/loop), drills, text-source badge, Read Aloud. */
const fmt = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`
const SEV_PILL = {
  major: 'border-red-400 text-red-300 bg-red-400/10',
  moderate: 'border-amber-400 text-amber-300 bg-amber-400/10',
  minor: 'border-sky-400 text-sky-300 bg-sky-400/10',
}
const MAX_SPOKEN_CUES = 3

/** Plain text read aloud: summary + top cues (the browser's own speech engine, nothing is sent anywhere). */
export function speechText(coaching) {
  const cues = (coaching.issues || []).slice(0, MAX_SPOKEN_CUES).map((it, i) => `Tip ${i + 1}. ${it.text}`)
  return [coaching.summary, ...cues].filter(Boolean).join(' ').replace(/–/g, ' to ').replace(/—/g, ', ')
}

function ReadAloud({ coaching }) {
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance !== 'undefined'
  const [speaking, setSpeaking] = useState(false)
  useEffect(() => () => { if (supported) window.speechSynthesis.cancel() }, [supported])
  if (!supported) return null
  function toggle() {
    const synth = window.speechSynthesis
    if (speaking) { synth.cancel(); setSpeaking(false); return }
    synth.cancel()
    const u = new window.SpeechSynthesisUtterance(speechText(coaching))
    const local = synth.getVoices().find((v) => v.localService && v.lang?.startsWith('en'))
    if (local) u.voice = local
    u.rate = 0.95
    u.onend = u.onerror = () => setSpeaking(false)
    setSpeaking(true)
    synth.speak(u)
  }
  return (
    <button onClick={toggle} aria-pressed={speaking}
      className="rounded-full px-3 py-1 text-xs font-semibold border border-purple-400 text-purple-300 hover:bg-purple-400/10"
      title="Uses your browser's built-in speech; no audio is sent anywhere">
      {speaking ? '■ Stop' : '🔊 Read aloud'}
    </button>
  )
}

function MistakePills({ items }) {
  if (!items?.length) return null
  return (
    <div>
      <h3 className="font-semibold mb-2">Detected mistake patterns</h3>
      <ul className="flex flex-wrap gap-2" aria-label="Detected mistake patterns">
        {items.map((m) => (
          <li key={m.code} className={`rounded-full px-3 py-1 text-xs font-semibold border ${SEV_PILL[m.severity] || SEV_PILL.minor}`}
            title={`${m.tip} (rule evidence ${Math.round(m.confidence * 100)}%${m.count > 1 ? `, ${m.count} episodes` : ''})`}>
            {m.label}{m.count > 1 ? ` ×${m.count}` : ''} · <span className="capitalize">{m.severity}</span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted mt-1">Rule-based tags from your measured numbers (hover for the tip). Thresholds are placeholders, not a validated diagnosis.</p>
    </div>
  )
}

export default function CoachingPanel({ coaching, onPick }) {
  if (!coaching) return <p className="text-muted text-sm">No coaching available for this session.</p>
  const llm = coaching.text_source === 'llm'
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-full px-3 py-1 text-xs font-semibold border ${llm ? 'border-pink-400 text-pink-400 bg-pink-400/10' : 'border-teal-400 text-teal-400 bg-teal-400/10'}`}>
          {llm ? '✦ Claude AI rewrite (numbers only sent)' : '⚙ Offline rule-based coaching'}
        </span>
        {coaching.llm_status === 'failed' && <span className="text-xs text-warn">AI rewrite unavailable, showing standard coaching.</span>}
        <ReadAloud coaching={coaching} />
      </div>
      <p className="text-lg leading-relaxed">{coaching.summary}</p>
      <MistakePills items={coaching.mistakes} />

      {coaching.issues?.length > 0 && (
        <div>
          <h3 className="font-semibold mb-2">What to fix first</h3>
          <ol className="space-y-2">
            {coaching.issues.map((it) => (
              <li key={it.rank}>
                <button onClick={() => onPick?.(it)} className="w-full text-left flex gap-3 p-3 rounded-[14px] bg-raised/60 hover:bg-raised transition-colors">
                  <span className={`font-display font-bold ${it.severity === 'major' ? 'text-bad' : 'text-warn'}`} aria-label={`rank ${it.rank}, ${it.severity}`}>
                    {it.severity === 'major' ? '■' : '▲'} {it.rank}
                  </span>
                  <span className="flex-1">
                    <span className="text-xs text-muted num">{fmt(it.start_s)}–{fmt(it.end_s)} · {it.metric.replace('_', ' ')}</span>
                    <span className="block">{it.text}</span>
                  </span>
                  <span className="text-purple-300 text-sm self-center" aria-hidden="true">▶</span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}
      <div className="grid md:grid-cols-2 gap-4">
        {coaching.strengths?.length > 0 && (
          <div>
            <h3 className="font-semibold mb-2">Strengths</h3>
            <ul className="space-y-2 text-sm">{coaching.strengths.map((s, i) => <li key={i}><span className="text-ok">✓</span> {s.text}</li>)}</ul>
          </div>
        )}
        {coaching.drills?.length > 0 && (
          <div>
            <h3 className="font-semibold mb-2">Practice drills</h3>
            <ul className="space-y-3 text-sm">
              {coaching.drills.map((d) => (
                <li key={d.key}><span className="text-teal-400 font-semibold">{d.title}</span> <span className="text-muted">· {d.reps}</span>
                  <span className="block text-muted">{d.how}</span></li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  )
}
