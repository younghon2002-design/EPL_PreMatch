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

  // 서버(C2)는 만들 때 응답에 recoveryCode를 한 번 더해 준다 → 사용자 정보에는 넣지 않고 화면에 한 번만 넘긴다
  const createProfile = useCallback(async (body) => {
    const { recoveryCode = null, ...me } = await api.createProfile(body)
    return { me: enter(me), recoveryCode }
  }, [enter])
  const restoreProfile = useCallback(async (code) => enter(await api.restoreProfile(code)), [enter])
  const switchProfile = useCallback(async (nickname) => enter(await api.switchProfile(nickname)), [enter])
  const demoLogin = useCallback(async () => enter(await api.demoLogin()), [enter])

  const logout = useCallback(async () => {
    await api.logout().catch(() => {})
    clearCache()
    setUser(null)
  }, [])

  // 프로필 삭제(C2): 실패하면 그대로 던진다(화면이 오류 문구를 보인다). 성공하면 로그아웃과 같이 비운다
  const deleteProfile = useCallback(async () => {
    await api.deleteProfile()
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
    () => ({ user, ready, walletVersion, createProfile, restoreProfile, switchProfile, demoLogin, logout, deleteProfile, refresh }),
    [user, ready, walletVersion, createProfile, restoreProfile, switchProfile, demoLogin, logout, deleteProfile, refresh],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export default AuthProvider
