import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../api/client.js'
import AiInsights from '../components/AiInsights.jsx'
import BodyHeatmap from '../components/BodyHeatmap.jsx'
import CoachingPanel from '../components/CoachingPanel.jsx'
import ErrorBanner from '../components/ErrorBanner.jsx'
import JointBreakdown from '../components/JointBreakdown.jsx'
import MetricCard from '../components/MetricCard.jsx'
import ProblemTimeline from '../components/ProblemTimeline.jsx'
import ScoreGauge from '../components/ScoreGauge.jsx'
import VideoPlayer from '../components/VideoPlayer.jsx'

// Fallback mirrors backend dancecoach/config.py (3B, PLACEHOLDER); the live values come from /meta/scoring.
const BANDS = { beginner: { yellow: 15, red: 30 }, intermediate: { yellow: 10, red: 22 }, pro: { yellow: 6, red: 15 } }

export default function Results() {
  const { id } = useParams()
  const [data, setData] = useState(null)
  const [scoring, setScoring] = useState(null)
  const [error, setError] = useState(null)
  const [now, setNow] = useState(null)
  const [pdfBusy, setPdfBusy] = useState(false)
  const [pdfError, setPdfError] = useState(null)
  const player = useRef(null)
  const lastTick = useRef(0)

  useEffect(() => {
    api.results(id).then(setData).catch((e) =>
      setError(e instanceof ApiError ? (e.details?.error || e) : { code: 'INTERNAL_ERROR', message: 'Could not load results.' }))
    api.scoring().then(setScoring).catch(() => setScoring(null))
  }, [id])

  if (error) return <div className="space-y-4"><ErrorBanner error={error} /><Link to="/analyse" className="text-purple-300 underline">Try another video</Link></div>
  if (!data) return <p className="text-muted animate-pulse">Loading results…</p>

  const { session, scores, warnings, joints, media } = data
  const bands = scoring?.difficulty_bands_deg?.[session.difficulty] || BANDS[session.difficulty]
  const formula = (k) => scoring?.metrics?.find((m) => m.key === k)
  const timeline = data.timeline || []

  function pick(m) {
    player.current?.loopAt(Math.max(0, m.start_s - 0.5), m.end_s + 0.5, 0.5)
    document.getElementById('player')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  async function downloadPdf() {
    setPdfBusy(true); setPdfError(null)
    try {
      await api.downloadReport(data.pdf_url, `dancecoach-report-${(session.finished_at || '').slice(0, 10).replaceAll('-', '')}.pdf`)
    } catch (e) {
      setPdfError(e instanceof ApiError ? e : { code: 'INTERNAL_ERROR', message: 'Could not create the PDF report.' })
    } finally { setPdfBusy(false) }
  }
  function onTime(t) {
    if (Math.abs(t - lastTick.current) > 0.2) { lastTick.current = t; setNow(t) }
  }

  return (
    <div className="space-y-6 rise">
      <header className="flex flex-wrap justify-between items-end gap-3">
        <div>
          <h1 className="text-3xl font-bold">Your results</h1>
          <p className="text-muted">{session.routine.title} · <span className="capitalize">{session.difficulty}</span> · {session.video_duration_s?.toFixed(1)} s clip
            {session.routine.bpm ? ` · ${session.routine.bpm} BPM` : ''}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={downloadPdf} disabled={pdfBusy || !data.pdf_url}
            className="px-4 py-2 rounded-[14px] bg-purple-600 text-white font-semibold hover:bg-purple-500 disabled:opacity-50">
            {pdfBusy ? 'Building PDF…' : '⬇ Download PDF report'}
          </button>
          <Link to="/analyse" className="px-4 py-2 rounded-[14px] border border-border-control hover:bg-raised">Analyse another</Link>
        </div>
      </header>

      <ErrorBanner error={pdfError} onDismiss={() => setPdfError(null)} />
      {warnings.map((w) => (
        <div key={w.code} role="status" className="rounded-[14px] border border-warn/60 bg-warn/10 p-3 text-sm">
          <span className="text-warn">▲</span> {w.message}
        </div>
      ))}

      <section className="grid lg:grid-cols-[260px_1fr] gap-6" aria-label="Scores">
        <div className="card p-6 flex flex-col items-center justify-center">
          <ScoreGauge score={scores.overall.score} />
          <p className="text-xs text-muted text-center mt-3">Weighted mean of the available metrics (default 25/20/20/15/20; unavailable metrics' weight is redistributed).</p>
        </div>
        <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">
          {scores.metrics.map((m) => <MetricCard key={m.key} metric={m} formula={formula(m.key)} />)}
        </div>
      </section>

      <section className="card p-5" aria-labelledby="coach">
        <h2 id="coach" className="font-semibold mb-3 text-xl">Coaching</h2>
        <CoachingPanel coaching={data.coaching} onPick={pick} />
      </section>

      {data.ai_insights && <AiInsights insights={data.ai_insights} />}

      <section id="player" className="card p-5">
        <h2 className="font-semibold mb-3">Skeleton video</h2>
        <VideoPlayer ref={player} media={media} onTime={onTime} />
      </section>

      <section className="card p-5">
        <h2 className="font-semibold mb-1">Problem moments</h2>
        <p className="text-xs text-muted mb-3">Mean joint-angle error over time (after DTW alignment). Click a marker or a card to loop that moment at 0.5x.</p>
        <ProblemTimeline series={data.series} moments={timeline} bands={bands} now={now} onPick={pick} />
      </section>

      <section className="grid lg:grid-cols-[auto_1fr] gap-6">
        <div className="card p-5">
          <h2 className="font-semibold mb-3">Body heatmap</h2>
          <BodyHeatmap joints={joints} />
        </div>
        <div className="card p-5">
          <h2 className="font-semibold mb-3">Per-joint angle breakdown</h2>
          <JointBreakdown joints={joints} bands={bands} />
        </div>
      </section>

      <p className="text-xs text-muted">{data.disclaimer} {session.video_deleted_at ? 'Your uploaded video (and music) has been deleted.' : session.retain_video ? 'Your video was kept because you opted in.' : ''}</p>
    </div>
  )
}
