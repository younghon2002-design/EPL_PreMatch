import { useMemo } from 'react'
import { api } from '../api/endpoints.js'
import { useApi } from './useApi.js'
import { currentRound, groupByMatchday, lastFinishedRound, latestPredictedAt } from '../lib/rounds.js'

/** 경기 목록 + 라운드 묶음 + 지금 라운드 (여러 화면이 같이 쓴다. 응답은 client 캐시로 한 번만 받는다) */
export function useSeason() {
  const res = useApi((signal) => api.matches({}, signal), [])
  const derived = useMemo(() => {
    const items = res.data?.items ?? []
    const rounds = groupByMatchday(items)
    return { items, rounds, current: currentRound(rounds), lastFinished: lastFinishedRound(rounds), predictedAt: latestPredictedAt(items) }
  }, [res.data])
  return { ...res, ...derived }
}
