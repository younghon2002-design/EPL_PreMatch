import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api/endpoints.js'
import { clearCache } from '../api/client.js'
import { AuthContext } from './auth.js'

function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const [walletVersion, setWalletVersion] = useState(0)

  useEffect(() => {
    api.me().then(setUser, () => setUser(null)).finally(() => setReady(true))
  }, [])

  const enter = useCallback((u) => {
    setUser(u)
    setWalletVersion((v) => v + 1)
    return u
  }, [])

  const login = useCallback(async (body) => enter(await api.login(body)), [enter])
  const signup = useCallback(async (body) => enter(await api.signup(body)), [enter])
  const demoLogin = useCallback(async () => enter(await api.demoLogin()), [enter])

  const logout = useCallback(async () => {
    await api.logout().catch(() => {})
    clearCache()
    setUser(null)
  }, [])

  // 포인트·장착이 바뀐 뒤 프로필과 포인트를 다시 읽는다
  const refresh = useCallback(async () => {
    clearCache()
    setWalletVersion((v) => v + 1)
    const u = await api.me().catch(() => null)
    setUser(u)
  }, [])

  const value = useMemo(
    () => ({ user, ready, walletVersion, login, signup, demoLogin, logout, refresh }),
    [user, ready, walletVersion, login, signup, demoLogin, logout, refresh],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export default AuthProvider
