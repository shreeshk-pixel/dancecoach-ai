import { Link } from 'react-router-dom'

const STEPS = [
  { n: '1', title: 'Pick a routine', text: 'Choose a reference from the library and a difficulty: Beginner, Intermediate or Pro.', color: 'text-pink-400' },
  { n: '2', title: 'Upload or record', text: 'Upload a clip or record with your webcam. 33 body landmarks are tracked locally.', color: 'text-purple-300' },
  { n: '3', title: 'Get coached', text: 'Five scores, a ghost-overlay video, timestamped cues, drills and a PDF report.', color: 'text-teal-400' },
]

export default function Landing() {
  return (
    <div className="space-y-12 rise">
      <section className="grid md:grid-cols-2 gap-10 items-center pt-6">
        <div>
          <p className="inline-flex items-center gap-2 rounded-full border border-teal-400/50 bg-teal-400/10 px-3 py-1 text-teal-400 text-sm font-semibold">
            🔒 Privacy first · processed on your computer
          </p>
          <h1 className="text-4xl md:text-5xl font-bold leading-tight mt-4">
            Dance next to a <span className="text-transparent bg-clip-text brand-gradient">reference</span>, see exactly where your form drifts.
          </h1>
          <p className="text-muted mt-4 max-w-prose">
            DanceCoach AI aligns your timing with the reference (DTW), scores posture, synchronization, body movement, rhythm and
            balance, and turns the numbers into specific coaching cues like “Left elbow was 25° more bent than the reference at 0:12”.
          </p>
          <div className="flex flex-wrap gap-3 mt-6">
            <Link to="/analyse" className="px-6 py-3 rounded-[14px] bg-purple-600 text-white font-semibold hover:bg-purple-500 transition-colors">Start an analysis</Link>
            <Link to="/library" className="px-6 py-3 rounded-[14px] border border-border-control hover:bg-raised transition-colors">Browse the library</Link>
          </div>
        </div>
        <div className="card p-6 space-y-3 text-sm" aria-label="What you get">
          {[['text-ok', '●', 'Skeleton-only result videos: no camera image is ever shown or stored by default.'],
            ['text-pink-400', '◆', 'Five metric cards with formulas, a clickable problem-moment timeline and a body heatmap.'],
            ['text-teal-400', '▲', 'Progress tracking with streaks; vector PDF reports with zero embedded images.'],
            ['text-warn', '!', 'Scores measure similarity to the chosen reference, not artistic quality, and are not yet validated against human judges.']]
            .map(([c, g, t]) => <p key={t}><span className={c}>{g}</span> {t}</p>)}
        </div>
      </section>
      <section aria-labelledby="how">
        <h2 id="how" className="text-2xl font-bold mb-4">How it works</h2>
        <ol className="grid md:grid-cols-3 gap-4">
          {STEPS.map((s) => (
            <li key={s.n} className="card p-5 hover:-translate-y-1">
              <span className={`font-display text-3xl font-bold ${s.color}`}>{s.n}</span>
              <h3 className="font-semibold mt-2">{s.title}</h3>
              <p className="text-muted text-sm mt-1">{s.text}</p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  )
}
