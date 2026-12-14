import { useState } from 'react'
import { ShowQueryButton } from './components/ShowQuery'
import { post, useMaster, type MasterControl } from './hooks'

export function MasterSet() {
  const master = useMaster()
  const [open, setOpen] = useState<string | null>(null)
  const controls = master.data?.results ?? []
  const categories = [...new Set(controls.map((c) => c.category))]
  const requirements = controls.reduce((n, c) => n + c.requirements.length, 0)

  return (
    <div className="space-y-4">
      <section className="flex items-center gap-4 rounded-lg border border-slate-200 bg-white p-4">
        <p className="text-sm text-slate-700">
          <strong>{controls.length}</strong> master controls in <strong>{categories.length}</strong> categories, split into{' '}
          <strong>{requirements}</strong> requirements (one per “must”). A control’s score is the share of its requirements
          met (met 1, partial ½, missing 0); the overall score weights High-criticality controls ×2.
        </p>
        <ShowQueryButton
          title="Master set ($lookup requirements)"
          data={master.data}
          fetchExplain={() => post<MasterControl>('/master', { explain: true })}
        />
      </section>
      {categories.map((cat) => (
        <section key={cat} className="rounded-lg border border-slate-200 bg-white p-4">
          <h3 className="mb-2 font-semibold">{cat}</h3>
          <ul className="divide-y divide-slate-100">
            {controls
              .filter((c) => c.category === cat)
              .map((c) => (
                <li key={c.control_id} className="py-1.5">
                  <button
                    type="button"
                    aria-expanded={open === c.control_id}
                    className="flex w-full items-center gap-2 text-left text-sm"
                    onClick={() => setOpen(open === c.control_id ? null : c.control_id)}
                  >
                    <span className="font-mono text-xs">{c.control_id}</span>
                    <span className="flex-1">{c.title}</span>
                    <span className={`text-xs ${c.criticality === 'High' ? 'font-semibold' : 'text-slate-500'}`}>
                      {c.criticality}
                    </span>
                    <span className="text-xs text-slate-500">{c.requirements.length} reqs</span>
                  </button>
                  {open === c.control_id && (
                    <div className="mt-2 space-y-2 pl-14 text-sm">
                      <p className="text-slate-600">{c.statement}</p>
                      <ol className="space-y-1">
                        {c.requirements.map((r) => (
                          <li key={r.req_id}>
                            <span className="mr-2 font-mono text-xs text-slate-500">{r.req_id}</span>
                            {r.text}
                          </li>
                        ))}
                      </ol>
                    </div>
                  )}
                </li>
              ))}
          </ul>
        </section>
      ))}
    </div>
  )
}
