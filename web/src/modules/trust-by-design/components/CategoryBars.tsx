import { scaleBand, scaleLinear } from 'd3'
import type { CategoryRow } from '../hooks'
import { BAND_FILL, bandFor, pct } from './Band'

const LABEL_W = 230
const BAR_W = 300
const ROW_H = 26

interface Props {
  rows: CategoryRow[]
  selected: string | null
  onSelect: (category: string | null) => void
}

export function CategoryBars({ rows, selected, onSelect }: Props) {
  const height = rows.length * ROW_H
  const y = scaleBand<string>()
    .domain(rows.map((r) => r.category))
    .range([0, height])
    .padding(0.25)
  const x = scaleLinear().domain([0, 100]).range([0, BAR_W])
  return (
    <svg viewBox={`0 0 ${LABEL_W + BAR_W + 50} ${height}`} className="w-full max-w-2xl" role="list" aria-label="Categories">
      {rows.map((r) => {
        const top = y(r.category) ?? 0
        const active = selected === r.category
        return (
          <g
            key={r.category}
            role="listitem"
            aria-label={`${r.category} ${pct(r.pct)}`}
            aria-current={active}
            className="cursor-pointer"
            opacity={selected && !active ? 0.4 : 1}
            onClick={() => onSelect(active ? null : r.category)}
          >
            <text x={LABEL_W - 8} y={top + y.bandwidth() / 2} dy="0.35em" textAnchor="end" className="text-[12px]">
              {r.category}
            </text>
            <rect x={LABEL_W} y={top} width={BAR_W} height={y.bandwidth()} rx={3} fill="#f1f5f9" />
            <rect x={LABEL_W} y={top} width={x(r.pct)} height={y.bandwidth()} rx={3} fill={BAND_FILL[bandFor(r.pct)]} />
            <text x={LABEL_W + BAR_W + 6} y={top + y.bandwidth() / 2} dy="0.35em" className="text-[12px] tabular-nums">
              {pct(r.pct)}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
