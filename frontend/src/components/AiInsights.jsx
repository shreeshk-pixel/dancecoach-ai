/** "AI Style & Pro-Form Insights (AIST++)" card: numbers from the bundled NumPy models only (never video). */
const pct = (v) => `${(v * 100).toFixed(v >= 0.995 || v < 0.005 ? 0 : 1)}%`
const FORM_COLOUR = (p) => (p >= 70 ? '#34D399' : p >= 40 ? '#FBBF24' : '#FB7185')
const SIGNAL_LABELS = {
  timing_lag: 'Timing lag', arm_drop: 'Arm drop', knee_collapse: 'Knee collapse',
  torso_slouch: 'Torso slouch', low_energy: 'Low energy',
}

function Bar({ value, colour, label }) {
  const w = Math.max(0, Math.min(100, value))
  return (
    <div className="h-2 rounded-full bg-raised overflow-hidden" role="meter" aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={Math.round(w)} aria-label={label}>
      <div className="h-full rounded-full transition-all duration-700" style={{ width: `${w}%`, background: colour }} />
    </div>
  )
}

export default function AiInsights({ insights }) {
  if (!insights || !insights.predicted_style) return null
  const form = Math.max(0, Math.min(100, Number(insights.pro_form_similarity) || 0))
  const signals = (insights.top_form_signals || []).slice(0, 3)
  return (
    <section className="card p-5 space-y-4" aria-labelledby="ai-insights">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="ai-insights" className="font-semibold text-xl">AI Style &amp; Pro-Form Insights (AIST++)</h2>
        <span className="text-[11px] rounded-full px-2 py-0.5 bg-raised text-muted num">{insights.model}</span>
      </div>

      <div className="grid md:grid-cols-2 gap-6">
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <span className="rounded-full bg-purple-600 text-white font-semibold px-3 py-1" data-testid="ai-style-badge">
              {insights.predicted_style.label}
            </span>
            <span className="text-sm text-muted num">{pct(insights.style_confidence)} confidence</span>
          </div>
          <ul className="space-y-2" aria-label="Top 3 style probabilities">
            {(insights.top3_styles || []).map((s) => (
              <li key={s.code}>
                <div className="flex justify-between text-sm mb-1">
                  <span>{s.label}</span><span className="num text-muted">{pct(s.confidence)}</span>
                </div>
                <Bar value={s.confidence * 100} colour="#A78BFA" label={`${s.label} ${pct(s.confidence)}`} />
              </li>
            ))}
          </ul>
        </div>

        <div className="space-y-3">
          <div className="flex justify-between items-baseline">
            <h3 className="text-sm font-semibold text-muted">Pro-form similarity <span className="text-warn">(experimental)</span></h3>
            <span className="text-3xl font-bold num font-display" style={{ color: FORM_COLOUR(form) }}>{form.toFixed(0)}%</span>
          </div>
          <Bar value={form} colour={FORM_COLOUR(form)} label={`Pro-form similarity ${form.toFixed(0)} of 100`} />
          {signals.length > 0 && (
            <div className="flex flex-wrap gap-1.5" aria-label="Likely form signals">
              {signals.map((s) => (
                <span key={s.signal} className="text-[11px] bg-raised rounded-full px-2 py-0.5 num">
                  {SIGNAL_LABELS[s.signal] || s.signal}: {pct(s.probability)}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      <p className="text-xs text-muted">{insights.experimental_note}</p>
    </section>
  )
}
