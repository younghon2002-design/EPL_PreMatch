import { useRef, useState } from 'react'
import { copyText, selectAll } from '../../lib/clipboard.js'
import styles from './RecoveryCode.module.css'

// 복구 코드 한 번 보여 주기 (C2 서버: 만들 때·새로 받을 때만 응답에 나온다, DB에는 해시만)
// 시안 Signup(완료 단계)·MyPage(복구 코드 새로 받기)
// 프로필을 다시 불러오는 유일한 방법이라 복사가 꼭 돼야 한다: HTTP에서는 execCommand로, 그것도 안 되면 코드를 선택해 두고 길게 눌러 복사하도록 안내
function RecoveryCode({ code, compact = false }) {
  const [state, setState] = useState('idle') // idle | copied | failed
  const codeRef = useRef(null)
  const copy = async () => {
    if (await copyText(code)) {
      setState('copied')
      return
    }
    setState('failed')
    selectAll(codeRef.current)
  }
  return (
    <div className={compact ? `${styles.wrap} ${styles.compact}` : styles.wrap}>
      <div className={styles.box}>
        <span ref={codeRef} className={styles.code} aria-label={`복구 코드 ${code.split('').join(' ')}`} onClick={() => selectAll(codeRef.current)}>
          {code}
        </span>
        <button type="button" className="btn btn-sm" onClick={copy}>{state === 'copied' ? '복사했습니다' : '복사'}</button>
      </div>
      {state === 'failed' && (
        <p className={styles.fail} role="alert">
          자동 복사가 되지 않았습니다. 선택된 코드를 길게 눌러 복사해 주세요 (PC는 Ctrl+C)
        </p>
      )}
    </div>
  )
}

export default RecoveryCode
