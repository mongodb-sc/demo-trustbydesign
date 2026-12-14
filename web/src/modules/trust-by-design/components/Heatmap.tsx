import { scaleBand } from 'd3'
import type { CompareRow } from '../hooks'
import { BAND_FILL, pct } from './Band'

const LABEL_W = 330
const CELL_W = 190
const ROW_H = 24
const HEADER_H = 30
const CATEGORY_H = 26

export interface OrgColumn {
  org_id: string
  org_name: string
}

interface Props {
  rows: CompareRow[]
  orgs: OrgColumn[]
  onSelect: (org: string, control: string) => void
}

type Line = { kind: 'category'; label: string } | { kind: 'control'; row: CompareRow }

export function Heatmap({ rows, orgs, onSelect }: Props) {
  const lines: Line[] = []
  let lastCategory: string | null = null
  for (const row of rows) {
    if (row.category !== lastCategory) {
      lines.push({ kind: 'category', label: row.category })
      lastCategory = row.category
    }
    lines.push({ kind: 'control', row })
  }
  const x = scaleBand<string>()
    .domain(orgs.map((o) => o.org_id))
    .range([LABEL_W, LABEL_W + orgs.length * CELL_W])
    .padding(0.06)
  let y = HEADER_H
  const height = HEADER_H + lines.reduce((h, l) => h + (l.kind === 'category' ? CATEGORY_H : ROW_H), 0)
  const width = LABEL_W + orgs.length * CELL_W

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full max-w-4xl" aria-label="Compliance heatmap">
      {orgs.map((o) => (
        <text
          key={o.org_id}
          x={(x(o.org_id) ?? 0) + x.bandwidth() / 2}
          y={HEADER_H - 10}
          textAnchor="middle"
          className="text-[11px] font-semibold"
        >
          {o.org_name}
        </text>
      ))}
      {lines.map((line) => {
        const top = y
        if (line.kind === 'category') {
          y += CATEGORY_H
          return (
            <text key={`cat-${line.label}`} x={0} y={top + 18} className="fill-slate-500 text-[11px] font-semibold uppercase">
              {line.label}
            </text>
          )
        }
        y += ROW_H
        const r = line.row
        return (
          <g key={r.control_id}>
            <text x={0} y={top + ROW_H / 2} dy="0.35em" className="text-[12px]">
              <tspan className="font-mono">{r.control_id}</tspan> {r.title}
            </text>
            {orgs.map((o) => {
              const cell = r.cells.find((c) => c.org_id === o.org_id)
              const cx = x(o.org_id) ?? 0
              if (!cell) {
                return <rect key={o.org_id} x={cx} y={top + 2} width={x.bandwidth()} height={ROW_H - 4} fill="#f8fafc" />
              }
              return (
                <g
                  key={o.org_id}
                  role="button"
                  aria-label={`${o.org_name} ${r.control_id} ${cell.band} ${pct(cell.pct)}`}
                  data-band={cell.band}
                  className="cursor-pointer"
                  onClick={() => onSelect(o.org_id, r.control_id)}
                >
                  <title>{`${o.org_name} · ${r.control_id} ${r.title}: ${cell.band} (${pct(cell.pct)})`}</title>
                  <rect x={cx} y={top + 2} width={x.bandwidth()} height={ROW_H - 4} rx={3} fill={BAND_FILL[cell.band]} />
                  <text
                    x={cx + x.bandwidth() / 2}
                    y={top + ROW_H / 2}
                    dy="0.35em"
                    textAnchor="middle"
                    className="fill-white text-[11px] font-semibold"
                  >
                    {pct(cell.pct)}
                  </text>
                </g>
              )
            })}
          </g>
        )
      })}
    </svg>
  )
}

/** Controls where every organization's latest result is a Gap. */
export function sharedGaps(rows: CompareRow[], orgCount: number): CompareRow[] {
  return rows.filter((r) => orgCount > 1 && r.cells.length === orgCount && r.cells.every((c) => c.band === 'Gap'))
}
