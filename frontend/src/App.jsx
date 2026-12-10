import { Navigate, Route, Routes } from 'react-router-dom'
import AppLayout from './components/layout/AppLayout.jsx'
import AdminLayout from './components/layout/AdminLayout.jsx'
import HomePage from './pages/HomePage.jsx'
import NewsPage from './pages/NewsPage.jsx'
import ResultsPage from './pages/ResultsPage.jsx'
import StandingsPage from './pages/StandingsPage.jsx'
import SimulationPage from './pages/SimulationPage.jsx'
import MatchDetailPage from './pages/MatchDetailPage.jsx'
import TeamsPage from './pages/TeamsPage.jsx'
import MatchupPage from './pages/MatchupPage.jsx'
import TeamPage from './pages/TeamPage.jsx'
import TeamStatsPage from './pages/TeamStatsPage.jsx'
import PlayerPage from './pages/PlayerPage.jsx'
import PlayersPage from './pages/PlayersPage.jsx'
import BestXiPage from './pages/BestXiPage.jsx'
import GamePage from './pages/game/GamePage.jsx'
import SeasonPickPage from './pages/game/SeasonPickPage.jsx'
import RankingPage from './pages/game/RankingPage.jsx'
import RulesPage from './pages/game/RulesPage.jsx'
import MyGamePage from './pages/game/MyGamePage.jsx'
import ModelPage from './pages/ModelPage.jsx'
import AboutPage from './pages/AboutPage.jsx'
import LegalPage from './pages/LegalPage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import SignupPage from './pages/SignupPage.jsx'
import ShopPage from './pages/ShopPage.jsx'
import MePage from './pages/MePage.jsx'
import AlertsPage from './pages/AlertsPage.jsx'
import AdminPage from './pages/AdminPage.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'

// 주소 구조. /api 밖의 주소는 Spring Boot가 index.html로 넘기므로 새로고침해도 이 라우터가 받는다 (PLAN 11절)
function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        {/* 리그 */}
        <Route index element={<HomePage />} />
        <Route path="best-xi" element={<BestXiPage />} /> {/* 12-09 팀 탭에서 리그 탭으로 옮김 (주소 그대로) */}
        <Route path="news" element={<NewsPage />} />
        {/* 일정 탭은 홈으로 합침 (11-29). 예전 주소·즐겨찾기는 홈 시즌 일정으로 */}
        <Route path="fixtures" element={<Navigate to="/#schedule" replace />} />
        <Route path="results" element={<ResultsPage />} /> {/* 결과 탭은 홈 일정으로 합침 (12-09) */}
        <Route path="standings" element={<StandingsPage />} />
        <Route path="simulation" element={<SimulationPage />} />
        <Route path="matches/:id" element={<MatchDetailPage />} />
        {/* 팀 */}
        <Route path="teams" element={<TeamsPage />} />
        <Route path="matchup" element={<MatchupPage />} />
        <Route path="teams/:id" element={<TeamPage />} />
        <Route path="teams/:id/stats" element={<TeamStatsPage />} />
        <Route path="players" element={<PlayersPage />} />
        <Route path="players/:id" element={<PlayerPage />} />
        {/* 예측 게임 */}
        <Route path="game" element={<GamePage />} />
        <Route path="game/season" element={<SeasonPickPage />} />
        <Route path="game/ranking" element={<RankingPage />} />
        <Route path="game/rules" element={<RulesPage />} />
        <Route path="game/me" element={<MyGamePage />} />
        <Route path="shop" element={<ShopPage />} />
        {/* 모델 */}
        <Route path="model" element={<ModelPage />} />
        <Route path="model/about" element={<AboutPage />} /> {/* 모델 화면의 작동 원리 보기로 넘김 (12-10) */}
        <Route path="legal" element={<LegalPage />} />
        {/* 계정 */}
        <Route path="login" element={<LoginPage />} />
        <Route path="signup" element={<SignupPage />} />
        <Route path="me" element={<MePage />} />
        <Route path="alerts" element={<AlertsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
      <Route element={<AdminLayout />}>
        <Route path="admin" element={<AdminPage />} />
      </Route>
    </Routes>
  )
}

export default App
