import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { BandPill, bandFor } from './Band'
import { Heatmap, sharedGaps } from './Heatmap'
import { Highlight } from './Highlight'
import type { CompareRow } from '../hooks'

describe('bands', () => {
  it('maps percentages to bands at the documented thresholds', () => {
    expect([80, 79.9, 50, 49.9, 20, 19.9].map(bandFor)).toEqual(['High', 'Partial', 'Partial', 'Low', 'Low', 'Gap'])
  })

  it('labels the pill', () => {
    render(<BandPill band="Gap" />)
    expect(screen.getByText('Gap')).toHaveClass('bg-red-100')
  })
})

describe('Highlight', () => {
  it('marks the quoted passage', () => {
    const { container } = render(<Highlight text="Logs are kept. Agents stop in a minute." quote="stop in a minute" />)
    expect(container.querySelector('mark')).toHaveTextContent('stop in a minute')
    expect(container).toHaveTextContent('Logs are kept. Agents stop in a minute.')
  })

  it('renders plain text when the quote is absent', () => {
    const { container } = render(<Highlight text="Logs are kept." quote="not there" />)
    expect(container.querySelector('mark')).toBeNull()
  })
})

const rows: CompareRow[] = [
  { control_id: 'MP-001', title: 'Acceptable Use', category: 'Governance', criticality: 'High', cells: [
    { org_id: 'A', org_name: 'Org A', pct: 90, band: 'High' },
    { org_id: 'B', org_name: 'Org B', pct: 10, band: 'Gap' },
  ] },
  { control_id: 'MP-037', title: 'Privacy', category: 'Security', criticality: 'High', cells: [
    { org_id: 'A', org_name: 'Org A', pct: 0, band: 'Gap' },
    { org_id: 'B', org_name: 'Org B', pct: 0, band: 'Gap' },
  ] },
]
const orgs = [
  { org_id: 'A', org_name: 'Org A' },
  { org_id: 'B', org_name: 'Org B' },
]

describe('Heatmap', () => {
  it('renders one colored cell per control and organization and opens on click', async () => {
    const onSelect = vi.fn()
    render(<Heatmap rows={rows} orgs={orgs} onSelect={onSelect} />)
    const cells = screen.getAllByRole('button')
    expect(cells).toHaveLength(4)
    expect(cells.map((c) => c.getAttribute('data-band'))).toEqual(['High', 'Gap', 'Gap', 'Gap'])
    expect(screen.getByText('Governance')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Org B MP-001 Gap 10%' }))
    expect(onSelect).toHaveBeenCalledWith('B', 'MP-001')
  })

  it('finds gaps shared by every organization', () => {
    expect(sharedGaps(rows, 2).map((r) => r.control_id)).toEqual(['MP-037'])
    expect(sharedGaps(rows, 1)).toEqual([])
  })
})
