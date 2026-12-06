import { createContext, useContext } from 'react'

// 내 프로필과 보유 포인트. C1에서는 프로필이 이 브라우저에만 저장된다 (src/api/local), C2에서는 서버
// walletVersion: 포인트가 바뀌는 요청(예측 저장·구매·출석) 뒤에 refresh()로 올려서 헤더·마이페이지가 다시 읽게 한다
export const AuthContext = createContext({
  user: null,
  ready: false,
  walletVersion: 0,
  createProfile: async () => {},
  switchProfile: async () => {},
  demoLogin: async () => {},
  logout: async () => {},
  deleteProfile: async () => {},
  refresh: async () => {},
})

export const useAuth = () => useContext(AuthContext)
