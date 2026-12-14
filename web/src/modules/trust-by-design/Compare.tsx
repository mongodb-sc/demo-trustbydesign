import { BAND_FILL, BANDS, BAND_RANGE, pct } from './components/Band'
import { Heatmap, sharedGaps } from './components/Heatmap'
import { ShowQueryButton } from './components/ShowQuery'
import { useTrust } from './context'
import { post, useCompare, type CompareRow } from './hooks'

const card = 'rounded-lg border border-slate-200 bg-white p-4'

export function Compare() {
  const { orgs, openControl } = useTrust()
  const compare = useCompare()
  const rows = compare.data?.results ?? []
  const columns = orgs.filter((o) => rows.some((r) => r.cells.some((c) => c.org_id === o.org_id)))
  const shared = sharedGaps(rows, columns.length)

  return (
    <div className="space-y-4">
      <section className={`${card} flex flex-wrap items-center gap-6`}>
        {columns.map((o) => (
          <div key={o.org_id}>
            <div className="text-xs text-slate-500">{o.org_name}</div>
            <div className="text-2xl font-bold tabular-nums">{pct(o.latest_pct)}</div>
          </div>
        ))}
        <ul className="flex gap-3 text-xs" aria-label="Legend">
          {BANDS.map((b) => (
            <li key={b} className="flex items-center gap-1">
              <span className="inline-block h-3 w-3 rounded-sm" style={{ backgroundColor: BAND_FILL[b] }} />
              {b} {BAND_RANGE[b]}
            </li>
          ))}
        </ul>
        <div className="ml-auto">
          <ShowQueryButton
            title="Latest run per organization ($group + pivot)"
            data={compare.data}
            fetchExplain={() => post<CompareRow>('/compare', { explain: true })}
          />
        </div>
      </section>

      {shared.length > 0 && (
        <section className="rounded-lg border border-red-200 bg-red-50 p-4" aria-label="Shared gaps">
          <h3 className="font-semibold text-red-900">Gaps shared by every organization</h3>
          <p className="text-sm text-red-900">
            {shared.map((r) => `${r.control_id} ${r.title}`).join(' · ')}
          </p>
        </section>
      )}

      <section className={card}>
        {compare.isSuccess && rows.length === 0 ? (
          <p className="text-center text-slate-600">Run an assessment for at least one organization to compare.</p>
        ) : (
          <Heatmap rows={rows} orgs={columns} onSelect={openControl} />
        )}
      </section>
    </div>
  )
}
