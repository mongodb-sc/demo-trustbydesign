import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { validateFile } from './Documents'
import { BASE_ROUTES, CONTROL, RUN, SUMMARY, mockApi, qr, renderTrust } from './test-utils'

afterEach(() => vi.unstubAllGlobals())

describe('TrustApp', () => {
  it('shows the tabs and keeps the selected organization in the URL', async () => {
    mockApi(BASE_ROUTES)
    renderTrust('/trust/dashboard?org=HPG')
    expect(screen.getByRole('link', { name: 'Compare' })).toHaveAttribute('href', '/trust/compare?org=HPG')
    await screen.findByRole('heading', { name: 'Helvetia Precision Group' })
    await userEvent.selectOptions(screen.getByLabelText('Organization'), 'BF')
    expect(screen.getByTestId('location')).toHaveTextContent('/trust/dashboard?org=BF')
  })
})

describe('Dashboard', () => {
  it('shows band counts and filters controls by category', async () => {
    mockApi(BASE_ROUTES)
    renderTrust('/trust/dashboard?org=HPG')
    const bands = await screen.findByRole('list', { name: 'Bands' })
    expect(within(bands).getByRole('listitem', { name: 'Gap 4' })).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /MP-007/ })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('listitem', { name: 'Security & Data Protection 36%' }))
    expect(screen.queryByRole('row', { name: /MP-007/ })).toBeNull()
    expect(screen.getByRole('row', { name: /MP-037/ })).toBeInTheDocument()
  })

  it('offers to run an assessment when there is none', async () => {
    mockApi({ ...BASE_ROUTES, 'POST /api/trust-by-design/summary': qr([{ categories: [], controls: [], top_gaps: [] }]) })
    renderTrust('/trust/dashboard?org=BF')
    expect(await screen.findByText('No assessment for Brightmoor Foods yet.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run assessment' })).toBeEnabled()
  })

  it('flags rerank-only runs', async () => {
    const run = { ...RUN, mode: 'rerank-only', model: null }
    mockApi({ ...BASE_ROUTES, 'POST /api/trust-by-design/summary': qr([{ ...SUMMARY, run }]) })
    renderTrust('/trust/dashboard?org=HPG')
    expect(await screen.findByText(/Rerank only/)).toBeInTheDocument()
  })
})

describe('ControlDrawer', () => {
  it('shows verdicts with highlighted evidence and re-queries one document live', async () => {
    const calls = mockApi({
      ...BASE_ROUTES,
      'POST /api/trust-by-design/control': qr([CONTROL]),
      'POST /api/trust-by-design/evidence': qr([]),
    })
    renderTrust('/trust/dashboard?org=HPG&control=MP-033')
    const drawer = await screen.findByRole('dialog', { name: 'MP-033 details' })
    await within(drawer).findByText('Stop Capability')
    expect(within(drawer).getByRole('region', { name: 'MP-033-R1 Met' })).toBeInTheDocument()
    expect(within(drawer).getByText('Missing: No stop test before go-live.')).toBeInTheDocument()
    expect(drawer.querySelector('mark')).toHaveTextContent('stoppable by a named person within one minute')

    await userEvent.selectOptions(within(drawer).getByLabelText('Filter by document'), 'HPG-POL-AI-001')
    await waitFor(() =>
      expect(calls.some((c) => c.url.endsWith('/evidence') && (c.body as { doc_id?: string }).doc_id === 'HPG-POL-AI-001')).toBe(true),
    )
  })
})

describe('Documents', () => {
  it('validates extension and size before uploading', () => {
    expect(validateFile(new File(['x'], 'virus.exe'))).toMatch(/aren't supported/)
    expect(validateFile(new File(['x'], 'policy.PDF'))).toBeNull()
    const big = new File(['x'], 'big.txt')
    Object.defineProperty(big, 'size', { value: 11 * 1024 * 1024 })
    expect(validateFile(big)).toMatch(/10 MB/)
  })

  it('rejects unsupported files without calling the API and only lets uploads be deleted', async () => {
    const calls = mockApi(BASE_ROUTES)
    renderTrust('/trust/documents?org=HPG')
    await screen.findByText('AI Governance Policy')
    expect(screen.queryByRole('button', { name: 'Delete HPG-POL-AI-001' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Delete HPG-NOTE-1' })).toBeInTheDocument()

    await userEvent.upload(screen.getByLabelText('Policy document'), new File(['MZ'], 'virus.exe'), {
      applyAccept: false,
    })
    expect(screen.getByRole('alert')).toHaveTextContent("aren't supported")
    expect(calls.some((c) => c.method === 'POST' && c.url.endsWith('/documents'))).toBe(false)
  })
})

describe('MasterSet', () => {
  it('expands a control to show its requirements', async () => {
    mockApi({
      ...BASE_ROUTES,
      'POST /api/trust-by-design/master': qr([
        {
          control_id: 'MP-033',
          category: 'Reversibility & Human Oversight',
          title: 'Stop Capability',
          statement: 'Every AI agent must be stoppable quickly.',
          criticality: 'High',
          weight: 2,
          requirements: [{ req_id: 'MP-033-R1', text: 'Every AI agent must be stoppable quickly by a named person.' }],
        },
      ]),
    })
    renderTrust('/trust/master?org=HPG')
    const toggle = await screen.findByRole('button', { name: /Stop Capability/ })
    expect(screen.queryByText('MP-033-R1')).toBeNull()
    await userEvent.click(toggle)
    expect(screen.getByText('MP-033-R1')).toBeInTheDocument()
  })
})
