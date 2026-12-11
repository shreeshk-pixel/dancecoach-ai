/** One metric card: score, animated bar, effective weight, key detail chips and an expandable formula. */
const COLOUR = (s) => (s == null ? '#5C69B5' : s >= 75 ? '#34D399' : s >= 50 ? '#FBBF24' : '#FB7185')
const DETAIL_LABELS = {
  by_joint_group_deg: null,
  dtw_distance_norm: 'DTW distance', median_abs_lag_ms: 'median |lag| ms', tempo_ratio: 'tempo ratio',
  pose_cosine: 'pose cos', limb_path_cosine: 'path cos',
  beat_source: 'beats', bpm: 'BPM', peak_precision: 'on-beat', beat_recall: 'beats hit',
  hip_sway: 'hip sway', torso_lean_deg: 'excess lean °', foot_instability: 'foot instability',
}

export default function MetricCard({ metric, formula }) {
  const s = metric.score
  const d = metric.detail || {}
  const chips = Object.entries(DETAIL_LABELS).filter(([k, l]) => l && d[k] != null)
  return (
    <article className="card p-5 flex flex-col gap-2 hover:-translate-y-0.5" aria-label={`${metric.label} score`}>
      <div className="flex justify-between items-baseline">
        <h3 className="text-muted text-sm font-semibold">{metric.label}</h3>
        <span className="text-xs text-muted num" title="Effective weight in the overall score">
          {(metric.weight * 100).toFixed(0)}% weight
        </span>
      </div>
      {metric.available ? (
        <p className="text-4xl font-bold num font-display" style={{ color: COLOUR(s) }}>{s.toFixed(1)}</p>
      ) : (
        <p className="text-xl font-bold text-muted">Not available</p>
      )}
      <div className="h-2 rounded-full bg-raised overflow-hidden" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={s ?? 0} aria-label={`${metric.label} ${s ?? 'n/a'} of 100`}>
        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${s ?? 0}%`, background: COLOUR(s) }} />
      </div>
      {!metric.available && <p className="text-xs text-muted">{d.note || metric.reason_code}</p>}
      {d.note && metric.available && <p className="text-xs text-warn">▲ {d.note}</p>}
      {chips.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {chips.map(([k, l]) => (
            <span key={k} className="text-[11px] bg-raised rounded-full px-2 py-0.5 num">{l}: {String(d[k]).replace('_', ' ')}</span>
          ))}
        </div>
      )}
      {formula && (
        <details className="text-xs text-muted mt-1">
          <summary className="cursor-pointer text-purple-300">How is this computed?</summary>
          <p className="mt-1">{formula.summary}</p>
          <p className="mt-1 font-mono text-[11px] leading-relaxed text-text/80">{formula.formula_md}</p>
        </details>
      )}
    </article>
  )
}
