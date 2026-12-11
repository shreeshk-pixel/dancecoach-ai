import { Area, AreaChart, CartesianGrid, ReferenceArea, ReferenceDot, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

const SEV_COLOUR = { major: '#FB7185', minor: '#FBBF24' }
const fmt = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`

/** Mean joint error over time with clickable problem-moment markers (click = jump + loop at 0.5x). */
export default function ProblemTimeline({ series, moments, bands, now, onPick }) {
  const data = (series?.t_s || []).map((t, i) => ({ t, err: series.error_deg[i], lag: series.lag_ms?.[i] }))
  return (
    <div className="space-y-4">
      {data.length > 0 && (
        <div className="h-56" aria-hidden="true">
          <ResponsiveContainer>
            <AreaChart data={data} margin={{ left: 0, right: 12, top: 8 }}
              onClick={(e) => { if (e?.activeLabel != null) onPick({ start_s: e.activeLabel - 1, end_s: e.activeLabel + 1 }) }}>
              <defs>
                <linearGradient id="errfill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#FF5CA8" stopOpacity={0.6} />
                  <stop offset="100%" stopColor="#7C3AED" stopOpacity={0.05} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#2A3470" vertical={false} />
              <XAxis dataKey="t" type="number" domain={['dataMin', 'dataMax']} tickFormatter={fmt} stroke="#A3ABD1" />
              <YAxis stroke="#A3ABD1" unit="°" width={44} />
              <Tooltip contentStyle={{ background: '#1C2552', border: '1px solid #5C69B5', borderRadius: 14 }}
                labelFormatter={(t) => `t = ${Number(t).toFixed(1)} s`}
                formatter={(v, k) => (k === 'err' ? [`${Number(v).toFixed(1)}°`, 'mean joint error'] : [v, k])} />
              {moments.map((m) => (
                <ReferenceArea key={`a${m.id}`} x1={m.start_s} x2={m.end_s} fill={SEV_COLOUR[m.severity]} fillOpacity={0.12} />
              ))}
              {bands && <ReferenceLine y={bands.yellow} stroke="#FBBF24" strokeDasharray="4 4" />}
              {bands && <ReferenceLine y={bands.red} stroke="#FB7185" strokeDasharray="4 4" />}
              <Area type="monotone" dataKey="err" stroke="#FF5CA8" fill="url(#errfill)" strokeWidth={2} isAnimationActive={false} />
              {now != null && <ReferenceLine x={now} stroke="#2DD4BF" strokeWidth={2} />}
              {moments.map((m) => (
                <ReferenceDot key={`d${m.id}`} x={m.peak_s} y={Math.min(Math.abs(m.error_deg ?? (bands?.red || 20)), 180)} r={7}
                  fill={SEV_COLOUR[m.severity]} stroke="#0B1026" strokeWidth={2} style={{ cursor: 'pointer' }}
                  onClick={() => onPick(m)} />
              ))}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
      {moments.length === 0 ? (
        <p className="text-ok text-sm">● No problem moments found: you stayed within the tolerance band.</p>
      ) : (
        <ol className="grid md:grid-cols-2 gap-2" aria-label="Problem moments">
          {moments.map((m) => (
            <li key={m.id}>
              <button onClick={() => onPick(m)}
                className="w-full text-left p-3 rounded-[14px] border border-border-control hover:bg-raised transition-colors flex gap-3 items-start">
                <span className="num text-sm font-semibold mt-0.5" style={{ color: SEV_COLOUR[m.severity] }}>
                  {m.severity === 'major' ? '■' : '▲'} {fmt(m.start_s)}
                </span>
                <span className="text-sm">
                  {m.text}
                  <span className="block text-xs text-muted capitalize">{m.metric}{m.worst_joint ? ` · ${m.worst_joint.replace('_', ' ')}` : ''} · {m.start_s.toFixed(1)}–{m.end_s.toFixed(1)} s · click to loop at 0.5x</span>
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
