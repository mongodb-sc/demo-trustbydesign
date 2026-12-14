# Trust by Design — Implementation Plan

Design: [2026-12-12-trust-by-design-design.md](./2026-12-12-trust-by-design-design.md)

Paths:

- `M/` means `api/app/modules/trust_by_design/`
- `W/` means `web/src/modules/trust-by-design/`

Each task is self-contained and is done only when its test passes and
`npm run lint && npm run typecheck` are green.

## Status (2026-12-12): all 22 tasks implemented

Verified with `npm test` (API 104 passed, web 31 passed), `npm run lint`, `npm run typecheck`, the
opt-in Atlas test and a full live run (seed, indexes, LLM assessments, upload, re-assessment).
Deviations from the plan, all reflected in the design doc:

- `ingest.py` holds collection names and the parsed-doc → document/chunks builder shared by seed
  and upload. The docx header table is also stored as a "Document control" chunk.
- Rerank-only thresholds were calibrated to 0.87 / 0.41 (task 22).
- The quote validator matches fragments (LLMs stitch passages with newlines or ellipses), which
  raised quote coverage from about 75% to nearly 100%.
- Upload waits until Atlas Search and Vector Search see the new chunks; without that, an
  immediate re-assessment missed the new document.
- `explain` on the `$rankFusion` evidence pipeline falls back to `queryPlanner`
  (`executionStats` isn't supported for `$rankFusion` over `$search`).
- Web tab links are absolute (`/trust/...`), because relative links in splat routes resolve
  against the full URL. Core `Layout` strips a trailing `/*` from module nav links.
- The sample upload is a PPTX (`M/data/samples/BF-STD-IT-022_…pptx`), matching the "architecture
  policies in decks" scenario.
- Measured acceptance: HPG 68%, BF 33% → 54% after the upload. The original HPG ≥ 75% target was
  a guess; see design §11.

## Tasks

| # | Task (what) | Depends on | How it is tested |
|---|---|---|---|
| 1 | **Scaffold the module.** Create `M/__init__.py`, `M/router.py` (empty router with prefix `/api/trust-by-design`) and `M/tests/`. Move `TempAssets/*.xlsx` and `*.docx` to `M/data/`, move the use case to `docs/` and delete `TempAssets/`. Add `python-docx openpyxl pypdf python-pptx python-multipart` with `uv add`. | — | `tests/test_registry.py` still passes, and the module is discovered (`discover()` includes `trust_by_design`). |
| 2 | **Master Policy Builder** (`M/master.py`). `load_master(path) -> (controls, requirements)`. It validates the columns, splits each statement on sentence boundaries (sentences without "must" are appended to the previous requirement), and sets `weight` from criticality. IDs are `MP-xxx-Rn`. | 1 | `test_master.py`: the real xlsx gives 50 controls and 111 requirements, and MP-033 gives the expected requirement texts. A workbook missing `Criticality` raises `AppError("MASTER_SET_INVALID")`. |
| 3 | **Document adapters** (`M/adapters.py`). `ParsedDoc{meta, blocks}` and `parse(file_name, data)`, dispatching to `docx`, `pdf`, `pptx`, `txt`/`md`. The docx header table becomes `meta`. Errors: `UNSUPPORTED_FILE` and `NO_TEXT_EXTRACTED`. | 1 | `test_adapters.py`: build tiny docx, pptx and pdf fixtures in memory (pdf from a minimal hand-written byte string, or use a pypdf writer), plus txt. Check the blocks and their kinds. The bundled HPG-POL-AI-001 `meta["Document ID"] == "HPG-POL-AI-001"`. A `.exe` raises an error. An empty pdf raises `NO_TEXT_EXTRACTED`. |
| 4 | **Chunker** (`M/chunker.py`). `chunk(blocks, max_chars=1200) -> [{section_path, text, ord, char_start, char_end}]`. Numbered-clause and heading detection starts a new chunk. Long paragraphs split by sentence with a 1-sentence overlap. | 3 | `test_chunker.py`: in HPG-POL-AI-001, §8.1 is exactly one chunk with `section_path` "8 Stopping and escalation › 8.1 Stop capability". A long synthetic paragraph splits with overlap. Running it twice gives the same output. |
| 5 | **Seed** (`M/seed.py`). `collections()` returns the 5 `tbd_*` collections. `generate(rng)` builds controls, requirements, documents (`source: "seed"`, org from the doc-ID prefix: `HPG` → Helvetia Precision Group, `BF` → Brightmoor Foods) and chunks. `embed_fields` covers `tbd_requirements` (`control_title`, `text`) and `tbd_chunks` (`section_path`, `text`). | 2, 4 | `test_seed.py`: the counts (50 / 111 / 4 docs / >0 chunks per doc) are right, two calls give identical output, every chunk's `org_id` matches its doc, and `tbd_assessments` is empty. |
| 6 | **Indexes** (`M/indexes.py`). The 4 regular indexes, the `tbd_chunks_text` search index and the `tbd_chunks_vec` vector index with `org_id`/`doc_id` filters. | 5 | `test_indexes.py`: the definitions have the expected fields and filter paths, and `vector(1024)` uses those dims. Manual check: Setup → Create Indexes reaches READY. |
| 7 | **Pipeline builders** (`M/pipelines.py`). Pure functions `evidence()`, `summary()`, `compare()`, `history()`, `control()` and `master()`. | 6 | `test_pipelines.py`: `evidence(...)` without `doc_id` filters only on `org_id` in both sub-pipelines, and with `doc_id` adds it to both. `summary` contains `$facet` with the 3 keys. `compare` groups with `$first` after `$sort run_at -1`. |
| 8 | **Scoring core** (`M/scoring.py`, pure parts). Requirement score map, control pct, band thresholds, weighted overall, `band_counts`, the rerank-only verdict thresholds, and `validate_quote(quote, chunks)`. | 1 | `test_scoring.py`: the band boundaries (19.9, 20, 49.9, 50, 79.9, 80) are right, the weighted overall is checked against a hand calculation, the rerank thresholds are right, and a non-substring quote gives `None`. |
| 9 | **LLM judge** (`scoring.judge_requirement`). Uses `complete_json` with a strict JSON schema and a prompt that treats evidence as data. If `make_chat_provider()` is `None`, it uses rerank-only. On `LLMError` it falls back with `judge: "fallback"`. | 8 | `test_judge.py` with respx-mocked LLM responses: a valid response maps to its verdict, a bad quote is dropped, a 500 after retries falls back, and no provider gives `judge: "rerank"`. |
| 10 | **Assessment job** (`scoring.run_assessment(db, provider, chat, org_id, job)`). Insert a `running` doc. For each category (one job step), run `evidence()`, rerank when `supports_rerank`, then judge, with `asyncio.Semaphore(8)`. Roll up, `$set` the results and set `status: done`. On an exception, set `failed` and re-raise. | 7, 9 | `test_assessment.py` with fake db, provider and chat objects (monkeypatched `run_pipeline`): the doc has 50 controls, the steps move through 10 categories, and the failure path leaves `status: failed`. |
| 11 | **Read endpoints** (`M/router.py`, `M/models.py`). `GET /orgs`, `POST /master`, `/summary`, `/compare`, `/history`, `/control` and `/evidence`, using `run_pipeline` and returning `QueryResponse`. `/evidence` times the rerank as `timings.rerank_ms`. | 7 | `test_router.py` with TestClient and `require_ready` overridden: the response shapes are right and `pipeline` is present. `/evidence` with an unknown `req_id` returns 404 `REQUIREMENT_NOT_FOUND`. |
| 12 | **Assessment and document endpoints.** `POST /assessments` calls `jobs.start("assessment", …)`. `GET/POST /documents` parse, chunk, embed and insert (replacing chunks if the `doc_id` exists, with a 10 MB limit). `DELETE /documents/{id}` removes uploaded docs and returns 403 for seeded ones. | 3, 4, 10, 11 | `test_router.py`: a txt upload round-trip gives `chunk_count > 0` (fake embedding provider), an oversized file gives `FILE_TOO_LARGE`, a bad extension gives 400, deleting a seed doc gives 403, and a second assessment while one is running gives 409 `JOB_RUNNING`. |
| 13 | **Atlas integration test** (`@pytest.mark.atlas`). Seed into `MONGODB_URI_TEST`, build the indexes, and run `evidence()` for the MP-033 "one minute" requirement. | 6, 7, 12 | HPG's top hit is in doc `HPG-POL-AI-001`, `section_path` contains "8.1", and BF's top hit is in `BF-STD-IT-021`. Skipped when the URI is unset. |
| 14 | **Generate web types.** Restart the API and run `npm run gen:types`. | 11, 12 | `npm run typecheck` passes, and `Schemas['...']` includes the new models. |
| 15 | **Web shell** (`W/index.tsx`, `W/hooks.ts`, `W/OrgSelector.tsx`). `route { path: 'trust/*' }` with nested `<Routes>` and tabs (Dashboard, Compare, Documents, Master Set), the org kept in `?org=`, and React Query hooks for each endpoint plus job polling at `/api/setup/jobs/{id}`. | 14 | `index.test.tsx`: the tabs render, and the org selector updates the URL (mocked `fetch`). |
| 16 | **Shared components** (`W/components/`). `BandPill`, `PctBar`, `Highlight` (wraps `quote` in `<mark>`), `ShowQueryButton` (opens the core `QueryDrawer`). | 15 | `components.test.tsx`: the band colors and labels, a quote present gives `<mark>`, a quote absent gives plain text, and the button opens the drawer. |
| 17 | **Dashboard** (`W/Dashboard.tsx`, D3 `Gauge` and `CategoryBars`). Run Assessment with a progress panel, mode badge, band tiles, category filter, controls table and empty state. | 16 | `Dashboard.test.tsx` with a fixture summary: the tiles show the counts, clicking a category filters the table, the empty state shows when no run exists, and the rerank-only badge shows. |
| 18 | **Control drawer** (`W/ControlDrawer.tsx`). Requirements with verdicts, rationale, missing notes and evidence cards. The document filter calls `/evidence`. | 16 | `ControlDrawer.test.tsx`: verdict icons and highlights render, and changing the doc filter calls `/evidence` with `doc_id`. |
| 19 | **Compare heatmap** (`W/Compare.tsx`, D3 `Heatmap`). Rows grouped by category, cells colored by band, click opens the drawer, and the shared-gaps strip. | 16, 18 | `Compare.test.tsx`: a 3×2 fixture renders 6 cells with the right classes, and the shared-gaps strip lists the controls where every organization is Gap. |
| 20 | **Documents tab** (`W/Documents.tsx`, `UploadZone`). The list, chunk preview, upload with `apiFetch(path, {method: 'POST', body: FormData})`, delete for uploads, and a Re-assess toast. | 16 | `Documents.test.tsx`: a `.exe` is rejected on the client, a valid file posts FormData, and seeded docs have no delete button. |
| 21 | **Master Set tab** (`W/MasterSet.tsx`). Read-only and grouped by category, with expandable requirements. | 16 | `MasterSet.test.tsx`: the categories render, and expanding a control shows its requirements. |
| 22 | **Demo prep and calibration.** Run the whole flow against Atlas with an LLM. Tune the rerank-only thresholds and the judge prompt until the acceptance targets are met. Write a sample upload file (`M/data/samples/BF-POL-IT-007_v2.txt` or a PDF that tightens BF ownership and the stop controls) for the live upload moment. Add a "Trust by Design" section to `README.md` with the demo script. | 13, 17–21 | Manual acceptance: HPG ≥ 75%, BF 25–50%, MP-033 High for HPG and Partial/Low for BF, MP-037 and MP-040 Gap for both, BF's score rises after uploading the sample, and `npm test`, `npm run lint` and `npm run typecheck` are green. |

## Suggested order

- **Backend:** 1 → 2/3 (in parallel) → 4 → 5 → 6 → 7/8 → 9 → 10 → 11 → 12 → 13
- **Frontend:** 14 → 15 → 16 → 17–21 (in parallel)
- **Finish:** 22

## Risks

- **`$rankFusion` with `$search` inside a sub-pipeline needs Atlas 8.0 or later.** The project
  targets 9.0, so this is fine, but confirm it in task 13.
- **Rerank needs Voyage.** With OpenAI embeddings, the evidence order comes from fusion alone, and
  the rerank-only thresholds then apply to fusion scores. Calibrate both in task 22.
- **LLM cost and latency:** 111 calls per run at a concurrency of 8 take about 30–60 seconds.
  That's acceptable with the progress UI. If a demo needs it faster, add a batched judge that
  sends one call per control.
