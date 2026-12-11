import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, tokenStore } from '../api/client.js'

const AuthCtx = createContext(null)

/** Holds the signed-in user (or null = guest/demo mode) and the backend /meta flags. */
export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [meta, setMeta] = useState(null)
  const [ready, setReady] = useState(false)

  const logout = useCallback(() => { tokenStore.set(null); setUser(null) }, [])

  useEffect(() => {
    api.meta().then(setMeta).catch(() => setMeta(null))
    if (!tokenStore.get()) { setReady(true); return }
    api.me().then((r) => setUser(r.user)).catch(() => tokenStore.set(null)).finally(() => setReady(true))
  }, [])

  useEffect(() => {
    const onExpired = () => logout()
    window.addEventListener('dancecoach:unauthenticated', onExpired)
    return () => window.removeEventListener('dancecoach:unauthenticated', onExpired)
  }, [logout])

  const accept = (r) => { tokenStore.set(r.access_token); setUser(r.user); return r.user }
  const value = {
    user, meta, ready, logout, setUser,
    login: (email, password) => api.login({ email, password }).then(accept),
    register: (body) => api.register(body).then(accept),
    guest: () => api.guest().then(accept),
    authMode: meta?.auth_mode ?? 'optional',
    isAdmin: user?.role === 'admin' || meta?.auth_mode === 'off',
  }
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>
}

export const useAuth = () => useContext(AuthCtx)
