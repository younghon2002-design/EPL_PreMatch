import { Link } from 'react-router-dom'
import { api } from '../../api/endpoints.js'
import { errorMessage } from '../../api/client.js'
import { useApi } from '../../hooks/useApi.js'
import { useAuth } from '../../context/auth.js'
import { fmtP } from '../../lib/points.js'
import { formatShortDateTime } from '../../lib/time.js'
import { shortName } from '../../lib/teams.js'
import StateMessage from '../../components/common/StateMessage.jsx'
import LoginGate from '../../components/common/LoginGate.jsx'

const STATUS = { pending: ['경기 전', ''], won: ['적중', 'badge-accent'], lost: ['빗나감', ''] }

// 예측 게임 › 내 기록: 건 픽과 결과
function MyGamePage() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="page"><StateMessage kind="loading">불러오는 중이에요</StateMessage></div>
  if (!user) {
    return (
      <div className="page">
        <h1 className="page-title">내 기록</h1>
        <LoginGate>로그인하면 내 픽과 포인트 기록을 볼 수 있어요</LoginGate>
      </div>
    )
  }
  return <MyGame user={user} />
}

function MyGame({ user }) {
  const { walletVersion } = useAuth()
  const { data, error, loading, reload } = useApi((signal) => api.myGame(signal), [user.email, walletVersion])
  if (loading && !data) return <div className="page"><StateMessage kind="loading">내 기록을 불러오는 중이에요</StateMessage></div>
  if (error) return <div className="page"><StateMessage kind="error" onRetry={reload}>{errorMessage(error)}</StateMessage></div>

  const settled = data.bets.filter((b) => b.status !== 'pending')
  const won = settled.filter((b) => b.status === 'won')
  const choice = (b) => ({ HOME: `${shortName(b.match.home)} 승`, DRAW: '무승부', AWAY: `${shortName(b.match.away)} 승` })[b.choice]

  return (
    <div className="page">
      <h1 className="page-title">{user.nickname} 님의 기록</h1>
      <div className="tiles">
        <div className="tile">
          <p className="tile-label">보유 포인트</p>
          <p className="tile-value">{fmtP(data.balance)}</p>
        </div>
        <div className="tile">
          <p className="tile-label">순위</p>
          <p className="tile-value">
            {data.rank?.toLocaleString() ?? '—'}
            <small>/ {data.participants.toLocaleString()}명</small>
          </p>
        </div>
        <div className="tile">
          <p className="tile-label">적중</p>
          <p className="tile-value">
            {won.length}
            <small>/ {settled.length}경기</small>
          </p>
        </div>
        <div className="tile">
          <p className="tile-label">시즌 특별 예측</p>
          <p className="tile-value">{data.seasonBet ? data.seasonBet.name : '—'}</p>
          {data.seasonBet && <p className="tile-note">{fmtP(data.seasonBet.stake)} · 배당 {data.seasonBet.odds.toFixed(2)}</p>}
        </div>
      </div>
      <section className="panel" aria-label="내 픽">
        <h2 className="panel-title">내 픽</h2>
        {data.bets.length === 0 ? (
          <p className="note">
            아직 건 픽이 없어요 · <Link to="/game">이번 라운드 픽하러 가기</Link>
          </p>
        ) : (
          <div className="table-wrap">
            <table className="tbl">
              <thead>
                <tr>
                  <th>경기</th>
                  <th>킥오프</th>
                  <th>내 픽</th>
                  <th className="num">건 포인트</th>
                  <th className="num">배당</th>
                  <th className="num">맞히면</th>
                  <th>결과</th>
                </tr>
              </thead>
              <tbody>
                {data.bets.map((b) => (
                  <tr key={b.match.id}>
                    <td>
                      <Link to={`/matches/${b.match.id}`}>{shortName(b.match.home)} vs {shortName(b.match.away)}</Link>
                    </td>
                    <td className="muted">{formatShortDateTime(b.match.kickoffAt)}</td>
                    <td className="strong">{choice(b)}</td>
                    <td className="num">{fmtP(b.stake)}</td>
                    <td className="num">{b.odds.toFixed(2)}</td>
                    <td className="num strong">{fmtP(b.payout)}</td>
                    <td><span className={`badge ${STATUS[b.status][1]}`}>{STATUS[b.status][0]}</span></td>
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
