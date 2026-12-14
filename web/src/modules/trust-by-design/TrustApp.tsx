import { useEffect, useState } from 'react'
import { NavLink, Navigate, Route, Routes, useLocation, useSearchParams } from 'react-router'
import { pushToast, toastError } from '../../core/toast'
import { Compare } from './Compare'
import { ControlDrawer } from './ControlDrawer'
import { Dashboard } from './Dashboard'
import { Documents } from './Documents'
import { MasterSet } from './MasterSet'
import { BASE_PATH, TrustContext, type TrustState } from './context'
import { startAssessment, useAssessmentJob, useOrgs } from './hooks'

const TABS = [
  { path: 'dashboard', label: 'Dashboard' },
  { path: 'compare', label: 'Compare' },
  { path: 'documents', label: 'Documents' },
  { path: 'master', label: 'Master Set' },
]

const tabClass = ({ isActive }: { isActive: boolean }) =>
  `border-b-2 px-3 py-2 text-sm font-medium ${
    isActive ? 'border-mdb-forest text-mdb-forest' : 'border-transparent text-slate-600 hover:text-slate-900'
  }`

export function TrustApp() {
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const orgs = useOrgs()
  const org = params.get('org') ?? orgs.data?.[0]?.org_id ?? null
  const control = params.get('control')
  const [started, setStarted] = useState<{ id: string; org: string } | null>(null)
  const jobData = useAssessmentJob(started?.id ?? null)

  const update = (changes: Record<string, string | null>) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev)
      for (const [k, v] of Object.entries(changes)) {
        if (v == null) next.delete(k)
        else next.set(k, v)
      }
      return next
    })

  useEffect(() => {
    if (jobData?.status === 'done') pushToast({ kind: 'success', title: 'Assessment complete' })
    if (jobData?.status === 'error' && jobData.error) {
      pushToast({ kind: 'error', title: jobData.error.message, hint: jobData.error.hint })
    }
  }, [jobData?.status, jobData?.error])

  const state: TrustState = {
    org,
    orgs: orgs.data ?? [],
    setOrg: (o) => update({ org: o, control: null }),
    openControl: (o, c) => update({ org: o, control: c }),
    job: jobData && started ? { ...jobData, org: started.org } : null,
    runAssessment: async (o) => {
      try {
        const job = await startAssessment(o)
        setStarted({ id: job.id, org: o })
      } catch (e) {
        toastError(e)
      }
    },
  }

  const search = new URLSearchParams(params)
  search.delete('control')
  const keep = search.toString() ? `?${search}` : ''

  return (
    <TrustContext.Provider value={state}>
      <div className="space-y-4">
        <header className="flex flex-wrap items-end gap-x-6 gap-y-2 border-b border-slate-200">
          <div className="pb-2">
            <h1 className="text-xl font-semibold">Trust by Design</h1>
            <p className="text-sm text-slate-600">
              Are our AI policies ready for go-live against the master control set?
            </p>
          </div>
          <nav className="flex gap-1" aria-label="Trust by Design">
            {TABS.map((t) => (
              <NavLink key={t.path} to={{ pathname: `${BASE_PATH}/${t.path}`, search: keep }} className={tabClass}>
                {t.label}
              </NavLink>
            ))}
          </nav>
          <label className="mb-2 ml-auto flex items-center gap-2 text-sm">
            Organization
            <select
              aria-label="Organization"
              className="rounded border border-slate-300 bg-white px-2 py-1"
              value={org ?? ''}
              onChange={(e) => state.setOrg(e.target.value)}
            >
              {(orgs.data ?? []).map((o) => (
                <option key={o.org_id} value={o.org_id}>
                  {o.org_name}
                </option>
              ))}
            </select>
          </label>
        </header>
        <Routes>
          <Route index element={<Navigate to={{ pathname: `${BASE_PATH}/dashboard`, search: location.search }} replace />} />
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="compare" element={<Compare />} />
          <Route path="documents" element={<Documents />} />
          <Route path="master" element={<MasterSet />} />
          <Route path="*" element={<Navigate to={`${BASE_PATH}/dashboard`} replace />} />
        </Routes>
        {control && org && <ControlDrawer org={org} controlId={control} onClose={() => update({ control: null })} />}
      </div>
    </TrustContext.Provider>
  )
}
