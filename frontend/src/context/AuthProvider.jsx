import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api/endpoints.js'
import { PROFILE_EXPIRED, clearCache } from '../api/client.js'
import { AuthContext } from './auth.js'

function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const [walletVersion, setWalletVersion] = useState(0)

  useEffect(() => {
    api.me().then(setUser, () => setUser(null)).finally(() => setReady(true))
  }, [])

  // 게임 서버 세션이 끝나면(401) 로그아웃 상태로
  useEffect(() => {
    const onExpired = () => {
      clearCache()
      setUser(null)
    }
    window.addEventListener(PROFILE_EXPIRED, onExpired)
    return () => window.removeEventListener(PROFILE_EXPIRED, onExpired)
  }, [])

  const enter = useCallback((u) => {
    clearCache()
    setUser(u)
    setWalletVersion((v) => v + 1)
    return u
  }, [])

  const createProfile = useCallback(async (body) => enter(await api.createProfile(body)), [enter])
  const switchProfile = useCallback(async (nickname) => enter(await api.switchProfile(nickname)), [enter])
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
    () => ({ user, ready, walletVersion, createProfile, switchProfile, demoLogin, logout, refresh }),
    [user, ready, walletVersion, createProfile, switchProfile, demoLogin, logout, refresh],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export default AuthProvider
