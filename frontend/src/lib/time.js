// 시각 표시. API는 UTC ISO 8601(끝에 Z)로 내려주고, 화면은 모두 한국 시간(KST)으로 보여준다 (conventions.md)

const TZ = 'Asia/Seoul'
const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토']

// KST 기준 연·월·일·요일·시·분 조각
function kstParts(iso) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: TZ,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date(iso))
  const get = (type) => parts.find((p) => p.type === type).value
  const year = Number(get('year'))
  const month = Number(get('month'))
  const day = Number(get('day'))
  // 요일은 KST 날짜로 다시 계산한다 (UTC 요일과 다를 수 있음)
  const weekday = WEEKDAYS[new Date(Date.UTC(year, month - 1, day)).getUTCDay()]
  return { year, month, day, weekday, hour: get('hour'), minute: get('minute') }
}

/** "11월 21일 (토)" */
export function formatKstDate(iso) {
  const p = kstParts(iso)
  return `${p.month}월 ${p.day}일 (${p.weekday})`
}

/** "21:30" */
export function formatKstTime(iso) {
  const p = kstParts(iso)
  return `${p.hour}:${p.minute}`
}

/** "2026-11-21" (날짜별로 묶을 때 쓰는 KST 날짜 키) */
export function kstDateKey(iso) {
  const p = kstParts(iso)
  return `${p.year}-${String(p.month).padStart(2, '0')}-${String(p.day).padStart(2, '0')}`
}

/** { date: "12월 13일", weekday: "일요일" } (일정의 날짜 제목) */
export function formatKstDay(iso) {
  const p = kstParts(iso)
  return { date: `${p.month}월 ${p.day}일`, weekday: `${p.weekday}요일` }
}

/** "12.13" (라운드 선택기의 짧은 날짜) */
export function formatDotDate(iso) {
  const p = kstParts(iso)
  return `${p.month}.${String(p.day).padStart(2, '0')}`
}

/** "방금" · "12분 전" · "3시간 전" · "2일 전" */
export function formatRelative(iso, now = new Date()) {
  const minutes = Math.floor((now.getTime() - new Date(iso).getTime()) / 60000)
  if (minutes < 1) return '방금'
  if (minutes < 60) return `${minutes}분 전`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}시간 전`
  return `${Math.floor(hours / 24)}일 전`
}

/** 날짜만 있는 값 "2026-07-01" → "2026.07.01": 생년월일·이적일처럼 연도까지 보이는 날짜 (시간대 변환 없음) */
export const formatDate = (d) => (d ? d.replaceAll('-', '.') : null)

/** "11/21(토)" */
export function formatShortDate(iso) {
  const p = kstParts(iso)
  return `${p.month}/${String(p.day).padStart(2, '0')}(${p.weekday})`
}

/** "11/21(토) 21:30" */
export function formatShortDateTime(iso) {
  return `${formatShortDate(iso)} ${formatKstTime(iso)}`
}

/** 킥오프까지 남은 날 "8일 남음" · "오늘" · null(지남) */
export function daysLeft(iso, now = new Date()) {
  const diff = new Date(iso).getTime() - now.getTime()
  if (diff < 0) return null
  const days = Math.floor(diff / 86400000)
  return days === 0 ? '오늘' : `${days}일 남음`
}

/** 킥오프까지 남은 시간(일, 소수). 지났으면 음수 */
export function daysUntil(iso, now = new Date()) {
  return (new Date(iso).getTime() - now.getTime()) / 86400000
}

/** 킥오프·마감까지 남은 시간 "1일 17시간 남음" · "3시간 남음" · "25분 남음" · null(지남) */
export function timeLeft(iso, now = Date.now()) {
  const minutes = Math.floor((new Date(iso).getTime() - now) / 60000)
  if (minutes < 0) return null
  const days = Math.floor(minutes / 1440)
  const hours = Math.floor((minutes % 1440) / 60)
  if (days > 0) return `${days}일 ${hours}시간 남음`
  if (hours > 0) return `${hours}시간 남음`
  return `${Math.max(minutes, 1)}분 남음`
}
