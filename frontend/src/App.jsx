import { Route, Routes } from 'react-router-dom'
import AppLayout from './components/layout/AppLayout.jsx'
import HomePage from './pages/HomePage.jsx'
import MatchDetailPage from './pages/MatchDetailPage.jsx'
import StandingsPage from './pages/StandingsPage.jsx'
import TeamsPage from './pages/TeamsPage.jsx'
import TeamPage from './pages/TeamPage.jsx'
import PlayerPage from './pages/PlayerPage.jsx'
import NewsPage from './pages/NewsPage.jsx'
import ModelPage from './pages/ModelPage.jsx'
import NotFoundPage from './pages/NotFoundPage.jsx'

// 주소 구조. /api 밖의 주소는 Spring Boot가 index.html로 넘기므로 새로고침해도 이 라우터가 받는다 (PLAN 11절)
function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<HomePage />} />
        <Route path="standings" element={<StandingsPage />} />
        <Route path="matches/:id" element={<MatchDetailPage />} />
        <Route path="teams" element={<TeamsPage />} />
        <Route path="teams/:id" element={<TeamPage />} />
        <Route path="players/:id" element={<PlayerPage />} />
        <Route path="news" element={<NewsPage />} />
        <Route path="model" element={<ModelPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
