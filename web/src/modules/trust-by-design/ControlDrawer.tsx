import { useState } from 'react'
import { BandPill, pct } from './components/Band'
import { Highlight } from './components/Highlight'
import { LiveQueryButton, ShowQueryButton } from './components/ShowQuery'
import {
  post,
  useControl,
  useDocuments,
  useEvidence,
  type ControlResult,
  type Evidence,
  type EvidenceHit,
  type RequirementResult,
} from './hooks'

const VERDICT = {
  met: { icon: '✓', label: 'Met', cls: 'bg-emerald-100 text-emerald-800' },
  partial: { icon: '◐', label: 'Partial', cls: 'bg-amber-100 text-amber-800' },
  missing: { icon: '✗', label: 'Missing', cls: 'bg-red-100 text-red-800' },
} as const

interface Props {
  org: string
  controlId: string
  onClose: () => void
}

export function ControlDrawer({ org, controlId, onClose }: Props) {
  const control = useControl(org, controlId)
  const docs = useDocuments(org)
  const [docId, setDocId] = useState<string | null>(null)
  const c = control.data?.results[0]

  return (
    <aside
      role="dialog"
      aria-label={`${controlId} details`}
      className="fixed inset-y-0 right-0 z-30 flex w-[46rem] max-w-full flex-col border-l border-slate-200 bg-white shadow-2xl"
    >
      <header className="flex items-start gap-3 border-b border-slate-200 px-5 py-3">
        <div className="flex-1">
          <p className="font-mono text-xs text-slate-500">
            {controlId} · {c?.category}
          </p>
          <h2 className="text-lg font-semibold">{c?.title ?? 'Loading…'}</h2>
        </div>
        {c && (
          <div className="flex items-center gap-2">
            <span className="text-2xl font-bold tabular-nums">{pct(c.pct)}</span>
            <BandPill band={c.band} />
          </div>
        )}
        <button type="button" onClick={onClose} aria-label="Close" className="text-xl text-slate-500 hover:text-slate-900">
          ×
        </button>
      </header>
      {control.isError && <p className="p-5 text-sm text-red-700">{control.error.message}</p>}
      {c && (
        <div className="flex-1 space-y-4 overflow-auto px-5 py-4">
          <p className="text-sm text-slate-700">{c.statement}</p>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
            <span>
              Criticality <strong>{c.criticality}</strong>
            </span>
            <span>Assessed {c.run_at ? new Date(c.run_at).toLocaleString() : ''}</span>
            <label className="ml-auto flex items-center gap-1">
              Evidence from
              <select
                aria-label="Filter by document"
                className="rounded border border-slate-300 px-1 py-0.5"
                value={docId ?? ''}
                onChange={(e) => setDocId(e.target.value || null)}
              >
                <option value="">All documents (stored verdict)</option>
                {(docs.data ?? []).map((d) => (
                  <option key={d.doc_id} value={d.doc_id}>
                    {d.doc_id} — live
                  </option>
                ))}
              </select>
            </label>
            <ShowQueryButton
              title={`${controlId} stored result`}
              data={control.data}
              fetchExplain={() => post<ControlResult>('/control', { org_id: org, control_id: controlId, explain: true })}
            />
          </div>
          {c.requirements.map((r) => (
            <RequirementCard key={r.req_id} org={org} req={r} docId={docId} />
          ))}
        </div>
      )}
    </aside>
  )
}

function RequirementCard({ org, req, docId }: { org: string; req: RequirementResult; docId: string | null }) {
  const v = VERDICT[req.verdict]
  const cited = req.evidence.filter((e) => e.cited)
  const others = req.evidence.filter((e) => !e.cited)
  const run = (explain: boolean) =>
    post<EvidenceHit>('/evidence', { org_id: org, req_id: req.req_id, doc_id: docId, explain })
  return (
    <section className="rounded-lg border border-slate-200 p-3" aria-label={`${req.req_id} ${v.label}`}>
      <div className="flex items-start gap-2">
        <span className={`rounded px-1.5 py-0.5 text-xs font-semibold ${v.cls}`} aria-label={v.label}>
          {v.icon} {v.label}
        </span>
        <p className="flex-1 text-sm font-medium">{req.text}</p>
        <span className="font-mono text-[10px] text-slate-400">{req.req_id}</span>
      </div>
      <p className="mt-2 text-sm text-slate-700">{req.rationale}</p>
      {req.missing_note && <p className="mt-1 text-sm text-red-700">Missing: {req.missing_note}</p>}
      {req.judge !== 'llm' && (
        <p className="mt-1 text-xs text-amber-800">
          {req.judge === 'fallback' ? 'LLM call failed — verdict from rerank score' : 'Verdict from rerank score (no LLM)'}
        </p>
      )}
      <div className="mt-2 flex justify-end">
        <LiveQueryButton title={`${req.req_id} evidence ($rankFusion)`} run={run} />
      </div>
      {docId ? (
        <LiveEvidence org={org} req={req} docId={docId} />
      ) : (
        <div className="mt-2 space-y-2">
          {(cited.length ? cited : req.evidence.slice(0, 1)).map((e) => (
            <EvidenceCard key={e.chunk_id} e={e} quote={req.quote} />
          ))}
          {cited.length > 0 && others.length > 0 && (
            <details className="text-xs text-slate-600">
              <summary className="cursor-pointer">Other candidates ({others.length})</summary>
              <div className="mt-2 space-y-2">
                {others.map((e) => (
                  <EvidenceCard key={e.chunk_id} e={e} />
                ))}
              </div>
            </details>
          )}
        </div>
      )}
    </section>
  )
}

function LiveEvidence({ org, req, docId }: { org: string; req: RequirementResult; docId: string }) {
  const live = useEvidence(org, req.req_id, docId)
  if (live.isLoading) return <p className="mt-2 text-xs text-slate-500">Searching {docId}…</p>
  const hits = live.data?.results ?? []
  if (!hits.length) return <p className="mt-2 text-xs text-slate-500">No passages in {docId}.</p>
  return (
    <div className="mt-2 space-y-2">
      {hits.map((h) => (
        <EvidenceCard key={h.chunk_id} e={h} quote={req.quote} />
      ))}
    </div>
  )
}

function EvidenceCard({ e, quote }: { e: Evidence | EvidenceHit; quote?: string | null }) {
  return (
    <blockquote className="rounded border-l-4 border-slate-300 bg-slate-50 px-3 py-2 text-sm">
      <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <span className="rounded bg-white px-1.5 py-0.5 font-mono ring-1 ring-slate-200">{e.doc_id}</span>
        <span>{e.section_path}</span>
        {e.rerank_score != null && <span className="ml-auto tabular-nums">relevance {e.rerank_score.toFixed(2)}</span>}
      </div>
      <p className="whitespace-pre-line">
        <Highlight text={e.text} quote={quote} />
      </p>
    </blockquote>
  )
}
