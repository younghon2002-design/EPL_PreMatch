// 클립보드 복사. navigator.clipboard는 HTTPS·localhost(보안 컨텍스트)에서만 있어서,
// HTTP 배포에서는 숨긴 textarea + document.execCommand('copy')로 대신한다 (오래된 방식이지만 주요 브라우저가 아직 지원).
// 둘 다 안 되면 false → 화면이 글자를 선택해 두고 "길게 눌러 복사"를 안내한다

/** text를 복사하고 성공 여부를 돌려준다. 버튼 클릭 같은 사용자 동작 안에서 불러야 한다 */
export async function copyText(text) {
  if (window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // 권한 거부 등 → 아래 방식으로 한 번 더
    }
  }
  return legacyCopy(text)
}

function legacyCopy(text) {
  const active = document.activeElement
  const selection = document.getSelection()
  const range = selection && selection.rangeCount > 0 ? selection.getRangeAt(0) : null
  const ta = document.createElement('textarea')
  ta.value = text
  ta.setAttribute('readonly', '') // 폰에서 키보드가 뜨지 않게
  Object.assign(ta.style, { position: 'fixed', top: '0', left: '0', width: '1px', height: '1px', opacity: '0', fontSize: '16px' }) // 16px: iOS 확대 방지
  document.body.appendChild(ta)
  ta.focus()
  ta.select()
  ta.setSelectionRange(0, text.length) // iOS Safari는 select()만으로 안 잡힌다
  let ok = false
  try {
    ok = document.execCommand('copy')
  } catch {
    ok = false
  }
  ta.remove()
  if (range && selection) {
    selection.removeAllRanges()
    selection.addRange(range)
  }
  if (active instanceof HTMLElement) active.focus()
  return ok
}

/** 요소 안의 글자를 전부 선택해 둔다 (복사 실패 뒤 사용자가 바로 복사할 수 있게) */
export function selectAll(el) {
  if (!el) return
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    el.focus()
    el.select()
    el.setSelectionRange(0, el.value.length)
    return
  }
  const range = document.createRange()
  range.selectNodeContents(el)
  const selection = window.getSelection()
  selection.removeAllRanges()
  selection.addRange(range)
}
