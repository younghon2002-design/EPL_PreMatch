import { createContext, useContext } from 'react'

// 로그인 상태 (예측 게임 · 알림 · 마이). 로그인 API는 [제안] 단계라 지금은 mock에서만 동작한다
export const AuthContext = createContext({ user: null, ready: false, login: async () => {}, logout: async () => {} })

export const useAuth = () => useContext(AuthContext)
