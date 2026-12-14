import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router'
import { toastError } from '../../core/toast'
import { BASE_PATH, useTrust } from './context'
import { deleteDocument, keys, uploadDocument, useChunks, useDocuments, type DocumentInfo } from './hooks'

export const ACCEPTED = ['.docx', '.pdf', '.pptx', '.txt', '.md']
export const MAX_BYTES = 10 * 1024 * 1024
const NEW = '__new__'

const card = 'rounded-lg border border-slate-200 bg-white p-4'

export function validateFile(file: File): string | null {
  const ext = file.name.includes('.') ? file.name.slice(file.name.lastIndexOf('.')).toLowerCase() : ''
  if (!ACCEPTED.includes(ext)) return `${ext || file.name} files aren't supported. Use ${ACCEPTED.join(', ')}.`
  if (file.size > MAX_BYTES) return 'The file is larger than 10 MB.'
  return null
}

export function Documents() {
  const { org, orgs, setOrg, runAssessment } = useTrust()
  const docs = useDocuments(org)
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [expanded, setExpanded] = useState<string | null>(null)
  const [uploaded, setUploaded] = useState<DocumentInfo | null>(null)
  const remove = useMutation({
    mutationFn: deleteDocument,
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all }),
    onError: toastError,
  })

  const reassess = async (doc: DocumentInfo) => {
    await runAssessment(doc.org_id)
    navigate({ pathname: `${BASE_PATH}/dashboard`, search: `?org=${encodeURIComponent(doc.org_id)}` })
  }

  return (
    <div className="space-y-4">
      <UploadPanel
        org={org}
        orgs={orgs}
        onUploaded={(doc) => {
          setUploaded(doc)
          setOrg(doc.org_id)
        }}
      />
      {uploaded && (
        <div role="status" className="flex items-center gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm">
          <span>
            Ingested <strong>{uploaded.title}</strong> for {uploaded.org_name}: {uploaded.chunk_count} chunks embedded.
          </span>
          <button
            type="button"
            className="bg-mdb-forest ml-auto rounded px-3 py-1 font-medium text-white"
            onClick={() => reassess(uploaded)}
          >
            Re-assess {uploaded.org_name} now →
          </button>
        </div>
      )}
      <section className={card}>
        <h3 className="mb-2 font-semibold">Policy documents · {orgs.find((o) => o.org_id === org)?.org_name}</h3>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500 uppercase">
            <tr>
              <th className="py-1">Document</th>
              <th>Format</th>
              <th>Version</th>
              <th>Owner</th>
              <th>Chunks</th>
              <th>Source</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {(docs.data ?? []).map((d) => (
              <DocumentRow
                key={d.doc_id}
                doc={d}
                expanded={expanded === d.doc_id}
                onToggle={() => setExpanded(expanded === d.doc_id ? null : d.doc_id)}
                onDelete={() => {
                  if (window.confirm(`Delete ${d.doc_id} and its chunks?`)) remove.mutate(d.doc_id)
                }}
              />
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}

function DocumentRow({ doc, expanded, onToggle, onDelete }: {
  doc: DocumentInfo
  expanded: boolean
  onToggle: () => void
  onDelete: () => void
}) {
  return (
    <>
      <tr className="border-t border-slate-100 align-top">
        <td className="py-1.5">
          <div className="font-medium">{doc.title}</div>
          <div className="font-mono text-xs text-slate-500">{doc.doc_id}</div>
        </td>
        <td className="uppercase">{doc.format}</td>
        <td className="max-w-48 text-xs">{doc.version ?? '—'}</td>
        <td className="max-w-40 text-xs">{doc.owner ?? '—'}</td>
        <td className="tabular-nums">{doc.chunk_count}</td>
        <td>
          <span className={`rounded px-1.5 py-0.5 text-xs ${doc.source === 'seed' ? 'bg-slate-100' : 'bg-emerald-100 text-emerald-800'}`}>
            {doc.source}
          </span>
        </td>
        <td className="space-x-2 text-right whitespace-nowrap">
          <button type="button" className="text-xs text-slate-700 underline" onClick={onToggle}>
            {expanded ? 'Hide chunks' : 'Chunks'}
          </button>
          {doc.source === 'upload' && (
            <button type="button" className="text-xs text-red-700 underline" onClick={onDelete} aria-label={`Delete ${doc.doc_id}`}>
              Delete
            </button>
          )}
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={7}>
            <ChunkList docId={doc.doc_id} />
          </td>
        </tr>
      )}
    </>
  )
}

function ChunkList({ docId }: { docId: string }) {
  const chunks = useChunks(docId)
  return (
    <ol className="my-2 max-h-96 space-y-2 overflow-auto rounded bg-slate-50 p-3">
      {(chunks.data ?? []).map((c) => (
        <li key={c.chunk_id} className="text-xs">
          <div className="font-semibold text-slate-600">
            #{c.ord} · {c.section_path}
          </div>
          <p className="whitespace-pre-line text-slate-800">{c.text}</p>
        </li>
      ))}
    </ol>
  )
}

function UploadPanel({ org, orgs, onUploaded }: {
  org: string | null
  orgs: { org_id: string; org_name: string }[]
  onUploaded: (doc: DocumentInfo) => void
}) {
  const qc = useQueryClient()
  const [target, setTarget] = useState<string>('')
  const [newName, setNewName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const chosen = target || org || ''
  const upload = useMutation({
    mutationFn: (file: File) =>
      uploadDocument(file, chosen === NEW ? { org_name: newName.trim() } : { org_id: chosen }),
    onSuccess: (doc) => {
      qc.invalidateQueries({ queryKey: keys.all })
      onUploaded(doc)
    },
    onError: toastError,
  })

  const submit = (file: File | undefined) => {
    if (!file) return
    const problem = validateFile(file) ?? (chosen === NEW && !newName.trim() ? 'Enter the new organization name.' : null)
    setError(problem)
    if (!problem) upload.mutate(file)
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    submit(e.dataTransfer.files[0])
  }

  return (
    <section className={card}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="font-semibold">Upload a policy document</h3>
        <label className="flex items-center gap-1 text-sm">
          for
          <select
            aria-label="Upload for organization"
            className="rounded border border-slate-300 px-2 py-1"
            value={chosen}
            onChange={(e) => setTarget(e.target.value)}
          >
            {orgs.map((o) => (
              <option key={o.org_id} value={o.org_id}>
                {o.org_name}
              </option>
            ))}
            <option value={NEW}>New organization…</option>
          </select>
        </label>
        {chosen === NEW && (
          <input
            aria-label="New organization name"
            placeholder="Organization name"
            className="rounded border border-slate-300 px-2 py-1 text-sm"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
        )}
      </div>
      <label
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`mt-3 flex cursor-pointer flex-col items-center rounded-lg border-2 border-dashed p-6 text-sm ${
          dragging ? 'border-mdb-forest bg-emerald-50' : 'border-slate-300'
        }`}
      >
        <span className="font-medium">{upload.isPending ? 'Parsing, chunking and embedding…' : 'Drop a file here or click to browse'}</span>
        <span className="text-xs text-slate-500">{ACCEPTED.join(' ')} · up to 10 MB</span>
        <input
          type="file"
          aria-label="Policy document"
          accept={ACCEPTED.join(',')}
          className="sr-only"
          disabled={upload.isPending}
          onChange={(e) => {
            submit(e.target.files?.[0])
            e.target.value = ''
          }}
        />
      </label>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error}
        </p>
      )}
    </section>
  )
}
