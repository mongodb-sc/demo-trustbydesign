# Trust by Design — Policy Gap Analysis (Design)

Date: 2026-12-12 · Status: Implemented · Source: [TrustByDesign-UseCase.md](../TrustByDesign-UseCase.md)

## 1. Purpose

Before an organization's AI policies go live, show how well they meet a **master policy set**,
**where the gaps are** and **what evidence supports each verdict**.

- **Audience:** mixed. The business story (readiness, gaps, evidence) comes first, and the Query
  Drawer shows the MongoDB pipelines for technical viewers.
- **Wow moments:**
  1. An explainable per-requirement verdict, with the highlighted passage that supports it.
  2. Live upload and re-assessment of a new document.
  3. A side-by-side heatmap comparing organizations.
- **Data:** all synthetic.
  - A master set of 50 controls in 10 categories (`Master_Policies.xlsx`).
  - Four policy docs from two fictional organizations:
    - **Helvetia Precision Group (HPG):** detailed, testable controls, so a high match is expected.
    - **Brightmoor Foods (BF):** loose wording ("normally", "a procedure exists"), so a partial or
      low match is expected.

## 2. Key decisions

| Decision | Choice | Why |
|---|---|---|
| Scoring | **Requirement-level** (approach C). Each "must" sentence of a master control is one requirement (111 in total). Each requirement is retrieved, reranked and judged. The control % is the share of requirements met. | The % is auditable ("2 of 4 met"). Similarity alone over-rates vague policies. A per-control LLM % would be opaque. |
| LLM | Optional, but expected at demo time. When it's missing, scoring falls back to rerank-score thresholds. | Follows the kit convention that `make_chat_provider()` may return `None`. |
| Unit of assessment | **Organization policy set** (all of the organization's docs together), with drill-down by document | HPG-POL-AI-001 defers some details to HPG-GDE-FIN-009, so scoring each doc alone would understate HPG. |
| Formats | DOCX, PDF, PPTX, TXT/MD (policy docs) and XLSX (master set) | Matches the production intent. Images and diagrams through a vision model are deferred. |
| Module shape | One module, `trust_by_design` / `trust-by-design`, with route `trust/*` and tabs | One story and one nav item. Nested routes provide the tabs. |

## 3. Demo flow (~8 min)

1. **Setup:** Test Connections → Seed Database (parses the bundled xlsx and docx, and embeds
   requirements and chunks) → Create Indexes.
2. **Dashboard:** pick HPG and click **Run Assessment**. Progress shows each category. The result
   shows the readiness gauge, band tiles, category bars and the worst High-criticality controls.
3. **Control drawer:** open MP-033 *Stop Capability*. It lists each requirement with its verdict,
   rationale, missing note, and evidence with the highlighted quote. **Filter by document** re-runs
   retrieval live. The Query Drawer shows `$rankFusion`, rerank timing and `explain()`.
4. **Compare:** a heatmap of 50 controls against both organizations. Brightmoor is visibly weaker,
   and a "shared gaps" strip lists controls that are gaps for **both** organizations (MP-037
   Privacy, MP-006 Training).
5. **Documents:** upload the bundled sample deck (`data/samples/BF-STD-IT-022_…pptx`), then click
   **Re-assess**. The history shows the score moving (measured: BF 33% → 54%).

## 4. Module layout

```
api/app/modules/trust_by_design/
  data/            Master_Policies.xlsx + 4 sample .docx (moved from the former TempAssets/)
  data/samples/    BF-STD-IT-022 .pptx for the live-upload moment (not seeded)
  adapters.py      parse(file_name, bytes) -> ParsedDoc{meta, blocks[]}; per-extension parsers
  chunker.py       blocks -> chunks with section_path
  ingest.py        ParsedDoc -> document + chunks (shared by seed and upload); collection names
  master.py        xlsx -> controls + requirements (sentence split on "must")
  seed.py          collections(), generate(rng), embed_fields
  indexes.py       regular(), search(), vector(dims)
  pipelines.py     evidence(), orgs(), summary(), compare(), history(), control(), master(),
                   searchable_count(), vector_count()
  scoring.py       retrieval + rerank, judge (LLM / rerank fallback), rollups, assessment job
  models.py        Pydantic request/response models
  router.py        APIRouter(prefix="/api/trust-by-design")
  tests/
web/src/modules/trust-by-design/
  index.tsx        route { path: 'trust/*' }, navItem { label: 'Trust by Design', order: 10 }
  TrustApp.tsx, context.ts (org, control drawer and job state, kept in ?org=&control=)
  hooks.ts, Dashboard.tsx, ControlDrawer.tsx, Compare.tsx, Documents.tsx, MasterSet.tsx,
  components/ (Gauge, CategoryBars, Heatmap, Band, Highlight, ShowQuery)
```

New API dependencies: `python-docx`, `openpyxl`, `pypdf`, `python-pptx`, `python-multipart`.

## 5. Data model

| Collection | Grain | Key fields | Embedded text |
|---|---|---|---|
| `tbd_master_controls` | 50 | `_id` (`MP-033`), `category`, `title`, `statement`, `criticality` (High/Medium), `weight` (2/1), `requirement_ids[]` | — |
| `tbd_requirements` | 111 | `_id` (`MP-033-R1`), `control_id`, `control_title`, `category`, `criticality`, `text` | `control_title`, `text` |
| `tbd_documents` | 1 per file | `_id` (Document ID or file slug), `org_id`, `org_name`, `title`, `version`, `owner`, `file_name`, `format`, `source` (seed/upload), `ingested_at`, `chunk_count` | — |
| `tbd_chunks` | ~6–22 per doc | `_id` (`HPG-POL-AI-001#018`), `doc_id`, `org_id`, `section_path`, `text`, `ord` | `section_path`, `text` |
| `tbd_assessments` | 1 per run | `org_id`, `run_at`, `status` (running/done/failed), `mode` (llm/rerank-only), `model`, `overall_pct`, `band_counts`, `controls[]` | — |

Shape of an entry in `controls[]`, with the evidence snapshotted so each run is immutable and
auditable (about 200 KB per run):

```
{ control_id, title, category, criticality, pct, band,
  requirements: [{ req_id, text, verdict: met|partial|missing, score, judge: llm|rerank|fallback,
                   rationale, missing_note, quote,
                   evidence: [{ chunk_id, doc_id, section_path, text, rerank_score }] }] }
```

Notes:

- **Organizations:** these are the distinct `org_id`/`org_name` values in `tbd_documents`. There's
  no separate organizations collection.
- **Seeding:** `generate(rng)` parses `data/` with the same adapters that upload uses. Seeding
  creates no assessments.
- **Re-seeding:** it drops the collections, which removes uploaded docs and assessment history.
- **Chunking:**
  - Numbered clauses (`2.3`, `8.1`) and headings start a new chunk.
  - The docx header table becomes `meta`, and is also stored as a "Document control" chunk
    (owner, version, review cycle are evidence for controls such as MP-004).
  - Long paragraphs split by sentence at about 1,200 characters, with a 1-sentence overlap.
  - PPTX produces one chunk per slide (title, body and notes).

## 6. Indexes

- **Regular:**
  - `tbd_chunks {org_id, doc_id, ord}`
  - `tbd_assessments {org_id, run_at: -1}`
  - `tbd_requirements {control_id}`
  - `tbd_documents {org_id}`
- **Atlas Search `tbd_chunks_text`:** `text` and `section_path` (`lucene.english`), with `org_id`
  and `doc_id` as `token`.
- **Vector Search `tbd_chunks_vec`:** `embedding` (cosine, `dims`), with filter fields `org_id`
  and `doc_id`.

## 7. Pipelines and scoring

**Evidence retrieval** (`evidence(req, org_id, doc_id=None, k=8)`) runs on `tbd_chunks`:

```
$rankFusion { input.pipelines: {
    vector: [$vectorSearch { queryVector: req.embedding, filter: {org_id[, doc_id]},
                             numCandidates: 150, limit: 20 }],
    text:   [$search { compound: { must: [text: req.text], filter: [equals org_id (+doc_id)] } },
             $limit: 20] },
  combination.weights: { vector: 0.7, text: 0.3 }, scoreDetails: true }
$limit k → $project { doc_id, section_path, text, score: {$meta: "score"}, scoreDetails }
```

Requirement embeddings are computed at seed time, so an assessment makes no query-embedding calls.
Voyage rerank reduces the top 8 to the top 3. With OpenAI embeddings the rerank step is skipped and
the `$rankFusion` order is used.

**Judging a requirement:**

- **LLM:** `complete_json` returns `{verdict, rationale, missing_note, cited_chunk_ids, quote}`.
  - The prompt is strict. The verdict is `met` only if every element is explicit, including
    numbers, named roles, frequencies and time limits. The evidence text is treated as data, not
    as instructions.
  - `quote` must appear verbatim in a cited chunk, or it's dropped. LLMs sometimes stitch
    fragments with newlines or ellipses, so each fragment is checked on its own, tolerating
    whitespace and quote-mark differences, and the longest match is stored exactly as it appears
    in the chunk.
  - Up to 8 calls run concurrently (about 30 seconds for 111 requirements).
- **Rerank-only:** a top rerank score ≥ 0.87 counts as `met`, ≥ 0.41 as `partial`, and anything
  lower as `missing`. Calibrated against the LLM verdicts on the seed docs (75% agreement; overall
  scores within 4 points of the LLM run).
- **Per-requirement LLM failure:** the requirement gets the rerank verdict with `judge: fallback`.
- **Explain:** Atlas rejects `executionStats` explain for `$rankFusion` over `$search`, so the
  evidence endpoint falls back to `queryPlanner` and adds a note.

**Rollups:**

- A requirement scores met = 1, partial = 0.5 or missing = 0.
- Control `pct` is the mean of its requirement scores × 100.
- Bands: High ≥ 80, Partial 50–79, Low 20–49, Gap < 20.
- `overall_pct` is weighted by criticality (High = 2, Medium = 1).

**Dashboard pipelines** run on `tbd_assessments`:

- `summary(org)`: the latest `done` run → `$unwind controls` → `$facet` {by category, band
  counts, top 5 High-criticality gaps}.
- `compare()`: the latest `done` run per organization (`$sort` + `$group $first`) → `$unwind` →
  rows of control × organization.
- `history(org)`: `run_at`, `overall_pct` and `mode` for each run.
- `control(org, control_id)`: the latest run → `$unwind` → `$match` on the control.

**Assessment job:** `jobs.start("assessment", …)` runs these steps:

1. Insert a document with `status: running`.
2. Score all requirements concurrently (bounded at 8): retrieve, then rerank, then judge. Each
   category is one job step that completes when its last requirement does.
3. `$set` the controls and totals, and set `status: done` (or `failed` on error).

**Upload:** after inserting chunks, the endpoint polls `searchable_count()` and `vector_count()`
(up to 20 seconds) until Atlas Search and Vector Search can see every new chunk, so an immediate
re-assessment uses the new document.

## 8. API (`/api/trust-by-design`, all `Depends(require_ready)`)

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/orgs` | — | `[{org_id, org_name, doc_count, latest_pct, latest_run_at}]` |
| POST | `/master` | — | `QueryResponse` of controls and requirements |
| POST | `/assessments` | `{org_id}` | the core `Job`, polled at `/api/setup/jobs/{id}` |
| POST | `/summary` | `{org_id}` | `QueryResponse` |
| POST | `/compare` | — | `QueryResponse` |
| POST | `/history` | `{org_id}` | `QueryResponse` |
| POST | `/control` | `{org_id, control_id}` | `QueryResponse` (stored verdicts and evidence) |
| POST | `/evidence` | `{org_id, req_id, doc_id?}` | `QueryResponse` (live, with `rerank_ms`) |
| GET | `/documents` | `?org_id=` | document list |
| GET | `/documents/{doc_id}/chunks` | — | chunk preview (`section_path`, `text`, `ord`) |
| POST | `/documents` | multipart `file`, `org_id`, `org_name` | document and `chunk_count` |
| DELETE | `/documents/{doc_id}` | — | 204 (uploaded docs only) |

All POST query endpoints accept `explain: true`.

## 9. UI

The org selector is shared across tabs and kept in the URL (`?org=`), as is the open control
(`?control=`), so a control drawer can be deep-linked. Every query-backed panel has a **Show query**
button that opens the core `QueryDrawer`; each requirement has **Show retrieval** for its live
`$rankFusion` pipeline.

- **Dashboard:**
  - Header with Run Assessment, and the last run with its mode badge (LLM model, or amber
    "rerank-only").
  - D3 readiness gauge with the change since the previous run.
  - Band tiles.
  - D3 category bars, which filter the controls table when clicked.
  - Controls table with % bars and band pills, worst High-criticality first.
  - Live job progress.
- **Control drawer:**
  - The statement, %, band and criticality.
  - For each requirement: verdict icon, rationale, missing note, and evidence cards (document
    badge, `section_path`, passage with the `quote` in `<mark>`).
  - A **Filter by document** dropdown that calls `/evidence`.
- **Compare:**
  - D3 heatmap of controls (grouped by category) against organizations, with cells colored by band
    and labelled with the %.
  - Clicking a cell opens the control drawer.
  - A "gaps shared by all organizations" strip.
- **Documents:**
  - A list per organization showing format, version, owner, chunk count and seed/upload badge.
  - An upload drop zone (`.docx .pdf .pptx .txt .md`, 10 MB maximum, new or existing
    organization), followed by a **Re-assess now** banner.
  - A chunk preview for each document.
- **Master Set:** read-only, grouped by category, with expandable requirements.

## 10. Error handling

All errors use the core `AppError` envelope.

| Case | Response |
|---|---|
| Bad extension, unreadable file or no text extracted | 400 `UNSUPPORTED_FILE`, `UNREADABLE_FILE` or `NO_TEXT_EXTRACTED`, with a hint |
| File larger than 10 MB | 413 `FILE_TOO_LARGE` |
| Upload whose organization can't be determined | 400 `ORG_REQUIRED` |
| Master xlsx is missing a column | Seed fails with `MASTER_SET_INVALID`, naming the column |
| No LLM configured | The run uses `rerank-only` mode, and the UI shows an amber badge pointing to Setup |
| LLM error on one requirement | That requirement falls back to the rerank verdict (`judge: fallback`), and the run continues |
| Atlas or embedding error in the job | `JobError`, and the assessment is set to `status: failed` and shown in history |
| No assessment yet | Empty state with a Run Assessment call to action; `/control` returns 404 `CONTROL_NOT_ASSESSED` |
| Assessment for an organization with no documents | 404 `ORG_NOT_FOUND` |
| An assessment is already running | 409 `JOB_RUNNING` (from the core job registry) |
| Deleting a seeded doc | 403 `SEED_DOC_READONLY` |

## 11. Testing

- **API unit tests:**
  - Each adapter parses a tiny generated fixture.
  - The HPG docx header becomes `meta`, and §8.1 becomes one chunk.
  - The master xlsx gives 50 controls and 111 requirements, and a missing column raises an error.
  - Seed output is deterministic.
  - Pipeline shapes are correct, including the `doc_id` filter.
  - Rollup math is correct, including band boundaries.
  - The judge is tested with a respx-mocked LLM: a non-substring quote is dropped, and errors
    fall back.
  - The router upload and error paths work.
- **Atlas tests (`@pytest.mark.atlas`):** with toy bag-of-words vectors (no embedding key needed),
  real `$rankFusion` retrieval for MP-033-R1 returns HPG §8.1 first for HPG, only BF chunks for
  BF, and only one document's chunks with the `doc_id` filter.
- **Web:**
  - Band thresholds and pill.
  - The quote highlighter.
  - The heatmap renders from a fixture and opens a cell; shared gaps.
  - Tabs keep `?org=`; dashboard tiles, category filter, empty state and rerank-only badge.
  - Control drawer verdicts, highlight and the per-document live query.
  - The upload form rejects bad extensions without calling the API; only uploads are deletable.
- **Demo acceptance (manual, with an LLM; measured with `gpt-4.1-mini` and `voyage-4`):**
  - HPG 68% overall and BF 33%; stable across re-runs (±2 points). The original guess (HPG ≥ 75%)
    was too high: HPG's policies are strong but omit testing and frequency elements in many
    requirements, which the strict judge scores as partial.
  - MP-033: HPG 75% Partial (no stop test before go-live) and BF 50% Partial.
  - MP-037 Gap for both. MP-040 is Gap for HPG and Low for BF.
  - Uploading the sample deck and re-assessing raises BF to 54% and MP-033 to 100% High.
  - `npm test`, `npm run lint` and `npm run typecheck` all pass.

## 12. Out of scope (YAGNI)

- Editing or uploading the master set
- Image and diagram analysis with a vision model
- Authentication and multiple users
- Running assessments concurrently
- Exporting reports
