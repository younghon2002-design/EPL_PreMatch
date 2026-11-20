// 브라우저 저장소 (localStorage). 이 브라우저에만 남는다 (읽기·쓰기가 막히면 이번 화면에서만 메모리에 유지)
// C1: 프로필·포인트·예측·꾸미기를 여기에 둔다. mock 모드의 관리자 결장 입력도 여기에 둔다
const memory = new Map()
const PREFIX = 'eplplus:'

export const store = {
  get(key, fallback) {
    try {
      const v = localStorage.getItem(PREFIX + key)
      return v ? JSON.parse(v) : fallback
    } catch {
      return memory.has(key) ? memory.get(key) : fallback
    }
  },
  set(key, value) {
    memory.set(key, value)
    try {
      localStorage.setItem(PREFIX + key, JSON.stringify(value))
    } catch {
      /* 메모리에만 유지 */
    }
  },
}
