import { Link, useLocation } from 'react-router-dom'
import styles from './LoginGate.module.css'

// 로그인해야 쓸 수 있는 기능 안내
function LoginGate({ children = '로그인하면 픽을 저장하고 랭킹에 올라갈 수 있어요' }) {
  const { pathname } = useLocation()
  return (
    <div className={styles.box}>
      <p>{children}</p>
      <Link to={`/login?next=${encodeURIComponent(pathname)}`} className="btn btn-primary btn-sm">
        로그인
      </Link>
    </div>
  )
}

export default LoginGate
