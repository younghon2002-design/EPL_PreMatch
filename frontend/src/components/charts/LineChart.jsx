import { useWidth } from '../../hooks/useWidth.js'
import styles from './Charts.module.css'

// 간단한 꺾은선 (SVG). series: [{name, color(CSS 변수), values: number[], icon?, legend?}], xLabels: 첫·끝만 표시
// icon·legend가 있으면 범례에 이름 대신 아이콘(예: 엠블럼)+짧은 글을 보여 주고, 이름은 화면 낭독기용으로 남긴다
// 그림 아래 sr-only 표로 같은 값을 읽을 수 있게 한다
function LineChart({ series, xLabels = [], yTicks, height = 240, format = (v) => v, label }) {
  const [ref, W] = useWidth(640)
  const H = height
  const pad = { l: 44, r: 12, t: 12, b: 26 }
  const all = series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined)
  const ticks = yTicks ?? niceTicks(Math.min(...all), Math.max(...all))
  const lo = Math.min(ticks[0], ...all)
  const hi = Math.max(ticks.at(-1), ...all)
  const n = Math.max(...series.map((s) => s.values.length))
  const x = (i) => pad.l + (n <= 1 ? 0 : (i / (n - 1)) * (W - pad.l - pad.r))
  const y = (v) => pad.t + (1 - (v - lo) / (hi - lo || 1)) * (H - pad.t - pad.b)

  return (
    <figure className={styles.figure} ref={ref}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label={label}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className={styles.grid} />
            <text x={pad.l - 8} y={y(t) + 4} className={styles.tick} textAnchor="end">
              {format(t)}
            </text>
          </g>
        ))}
        {xLabels.length > 0 && (
          <>
            <text x={x(0)} y={H - 6} className={styles.tick}>{xLabels[0]}</text>
            <text x={x(n - 1)} y={H - 6} className={styles.tick} textAnchor="end">{xLabels.at(-1)}</text>
          </>
        )}
        {series.map((s) => (
          <polyline
            key={s.name}
            fill="none"
            stroke={s.color}
            strokeWidth="2.5"
            strokeLinejoin="round"
            strokeLinecap="round"
            points={s.values.map((v, i) => (v === null || v === undefined ? null : `${x(i)},${y(v)}`)).filter(Boolean).join(' ')}
          />
        ))}
      </svg>
      <figcaption className={styles.legend}>
        {series.map((s) => (
          <span key={s.name} className={s.icon ? styles.legendIcon : undefined} title={s.icon ? s.name : undefined}>
            <i style={{ background: s.color }} aria-hidden="true" />
            {s.icon ? (
              <>
                {s.icon}
                <span className="sr-only">{s.name}</span>
                {s.legend}
              </>
            ) : (
              ` ${s.name}`
            )}
          </span>
        ))}
      </figcaption>
      <div className="sr-only">
      <table>
        <tbody>
          {series.map((s) => (
            <tr key={s.name}>
              <th>{s.name}</th>
              {s.values.map((v, i) => (
                <td key={i}>{v === null || v === undefined ? '-' : format(v)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </figure>
  )
}

function niceTicks(min, max, count = 4) {
  if (!isFinite(min) || !isFinite(max)) return [0, 1]
  if (min === max) return [min - 1, min, min + 1]
  const span = max - min
  const step0 = span / count
  const mag = 10 ** Math.floor(Math.log10(step0))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? mag * 10
  const start = Math.floor(min / step) * step
  const out = []
  for (let v = start; v <= max + step * 0.5; v += step) out.push(Math.round(v * 1e6) / 1e6)
  return out
}

export default LineChart
