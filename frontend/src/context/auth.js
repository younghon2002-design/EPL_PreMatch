import { createContext, useContext } from 'react'

// 로그인 상태와 보유 포인트. 로그인·포인트 API는 [제안] 단계라 지금은 mock에서만 동작한다
// walletVersion: 포인트가 바뀌는 요청(픽 저장·구매·출석) 뒤에 refresh()로 올려서 헤더·마이페이지가 다시 읽게 한다
export const AuthContext = createContext({
  user: null,
  ready: false,
  walletVersion: 0,
  login: async () => {},
  signup: async () => {},
  demoLogin: async () => {},
  logout: async () => {},
  refresh: async () => {},
})

export const useAuth = () => useContext(AuthContext)
