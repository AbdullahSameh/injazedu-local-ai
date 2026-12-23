# Knowledge base and retrieval (RAG)

**Date**: 2026-12-07 · **Revised**: 2026-12-10, with your decisions of 2026-12-08, and your clarifications, retention approval and
final decisions of 2026-12-10 (master plan §4.2–§4.5) · **Status**:
planning only. Nothing is implemented. · **Part of**: the planning package led by
[`../platform/intelligence-platform-master-plan.md`](../platform/intelligence-platform-master-plan.md), where the
labels, IDs, rules R-1…R-12, guarantees C-1…C-12 and issues ISS-NN are defined. Tenancy conventions come from
[`../platform/multi-tenant-architecture.md`](../platform/multi-tenant-architecture.md). · **Owns**: KB-M0…KB-M4 and
decisions KBD-01…KBD-14.

**What changed on 2026-12-08** (the approved re-scope, PD-25)
- **KB-M1 is model-free:** authoring, approval, full-text search and inserting approved answers into the composer.
  It needs PF-M3 and CM-M3, not PF-M2. Embeddings, hybrid retrieval, evaluation and the playground move to KB-M2,
  which needs PF-M2.
- **A new kind, `context_card`** (KBD-03): one short approved text the decision engine reads whole (DE arm 4s).
- **Editing and approval** rest with owner and admin until CM-M7 adds supervisors.
- **The stored-query class ships with KB-M1** (90 days proposed) and is purged through `purge_content()` (PF-M6b;
  R-11).
- **RLS comes later than KB-M1** (PF-M5, step 16); the tables are born with `tenant_id` and composite keys.

**What changed on 2026-12-10** (master plan §4.3)
- **One context card per tenant initially** (KBD-03). A card carries a scope, `tenant` only in v1, so cards per
  channel, course or department can be added later without changing the existing card.
- **Stored queries are a proposed class** (90 days), purged only after you approve its scope (multi-tenant §10.1
  row 9).

**What your retention approval of 2026-12-10 changed** (master plan §4.4)
- **The context card is approved** with its scope extensibility (KBD-03).
- **The stored-query class is approved at 90 days** (multi-tenant §10.1 row 9). Its purge is still switched on
  only by your explicit approval of its registered scope (MTD-20).

---

## 0. Executive summary

- **One tenant-scoped knowledge base** of approved, versioned, citable content (articles, FAQs, policies and
  **approved answers**), shared by the inbox, Telegram and the decision engine.
- **Only an approved, current version can ever be retrieved.**
- **Retrieval, in two steps** (PD-25):
  - KB-M1, model-free: full-text search over the normalised text, so agents can find and insert approved answers
    before any model is involved;
  - KB-M2: hybrid, pgvector (HNSW, cosine) plus full-text search, fused by Reciprocal Rank Fusion;
  - always filtered by tenant, collection, audience and approval, and every retrieval recorded for provenance.
- **Everything already in the stack is reused:**
  - the M1 gateway's `embed` lane;
  - the active `ollama-embeddinggemma-300m` profile (768 dimensions);
  - the Arabic normaliser;
  - the retrieval design of the paused assessment plan: core plan §10, its HNSW settings and its gates.
- **Three sources are kept apart:**
  1. the knowledge base;
  2. conversation context, which is never indexed;
  3. live InjazEdu business data, fetched per request through API tools and never stored here.
- **Capacity comes first.** Production runs one model in memory at a time, so a query embedding during live hours
  could unload the moderation LLM. PF-M2 (master plan §8, §14.3) must decide the runtime configuration before KB-M2
  depends on it. KB-M1 calls no model.
- **Order** (master plan §13.2):
  1. KB-M0: content, the context card and the evaluation set, operator, now.
  2. KB-M1: the model-free foundation, after PF-M3 and CM-M3 (step 10, during Messenger's App Review).
  3. KB-M2: embeddings, hybrid retrieval, evaluation and the playground, after PF-M2.
  4. KB-M3: knowledge suggestions in the inbox.
  5. KB-M4: optional reranker and Arabic tuning.

---

## 1. Verified findings

| Fact | Status | Evidence |
|---|---|---|
| pgvector is installed and asserted at baseline, but **no vector column exists** | **BUILT-OFF** | `apps/ai-api/alembic/versions/0001_baseline.py:1-27` (asserts the extension, created by `infra/postgres/initdb/00-extensions.sql`); revisions `0001`–`0013` (ISS-47) |
| Embedding profile `ollama-embeddinggemma-300m`: `embeddinggemma:300m-qat-q4_0`, 768 dimensions, batch 32, prefixes `title: none \| text: {text}` and `task: search result \| query: {text}`, **active** | **BUILT-OFF** (used only by scripts) | `apps/ai-api/app/scripts/seed_profiles.py:110-120` |
| Profile `ollama-bge-m3`, 1024 dimensions, **inactive** | Candidate | `seed_profiles.py:125-131` |
| The gateway's `embed` / `embed_many`, a machine-wide `embed` lane, a fake embedding provider | **LIVE** code | `apps/ai-api/app/application/gateway/`; `lanes.py:1-18` |
| Embedding baseline: 15.32 chunks/s, about 1,944-character passages, batch 32, **on the Mac**; unmeasured on the VPS | Measured (dev only) | `apps/ai-api/app/scripts/bench_embed.py` (ISS-16) |
| Production Ollama: `MAX_LOADED_MODELS=1`, `NUM_PARALLEL=1`, CPUs 1–5 | **LIVE** | `infra/docker-compose.prod.yml:53-81` (ISS-14, ISS-15) |
| The Arabic normaliser (seven steps) and redactor | **LIVE** in moderation | `apps/ai-api/app/application/moderation/text.py:63-75, 95-105`; `specs/003-tg-m0-moderation-foundation/contracts/moderation-text.md` |
| The core plan's retrieval design: 500–900-token structure-aware chunks with 80-token overlap; HNSW `m=16, ef_construction=64`, `ef_search=64`; hybrid with RRF; gates recall@5 ≥ 0.80 and MRR@10 ≥ 0.70; a Retrieval Tester UI | Planned for assessment, **PAUSED** | `docs/plan/core/final-injazedu-local-ai-code-agent-implementation-plan.md:572-573, 584, 587-600, 718-719, 833` |
| D-TG-12/13: no pgvector or RAG in moderation | **LIVE** decision | TG plan; kept (DE plan decides arm 4) |
| Textbooks, MCQ and assessment | **PAUSED** | out of scope here |

---

## 2. Scope, non-goals and the three sources

**In scope**
- Support knowledge: FAQs, policies, procedures, course facts, technical help, approved answers.
- Authoring, review and approval.
- Indexing.
- Full-text search (KB-M1), then hybrid retrieval (KB-M2).
- Evaluation, and a playground.
- Integration with the inbox and the decision engine.

**Non-goals**
- Textbooks, MCQ or assessment content.
- Indexing conversations.
- Storing InjazEdu business records.
- Generating answers. Generation is DE-M8, and gated.
- A separate vector database.
- Crawling websites automatically (❓ later).

**Three separate sources (KBD-13)**

| Source | What | Stored where | Indexed? |
|---|---|---|---|
| Knowledge base | Approved, versioned, citable content | `knowledge_*` tables | Yes |
| Conversation context | The messages of the current conversation or group thread | Communication / moderation tables | **Never** |
| Live business data | Enrolment, payment and certificate status for one person | The InjazEdu team's API, read per request (DE-M7) | **Never**, and never cached here |

---

## 3. Decisions (KBD)

| ID | Decision | Rejected | Rationale |
|---|---|---|---|
| KBD-01 | Postgres with pgvector and full-text search | A separate vector database (Qdrant, Weaviate) | One database, transactions, RLS, backups; the scale is small |
| KBD-02 | Collections → documents → **immutable versions**. Mutable drafts sit beside them. Review acts are append-only; state is derived in a view. Only the **approved, current, indexed** version is retrievable. A per-tenant setting can require four eyes (author ≠ approver). | Editing published rows in place | Trust, provenance, history, no partial states |
| KBD-03 | Kinds: `article`, `faq`, `policy`, `approved_answer`, `context_card`. An approved answer has the exact text, intent keys, a channel allowlist and a language. A **context card** (added 2026-12-08) is one short approved text per tenant (≤ 300 tokens): who the team is, what it handles, what is not the team's. It is never returned by search, never inserted or sent to a customer, and is read whole into a decision instruction's system message (DE plan `tg_ctx_v1c`, arm 4s); a run that uses it records the card's version in its context fingerprint. **One card per tenant initially** (approved 2026-12-10). Each card has a scope (`scope_kind`, `scope_ref`): `tenant` in v1; `channel`, `course` and `department` are reserved, so later cards are added without changing the tenant card. When they exist, a run reads the tenant card plus the most specific card that applies, within the budget, and records each card's version ❓. | One generic kind | Approved answers are **sent verbatim** (DE-M6), so they need their own rules; the card is read whole, not searched |
| KBD-04 | **One Python text kernel.** Moderation's normaliser and redactor move to `app/domain/text/`, and `app/application/moderation/text.py` re-exports them byte-identically. Moderation's tests run unchanged, plus a byte-identity corpus test. Each chunk stores its `normalizer_version`. No PHP or SQL copy of the normaliser is written. | Copying the code; a SQL port pinned by a parity test | One definition. A SQL port would need every Unicode format character listed by hand. |
| KBD-05 | Structure-aware chunking (`chunker_v1`): FAQ entries and approved answers stay atomic; sections split at headings; long sections split on paragraph boundaries into **200–600 tokens with about 15% overlap**, compared in KB-M2 against the core plan's 500–900/80 | Fixed windows | Support content is short and structured; smaller chunks cite more precisely |
| KBD-06 | One embedding table per dimension, keyed by `(chunk_id, model_profile_id)`. **In KB-M2** (amended 2026-12-08), `knowledge_embeddings_768` comes first, filled through the gateway's `embed` lane, with the profile's prefixes. bge-m3 (1024) is a measured candidate. **The runtime configuration and indexing schedule come from PF-M2, which KB-M2 needs.** | One table with a variable-dimension column; embeddings in KB-M1 | A pgvector index needs a fixed dimension; KB-M1 must not wait on the unmeasured runtime |
| KBD-07 | A stored, generated `tsvector` over the normalised text, with the `simple` configuration. ⚠ A Postgres `arabic` configuration is evaluated in KB-M2 if our image has one. | Stemming by default | Normalisation already folds letters; stemming is measured, not assumed |
| KBD-08 | **Hybrid retrieval:** vector top-30 and full-text top-30, fused by RRF (k = 60) into the top 8. A typed `RetrievalScope` becomes SQL filters: tenant, collections, visibility, audience, language, approved and current. HNSW `m=16, ef_construction=64`, with pgvector ≥ 0.8 iterative scans for filtered search. | Vector-only | Arabic keyword matches (course codes, names of procedures) matter; the core plan reached the same conclusion |
| KBD-09 | `retrieval_runs` (append-only) records every retrieval, from KB-M1: consumer, query SHA-256, the **redacted, normalised** query, scope, profile (NULL for full-text only), ranked chunk and version ids with their ranks and scores, latency, degraded flag. The stored queries are a data class (90 days, approved 2026-12-10) registered by KB-M1 and purged only through `purge_content()` (PF-M6b; R-7, R-11). | No provenance | Every suggestion and answer can be traced to its exact source version |
| KBD-10 | **Gates:** recall@5 ≥ 0.80 and MRR@10 ≥ 0.70 (core plan), with nDCG@10 reported. An **answerability** set of questions the base cannot answer measures the false-hit rate at the operating threshold. It gates suggestions in KB-M3 and is the input to DE-M6's stricter gate. Run by `make eval-retrieval`. | Judging quality by eye | Measured before use, as moderation's qualification is |
| KBD-11 | **The panel never retrieves by itself.** Agent search, suggestions and the playground write a request row that Python answers: **full-text only in KB-M1** (no model), hybrid from KB-M2. The panel shows the result on its next poll (the ⚡ picker polls every 1 s while a request is pending, within CM-M3's polling budget), with a target p95 ≤ 1.5 s from request to result. | A full-text query from PHP; calling the model from PHP | R-3; one normaliser; one retrieval code path |
| KBD-12 | **Re-indexing:** approval triggers indexing. In KB-M1 indexing is normalise, chunk and `tsvector`, with no model. From KB-M2, each embedding model gets its own table, a backfill and a cutover flag, and the old embeddings stay until the cutover is verified; full-text results continue during a backfill. A new chunker or normaliser version re-indexes every current version before the cutover. | Re-embedding in place | No retrieval gap; reversible |
| KBD-13 | The three sources stay separate (§2) | One index of everything | Privacy, staleness, PD-12 |
| KBD-14 | A reranker is optional (KB-M4). It is adopted only if it beats hybrid by a set margin (proposed +0.05 MRR@10) within the CPU latency budget. | Always rerank | A cross-encoder on CPU is expensive |

---

## 4. Architecture and flows

```
Authoring (panel)                       Indexing (Python)                       Retrieval (Python)
draft ─► submit ─► review event         approval ─► index job                     request row / DE call
  (knowledge_drafts)  (append-only)        normalise ─► chunk ─► tsvector (KB-M1)     ─► normalise
approve ─► immutable version             ─► embed, embed lane (KB-M2)               ─► FTS top-30 (KB-M1: top-8 by rank)
                                         ─► index state = indexed                    ∥ embed ─► vector top-30 (KB-M2)
retire ─► immediately unretrievable                                                  ─► RRF (k=60) ─► top-8 (KB-M2)
                                                                                     ─► Evidence + retrieval_runs
```

**Indexing**
- **KB-M1:** the full-text job (normalise, chunk, `tsvector`; no model) runs on `ai-worker`'s `default` queue.
- **From KB-M2:** the embedding step runs on `knowledge_index`, on the model-bound `ai-classifier` worker, at a lower
  priority than live moderation. Its window and batch size follow PF-M2.
- Each step is idempotent per (version, chunker version, profile or full-text): a rerun creates nothing new.
- A sweep in `ai-scheduler` re-dispatches approved versions that are not yet indexed (R-1).

**No retrieval gap.** The current version stays the latest approved **and indexed** version. A newer approval that
is not yet indexed does not replace it until indexing finishes. A **retire** takes effect at once, without waiting
for indexing.

**Degraded mode** (from KB-M2). If the embedding call fails or misses its deadline (breaker open, lane busy),
retrieval returns full-text results only, with `degraded = true`. In KB-M1 full-text is the whole answer and is not
degraded. Consumers see the flag: the decision engine treats it as an
uncertainty fact (DE plan DED-06).

---

## 5. Data model

Every table is tenant-owned with composite keys (multi-tenant plan §5). **AO** = append-only by REVOKE. KB-M1
creates every table except those marked KB-M2 or KB-M3.

| Table | Key columns | Notes |
|---|---|---|
| `knowledge_collections` | `name`, `visibility` (`agents` / `customers` / `both`), `audience_tags text[]`, `default_language`, `require_four_eyes` | An agents-only collection never feeds customer-facing evidence |
| `knowledge_documents` | `collection_id`, `kind`, `title`, `owner_user_id`, `review_due_at`, `created_at`; for a context card, `scope_kind` (`tenant` in v1; `channel`, `course`, `department` reserved) and `scope_ref` (NULL for `tenant`) | Partial unique `NULLS NOT DISTINCT` (`tenant_id`, `scope_kind`, `scope_ref`) where `kind = 'context_card'`: one card per scope |
| `knowledge_drafts` | `document_id`, `body_markdown`, `language`, `metadata jsonb`, `updated_by`, `updated_at` | Mutable working copy, autosaved |
| `knowledge_document_versions` | `document_id`, `version_no`, `body_markdown`, `language`, `metadata jsonb` (approved answers: `intent_keys`, `channels`), `content_sha256`, `authored_by`, `created_at` | **AO.** Created on "submit for review", never edited. |
| `knowledge_review_events` | `version_id`, `action` (`submitted` / `approved` / `rejected` / `retired`), `actor_user_id`, `note`, `pii_lint jsonb`, `occurred_at` | AO |
| `knowledge_version_index` | `version_id`, `chunker_version`, `normalizer_version`, `model_profile_id` (**NULL = the full-text index**, KB-M1), `state` (`pending` / `indexed` / `failed`), `attempts`, `error_class`, `indexed_at` | Unique `NULLS NOT DISTINCT` (`tenant_id`, `version_id`, `chunker_version`, `model_profile_id`), so one full-text row per version and chunker (Postgres 16) |
| `knowledge_chunks` | `version_id`, `chunker_version`, `ordinal`, `heading_path`, `text_display`, `text_normalized`, `token_estimate`, `tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', text_normalized)) STORED`, `normalizer_version` | AO. Unique (`tenant_id`, `version_id`, `chunker_version`, `ordinal`). GIN on `tsv`. |
| `knowledge_embeddings_768` (KB-M2) | `chunk_id`, `model_profile_id`, `embedding vector(768)`, `created_at` | PK (`chunk_id`, `model_profile_id`). HNSW `vector_cosine_ops`, `m=16, ef_construction=64`. |
| `retrieval_requests` | `requested_by_user_id`, `consumer`, `query` (purgeable; 90 days, approved), `query_purged_at`, `scope jsonb`, `state`, `retrieval_run_id`, `created_at` | The panel's request rows (KBD-11) |
| `retrieval_runs` | KBD-09 fields (the redacted query purgeable; 90 days, approved); `degraded`, `empty`, `latency_ms` per stage, `model_run_id` (NULL for full-text only) | AO, except the purgeable column (R-7) |
| `knowledge_feedback` (KB-M3) | `retrieval_run_id`, `chunk_id`, `verdict` (`helpful` / `not_helpful` / `inserted`), `user_id`, `occurred_at` | AO |
| `knowledge_eval_items` (KB-M2) | `set_name`, `question` (redacted at entry), `language`, `expected_document_ids bigint[]`, `answerable bool`, `created_by` | ❓ Or kept outside the repository as JSONL. A set is pinned by the SHA-256 of its export. Its retention is G19. |

**Views**
- `knowledge_version_state`: the latest review act per version.
- `knowledge_current_versions`: per document, the latest approved, not retired version that is indexed for the
  active chunker's full-text index and, once KB-M2's cutover flag names a profile, for that profile too. Context
  cards are excluded: they have their own read path (KBD-03).

**Data classes (R-11).** KB-M1 registers the stored queries (`retrieval_requests.query` and the redacted query on
`retrieval_runs`) as one class, with a period of 90 days (approved 2026-12-10), purged through `purge_content()` (PF-M6b) only after you approve its
scope (multi-tenant §10.1 row 9, MTD-20).
Approved content is tenant-authored and kept while current; retired versions are kept for provenance, and the PII
lint at approval keeps personal data out of them.

---

## 6. Retrieval design

```sql
-- Sketch (KB-M2). RLS adds tenant_id; :scope expands to collection, visibility, audience, language filters.
SET LOCAL hnsw.ef_search = 64;
SET LOCAL hnsw.iterative_scan = relaxed_order;          -- pgvector ≥ 0.8, filtered ANN
WITH vec AS (
  SELECT c.id, row_number() OVER (ORDER BY e.embedding <=> :qvec) AS r
  FROM knowledge_embeddings_768 e
  JOIN knowledge_chunks c            ON (c.tenant_id, c.id) = (e.tenant_id, e.chunk_id)
  JOIN knowledge_current_versions cv ON (cv.tenant_id, cv.version_id) = (c.tenant_id, c.version_id)
  WHERE e.model_profile_id = :profile AND c.chunker_version = cv.chunker_version AND <scope filters on cv>
  ORDER BY e.embedding <=> :qvec
  LIMIT 30
), fts AS (
  SELECT c.id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv, q) DESC) AS r
  FROM knowledge_chunks c
  JOIN knowledge_current_versions cv ON (cv.tenant_id, cv.version_id) = (c.tenant_id, c.version_id),
       plainto_tsquery('simple', :qnorm) q
  WHERE c.tsv @@ q AND c.chunker_version = cv.chunker_version AND <scope filters on cv>
  ORDER BY ts_rank_cd(c.tsv, q) DESC
  LIMIT 30
)
SELECT id, sum(1.0 / (60 + r)) AS rrf
FROM (SELECT * FROM vec UNION ALL SELECT * FROM fts) u
GROUP BY id ORDER BY rrf DESC LIMIT 8;
```

In KB-M1 only the `fts` arm runs, and its top 8 are returned in rank order.

**Evidence returned to consumers**
- `retrieval_run_id`.
- Per item:
  - chunk, version and document ids;
  - kind, title, heading path and display text;
  - RRF score and both ranks;
  - collection, visibility and approval time;
  - for approved answers, the answer id and its intent keys.
- Facts for answerability: `empty`, `degraded`, `top_rrf`, `margin` (top-1 minus top-2), `approved_answer_match`.

---

## 7. Arabic normalisation and chunking

- **Full-text search** uses the full seven-step normaliser on both the chunks and the query: NFKC, format-character
  strip, tatweel, tashkeel, letter folding, digits, repetition collapse. The query and the chunks always match the
  same way.
- **Embeddings** get light cleanup only: NFKC, format characters and whitespace. Letter folding may hurt the
  embedding model. KB-M2 measures light against full normalisation.
- **Changing a normaliser** creates a new `normalizer_version`, a re-index, then a cutover (KBD-12).
- **Chunk text** for embedding is prefixed with its heading path ("Title › Section"). Whether the document prefix
  should carry the real title (`title: {title} | text: …`) instead of the profile's `title: none` is measured in
  KB-M2.
- **Token counts** are estimated from characters, with an Arabic and an English ratio measured in KB-M1.

---

## 8. Evaluation and the playground

**Sets (KB-M0 supplies them; ❓ sizes, G8)**
- **Answerable:** at least 100 real questions with their expected documents, at least 70% in Arabic, in the
  phrasing customers actually use, redacted.
- **Unanswerable:** at least 50 questions the base must not answer.
- **Variants:** paraphrases and dialect forms.

**Metrics**
- recall@5, recall@10, MRR@10, nDCG@10, per language.
- The false-hit rate on the unanswerable set at the operating threshold, with a Wilson 95% interval.
- Latency p50/p95 per stage: normalise, embed, vector, full-text, fusion.

**Gates (KB-M2)**
- recall@5 ≥ 0.80 and MRR@10 ≥ 0.70 on the answerable set.
- A false-hit rate for agent suggestions at a threshold you choose. Proposed: ≤ 10%, with the upper bound reported.
- Automatic answers need DE-M6's stricter gate.

**`make eval-retrieval SET=… CONFIG=…`**
- Read-only, like `make qualify`.
- It prints versions (chunker, normaliser, profile, policy), the set's SHA-256 and every metric.
- Two runs on the same inputs give the same report.

**Comparisons in KB-M2**
- Vector-only, full-text-only and hybrid.
- 200–600 against 500–900-token chunks.
- Light against full normalisation for embeddings.
- `simple` against `arabic` full-text configuration (⚠ if available).
- embeddinggemma against bge-m3, if PF-M2 shows the memory exists.

**The playground** (panel)
- A query box and a scope selector.
- Side-by-side vector, full-text and fused results, with ranks and scores.
- "Save as evaluation item".

It works through request rows (KBD-11).

---

## 9. Panel UI (`/inbox` → Knowledge)

- **Collections and documents:** state, owner and review-due date.
- **Editor:** Markdown, RTL-aware, `dir="auto"` per field, autosaving the draft.
- **Submit for review → review screen:**
  - a diff against the current approved version;
  - PII-lint warnings from the redactor (phone numbers, emails, handles found in the content);
  - approve or reject with a note;
  - four eyes when the collection requires it.
- **Retire** takes effect at once.
- **Approved answers:** intent keys, channels, languages and the exact text, with a preview of how it will look.
- **The context card:** one per tenant in v1 (scopes later, KBD-03), with the same review and a token count against
  its 300-token budget.
- **In the composer (KB-M1):** the ⚡ picker's knowledge tab searches approved answers and articles by full text,
  previews one, and inserts it; the agent may edit it and sends it as their own message (omnichannel §8.2).
- **Also:** review-due reminders; from KB-M2, the playground and evaluation results (read-only).

Permissions follow multi-tenant plan §7.2. With the three pilot roles, owner and admin edit and approve, and agents
may suggest a draft; four eyes means the approver is not the author. From CM-M7, supervisors edit, and approve where
the tenant allows. Every string goes through `__()` with an `ar.json` entry (`PanelTranslationCoverageTest`).

---

## 10. Contracts with consumers

| Consumer | Uses | Milestone |
|---|---|---|
| Inbox: the ⚡ picker's full-text search, inserting an approved answer into the composer. The agent still sends, and the policy engine still applies. | Evidence via request rows (full-text) | KB-M1 |
| Inbox: hybrid search and suggested articles | Evidence via request rows | KB-M3 |
| Decision engine, arm 4s of the evaluation (AI + context + the context card) | The approved card's text and version id | DE-M1b (needs KB-M1) |
| Decision engine, arm 4 of the evaluation (AI + context + retrieved knowledge) | Evidence + answerability facts | DE-M1b (needs KB-M2) |
| Decision engine, support assist and approved replies | Evidence; `approved_answer_match` | DE-M5, DE-M6 |
| Decision engine, grounded generation | Evidence only from customer-visible collections | DE-M8 (gated) |
| Telegram moderation | Nothing live, unless arm 4s or 4 earns it in DE-M1b **and** you approve; live retrieval also needs D-TG-12/13 lifted (master §11) | DE-M2+ |

**The contract**
- The consumer passes a `RetrievalScope`. Tenant and visibility are mandatory.
- It receives Evidence, and never raw SQL access.
- It records `retrieval_run_id` with its own decision.

---

## 11. Security, privacy and failure handling

**Security and privacy**
- **Knowledge text is data.** When it reaches a model it is quoted evidence inside the user message, never
  instructions (DE plan §11).
- **PII lint at approval.** The approver confirms any warning.
- **Visibility.** Agents-only collections never appear in customer-facing evidence (tested).
- **Tenant isolation.** `tenant_id` and composite keys from KB-M1, with the application layer of the leakage suite
  (PF-M3). RLS arrives with PF-M5 (step 16, after KB-M1), which enables it on these tables with the rest;
  `create_tenant()` refuses a real second tenant until then (multi-tenant MTD-18).
- **Queries.** Stored redacted and normalised; a registered data class purged through `purge_content()` (PF-M6b),
  at 90 days (approved 2026-12-10), only once you approve its registered scope (MTD-20).
- **Audit.** Approvals and retirements are audited.

| Failure | Behaviour |
|---|---|
| Indexing fails | The previous indexed version stays current; retried with backoff; alert after N attempts |
| Embedding unavailable | Full-text only, `degraded = true` |
| A new normaliser, chunker or model | Parallel index, verification, cutover flag (KBD-12) |
| An unapproved or retired version in a query path | Impossible by the view; tested on every path (KB-M1-A1) |
| Live LLM eviction by an embedding call (KB-M2) | Prevented by PF-M2's configuration. If none fits, live queries use full-text only and hybrid runs off-peak. KB-M1 makes no model call. |

---

## 12. Milestones

### KB-M0 — Content and evaluation set (operator, starts now)

**Operator**
- **KB-M0-O1** Inventory the content: FAQs, policies, procedures, course facts, technical help.
- **KB-M0-O2** Name owners and approvers, and decide on four eyes (G8).
- **KB-M0-O3** Collect at least 100 real questions with their expected sources, and at least 50 the base cannot
  answer. Redact them. Keep them outside the repository until KB-M2 provides the table.
- **KB-M0-O4** Decide languages and which collections customers may see.
- **KB-M0-O5** Draft the context card (KBD-03): who the team is, what it handles, and what is not the team's (for
  Telegram, Policy D′: outside institutions are not the team's).

**Engineering**
- **KB-M0-E1** A template for the inventory and the question set (documentation only).

**Acceptance**
- **KB-M0-A1** An inventory with an owner per item.
- **KB-M0-A2** Approvers named.
- **KB-M0-A3** The question sets exist, with counts per language.
- **KB-M0-A4** A draft context card exists.

### KB-M1 — Knowledge foundation, model-free

**Needs:** PF-M3 (tenancy, the three roles) and CM-M3 (the composer). It does **not** need PF-M2: it calls no model
(amended 2026-12-08, PD-25). In the default order it is step 10, during Messenger's App Review.

**Engineering**
- **KB-M1-E1** An expand-only revision: §5's tables and views except those marked KB-M2 or KB-M3; REVOKE on the
  append-only tables; the stored-query class registered with its purge (R-11).
- **KB-M1-E2** The shared text kernel extraction (KBD-04), with the check.sh allowlist amendment (master §11).
- **KB-M1-E3** `chunker_v1` and the token ratio measurement.
- **KB-M1-E4** The full-text indexing actor (normalise, chunk, `tsvector`; no model) and its sweep.
- **KB-M1-E5** Authoring, review, approval and retirement screens, with the PII lint (owner and admin; agents
  suggest).
- **KB-M1-E6** Conformance and the `scripts/check.sh` rules for knowledge.
- **KB-M1-E7** Full-text search through request rows (KBD-11), answered in Python with `RetrievalScope` and Evidence,
  recorded in `retrieval_runs`; the ⚡ picker's knowledge tab that previews and inserts an approved answer into the
  composer.
- **KB-M1-E8** The `context_card` kind (KBD-03) with its scope columns (`tenant` only in v1), its review, and a read function for the decision engine (DE-M1b's
  arm 4s).

**Operator**
- **KB-M1-O1** Approve the schema.
- **KB-M1-O2** Try authoring and approving five documents.
- **KB-M1-O3** Approve the first approved answers and the context card.

**Acceptance**
- **KB-M1-A1** No query path can return a draft, unapproved, retired or unindexed version (a test per path).
- **KB-M1-A2** *Moved to KB-M2 on 2026-12-08* (KB-M2-A6), since KB-M1 calls no model.
- **KB-M1-A3** Moderation's normaliser tests are unchanged, and the byte-identity corpus test passes.
- **KB-M1-A4** Re-running indexing creates no duplicate chunks or index rows.
- **KB-M1-A5** UPDATE and DELETE are refused on the append-only tables.
- **KB-M1-A6** Retirement removes a document from every query path at once.
- **KB-M1-A7** A full-text request is answered within p95 ≤ 1.5 s on the VPS, and KB-M1 makes no model call (the fake
  gateway records zero calls in every KB-M1 test).
- **KB-M1-A8** An inserted approved answer is sent only through the outbox and the policy engine (test).
- **KB-M1-A9** The stored-query class is registered, and its purge runs only through `purge_content()` (test).
- **KB-M1-A10** The context card is never returned by search and never offered for insertion (test).
- **KB-M1-A11** A second context card for the same scope is refused, and so is any scope other than `tenant` in v1
  (tests).

**Rollback.** Hide the Knowledge section and the ⚡ picker's knowledge tab; downgrade the revision while nothing
depends on it.

### KB-M2 — Embeddings, hybrid retrieval, evaluation and the playground

**Needs:** KB-M1, KB-M0 and PF-M2 (the runtime configuration and the query-embedding budget).

**Engineering**
- **KB-M2-E1** `knowledge_embeddings_768`, the embedding step on `knowledge_index` with a backfill of every current
  version, the hybrid retrieval service and the cutover flag (KBD-12).
- **KB-M2-E2** Hybrid results in the existing request rows and `retrieval_runs` (per-stage latency, `degraded`).
- **KB-M2-E3** `make eval-retrieval`, `knowledge_eval_items` and the report.
- **KB-M2-E4** The §8 comparisons.
- **KB-M2-E5** The playground.
- **KB-M2-E6** The leakage tests for knowledge retrieval.

**Operator**
- **KB-M2-O1** Author and approve the content.
- **KB-M2-O2** Load the question sets.
- **KB-M2-O3** Review the evaluation and choose the suggestion threshold.

**Acceptance**
- **KB-M2-A1** recall@5 ≥ 0.80 and MRR@10 ≥ 0.70 on the answerable set, with Arabic reported separately.
- **KB-M2-A2** The false-hit rate is reported with a 95% interval, and the threshold you choose is recorded.
- **KB-M2-A3** Tenant and visibility leakage tests pass.
- **KB-M2-A4** End-to-end retrieval p95 ≤ 800 ms including the query embedding (proposed; confirmed against PF-M2's
  budget).
- **KB-M2-A5** The report is reproducible from pinned versions and the set's SHA-256.
- **KB-M2-A6** (moved from KB-M1-A2) Query-embedding p95 is measured on the VPS under PF-M2's chosen configuration,
  with no LLM reload seen in `ollama ps` during an hour of mixed load.
- **KB-M2-A7** During the backfill and after the cutover there is no retrieval gap: full-text results continue
  until a version's embeddings are indexed (test).

**Rollback.** Turn the cutover flag back: the ⚡ picker returns to full-text results. Hybrid retrieval has no other
consumer until KB-M3.

### KB-M3 — Knowledge suggestions in the inbox

**Needs:** KB-M2 and CM-M3.

**Engineering**
- **KB-M3-E1** A knowledge panel in the conversation view, with hybrid search (KB-M1's ⚡ search becomes hybrid at
  the cutover).
- **KB-M3-E2** Suggested articles for the open conversation, on request or automatically when a conversation opens.
  Automatic only if PF-M2's budget allows.
- **KB-M3-E3** Insert a suggested approved answer into the composer, through KB-M1's insert path.
- **KB-M3-E4** Feedback events (`knowledge_feedback`).

**Operator**
- **KB-M3-O1** Ask the pilot agents to use it.
- **KB-M3-O2** Review the feedback monthly.

**Acceptance**
- **KB-M3-A1** PHP tests pass: no `Http::`, translation coverage.
- **KB-M3-A2** Suggestions appear within 2 s at p95 of the request.
- **KB-M3-A3** An inserted answer is sent only through the outbox and the policy engine (test).
- **KB-M3-A4** Usage is reported: insert and helpful rates per collection. No gate.

**Rollback.** Hide the panel sections.

### KB-M4 — Reranker and Arabic tuning (optional)

**Needs:** KB-M2.

**Engineering**
- **KB-M4-E1** Evaluate a CPU reranker and the Arabic full-text configuration against KBD-14's margin.

**Operator**
- **KB-M4-O1** Decide whether to adopt.

**Acceptance**
- **KB-M4-A1** A decision report with metrics and latency. Adopted only above the margin and within budget.

### Constitution Check

| Milestone | 1. High-risk behaviour tested · exempt | 2. Database tests | 3. `injazedu/` | 4. Git | 5. Traceable |
|---|---|---|---|---|---|
| KB-M0 | None (operator) · docs exempt | None | No | Operator | §12 KB-M0 |
| KB-M1 | Approval visibility on every path, immutability, idempotent indexing, the normaliser byte identity, no model call, the insert path through the outbox, the query-class purge, the card never searchable | `injaz_ai_test`; the fake gateway asserts zero calls | No | Operator | §12 KB-M1; its own spec |
| KB-M2 | Retrieval scope filters, fusion, leakage, the cutover without a gap, the eval command's arithmetic | `injaz_ai_test`; embeddings from the fake provider | No | Operator | §12 KB-M2 |
| KB-M3 | Panel acts, outbox path, translation | `injaz_ai_test` (`DatabaseTransactions`) | No | Operator | §12 KB-M3 |
| KB-M4 | The evaluation arithmetic | `injaz_ai_test` | No | Operator | §12 KB-M4 |

---

## 13. Operator actions

| When | Action | Ref |
|---|---|---|
| Now | Inventory the content; name owners and approvers; decide on four eyes | KB-M0-O1, O2 |
| Now | Collect the answerable and unanswerable question sets (redacted, outside the repository) | KB-M0-O3 |
| Now | Decide languages and customer-visible collections | KB-M0-O4 |
| Now | Draft the context card | KB-M0-O5 |
| PF-M2 | Approve the benchmark window, which KB-M2 depends on | master §14.3 |
| KB-M1 | Approve the schema; try authoring and approval; approve the first answers and the card | KB-M1-O1…O3 |
| KB-M2 | Author and approve the content; load the sets; choose the suggestion threshold | KB-M2-O1…O3 |
| KB-M3 | Agents use it; monthly feedback review | KB-M3-O1, O2 |
| KB-M4 | Decide on the reranker | KB-M4-O1 |
| Ongoing | Review documents when they fall due | — |

---

## 14. Deployment, capacity, migration and rollback

- **Deployment.** Revisions are expand-only, deployed with `deploy.sh`. KB-M1's full-text indexing runs on
  `ai-worker`. From KB-M2 the `knowledge_index` queue is added to `ai-classifier`, below the moderation queues in
  priority.
- **Capacity.** KB-M1 needs no model. From KB-M2 it depends on PF-M2's outcome:

  | PF-M2 outcome | KB behaviour |
  |---|---|
  | Both models fit resident (`MAX_LOADED_MODELS=2`) or a separate embedding container fits | Hybrid at all hours; indexing at low priority any time |
  | Neither fits | Live queries are full-text only (`degraded`); hybrid and indexing run in an off-peak window; DE arm 4 is evaluated offline only |

- **Model change.** A new table or profile, a backfill, verification, then the cutover flag. The old embeddings are
  kept until verified (KBD-12).
- **Rollback.** Turn the cutover flag back; hide the UI; downgrade only unused revisions. Moderation is unaffected
  (C-1, C-2), and the normaliser extraction is byte-identical (KB-M1-A3).

## 15. Risks, limitations and open decisions

| Risk | Control |
|---|---|
| Thin or stale content | Owners, review-due dates, feedback, unanswerable-set monitoring |
| Weak Arabic or dialect retrieval | Hybrid search, normalisation, variant sets, KB-M4 |
| CPU capacity | PF-M2; degraded mode; GPU triggers (master §8.4) |
| PII inside content | PII lint at approval |
| The evaluation set does not represent real questions | Real phrasing, refreshed from pilot conversations through a redacted sampling step (❓) |
| Approver bandwidth | Four eyes optional per collection; only owner and admin approve until CM-M7 |
| Full-text misses paraphrases and dialect forms in KB-M1 | Agents see the gap through the ⚡ picker; KB-M2's hybrid retrieval and variant sets |

**Limitations**
- No generation before DE-M8.
- No automatic crawling.
- No cross-tenant shared knowledge.
- Full-text search only until KB-M2.

**Open decisions**
- G8: approvers and four eyes.
- G19: how long the evaluation sets are kept.
- Set sizes and where the sets live.
- When to add context cards per channel, course or department (KBD-03); the scope columns exist from KB-M1.
- The suggestion threshold.
- Whether suggestions are automatic.
- Whether to crawl the website later.

---

## Appendix — Sources

**Repository** (✅ checked 2026-12-07)
- `apps/ai-api/app/scripts/seed_profiles.py`
- `apps/ai-api/app/scripts/bench_embed.py`
- `apps/ai-api/app/application/moderation/text.py`
- `apps/ai-api/alembic/versions/0001_baseline.py`
- `infra/docker-compose.prod.yml`
- `docs/plan/core/final-injazedu-local-ai-code-agent-implementation-plan.md` §8, §10

**External** (⚠ re-check the exact syntax when KB-M1 starts)
- pgvector's README: HNSW options and iterative index scans from 0.8 (`github.com/pgvector/pgvector`).
- PostgreSQL full-text search (`postgresql.org/docs/16/textsearch.html`).
- Reciprocal Rank Fusion: Cormack, Clarke and Büttcher, SIGIR 2009.
