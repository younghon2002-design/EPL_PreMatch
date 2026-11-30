import { Link, useLocation } from 'react-router-dom'
import styles from './LoginGate.module.css'

// 프로필(닉네임)이 있어야 쓸 수 있는 기능 안내
function LoginGate({ children = '닉네임만 정하면 포인트로 예측 게임에 참여할 수 있습니다' }) {
  const { pathname } = useLocation()
  return (
    <div className={styles.box}>
      <p>{children}</p>
      <Link to={`/login?next=${encodeURIComponent(pathname)}`} className="btn btn-primary btn-sm">
        시작하기
      </Link>
    </div>
  )
}

export default LoginGate
