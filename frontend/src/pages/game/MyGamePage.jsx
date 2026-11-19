import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { formatShortDateTime } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'

const CHOICE = { HOME: '홈 승', DRAW: '무승부', AWAY: '원정 승' }

// 예측 게임 › 내 기록
function MyGamePage() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="page"><StateMessage kind="loading">불러오는 중이에요</StateMessage></div>
  if (!user) {
    return (
      <div className="page">
        <h1 className="page-title">내 기록</h1>
        <LoginGate>로그인하면 내 픽과 점수를 볼 수 있어요</LoginGate>
      </div>
    )
  }
  return <MyGame user={user} />
}

function MyGame({ user }) {
  const { data, error, loading, reload } = useApi((signal) => api.myGame(signal), [user.nickname])
  if (loading && !data) return <div className="page"><StateMessage kind="loading">내 기록을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  return (
    <div className="page">
      <h1 className="page-title">{user.nickname} 님의 기록</h1>
      <div className="tiles three">
        <div className="tile">
          <p className="tile-label">시즌 점수</p>
          <p className="tile-value">{data.points.toLocaleString()}점</p>
        </div>
        <div className="tile">
          <p className="tile-label">순위</p>
          <p className="tile-value">
            {data.rank.toLocaleString()}
            <small>/ {data.participants.toLocaleString()}명</small>
          </p>
        </div>
        <div className="tile">
          <p className="tile-label">저장한 픽</p>
          <p className="tile-value">{data.picks.length}경기</p>
        </div>
      </div>
      <section className="panel" aria-label="내 픽">
        <h2 className="panel-title">내 픽</h2>
        {data.picks.length === 0 ? (
          <p className="note">
            아직 저장한 픽이 없어요 · <Link to="/game">이번 라운드 픽하러 가기</Link>
          </p>
        ) : (
          <div className="table-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>경기</th>
                  <th>킥오프</th>
                  <th>내 픽</th>
                  <th className="num">모델 확률</th>
                  <th className="num">맞히면</th>
                  <th>상태</th>
                </tr>
              </thead>
              <tbody>
                {data.picks.map((p) => (
                  <tr key={p.match.id}>
                    <td>
                      <Link to={`/matches/${p.match.id}`}>{shortName(p.match.home)} vs {shortName(p.match.away)}</Link>
                    </td>
                    <td className="muted">{formatShortDateTime(p.match.kickoffAt)}</td>
                    <td className="strong">{CHOICE[p.choice]}</td>
                    <td className="num">{Math.round(p.modelP * 100)}%</td>
                    <td className="num strong">{p.points}점</td>
                    <td><span className="badge">{p.status === 'pending' ? '경기 전' : '정산'}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export default MyGamePage
