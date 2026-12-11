/** Circular 0-100 gauge with the purple->pink brand gradient (SVG, accessible label). */
export default function ScoreGauge({ score, label = 'Overall', size = 180 }) {
  const r = 70
  const c = 2 * Math.PI * r
  const pct = Math.max(0, Math.min(100, score ?? 0))
  return (
    <figure className="flex flex-col items-center" aria-label={`${label} score ${score ?? 'not available'} out of 100`}>
      <svg width={size} height={size} viewBox="0 0 180 180" role="img">
        <defs>
          <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#7C3AED" />
            <stop offset="100%" stopColor="#FF5CA8" />
          </linearGradient>
        </defs>
        <circle cx="90" cy="90" r={r} stroke="#1C2552" strokeWidth="16" fill="none" />
        <circle cx="90" cy="90" r={r} stroke="url(#g)" strokeWidth="16" fill="none" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} transform="rotate(-90 90 90)"
          style={{ transition: 'stroke-dashoffset 700ms ease-out' }} />
        <text x="90" y="98" textAnchor="middle" className="num" fill="#E8EAF6" fontSize="40" fontWeight="700"
          fontFamily="Space Grotesk">{score == null ? '–' : Math.round(score)}</text>
      </svg>
      <figcaption className="text-muted text-sm mt-1">{label}</figcaption>
    </figure>
  )
}
