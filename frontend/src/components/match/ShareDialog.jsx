import { useEffect, useRef, useState } from 'react'
import { predictionPercents } from '../../lib/prob.js'
import { formatShortDateTime } from '../../lib/time.js'
import Icon from '../common/Icon.jsx'
import { readFeatures, xgText } from '../../lib/features.js'
import { copyText, selectAll } from '../../lib/clipboard.js'
import { BRAND_LOGO } from '../../config/images.js'
import BrandLogo from '../common/BrandLogo.jsx'
import styles from './ShareDialog.module.css'

// 예측 공유 (시안 ShareCard 1200×630). 링크 복사 · 이미지 저장(캔버스로 직접 그림) · 기기 공유
function ShareDialog({ match: m, onClose }) {
  const [msg, setMsg] = useState(null)
  const [showUrl, setShowUrl] = useState(false) // 복사가 안 되면 링크를 보여 주고 선택해 둔다
  const urlRef = useRef(null)
  const logoRef = useRef(null) // 공유 이미지에 그릴 로고 (Promise<Image|null>)
  const pct = predictionPercents(m.prediction)
  const f = readFeatures(m.prediction?.features) // 예상 득점이 없는 모델(elo)이면 VS
  const url = `${window.location.origin}/matches/${m.id}`

  // 로고는 대화상자가 열릴 때 미리 불러 둔다. 같은 출처(/brand)라 캔버스가 오염되지 않아 toDataURL이 된다
  useEffect(() => {
    const img = new Image()
    img.src = BRAND_LOGO.src
    logoRef.current = img.decode().then(() => img, () => null)
  }, [])

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const copy = async () => {
    if (await copyText(url)) {
      setShowUrl(false)
      setMsg('링크를 복사했습니다')
      return
    }
    setShowUrl(true)
    setMsg('자동 복사가 되지 않았습니다. 아래 링크를 길게 눌러 복사해 주세요 (PC는 Ctrl+C)')
  }

  // 링크 칸이 처음 보일 때 전체 선택
  useEffect(() => {
    if (showUrl) selectAll(urlRef.current)
  }, [showUrl])

  const save = async () => {
    const logo = await logoRef.current // 못 불러오면 null → 글자 로고로 그린다
    const canvas = drawCard(m, pct, f, window.location.host, logo)
    const a = document.createElement('a')
    a.href = canvas.toDataURL('image/png')
    a.download = `eplplus-${m.home.tla}-${m.away.tla}.png`.toLowerCase()
    a.click()
    setMsg('이미지를 저장했습니다')
  }

  const share = async () => {
    try {
      await navigator.share({ title: `${m.home.nameKo} vs ${m.away.nameKo} 승무패 예측`, url })
    } catch {
      /* 사용자가 닫음 */
    }
  }

  return (
    <div className={styles.backdrop} onClick={onClose}>
      <div className={styles.dialog} role="dialog" aria-modal="true" aria-labelledby="share-title" onClick={(e) => e.stopPropagation()}>
        <div className={styles.head}>
          <h2 id="share-title" className="panel-title">예측 공유하기</h2>
          <button type="button" className={styles.close} onClick={onClose} aria-label="닫기">
            <Icon name="close" size={18} />
          </button>
        </div>
        <div className={styles.card} aria-label="공유 이미지 미리보기">
          <div className={styles.cardTop}>
            <BrandLogo height={26} className={styles.brand} />
            <span>프리미어리그 · {formatShortDateTime(m.kickoffAt)}</span>
          </div>
          <div className={styles.cardTeams}>
            <strong>{m.home.nameKo}</strong>
            <span className={styles.cardXg}>
              <small>예상 득점</small>
              {xgText(f) ?? 'VS'}
            </span>
            <strong>{m.away.nameKo}</strong>
          </div>
          <div className={styles.cardBar} aria-hidden="true">
            <span className={styles.h} style={{ width: `${pct[0]}%` }} />
            <span className={styles.d} style={{ width: `${pct[1]}%` }} />
            <span className={styles.a} style={{ width: `${pct[2]}%` }} />
          </div>
          <div className={styles.cardPcts}>
            <span>{m.home.nameKo} 승 <b>{pct[0]}%</b></span>
            <span>무 <b>{pct[1]}%</b></span>
            <span>{m.away.nameKo} 승 <b>{pct[2]}%</b></span>
          </div>
          <p className={styles.cardNote}>xG·Elo 기반 참고용 확률 · {window.location.host}</p>
        </div>
        <div className={styles.actions}>
          <button type="button" className="btn" onClick={copy}>링크 복사</button>
          <button type="button" className="btn" onClick={save}>이미지 저장</button>
          {typeof navigator.share === 'function' && (
            <button type="button" className="btn btn-primary" onClick={share}>공유</button>
          )}
        </div>
        {showUrl && (
          <input ref={urlRef} className={styles.url} type="text" readOnly value={url} aria-label="공유 링크" onFocus={(e) => e.target.select()} onClick={(e) => e.target.select()} />
        )}
        {msg && <p className={styles.msg} role="status">{msg}</p>}
      </div>
    </div>
  )
}

// 1200×630 PNG. 색은 tokens.css 변수에서 읽는다
function drawCard(m, pct, f, host, logo) {
  const css = getComputedStyle(document.documentElement)
  const v = (name) => css.getPropertyValue(name).trim()
  const font = v('--font-body')
  const c = document.createElement('canvas')
  c.width = 1200
  c.height = 630
  const g = c.getContext('2d')
  g.fillStyle = v('--bg')
  g.fillRect(0, 0, 1200, 630)
  g.textBaseline = 'middle'
  if (logo) {
    // 로고 이미지 높이 52 (폭 216): 예전 36px 글자 로고와 같은 줄(가운데 y=74)
    const h = 52
    g.drawImage(logo, 64, 74 - h / 2, Math.round(h * BRAND_LOGO.ratio), h)
  } else {
    g.fillStyle = v('--text')
    g.font = `700 36px ${v('--font-logo')}`
    g.fillText('EPL', 64, 74)
    g.fillStyle = v('--accent')
    g.fillText('PLUS', 64 + g.measureText('EPL').width, 74)
  }
  g.fillStyle = v('--text-2')
  g.font = `400 26px ${font}`
  g.textAlign = 'right'
  g.fillText(`프리미어리그 · ${formatShortDateTime(m.kickoffAt)}`, 1136, 74)
  g.textAlign = 'left'
  g.fillStyle = v('--text')
  // 팀 이름은 가운데 예상 득점과 겹치지 않게 360px 안에 맞춰 글자 크기를 줄인다
  const fit = (text) => {
    let size = 56
    do {
      g.font = `800 ${size}px ${font}`
      size -= 2
    } while (g.measureText(text).width > 360 && size > 24)
  }
  fit(m.home.nameKo)
  g.fillText(m.home.nameKo, 64, 264)
  g.textAlign = 'right'
  fit(m.away.nameKo)
  g.fillText(m.away.nameKo, 1136, 264)
  g.textAlign = 'center'
  g.fillStyle = v('--text-3')
  g.font = `400 24px ${font}`
  g.fillText('예상 득점', 600, 226)
  g.fillStyle = v('--text')
  g.font = `800 64px ${font}`
  g.fillText(xgText(f) ?? 'VS', 600, 286)
  let x = 64
  const W = 1072
  ;[v('--prob-home'), v('--prob-draw'), v('--prob-away')].forEach((col, i) => {
    const w = (W - 8) * (pct[i] / 100)
    g.fillStyle = col
    g.beginPath()
    g.roundRect(x, 436, w, 20, 10)
    g.fill()
    x += w + 4
  })
  g.font = `400 28px ${font}`
  const labels = [`${m.home.nameKo} 승 ${pct[0]}%`, `무 ${pct[1]}%`, `${m.away.nameKo} 승 ${pct[2]}%`]
  g.fillStyle = v('--text')
  g.textAlign = 'left'
  g.fillText(labels[0], 64, 508)
  g.textAlign = 'center'
  g.fillText(labels[1], 600, 508)
  g.textAlign = 'right'
  g.fillText(labels[2], 1136, 508)
  g.textAlign = 'left'
  g.fillStyle = v('--text-muted')
  g.font = `400 22px ${font}`
  g.fillText(`xG·Elo 기반 참고용 확률 · ${host}`, 64, 566)
  return c
}

export default ShareDialog
