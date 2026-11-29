import { useState } from 'react'
import styles from './RecoveryCode.module.css'

// 복구 코드 한 번 보여 주기 (C2 서버: 만들 때·새로 받을 때만 응답에 나온다, DB에는 해시만)
// 시안 Signup(완료 단계)·MyPage(복구 코드 새로 받기)
function RecoveryCode({ code, compact = false }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <div className={compact ? `${styles.box} ${styles.compact}` : styles.box}>
      <span className={styles.code} aria-label={`복구 코드 ${code.split('').join(' ')}`}>{code}</span>
      <button type="button" className="btn btn-sm" onClick={copy}>{copied ? '복사했어요' : '복사'}</button>
    </div>
  )
}

export default RecoveryCode
