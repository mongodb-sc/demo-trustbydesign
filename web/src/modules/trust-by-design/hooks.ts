import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api, apiFetch, type Schemas } from '../../core/api'

export type OrgSummary = Schemas['OrgSummary']
export type Summary = Schemas['Summary']
export type RunInfo = Schemas['RunInfo']
export type ControlRow = Schemas['ControlRow']
export type CategoryRow = Schemas['CategoryRow']
export type ControlResult = Schemas['ControlResult']
export type RequirementResult = Schemas['RequirementResult']
export type Evidence = Schemas['Evidence']
export type EvidenceHit = Schemas['EvidenceHit']
export type CompareRow = Schemas['CompareRow']
export type MasterControl = Schemas['MasterControl']
export type DocumentInfo = Schemas['DocumentInfo']
export type ChunkPreview = Schemas['ChunkPreview']
export type Job = Schemas['Job']
export type Band = ControlRow['band']

export interface QueryResult<T> {
  results: T[]
  pipeline: Record<string, unknown>[]
  timings: Schemas['Timings']
  explain: Record<string, unknown> | null
}

export const BASE = '/api/trust-by-design'

export const post = <T>(path: string, body: Record<string, unknown> = {}) =>
  api.post<QueryResult<T>>(`${BASE}${path}`, body)

export const keys = {
  all: ['tbd'] as const,
  orgs: ['tbd', 'orgs'] as const,
  summary: (org: string) => ['tbd', 'summary', org] as const,
  history: (org: string) => ['tbd', 'history', org] as const,
  compare: ['tbd', 'compare'] as const,
  master: ['tbd', 'master'] as const,
  control: (org: string, control: string) => ['tbd', 'control', org, control] as const,
  evidence: (org: string, req: string, doc: string | null) => ['tbd', 'evidence', org, req, doc] as const,
  documents: (org: string) => ['tbd', 'documents', org] as const,
  chunks: (doc: string) => ['tbd', 'chunks', doc] as const,
}

export function useOrgs() {
  return useQuery({ queryKey: keys.orgs, queryFn: () => api.get<OrgSummary[]>(`${BASE}/orgs`) })
}

export function useSummary(org: string | null) {
  return useQuery({
    queryKey: keys.summary(org ?? ''),
    queryFn: () => post<Summary>('/summary', { org_id: org }),
    enabled: !!org,
  })
}

export function useHistory(org: string | null) {
  return useQuery({
    queryKey: keys.history(org ?? ''),
    queryFn: () => post<RunInfo>('/history', { org_id: org }),
    enabled: !!org,
  })
}

export function useCompare() {
  return useQuery({ queryKey: keys.compare, queryFn: () => post<CompareRow>('/compare') })
}

export function useMaster() {
  return useQuery({ queryKey: keys.master, queryFn: () => post<MasterControl>('/master'), staleTime: Infinity })
}

export function useControl(org: string | null, control: string | null) {
  return useQuery({
    queryKey: keys.control(org ?? '', control ?? ''),
    queryFn: () => post<ControlResult>('/control', { org_id: org, control_id: control }),
    enabled: !!org && !!control,
  })
}

export function useEvidence(org: string, reqId: string, docId: string | null) {
  return useQuery({
    queryKey: keys.evidence(org, reqId, docId),
    queryFn: () => post<EvidenceHit>('/evidence', { org_id: org, req_id: reqId, doc_id: docId }),
    enabled: !!docId,
  })
}

export function useDocuments(org: string | null) {
  return useQuery({
    queryKey: keys.documents(org ?? ''),
    queryFn: () => api.get<DocumentInfo[]>(`${BASE}/documents?org_id=${encodeURIComponent(org ?? '')}`),
    enabled: !!org,
  })
}

export function useChunks(docId: string | null) {
  return useQuery({
    queryKey: keys.chunks(docId ?? ''),
    queryFn: () => api.get<ChunkPreview[]>(`${BASE}/documents/${encodeURIComponent(docId ?? '')}/chunks`),
    enabled: !!docId,
  })
}

export function uploadDocument(file: File, org: { org_id?: string; org_name?: string }) {
  const body = new FormData()
  body.append('file', file)
  if (org.org_id) body.append('org_id', org.org_id)
  if (org.org_name) body.append('org_name', org.org_name)
  return apiFetch<DocumentInfo>(`${BASE}/documents`, { method: 'POST', body })
}

export function deleteDocument(docId: string) {
  return apiFetch<void>(`${BASE}/documents/${encodeURIComponent(docId)}`, { method: 'DELETE' })
}

export function startAssessment(org: string) {
  return api.post<Job>(`${BASE}/assessments`, { org_id: org })
}

/** Polls an assessment job; refreshes every Trust by Design query when it finishes. */
export function useAssessmentJob(id: string | null) {
  const qc = useQueryClient()
  const query = useQuery({
    queryKey: ['job', id],
    queryFn: () => api.get<Job>(`/api/setup/jobs/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.status === 'running' || !q.state.data ? 1000 : false),
  })
  const status = query.data?.status
  useEffect(() => {
    if (status && status !== 'running') qc.invalidateQueries({ queryKey: keys.all })
  }, [status, qc])
  return query.data
}
