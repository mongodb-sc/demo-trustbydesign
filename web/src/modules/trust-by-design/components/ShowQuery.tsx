import { useState } from 'react'
import { QueryDrawer } from '../../../core/QueryDrawer'
import { toastError } from '../../../core/toast'
import type { QueryResult } from '../hooks'

interface Props {
  title: string
  data: Pick<QueryResult<unknown>, 'pipeline' | 'timings'> | undefined
  /** Re-runs the query with `explain: true`. */
  fetchExplain?: () => Promise<QueryResult<unknown>>
  label?: string
}

export function ShowQueryButton({ title, data, fetchExplain, label = 'Show query' }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button
        type="button"
        disabled={!data}
        onClick={() => setOpen(true)}
        className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
      >
        {label}
      </button>
      {data && (
        <QueryDrawer
          open={open}
          onClose={() => setOpen(false)}
          title={title}
          pipeline={data.pipeline}
          timings={data.timings}
          fetchExplain={fetchExplain && (async () => (await fetchExplain()).explain)}
        />
      )}
    </>
  )
}

/** Runs the query only when clicked (for live retrievals that aren't on screen yet). */
export function LiveQueryButton({ title, run, label = 'Show retrieval' }: {
  title: string
  run: (explain: boolean) => Promise<QueryResult<unknown>>
  label?: string
}) {
  const [data, setData] = useState<QueryResult<unknown> | null>(null)
  const [busy, setBusy] = useState(false)
  const open = async () => {
    setBusy(true)
    try {
      setData(await run(false))
    } catch (e) {
      toastError(e)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button
        type="button"
        onClick={open}
        disabled={busy}
        className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
      >
        {busy ? 'Running…' : label}
      </button>
      {data && (
        <QueryDrawer
          open
          onClose={() => setData(null)}
          title={title}
          pipeline={data.pipeline}
          timings={data.timings}
          fetchExplain={async () => (await run(true)).explain}
        />
      )}
    </>
  )
}
