import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

const SEV = {
  good: { colour: '#34D399', icon: '●', word: 'On track' },
  minor: { colour: '#FBBF24', icon: '▲', word: 'Check' },
  major: { colour: '#FB7185', icon: '■', word: 'Fix' },
}
const pretty = (j) => j.replace('_', ' ')

/** Per-joint mean angle deviation: bar chart + accessible table with shape+word severity. */
export default function JointBreakdown({ joints, bands }) {
  const data = [...joints].sort((a, b) => b.mean_dev_deg - a.mean_dev_deg)
  return (
    <div className="grid lg:grid-cols-2 gap-6">
      <div className="h-72" aria-hidden="true">
        <ResponsiveContainer>
          <BarChart data={data} layout="vertical" margin={{ left: 30, right: 16 }}>
            <CartesianGrid stroke="#2A3470" horizontal={false} />
            <XAxis type="number" stroke="#A3ABD1" unit="°" />
            <YAxis type="category" dataKey="joint" stroke="#A3ABD1" tickFormatter={pretty} width={100} />
            <Tooltip contentStyle={{ background: '#1C2552', border: '1px solid #5C69B5', borderRadius: 14 }}
              formatter={(v) => [`${v.toFixed(1)}°`, 'mean deviation']} labelFormatter={pretty} />
            {bands && <ReferenceLine x={bands.yellow} stroke="#FBBF24" strokeDasharray="4 4" />}
            {bands && <ReferenceLine x={bands.red} stroke="#FB7185" strokeDasharray="4 4" />}
            <Bar dataKey="mean_dev_deg" radius={[0, 8, 8, 0]}>
              {data.map((d) => <Cell key={d.joint} fill={SEV[d.severity]?.colour} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <table className="w-full text-sm">
        <caption className="sr-only">Per-joint angle deviation from the reference</caption>
        <thead className="text-muted text-left">
          <tr><th className="py-1">Joint</th><th>Mean</th><th>Max</th><th>% red</th><th>Status</th></tr>
        </thead>
        <tbody>
          {data.map((d) => (
            <tr key={d.joint} className="border-t border-border-subtle">
              <td className="py-1.5 capitalize">{pretty(d.joint)}</td>
              <td className="num">{d.mean_dev_deg.toFixed(1)}°</td>
              <td className="num">{d.max_dev_deg.toFixed(1)}°</td>
              <td className="num">{Math.round(d.pct_red * 100)}%</td>
              <td style={{ color: SEV[d.severity]?.colour }}>{SEV[d.severity]?.icon} {SEV[d.severity]?.word}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
