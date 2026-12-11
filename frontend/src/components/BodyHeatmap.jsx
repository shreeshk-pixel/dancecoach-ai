/** SVG body diagram: each joint coloured green/yellow/red by its mean angle error (shape-encoded too). */
const SEV = { good: ['#34D399', 'On track'], minor: ['#FBBF24', 'Check'], major: ['#FB7185', 'Fix'] }
// Front view, viewer's left = dancer's right.
const P = {
  head: [100, 30], neck: [100, 58], r_shoulder: [70, 66], l_shoulder: [130, 66], r_elbow: [56, 112], l_elbow: [144, 112],
  r_wrist: [48, 156], l_wrist: [152, 156], spine: [100, 108], r_hip: [82, 160], l_hip: [118, 160],
  r_knee: [78, 222], l_knee: [122, 222], r_ankle: [76, 284], l_ankle: [124, 284],
}
const BONES = [['neck', 'r_shoulder'], ['neck', 'l_shoulder'], ['r_shoulder', 'r_elbow'], ['r_elbow', 'r_wrist'],
  ['l_shoulder', 'l_elbow'], ['l_elbow', 'l_wrist'], ['neck', 'spine'], ['spine', 'r_hip'], ['spine', 'l_hip'], ['r_hip', 'l_hip'],
  ['r_hip', 'r_knee'], ['r_knee', 'r_ankle'], ['l_hip', 'l_knee'], ['l_knee', 'l_ankle']]
const JOINT_POS = {
  spine: 'spine', left_shoulder: 'l_shoulder', right_shoulder: 'r_shoulder', left_elbow: 'l_elbow', right_elbow: 'r_elbow',
  left_hip: 'l_hip', right_hip: 'r_hip', left_knee: 'l_knee', right_knee: 'r_knee',
}

function Marker({ x, y, sev }) {
  const c = SEV[sev]?.[0] || '#5C69B5'
  if (sev === 'major') return <rect x={x - 9} y={y - 9} width={18} height={18} rx={3} fill={c} stroke="#0B1026" strokeWidth={2} />
  if (sev === 'minor') return <polygon points={`${x},${y - 11} ${x - 10},${y + 8} ${x + 10},${y + 8}`} fill={c} stroke="#0B1026" strokeWidth={2} />
  return <circle cx={x} cy={y} r={9} fill={c} stroke="#0B1026" strokeWidth={2} />
}

export default function BodyHeatmap({ joints }) {
  const by = Object.fromEntries(joints.map((j) => [j.joint, j]))
  return (
    <div className="flex flex-col sm:flex-row gap-6 items-center">
      <svg viewBox="0 0 200 310" className="w-56 h-auto" role="img" aria-label="Body diagram coloured by joint error">
        <defs>
          <radialGradient id="glow"><stop offset="0%" stopColor="#7C3AED" stopOpacity="0.35" /><stop offset="100%" stopColor="#7C3AED" stopOpacity="0" /></radialGradient>
        </defs>
        <ellipse cx="100" cy="160" rx="95" ry="150" fill="url(#glow)" />
        <circle cx={P.head[0]} cy={P.head[1]} r="20" fill="#1C2552" stroke="#5C69B5" strokeWidth="3" />
        {BONES.map(([a, b]) => (
          <line key={a + b} x1={P[a][0]} y1={P[a][1]} x2={P[b][0]} y2={P[b][1]} stroke="#2A3470" strokeWidth="14" strokeLinecap="round" />
        ))}
        {BONES.map(([a, b]) => (
          <line key={'i' + a + b} x1={P[a][0]} y1={P[a][1]} x2={P[b][0]} y2={P[b][1]} stroke="#5C69B5" strokeWidth="3" strokeLinecap="round" />
        ))}
        {Object.entries(JOINT_POS).map(([name, pos]) => {
          const j = by[name]
          return (
            <g key={name} tabIndex={0} aria-label={`${name.replace('_', ' ')}: ${j ? `${j.mean_dev_deg.toFixed(1)} degrees, ${SEV[j.severity]?.[1]}` : 'no data'}`}>
              <title>{`${name.replace('_', ' ')}: ${j ? j.mean_dev_deg.toFixed(1) + '° mean error' : 'no data'}`}</title>
              <Marker x={P[pos][0]} y={P[pos][1]} sev={j?.severity} />
            </g>
          )
        })}
        <text x="20" y="305" fill="#A3ABD1" fontSize="9">your right</text>
        <text x="148" y="305" fill="#A3ABD1" fontSize="9">your left</text>
      </svg>
      <ul className="text-sm space-y-1 min-w-48">
        {[...joints].sort((a, b) => b.mean_dev_deg - a.mean_dev_deg).map((j) => (
          <li key={j.joint} className="flex justify-between gap-4">
            <span className="capitalize">{j.joint.replace('_', ' ')}</span>
            <span className="num" style={{ color: SEV[j.severity]?.[0] }}>{j.severity === 'major' ? '■' : j.severity === 'minor' ? '▲' : '●'} {j.mean_dev_deg.toFixed(1)}°</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
