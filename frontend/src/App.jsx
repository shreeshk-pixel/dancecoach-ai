import { lazy, Suspense, useState } from 'react'
import { NavLink, Route, Routes, useLocation } from 'react-router-dom'
import Landing from './pages/Landing.jsx'
import Analyse from './pages/Analyse.jsx'
import Library from './pages/Library.jsx'
import Auth from './pages/Auth.jsx'
import { useAuth } from './auth/AuthContext.jsx'
// Pages with Recharts are code-split so the first page loads faster.
const Results = lazy(() => import('./pages/Results.jsx'))
const Progress = lazy(() => import('./pages/Progress.jsx'))

const link = ({ isActive }) =>
  `block px-3 py-2 rounded-[14px] text-sm font-semibold transition-colors ${isActive ? 'bg-raised text-text' : 'text-muted hover:text-text'}`
const NAV = [['/', 'Home'], ['/analyse', 'Analyse'], ['/progress', 'Progress'], ['/library', 'Library']]

export default function App() {
  const { user } = useAuth()
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  const loading = <p className="text-muted animate-pulse">Loading…</p>
  return (
    <div className="min-h-screen flex flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 bg-raised p-2 rounded">Skip to content</a>
      <header className="border-b border-border-subtle sticky top-0 z-20 bg-base/90 backdrop-blur">
        <nav className="max-w-6xl mx-auto flex flex-wrap items-center gap-2 px-4 py-3" aria-label="Main">
          <NavLink to="/" className="font-display text-lg font-bold mr-auto md:mr-4">
            <span className="text-pink-400">Dance</span>Coach <span className="text-teal-400">AI</span>
          </NavLink>
          <button className="md:hidden px-3 py-2 rounded-[14px] border border-border-control" aria-expanded={open} aria-controls="navlinks"
            onClick={() => setOpen(!open)} aria-label="Toggle menu">☰</button>
          <div id="navlinks" className={`${open ? 'flex' : 'hidden'} md:flex w-full md:w-auto flex-col md:flex-row gap-1 md:items-center md:flex-1`} key={loc.pathname}>
            {NAV.map(([to, label]) => <NavLink key={to} to={to} end={to === '/'} className={link} onClick={() => setOpen(false)}>{label}</NavLink>)}
            <span className="md:ml-auto" />
            <NavLink to="/auth" className={link} onClick={() => setOpen(false)}>
              {user ? <span><span className="text-teal-400">●</span> {user.display_name}{user.role === 'admin' ? ' · admin' : ''}</span>
                : <span><span className="text-warn">○</span> Guest · Sign in</span>}
            </NavLink>
          </div>
        </nav>
      </header>
      <main id="main" className="flex-1 max-w-6xl w-full mx-auto px-4 py-8">
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/analyse" element={<Analyse />} />
          <Route path="/results/:id" element={<Suspense fallback={loading}><Results /></Suspense>} />
          <Route path="/progress" element={<Suspense fallback={loading}><Progress /></Suspense>} />
          <Route path="/library" element={<Library />} />
          <Route path="/auth" element={<Auth />} />
          <Route path="/profile" element={<Auth />} />
          <Route path="*" element={<p className="text-muted">Page not found.</p>} />
        </Routes>
      </main>
      <footer className="text-center text-xs text-muted py-4 border-t border-border-subtle">
        🔒 Your video is processed on this computer and deleted after analysis unless you choose to keep it. Only numbers ever leave this machine (optional AI coaching).
      </footer>
    </div>
  )
}
