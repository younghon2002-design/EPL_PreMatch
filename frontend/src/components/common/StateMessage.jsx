import styles from './StateMessage.module.css'

// 불러오는 중 · 빈 데이터 · 오류를 빈 화면 대신 보여주는 안내 (PLAN 2절 공통 완료 기준)
function StateMessage({ kind = 'empty', children, onRetry }) {
  return (
    <div className={`${styles.box} ${styles[kind] ?? ''}`} role={kind === 'error' ? 'alert' : 'status'}>
      <p className={styles.text}>{children}</p>
      {onRetry && (
        <button type="button" className={styles.retry} onClick={onRetry}>
          다시 시도
        </button>
      )}
    </div>
  )
}

export default StateMessage
