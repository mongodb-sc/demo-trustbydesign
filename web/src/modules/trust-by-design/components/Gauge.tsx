import { arc } from 'd3'
import { BAND_FILL, bandFor, pct } from './Band'

const R = 80
const background = arc()({ innerRadius: R - 18, outerRadius: R, startAngle: -Math.PI / 2, endAngle: Math.PI / 2 })

export function Gauge({ value, delta }: { value: number; delta: number | null }) {
  const fill = arc()({
    innerRadius: R - 18,
    outerRadius: R,
    startAngle: -Math.PI / 2,
    endAngle: -Math.PI / 2 + (Math.PI * Math.min(100, Math.max(0, value))) / 100,
  })
  return (
    <figure className="flex flex-col items-center" aria-label={`Readiness ${pct(value)}`}>
      <svg viewBox={`${-R} ${-R} ${2 * R} ${R + 4}`} className="w-48">
        <path d={background ?? ''} fill="#e2e8f0" />
        <path d={fill ?? ''} fill={BAND_FILL[bandFor(value)]} />
        <text y={-8} textAnchor="middle" className="fill-slate-900 text-[26px] font-bold">
          {pct(value)}
        </text>
      </svg>
      <figcaption className="text-sm text-slate-600">
        Overall readiness
        {delta != null && delta !== 0 && (
          <span className={`ml-2 font-semibold ${delta > 0 ? 'text-emerald-700' : 'text-red-700'}`}>
            {delta > 0 ? '▲' : '▼'} {Math.abs(delta).toFixed(1)} pts
          </span>
        )}
      </figcaption>
    </figure>
  )
}
