import { render, screen } from '@testing-library/react'
import DocumentPage from '../app/document/[id]/page'
import { Clause, getDocumentStatus } from '../lib/api'

// When the AI fails, the page must say so and must not show a made-up score.

jest.mock('next/navigation', () => ({ useParams: () => ({ id: 'doc-1' }) }))
jest.mock('../lib/api', () => ({
  ...jest.requireActual('../lib/api'),
  getDocumentStatus: jest.fn(),
  getTTSStatus: jest.fn().mockResolvedValue(null),
}))
// PDF.js needs a real browser canvas.
jest.mock('../components/PDFViewer', () => ({ __esModule: true, default: () => null }))

const clause = (id: string, category: Clause['category'], score: number | null): Clause => ({
  id, category, score, page_number: 1, text: 'Clause text', type: 'General',
  explanation: 'Explanation', summary: '', entities: [], legal_terms: [],
})

const showDocument = async (clauses: Clause[]) => {
  (getDocumentStatus as jest.Mock).mockResolvedValue({ documentId: 'doc-1', status: 'completed', analysis: clauses })
  render(<DocumentPage />)
  await screen.findByRole('heading', { name: 'Risk Overview' })
}

describe('document page when clauses were not analyzed', () => {
  beforeAll(() => {
    // jsdom has no matchMedia.
    window.matchMedia = jest.fn().mockReturnValue({ matches: true, addEventListener: jest.fn(), removeEventListener: jest.fn() })
  })

  it('says "Not analyzed" and shows no score when the AI failed for every clause', async () => {
    await showDocument([clause('a', 'NotAnalyzed', null), clause('b', 'NotAnalyzed', null)])

    expect(screen.getByText(/could not analyze this document/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '2 Not analyzed' })).toBeInTheDocument()
    expect(screen.queryByText('Complete')).not.toBeInTheDocument()
    expect(screen.queryByText(/\d+%/)).not.toBeInTheDocument()
  })

  it('says "Partly analyzed" and averages only the clauses that have a score', async () => {
    await showDocument([clause('a', 'Red', 0.8), clause('b', 'NotAnalyzed', null)])

    expect(screen.getByText('Partly analyzed')).toBeInTheDocument()
    expect(screen.getByText(/1 of 2 clauses could not be analyzed/)).toBeInTheDocument()
    expect(screen.getByText('Average clause risk 80%')).toBeInTheDocument()
  })

  it('still says "Complete" when every clause was analyzed', async () => {
    await showDocument([clause('a', 'Red', 0.8), clause('b', 'Green', 0.2)])

    expect(screen.getByText('Complete')).toBeInTheDocument()
    expect(screen.getByText('Average clause risk 50%')).toBeInTheDocument()
    expect(screen.queryByText(/not analyzed/i)).not.toBeInTheDocument()
  })
})
