import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, ApiError } from '../api/client.js'
import ErrorBanner from '../components/ErrorBanner.jsx'
import { useAuth } from '../auth/AuthContext.jsx'

const SERIES = [['overall', 'Overall', '#FF5CA8', 3], ['posture', 'Posture', '#B79CFF', 1.5], ['synchronization', 'Sync', '#2DD4BF', 1.5],
  ['body_movement', 'Body movement', '#60A5FA', 1.5], ['rhythm', 'Rhythm', '#FBBF24', 1.5], ['balance', 'Balance', '#34D399', 1.5]]

function Stat({ label, value, accent = 'text-text', note }) {
  return (
    <div className="card p-5">
      <p className="text-muted text-sm">{label}</p>
      <p className={`font-display text-3xl font-bold num ${accent}`}>{value ?? '–'}</p>
      {note && <p className="text-xs text-muted mt-1">{note}</p>}
    </div>
  )
}

export default function Progress() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [badges, setBadges] = useState(null)
  useEffect(() => {
    api.badges().then(setBadges).catch(() => setBadges(null))
    api.progress().then(setData).catch((e) => setError(e instanceof ApiError ? e : { code: 'INTERNAL_ERROR', message: 'Could not load progress.' }))
  }, [user])

  if (error) return <ErrorBanner error={error} />
  if (!data) return <p className="text-muted animate-pulse">Loading progress…</p>
  const s = data.summary
  const chart = data.trend.map((p, i) => ({ ...p, n: i + 1, date: p.at?.slice(5, 10) }))
  return (
    <div className="space-y-6 rise">
      <header className="flex flex-wrap justify-between items-end gap-3">
        <div>
          <h1 className="text-3xl font-bold">Your progress</h1>
          <p className="text-muted text-sm">{user ? `Signed in as ${user.display_name}` : 'Guest / demo history (shared on this computer). Sign in to keep a personal history.'}</p>
        </div>
        <Link to="/analyse" className="px-4 py-2 rounded-[14px] bg-purple-600 text-white font-semibold hover:bg-purple-500">Practise now</Link>
      </header>
      <section className="grid grid-cols-2 lg:grid-cols-5 gap-4" aria-label="Summary">
        <Stat label="Current streak" value={`${s.current_streak_days} 🔥`} accent="text-pink-400" note="days in a row" />
        <Stat label="Longest streak" value={s.longest_streak_days} accent="text-teal-400" note="days" />
        <Stat label="Sessions" value={s.completed_sessions} note={`${s.total_sessions} total incl. failed`} />
        <Stat label="Average score" value={s.average_score?.toFixed(1)} />
        <Stat label="Best score" value={s.best_score?.toFixed(1)} accent="text-ok" />
      </section>
      {badges && (
        <section className="card p-5" aria-labelledby="badges-h">
          <h2 id="badges-h" className="font-semibold mb-3">Badges <span className="text-muted text-sm num">{badges.earned_count}/{badges.total}</span></h2>
          <ul className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {[...badges.earned, ...badges.locked].map((b) => (
              <li key={b.key} className={`rounded-[14px] p-3 border ${b.earned ? 'border-pink-400 bg-raised' : 'border-border-subtle opacity-60'}`}
                aria-label={`${b.title}: ${b.earned ? 'earned' : 'locked'}`}>
                <p className="text-2xl" aria-hidden="true">{b.earned ? b.icon : '🔒'}</p>
                <p className="font-semibold text-sm">{b.title}</p>
                <p className="text-xs text-muted">{b.description}</p>
                {b.earned
                  ? <p className="text-xs text-ok mt-1">Earned {b.earned_at?.slice(0, 10)}</p>
                  : <div className="mt-2 h-1.5 rounded-full bg-border-subtle" role="progressbar" aria-valuenow={b.progress_pct} aria-valuemin={0} aria-valuemax={100}>
                      <div className="h-1.5 rounded-full bg-purple-500" style={{ width: `${b.progress_pct}%` }} />
                    </div>}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="card p-5">
        <h2 className="font-semibold mb-3">Scores over time</h2>
        {chart.length === 0 ? <p className="text-muted">No finished sessions yet. <Link to="/analyse" className="underline text-purple-300">Analyse your first clip</Link>.</p> : (
          <div className="h-80">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chart} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="#2A3470" strokeDasharray="3 3" />
                <XAxis dataKey="date" stroke="#A3ABD1" fontSize={12} />
                <YAxis domain={[0, 100]} stroke="#A3ABD1" fontSize={12} />
                <Tooltip contentStyle={{ background: '#141B3D', border: '1px solid #5C69B5', borderRadius: 12 }} />
                <Legend />
                {SERIES.map(([k, l, c, w]) => <Line key={k} dataKey={k} name={l} stroke={c} strokeWidth={w} dot={k === 'overall'} connectNulls />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
        <p className="text-xs text-muted mt-2">{data.note}</p>
      </section>
      <section className="card p-5 overflow-x-auto">
        <h2 className="font-semibold mb-3">Session history</h2>
        <table className="w-full text-sm">
          <thead className="text-muted text-left"><tr><th className="py-2">Date</th><th>Routine</th><th>Difficulty</th><th>Overall</th><th>Status</th><th /></tr></thead>
          <tbody>
            {data.history.map((h) => (
              <tr key={h.session_id} className="border-t border-border-subtle">
                <td className="py-2 num">{h.created_at?.replace('T', ' ').slice(0, 16)}</td>
                <td>{h.routine.title}</td>
                <td className="capitalize">{h.difficulty}</td>
                <td className="num font-semibold">{h.overall?.toFixed(1) ?? '–'}</td>
                <td>{h.status === 'done' ? <span className="text-ok">done</span> : <span className="text-bad">{h.error_code || h.status}</span>}</td>
                <td>{h.results_url && <Link className="text-purple-300 underline" to={h.results_url}>View results</Link>}</td>
              </tr>
            ))}
            {data.history.length === 0 && <tr><td colSpan="6" className="py-4 text-muted">No sessions yet.</td></tr>}
          </tbody>
        </table>
      </section>
    </div>
  )
}
