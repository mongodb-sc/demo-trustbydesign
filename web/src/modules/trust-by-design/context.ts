import { createContext, useContext } from 'react'
import type { Job, OrgSummary } from './hooks'

/** Where the module is mounted; tab links are absolute because relative links in splat routes resolve against the full URL. */
export const BASE_PATH = '/trust'

export interface TrustState {
  org: string | null
  orgs: OrgSummary[]
  setOrg: (org: string) => void
  openControl: (org: string, control: string) => void
  /** The assessment job started from this page, if any. */
  job: (Job & { org: string }) | null
  runAssessment: (org: string) => Promise<void>
}

export const TrustContext = createContext<TrustState | null>(null)

export function useTrust(): TrustState {
  const ctx = useContext(TrustContext)
  if (!ctx) throw new Error('useTrust() must be used inside <TrustApp>')
  return ctx
}
