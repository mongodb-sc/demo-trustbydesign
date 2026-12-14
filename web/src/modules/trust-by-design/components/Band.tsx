import type { Band } from '../hooks'

export const BAND_FILL: Record<Band, string> = {
  High: '#00a35c',
  Partial: '#f5b700',
  Low: '#f97316',
  Gap: '#dc2626',
}

const PILL: Record<Band, string> = {
  High: 'bg-emerald-100 text-emerald-800',
  Partial: 'bg-amber-100 text-amber-800',
  Low: 'bg-orange-100 text-orange-800',
  Gap: 'bg-red-100 text-red-800',
}

export const BANDS: Band[] = ['High', 'Partial', 'Low', 'Gap']

export const BAND_RANGE: Record<Band, string> = {
  High: '≥ 80%',
  Partial: '50–79%',
  Low: '20–49%',
  Gap: '< 20%',
}

export function pct(value: number | null | undefined): string {
  return value == null ? '—' : `${Math.round(value)}%`
}

export function bandFor(value: number): Band {
  return value >= 80 ? 'High' : value >= 50 ? 'Partial' : value >= 20 ? 'Low' : 'Gap'
}

export function BandPill({ band }: { band: Band }) {
  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${PILL[band]}`}>{band}</span>
}

export function PctBar({ value, band }: { value: number; band: Band }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-24 overflow-hidden rounded bg-slate-200">
        <div className="h-full" style={{ width: `${value}%`, backgroundColor: BAND_FILL[band] }} />
      </div>
      <span className="w-10 text-right text-sm tabular-nums">{pct(value)}</span>
    </div>
  )
}
