import { useState } from 'react'
import { BAND_FILL, BAND_RANGE, BANDS, BandPill, PctBar, pct } from './components/Band'
import { CategoryBars } from './components/CategoryBars'
import { Gauge } from './components/Gauge'
import { ShowQueryButton } from './components/ShowQuery'
import { useTrust } from './context'
import { post, useHistory, useSummary, type Job, type RunInfo, type Summary } from './hooks'

const card = 'rounded-lg border border-slate-200 bg-white p-4'

export function Dashboard() {
  const { org, orgs, job, runAssessment, openControl } = useTrust()
  const summary = useSummary(org)
  const history = useHistory(org)
  const [category, setCategory] = useState<string | null>(null)
  const orgName = orgs.find((o) => o.org_id === org)?.org_name ?? org
  const data = summary.data?.results[0]
  const run = data?.run ?? null
  const running = !!job && job.org === org && job.status === 'running'
  const done = (history.data?.results ?? []).filter((r) => r.status === 'done' && r.overall_pct != null)
  const delta = done.length > 1 ? (done[0].overall_pct ?? 0) - (done[1].overall_pct ?? 0) : null

  if (!org) return <p className="text-slate-500">Loading organizations…</p>

  return (
    <div className="space-y-4">
      <section className={`${card} flex flex-wrap items-center gap-4`}>
        <div>
          <h2 className="text-lg font-semibold">{orgName}</h2>
          {run ? <RunMeta run={run} /> : <p className="text-sm text-slate-500">Not assessed yet</p>}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <ShowQueryButton
            title="Dashboard rollup ($facet)"
            data={summary.data}
            fetchExplain={() => post<Summary>('/summary', { org_id: org, explain: true })}
          />
          <button
            type="button"
            disabled={running}
            onClick={() => runAssessment(org)}
            className="bg-mdb-forest rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {running ? 'Assessing…' : run ? 'Re-run assessment' : 'Run assessment'}
          </button>
        </div>
        {job && job.org === org && job.status !== 'done' && <JobPanel job={job} />}
      </section>

      {!run && !running && summary.isSuccess && (
        <section className={`${card} text-center`}>
          <p className="font-medium">No assessment for {orgName} yet.</p>
          <p className="mt-1 text-sm text-slate-600">
            Run an assessment to score its policy documents against the 50 master controls.
          </p>
        </section>
      )}

      {run && data && (
        <>
          <div className="grid gap-4 lg:grid-cols-3">
            <section className={card}>
              <Gauge value={run.overall_pct ?? 0} delta={delta} />
              <ul className="mt-4 grid grid-cols-4 gap-2" aria-label="Bands">
                {BANDS.map((b) => (
                  <li key={b} className="rounded border border-slate-200 p-2 text-center" aria-label={`${b} ${run.band_counts[b] ?? 0}`}>
                    <div className="text-2xl font-bold tabular-nums" style={{ color: BAND_FILL[b] }}>
                      {run.band_counts[b] ?? 0}
                    </div>
                    <div className="text-xs font-semibold">{b}</div>
                    <div className="text-[10px] text-slate-500">{BAND_RANGE[b]}</div>
                  </li>
                ))}
              </ul>
            </section>
            <section className={`${card} lg:col-span-2`}>
              <h3 className="mb-2 font-semibold">
                By category {category && <span className="text-sm font-normal text-slate-500">· filtering: {category}</span>}
              </h3>
              <CategoryBars rows={data.categories} selected={category} onSelect={setCategory} />
            </section>
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <section className={`${card} lg:col-span-2`}>
              <ControlsTable
                rows={data.controls.filter((c) => !category || c.category === category)}
                onOpen={(id) => openControl(org, id)}
              />
            </section>
            <section className={`${card} space-y-4`}>
              <div>
                <h3 className="mb-2 font-semibold">Top high-criticality gaps</h3>
                <ol className="space-y-1 text-sm">
                  {data.top_gaps.map((g) => (
                    <li key={g.control_id}>
                      <button type="button" className="flex w-full items-center gap-2 text-left hover:underline" onClick={() => openControl(org, g.control_id)}>
                        <span className="font-mono text-xs">{g.control_id}</span>
                        <span className="flex-1">{g.title}</span>
                        <BandPill band={g.band} />
                        <span className="w-9 text-right tabular-nums">{pct(g.pct)}</span>
                      </button>
                    </li>
                  ))}
                  {data.top_gaps.length === 0 && <li className="text-slate-500">None — every high-criticality control is ≥ 80%.</li>}
                </ol>
              </div>
              <div>
                <h3 className="mb-2 font-semibold">Assessment history</h3>
                <ol className="space-y-1 text-sm">
                  {(history.data?.results ?? []).slice(0, 6).map((r) => (
                    <li key={r.id} className="flex justify-between gap-2">
                      <span className="text-slate-600">{new Date(r.run_at).toLocaleString()}</span>
                      <span className={r.status === 'failed' ? 'text-red-600' : 'tabular-nums'}>
                        {r.status === 'done' ? pct(r.overall_pct) : r.status}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  )
}

function RunMeta({ run }: { run: RunInfo }) {
  return (
    <p className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
      Last assessed {new Date(run.run_at).toLocaleString()} · {run.doc_ids.length} documents ·
      {run.mode === 'llm' ? (
        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">LLM judge · {run.model}</span>
      ) : (
        <span className="rounded bg-amber-100 px-1.5 py-0.5 text-xs text-amber-900" title="Configure an LLM on Setup">
          Rerank only — configure an LLM on Setup for requirement-level reasoning
        </span>
      )}
    </p>
  )
}

function JobPanel({ job }: { job: Job }) {
  return (
    <div className="w-full space-y-2" aria-label="Assessment progress">
      <div className="h-2 overflow-hidden rounded bg-slate-200">
        <div className={`h-full transition-all ${job.status === 'error' ? 'bg-red-500' : 'bg-mdb-green'}`} style={{ width: `${job.progress}%` }} />
      </div>
      <ul className="grid gap-x-6 gap-y-0.5 text-xs sm:grid-cols-2">
        {job.steps.map((s) => (
          <li key={s.id} className="flex justify-between gap-2">
            <span>{s.label}</span>
            <span className={s.status === 'error' ? 'text-red-600' : 'text-slate-500'}>
              {s.status === 'done' ? '✓ ' : ''}
              {s.detail || s.status}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function ControlsTable({ rows, onOpen }: { rows: Summary['controls']; onOpen: (id: string) => void }) {
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-xs text-slate-500 uppercase">
        <tr>
          <th className="py-1">Control</th>
          <th>Criticality</th>
          <th title="Requirements met / partial / missing">Reqs</th>
          <th>Score</th>
          <th>Band</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.control_id} className="cursor-pointer border-t border-slate-100 hover:bg-slate-50" onClick={() => onOpen(c.control_id)}>
            <td className="py-1.5">
              <span className="mr-2 font-mono text-xs">{c.control_id}</span>
              {c.title}
            </td>
            <td className={c.criticality === 'High' ? 'font-medium' : 'text-slate-500'}>{c.criticality}</td>
            <td className="text-xs whitespace-nowrap tabular-nums">
              <span className="text-emerald-700">{c.met}✓</span> <span className="text-amber-700">{c.partial}◐</span>{' '}
              <span className="text-red-700">{c.missing}✗</span>
            </td>
            <td>
              <PctBar value={c.pct} band={c.band} />
            </td>
            <td>
              <BandPill band={c.band} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
