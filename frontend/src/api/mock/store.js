// mock 상태 저장소: 이 브라우저 localStorage에만 남는다 (실패하면 이번 화면에서만 유지)
const memory = new Map()

export const store = {
  get(key, fallback) {
    try {
      const v = localStorage.getItem(`eplplus:mock:${key}`)
      return v ? JSON.parse(v) : fallback
    } catch {
      return memory.has(key) ? memory.get(key) : fallback
    }
  },
  set(key, value) {
    memory.set(key, value)
    try {
      localStorage.setItem(`eplplus:mock:${key}`, JSON.stringify(value))
    } catch {
      /* 메모리에만 유지 */
    }
  },
}
