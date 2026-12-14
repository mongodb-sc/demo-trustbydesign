import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { vi } from 'vitest'
import { TrustApp } from './TrustApp'

type Handler = unknown | ((body: Record<string, unknown> | undefined) => unknown)

export interface Call {
  method: string
  url: string
  body: unknown
}

/** Stubs `fetch` with `"METHOD /path": response` handlers; records every call. */
export function mockApi(routes: Record<string, Handler>): Call[] {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      let body: unknown = init?.body
      if (typeof body === 'string') body = JSON.parse(body)
      calls.push({ method, url, body })
      const handler = routes[`${method} ${url.split('?')[0]}`]
      if (handler === undefined) {
        return new Response(JSON.stringify({ error: { code: 'NOT_MOCKED', message: `${method} ${url}` } }), {
          status: 404,
        })
      }
      const data =
        typeof handler === 'function' ? handler(body as Record<string, unknown> | undefined) : handler
      return new Response(JSON.stringify(data), { status: 200 })
    }),
  )
  return calls
}

function LocationProbe() {
  const location = useLocation()
  return <output data-testid="location">{location.pathname + location.search}</output>
}

export function renderTrust(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/trust/*" element={<TrustApp />} />
        </Routes>
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

export const qr = <T,>(results: T[]) => ({ results, pipeline: [{ $match: {} }], timings: { server_ms: 1 }, explain: null })

export const ORGS = [
  { org_id: 'BF', org_name: 'Brightmoor Foods', doc_count: 2, latest_pct: 33.4, latest_run_at: '2026-12-12T13:00:00Z' },
  { org_id: 'HPG', org_name: 'Helvetia Precision Group', doc_count: 2, latest_pct: 68.2, latest_run_at: '2026-12-12T13:00:00Z' },
]

export const RUN = {
  id: 'r1',
  org_id: 'HPG',
  org_name: 'Helvetia Precision Group',
  run_at: '2026-12-12T13:00:00Z',
  status: 'done',
  mode: 'llm',
  model: 'gpt-4.1-mini',
  overall_pct: 68.2,
  band_counts: { High: 16, Partial: 27, Low: 3, Gap: 4 },
  doc_ids: ['HPG-GDE-FIN-009', 'HPG-POL-AI-001'],
}

const control = (id: string, title: string, category: string, value: number, band: string) => ({
  control_id: id,
  title,
  category,
  criticality: 'High',
  weight: 2,
  pct: value,
  band,
  met: 1,
  partial: 0,
  missing: 1,
})

export const SUMMARY = {
  run: RUN,
  categories: [
    { category: 'Ownership & Accountability', pct: 95, controls: 5, gaps: 0 },
    { category: 'Security & Data Protection', pct: 35.7, controls: 7, gaps: 4 },
  ],
  controls: [
    control('MP-007', 'Named Accountable Owner', 'Ownership & Accountability', 100, 'High'),
    control('MP-037', 'Privacy and Data Protection Assessment', 'Security & Data Protection', 0, 'Gap'),
  ],
  top_gaps: [{ control_id: 'MP-037', title: 'Privacy and Data Protection Assessment', pct: 0, band: 'Gap' }],
}

export const STOP_TEXT = '8.1 Stop capability. Every agent must be stoppable by a named person within one minute.'

export const CONTROL = {
  control_id: 'MP-033',
  title: 'Stop Capability',
  category: 'Reversibility & Human Oversight',
  criticality: 'High',
  weight: 2,
  pct: 75,
  band: 'Partial',
  statement: 'Every AI agent must be stoppable quickly by a named person.',
  run_id: 'r1',
  run_at: '2026-12-12T13:00:00Z',
  mode: 'llm',
  requirements: [
    {
      req_id: 'MP-033-R1',
      text: 'Every AI agent must be stoppable quickly by a named person.',
      verdict: 'met',
      score: 1,
      judge: 'llm',
      rationale: 'Stoppable within one minute by a named person.',
      missing_note: '',
      quote: 'stoppable by a named person within one minute',
      evidence: [
        {
          chunk_id: 'HPG-POL-AI-001#018',
          doc_id: 'HPG-POL-AI-001',
          section_path: '8 Stopping and escalation › 8.1 Stop capability',
          text: STOP_TEXT,
          fusion_score: 0.016,
          rerank_score: 0.94,
          cited: true,
        },
      ],
    },
    {
      req_id: 'MP-033-R2',
      text: 'The organization must define a maximum time to stop and test it.',
      verdict: 'partial',
      score: 0.5,
      judge: 'llm',
      rationale: 'One minute is defined but testing is not.',
      missing_note: 'No stop test before go-live.',
      quote: null,
      evidence: [],
    },
  ],
}

export const DOCS = [
  {
    doc_id: 'HPG-POL-AI-001',
    org_id: 'HPG',
    org_name: 'Helvetia Precision Group',
    title: 'AI Governance Policy',
    version: '3.2',
    owner: 'General Counsel',
    file_name: 'HPG-POL-AI-001.docx',
    format: 'docx',
    source: 'seed',
    ingested_at: null,
    chunk_count: 22,
  },
  {
    doc_id: 'HPG-NOTE-1',
    org_id: 'HPG',
    org_name: 'Helvetia Precision Group',
    title: 'Ops note',
    version: null,
    owner: null,
    file_name: 'note.md',
    format: 'md',
    source: 'upload',
    ingested_at: '2026-12-12T13:00:00Z',
    chunk_count: 1,
  },
]

export const BASE_ROUTES = {
  'GET /api/trust-by-design/orgs': ORGS,
  'POST /api/trust-by-design/summary': qr([SUMMARY]),
  'POST /api/trust-by-design/history': qr([RUN]),
  'GET /api/trust-by-design/documents': DOCS,
}
