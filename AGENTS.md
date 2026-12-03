# AGENTS.md — LLM & Agent Codebase Guide (`KKTC_Meclis_Tutanak`)

> Authoritative architecture, module/function map, data schemas, operational guardrails, and backlog for any LLM or engineer continuing this project.
> Last verified: **2026-12-03** (Git `main` @ `06c4fb8`).

---

## 1. Project Summary & Live Endpoints

A serverless, bicommunal open-data search engine and dataset covering **66+ continuous years (`1960–2026+`)** of parliamentary debates across **both** Cypriot legislatures:

* **North / Kıbrıs Türk Meclisleri (`1963–2026`):** Türk Cemaat Meclisi (`TCM`), Kıbrıs Türk Yönetimi (`KTY`), KTFD Kurucu Meclisi (`KTFD_KM`), KTFD Meclisi (`KTFD`), KKTC Kurucu Meclisi (`KKTC_KM`), KKTC Cumhuriyet Meclisi (`KKTC`, Terms `1–10`), and Ara Dönem (`KKTC_ARA`).
* **South / Kıbrıs Cumhuriyeti Temsilciler Meclisi (`1960–2026+`, `13/13` terms):** `KC` (`1960–1970` `Α΄`), `KC:2` (`1970–1976` `Β΄`) through `KC:12` (`2021–2026` `ΙΒ΄`), plus active `KC:13` (`2026–2031` `ΙΓ΄`), storing verbatim Greek originals (`text`) alongside NLLB-200 Turkish translations (`text_tr`).

### Live URLs & Identifiers (Non-Secret)

| Resource | Identifier / URL |
| :--- | :--- |
| **Primary Web App** | https://kktcmeclisarsivi.org |
| **HF Static Space** | https://huggingface.co/spaces/stevevaius/KKTC-Meclis-Tutanak-Arama (`https://stevevaius-kktc-meclis-tutanak-arama.static.hf.space`) |
| **HF Dataset (CC BY 4.0)** | https://huggingface.co/datasets/stevevaius/KKTC_Meclis_Tutanak |
| **GitHub Repo** | https://github.com/RYucel/kktc-meclis-tutanak (`main`) |
| **Machine-Readable Guide** | https://kktcmeclisarsivi.org/llms.txt |
| **Sitemap / Robots** | https://kktcmeclisarsivi.org/sitemap.xml (`704` URLs) · https://kktcmeclisarsivi.org/robots.txt |
| **Cloudflare Worker** | `kktc-meclis-arsivi` (Account ID: `3adce1fdf3885b264010d2b5dcf69f79`, Zone ID: `cfa303c2ef1c015be1ecff408f99d755`) |
| **Cloudflare Analytics Engine** | Binding `ANALYTICS`, dataset `meclis_events`, RUM Site Tag `495dedd2a8ca4acbbd4bc84fed80f7d2` |
| **Google Search Console** | Submitted `https://kktcmeclisarsivi.org/sitemap.xml` on `2026-12-02` → `Status: Success` |
| **Weekly Auto-Sync Job** | Windows Task Scheduler `KKTC_Meclis_Tutanak_Sync` (Mondays 10:00 + `StartWhenAvailable` → `scripts/run_sync.ps1` → `src/sync_incremental.py`) |

---

## 2. Verified Live Metrics (`2026-12-03`)

Queried live from `kktcmeclisarsivi.org/*.json` after `KC:13` bicommunal auto-sync:

* **Total speeches:** **`1,761,331`** (`1,283,172` North + `478,159` South / `KC`) · **`144,570,691`** words
* **Total sittings:** **`6,322`** distinct sittings in `speeches.parquet` / `terms_index.json` (`3,719` North + `2,603` South; **`6,075`** rows in `documents.parquet`)
* **Date coverage:** **`1960-08-16`** – **`2026-10-08`** (`latest_doc_id`: `KC:13` sitting #3)
* **Terms (`terms_index.json`):** **`31`** (`18` North + `13` South — `KC`–`KC:12` complete + active `KC:13` `ΙΓ΄`, first 3 sittings `2026-09-17..2026-10-08`)
* **Speakers (`speakers_index.json`):** **`7,611`** total entries (`704` verified real persons, **`98.87%`** verified turn share)
* **Topics & Milestones:** **`20`** consolidated topics (`92` concepts) · **`14`** historical comparative milestones
* **Sitemap (`sitemap.xml`):** **`704`** canonical URLs (includes `/donem/KC-13`)
* **Translation QA (`src/cy_translate.py` + `src/cy_translate_nllb.py`):** `0` leftover Greek-script lines, `0` missing `text_tr` on Greek speeches, and `0` Greeklish/English defects remaining across all `478,159` `KC` speeches (enforced at ingestion time by `is_valid_turkish_translation()`).

---

## 3. End-to-End Architecture & Data Flow

```text
NORTH SOURCES (Turkish)                        SOUTH SOURCES (Greek)
evrakcm.gov.ct.tr + cm.gov.ct.tr/Tutanaklar    parliament.cy (1960–2026+ current & archive)
        │                                               │
        ▼                                               ▼
extract_text.py / ole_doc_fallback.py          cy_modern.py (PyMuPDF + ToUnicode repair + OCR)
        │                                      cy_parse.py  (1960–1964 historic volumes)
        ▼                                               │
parse_speakers.py (speaker turns + chair)      PeriodSpeakerResolver + parse_sitting()
        │                                               │
        ▼                                               ▼
speaker_resolution.py (3rd-pass OCR rescue     cy_translate_nllb.py (RTX 3060 / Kaggle NLLB-200 FP16)
  against data/official_rosters.json)          + cy_translate.py (is_valid_turkish_translation gate)
        └──────────────────────────┬────────────────────┘
                                   ▼
       sync_incremental.py / reprocess_docs.py / recanonicalize.py / build_dataset.py
                                   │
           ┌───────────────────────┴───────────────────────┐
           ▼                                               ▼
HF Dataset: stevevaius/KKTC_Meclis_Tutanak     HF Static Space: KKTC-Meclis-Tutanak-Arama
  • data/speeches.parquet (sorted ZSTD)          • index.html (DuckDB-WASM UI + 5 WebMCP tools)
  • data/documents.parquet                       • speakers_index.json, terms_index.json
  • data/speakers.parquet                        • topics_index.json, speaker_topics.json
  • terms_cache/*.parquet (per-term shards)      • mp_bios.json, llms.txt, og-image.png
  • README.md (bicommunal dataset card)                    │
                                                           ▼
                                               Cloudflare Worker (cloudflare/worker.js)
                                               https://kktcmeclisarsivi.org
                                                 • Edge-SSR HTMLRewriter (/konusmaci, /donem,
                                                   /karsilastir, /gundem) + Schema.org JSON-LD
                                                 • GET/HEAD /sitemap.xml (caches.default) & /robots.txt
                                                 • POST /api/event → Analytics Engine (meclis_events)
```

---

## 4. Complete Module & Function Reference

> **Important directory distinction:** Live web UI lives in **`space_static/`**. The top-level **`space/`** folder is a **DEPRECATED Docker prototype** — do NOT edit `space/` for live changes.

### 4.1 North (KKTC) Ingestion & Parsing (`src/`)

| File | Purpose & Key Public Functions / Classes |
| :--- | :--- |
| `src/crawl_manifest.py` | Crawls `evrakcm.gov.ct.tr` SharePoint library to `data/manifest.jsonl`. Key: `fetch_html`, `get_next_page_url`, `parse_items_on_page`, `list_folder_all_pages`, `classify_folder`, `crawl_subtree`, `main`. |
| `src/download_files.py` | Resumable concurrent downloader with SHA-256 verification. Key: `sha256_file`, `detect_magic`, `download_one`, `main`. |
| `src/extract_text.py` | Extracts clean text from `.docx`, `.doc`, `.rtf`, `.pdf` and classifies OCR quality (`pdf_digital`, `pdf_embedded_ocr`, `pdf_needs_ocr`). Key: `normalize_turkish_text`, `detect_magic`, `extract_paragraph_xml`, `extract_docx`, `looks_letter_spaced`, `rebuild_letter_spaced_page`, `extract_pdf`, `clean_word_text`, `WordComExtractor`. |
| `src/ole_doc_fallback.py` | Pure-Python MS-CFB (OLE2) & Word 6/95 / corrupted `.doc` fallback extractor (zero MS Word dependency). Key: `CFBReader`, `extract_ole_doc_text`. |
| `src/parse_speakers.py` | Parses North minutes into structured speaker turns & chair handoffs (`Başkanlık Kürsüsünü ... devreder`). Key: `fix_turkish_mojibake`, `collapse_spaced_letters`, `extract_date`, `extract_birlesim`, `parse_oturum_line`, `clean_person_name`, `looks_like_chair_declaration`, `parse_speaker_label`, `parse_document`. |
| `src/ocr_quality.py` | Scores OCR text quality and builds OCR typo variant lookup (`ocr_variants.json`) for tolerant search. Key: `tr_lower`, `build_vocab`, `score_text`, `build_ocr_variants`, `main`. |
| `src/reocr_vlm.py` | Optional vision-LLM (Gemini) page re-OCR utility for heavily degraded scans. Key: `clean_mogan_markdown`, `transcribe_openai`, `cached_pages`, `render_page_image`, `pick_pages`, `main`. |

### 4.2 South (Republic of Cyprus / `KC`) Ingestion, Parsing & NLLB Translation (`src/` & `notebooks/`)

| File | Purpose & Key Public Functions / Classes |
| :--- | :--- |
| `src/cy_parse.py` | Historic `1960–1964` (`KC` `Α΄`) bilingual Greek/Turkish minutes parser. Key: `strip_accents`, `shape`, `script_of`, `fold_tr`, `resolve_label`, `is_label`, `find_date`, `greek_header`, `join_hyphens`, `parse`, `main`. |
| `src/cy_modern.py` | Core parser for `1964–2026+` (`KC`–`KC:13+`) `parliament.cy` PDFs (digital, broken Word-2007 `/ToUnicode` CMap repair, and Tesseract `ell` OCR volumes). Key: `normalize_greek_pdf_text`, `clean_greek_token`, `transliterate_greek_word`, `greek_fullname_to_turkish`, `needs_tounicode_repair`, `fix_broken_tounicode`, `extract_sitting_pages`, `extract_header_meta`, `harvest_attendance_names`, `harvest_attendance_with_parties`, `PeriodSpeakerResolver`, `classify_speaker_line`, `parse_sitting`, `parse_toc_date`, `extract_consolidated_sittings`, `parse_ocr_sitting_date`, `extract_ocr_volume_sittings`, `build_consolidated_period`. Uses dynamic `tail_win = max(12, min(45, len(pages) // 5 + 8))` so long TOCs (e.g. 418-page `ΙΓΑ 1`) never bleed into speech text. |
| `src/cy_build.py` | Converts `cy_parse.py` JSONL output into unified KKTC Parquet-compatible `documents` + `speeches` rows. Key: `slug`, `build`, `main`. |
| `src/cy_translate.py` | Content-addressed Greek→Turkish chunk cache (`data/cy_translations/cache*.jsonl`), chunking, and strict translation quality validator. Key: `has_greek`, `chunk_hash`, `split_greek_chunks`, `load_cache`, `lookup_translation`, `detect_translation_defect`, `is_valid_turkish_translation`. |
| `src/cy_translate_nllb.py` | Local RTX 3060 CTranslate2 NLLB-200 FP16 translator (with automatic CPU `int8` fallback) and Turkish parliamentary terminology polisher. Key: `normalize_greek_for_nllb`, `polish_turkish_output`, `split_chunk_to_sentences`, `reassemble_paragraphs`, `ensure_cuda_dlls`, `translate_speeches_with_nllb` (reused by `sync_incremental.py`), `main`. |
| `src/export_colab_queue.py` | Exports uncached Greek chunks into compact `.jsonl.gz` queue for Colab/Kaggle workers. Key: `build_queue`, `main`. |
| `notebooks/colab_translate_nllb.ipynb` | Google Colab (`A100/L4`) & Kaggle (`2x T4`) NLLB-200 FP16 batch translator (auto-installs/preloads `libcublas.so.12`, walks `/kaggle/input` with `followlinks=True`). |

### 4.3 Speaker Identity, Rosters, Biographies & Topic Analytics (`src/`)

| File | Purpose & Key Public Functions / Classes |
| :--- | :--- |
| `src/speaker_resolution.py` | 3rd-pass accuracy-first OCR identity resolver for KKTC speeches using official rosters + high-evidence anchors + ±2y temporal windows. Key: `fold`, `looks_like_person`, `ocr_norm`, `Anchor`, `Resolution`, `load_rosters`, `roster_years`, `SpeakerResolver`, `stats_from_records`, `apply_to_records`, `load_manual_aliases`, `apply_manual_aliases`, `resolve_records`, `alias_folds`. |
| `src/speaker_index.py` | Shared builder for Static Space `speakers_index.json` entries (sets `v` verified, `r` role, `p` plausible flags and search aliases). Key: `stats_from_parquet`, `core_alias`, `build_speaker_entries`, `merge_alias_sets`, `aliases_from_canon_report`. |
| `src/analyze_topics.py` | Vectorized DuckDB regex scanner generating 20 unified topics + 92 concepts (`topics_index.json`) and per-speaker topic profiles (`speaker_topics.json`). Key: `norm_tr_i`, `build_re2_pattern`, `build_topics_index`, `build_speaker_topics`, `main`. |
| `src/fetch_official_rosters.py` | Fetches KKTC Terms 1–10 official MP tables (`1985–2026`). Key: `clean_wiki_text`, `norm_party`, `norm_constituency`, `fetch_wiki_html`, `parse_wiki_mp_table`, `fetch_cm_current_d10`, `main`. |
| `src/build_historic_rosters.py` | Adds pre-1985 assembly rosters (`TCM`, `KTY:2`, `KTFD_KM:1`, `KTFD:1`, `KTFD:2`, `KKTC_KM:1`) to `data/official_rosters.json`. Key: `build`, `main`. |
| `src/snapshot_cm_site.py` & `src/parse_cm_bios.py` | Snapshots `cm.gov.ct.tr` former-MP/Speaker pages and extracts pre-1985 term membership evidence (`data/cm_bios_terms.json`). |
| `src/build_mp_bios.py` | Builds clean official MP biographies (`space_static/mp_bios.json`). Key: `fetch_bytes`, `extract_doc_bytes`, `clean_bio_text`, `is_corrupted`, `parse_member_name`, `fetch_current_mps`, `build_speaker_matcher`, `main`. |
| `src/eval_speaker_index.py` | Offline preview of 3rd-pass speaker resolution directly against a `speakers_index.json`. Key: `load_groups`, `main`. |

### 4.4 Dataset Packing, Patching, Bicommunal Auto-Sync & Deployment (`src/` & `scripts/`)

| File | Purpose & Key Public Functions / Classes |
| :--- | :--- |
| `src/build_dataset.py` | Full local dataset build from `data/parsed/` → `data/hf_dataset/` Parquet files + local SQLite FTS5 `data/search.db`. Key: `fold_ascii`, `canonicalize_speakers`, `write_parquet`, `build_sqlite_fts`, `write_dataset_card`, `main`. |
| `src/optimize_for_wasm.py` | Repacks Parquet files with `ROW_GROUP_SIZE 32768` sorted by `(speaker_name ASC, tarih DESC, turn_index ASC)` for DuckDB-WASM zone-map pruning; builds `terms_index.json` (`TERM_CATALOG` + dynamic future terms) and per-term `terms_cache/*.parquet` shards. Key: `EXTRA_SEARCH_ALIASES`, `TERM_CATALOG`, `is_displayable_person`, `build_terms_index`, `term_shard_filename`, `export_term_shards`, `main`. |
| `src/reprocess_docs.py` | Hub round-trip patcher: replaces specific documents or adds new `--add-dir` JSONL batches into Hub `speeches.parquet`/`documents.parquet`, rebuilds all 4 Space JSONs + `terms_cache/`, and uploads atomically. Key: `load_index`, `reparse`, `stream_replace_documents`, `run`, `build_argparser`. |
| `src/recanonicalize.py` | Applies 3rd-pass speaker resolution directly to the published Hub dataset and atomically publishes Parquet + Space indices. Key: `resolve_groups`, `quality_metrics`, `run`, `build_argparser`. |
| `src/sync_incremental.py` | **Stateless weekly bicommunal auto-sync** (`--dry-run`, `--skip-north`, `--skip-cy`, `--model-dir`, `--simulate-drop`). Crawls North (`crawl_live_manifest` = `evrakcm.gov.ct.tr` + `crawl_cm_tutanaklar` on `cm.gov.ct.tr/Tutanaklar`) and South (`crawl_parliament_cy_current` + `extract_cy_links_from_html` + `parse_cy_period_label` on `parliament.cy`), deduplicates via `fetch_existing_doc_index()`, runs `ingest_new_cy_sittings()` with local NLLB-200 FP16 (`translate_speeches_with_nllb`) and zero-untranslated-Greek guard, runs KKTC `canonicalize_new_turns()` + `resolve_records()` on North turns only, merges Parquet, calls `rebuild_speakers_and_card()` (bicommunal `1960–2026+` HF card), rebuilds all 4 Space JSON indices + touched `terms_cache/*.parquet`, and uploads to HF Hub. Sets `HF_HUB_DISABLE_XET=1` before importing `huggingface_hub` and retries downloads via `_hf_download_with_retry()`. |
| `src/deploy_space.py` | Deploys **UI & docs ONLY** (`index.html`, `README.md`, `og-image.png`, `mp_bios.json`, `llms.txt`) to Hugging Face Static Space; protects against overwriting live JSON indices with stale local files via `local_is_stale()`. |
| `src/upload_hf.py` | Initial/full upload of `data/hf_dataset/` (and optional raw archive) to HF Hub. |
| `scripts/run_sync.ps1` | Windows Task Scheduler wrapper running `.venv\Scripts\python.exe -u src\sync_incremental.py` and rotating `data/sync_history.log` at 2 MB. |

### 4.5 Local Offline Search Tools (`src/`)

| File | Purpose & Key Public Functions / Classes |
| :--- | :--- |
| `src/search_cli.py` | Fast CLI over local SQLite FTS5 `data/search.db`. Key: `cmd_find_speakers`, `cmd_search`, `main`. |
| `src/web_search.py` | Zero-dependency local HTTP UI over `data/search.db`. Key: `get_conn`, `SearchHandler`, `main`. |

### 4.6 Edge Proxy, SEO & Serverless Frontend (`cloudflare/` & `space_static/`)

| File | Purpose & Key Public Functions / Components |
| :--- | :--- |
| `cloudflare/worker.js` | Cloudflare Worker (`kktc-meclis-arsivi`) proxying `kktcmeclisarsivi.org` → HF Static Space. Functions: `fetch()` (single-hop `http://`/`www.` → `https://` 301 redirect, `POST /api/event` → `env.ANALYTICS.writeDataPoint`, `GET`/`HEAD` `/robots.txt` & `/sitemap.xml`, `GET`/`HEAD` Edge-SSR routes), `handleSitemap()` (704 canonical URLs cached in `caches.default` 1h), `resolveSeoMeta()` (matches `/konusmaci/<slug>`, `/donem/<slug>`, `/karsilastir/<slug>`, `/gundem/<slug>` and builds `Schema.org` JSON-LD + `#seo-ssr-slot` HTML via `HTMLRewriter`), `buildNotFoundResponse()`, `breadcrumbLd()`, `fetchUpstreamJson()`, `slugifyTr()`. |
| `cloudflare/wrangler.jsonc` | Worker manifest (`name: "kktc-meclis-arsivi"`, `compatibility_date: "2026-12-02"`, `observability` logs+traces, `ANALYTICS` → `meclis_events`). |
| `space_static/index.html` | Single-file serverless SPA using DuckDB-WASM (`ensureDuckDB`, `ensureShardRegistered`, `resolveQuerySource`, `runPagedSpeechQuery`, `queryParliamentSide`), clean-path URL router (`syncUrl`), 3 wings (`north`, `cy`, `compare`), `CY_PARLIAMENT_PERIODS` (`KC`–`KC:13`), 14 `HISTORICAL_MILESTONES`, per-term floor-only leaderboard (`renderTermFloorLeaderboard` showing Top/Bottom 3 & 5 MPs excluding `baskan`/`gecici_baskan`/`katip` turns + floor-vs-chair MP card breakdown), `Schema.org` `@graph` (`WebSite`, `Dataset`, `FAQPage`), and **W3C WebMCP** (`document.modelContext` / `navigator.modelContext` / `window.meclisMCP`) registering 5 read-only tools (`search_speeches`, `compare_parliaments`, `get_speaker_profile`, `get_speech_context`, `list_archive_catalog`). |
| `space_static/llms.txt` | Public machine-readable guide served at `https://kktcmeclisarsivi.org/llms.txt` documenting WebMCP tools, JSON indices, Parquet URLs (`KC.parquet`–`KC_13.parquet`), and Edge-SSR routes. |
| `space/` *(LEGACY)* | Deprecated Docker Space prototype (`Dockerfile`, `app.py`, `README.md`). **Not deployed; do not edit.** |

### 4.7 Tracked Data Registries (`data/` & `scripts/`)

* `data/official_rosters.json` — Official MP lists per term (`KKTC:1`–`KKTC:10`, pre-1985 historic assemblies, and `KC` terms) with party/constituency metadata; used by `speaker_resolution.py` and `optimize_for_wasm.py`.
* `data/speaker_aliases.json` — Hand-curated manual OCR/name alias overrides applied by `speaker_resolution.py`.
* `data/doc_overrides.json` — Manual document metadata overrides (dates/session numbers) for corrupted source headers.
* `data/cm_bios_terms.json` — Extracted pre-1985 membership evidence from `cm.gov.ct.tr` former-MP biographies.
* `scripts/kc_1960_docs.txt` — Reference list of historic `1960–1964` KC documents.

*(All large generated artifacts under `data/` and `.tmp/` are gitignored; local NLLB model lives at `.tmp/models/nllb-1.3B-fp16/` and CUDA DLLs at `.tmp/llama/`.)*

---

## 5. Data Schemas (Parquet & Space JSON)

* **`data/speeches.parquet`** (sorted by `speaker_name ASC, tarih DESC NULLS LAST, turn_index ASC`, ZSTD, `ROW_GROUP_SIZE 32768`):
  `speech_id`, `doc_id`, `meclis` (`KKTC`, `KKTC_KM`, `KKTC_ARA`, `KTFD`, `KTFD_KM`, `KTY`, `TCM`, `KC`), `donem` (`int64`, nullable), `yasama_yili` (`int64`, nullable), `birlesim` (`int64`, nullable), `oturum` (`int64`), `tarih` (`YYYY-MM-DD`), `turn_index` (`int64`), `speaker_raw`, `speaker_name`, `speaker_name_parsed`, `speaker_role` (`milletvekili_bakan`, `baskan`, `gecici_baskan`, `katip`, `metin`), `speaker_title`, `constituency`, `modifiers` (`Türkçe`, `Yunanca`, `Yunanca/Türkçe`), `canon_method`, `text`, `text_tr` (`string`, nullable — NLLB-200 Turkish translation for Greek turns), `char_count`, `word_count`, `text_source`, `source_file`, `source_url`.
* **`data/documents.parquet`** (sorted by `doc_id ASC`, ZSTD, `ROW_GROUP_SIZE 128`):
  `doc_id`, `meclis`, `donem`, `yasama_yili`, `birlesim`, `tarih`, `oturum_sayisi`, `konusma_sayisi`, `konusmacilar` (`list<string>`), `baskanlar` (`list<string>`), `text`, `char_count`, `page_count`, `text_source`, `source_file`, `source_url`, `sha256`.
* **`data/speakers.parquet`**:
  `speaker_name`, `speech_count`, `word_count`, `doc_count`, `first_date`, `last_date`, `meclisler`, `donemler`, `titles`, `constituencies`, `raw_variants`.
* **Space JSON Indices** (`https://kktcmeclisarsivi.org/*.json`):
  * `speakers_index.json`: `{ stats: { speeches, docs, total_docs, words, min_date, max_date, speakers, speakers_verified, verified_turn_share, latest_*, synced_at }, speakers: [{ n, f, s, w, d, a, b, v, r, p, c, t, al, yr }] }`
  * `terms_index.json`: `{ generated_at, terms: [{ id, meclis, donem, label, years, group, docs, speeches, min_date, max_date, official, partial, members: [{ n, o, p, c, t, s, fs, cs, ts, w, fw, d, fd, nt }] }] }` (`fs`/`fw`/`fd` = floor/rostrum `milletvekili_bakan` turns/words/docs; `cs` = presiding/clerk `baskan`/`gecici_baskan`/`katip` turns)
  * `topics_index.json` / `speaker_topics.json`: 20 consolidated topics, 92 unified concepts, per-term and per-speaker counts/shares.

---

## 6. Critical Operational Guardrails (Do Not Break)

1. **Space Index Safety (`src/deploy_space.py`):**
   * **NEVER run `python src/deploy_space.py --with-indices`** unless you just rebuilt all four `space_static/*.json` indices from the latest `speeches.parquet`. Local JSON indices may lag behind Hugging Face!
   * Live JSON indices are published atomically alongside Parquet updates by `sync_incremental.py`, `reprocess_docs.py --from-hub --upload`, or `recanonicalize.py --from-hub --upload --upload-ui`.
   * Default `deploy_space.py` safely uploads ONLY `index.html`, `README.md`, `og-image.png`, plus `mp_bios.json` and `llms.txt` if present.
   * Hugging Face Hub enforces **`short_description` ≤ 60 characters** in `space_static/README.md` YAML frontmatter (`400 Bad Request` if exceeded).

2. **Cloudflare Worker Deployments (`cloudflare/worker.js` & `cloudflare/wrangler.jsonc`):**
   * When deploying via Cloudflare MCP `execute` (`PUT /accounts/3adce1fdf3885b264010d2b5dcf69f79/workers/scripts/kktc-meclis-arsivi`), **always preserve**:
     * `compatibility_date: "2026-12-02"`
     * `observability` (`enabled: true`, `logs.enabled: true`, `traces.enabled: true`)
     * `bindings`: `[{ type: "analytics_engine", name: "ANALYTICS", dataset: "meclis_events" }]`
   * Keep **`GET` and `HEAD`** handling intact for `/robots.txt`, `/sitemap.xml` (edge-cached in `caches.default`), and Edge-SSR routes (`/konusmaci/*`, `/donem/*`, `/karsilastir/*`, `/gundem/*`), plus single-hop 301 redirect for `http://` and `www.kktcmeclisarsivi.org` → `https://kktcmeclisarsivi.org`.
   * Before uploading via MCP `execute`, run `node --check cloudflare/worker.js` and verify byte length / SHA-256 against the uploaded blob.

3. **KC Translation Quality & `parliament.cy` Crawling (`src/cy_translate.py`, `src/sync_incremental.py`):**
   * **Do NOT bypass `detect_translation_defect()` or `is_valid_turkish_translation()`.**
   * Always translate untranslated Greek chunks with **NLLB-200 (`facebook/nllb-200-distilled-1.3B` / CTranslate2 FP16)** via `src/cy_translate_nllb.py` (`translate_speeches_with_nllb`) or `notebooks/colab_translate_nllb.ipynb` — never free-form LLM APIs that can emit Greeklish or English meta-text.
   * `parliament.cy` returns `HTTP 403` to bare `Mozilla/5.0`; always send full Chrome `User-Agent` (`CY_UA` in `sync_incremental.py`).
   * In `sync_incremental.py`, never run KKTC Turkish `canonicalize_new_turns()` / `resolve_records()` over `KC` turns (they are resolved via `PeriodSpeakerResolver`).

4. **Windows / PowerShell 5.1 & Hugging Face Hub Quirks:**
   * **Project venv:** `.venv\Scripts\python.exe` (Python 3.12 — DuckDB, PyArrow, CTranslate2, SentencePiece, PyMuPDF, RapidFuzz, BeautifulSoup4, pytest).
   * **Playwright / Chromium:** installed under system Python (`C:\Users\SuperComputers\AppData\Local\Programs\Python\Python312\python.exe`, Chromium-1228).
   * **HF Hub XetHub hangs on Windows:** Set `os.environ.setdefault("HF_HUB_DISABLE_XET", "1")` **before** importing `huggingface_hub` (already done in `sync_incremental.py`) to avoid `cas-server.xethub.hf.co` timeouts when downloading large Parquet files.
   * **PowerShell 5.1 syntax:** Never chain commands with `&&`; check `$LASTEXITCODE` explicitly and use `@' ... '@ | .venv\Scripts\python.exe -` for multiline Python snippets.
   * **Probing `kktcmeclisarsivi.org`:** Cloudflare Browser Integrity Check returns `HTTP 403 (error code: 1010)` for bare `Python-urllib` `User-Agent`; always send a standard browser or `Googlebot/2.1` `User-Agent`.
   * **Secrets hygiene:** Never write Hugging Face tokens, Cloudflare API tokens, or credentials into markdown, code, or git history.

---

## 7. Verification Commands

Run after code, sync, or Worker changes:

```powershell
# Core unit tests (97 tests, runs in .venv)
.venv\Scripts\python.exe -m pytest `
  tests/test_speaker_resolution.py `
  tests/test_parser.py `
  tests/test_topics.py `
  tests/test_cy_modern.py `
  tests/test_cy_translate_hardening.py `
  tests/test_cy_translate_validation.py `
  tests/test_webmcp_and_wings.py `
  tests/test_sync_incremental_cy.py `
  tests/test_terms_floor_stats.py

# Cloudflare Worker syntax check
node --check cloudflare/worker.js

# Dry-run bicommunal auto-sync (checks North + parliament.cy without uploading)
.venv\Scripts\python.exe -u src/sync_incremental.py --dry-run

# Live Space E2E / WebMCP (uses system Python with Playwright)
C:\Users\SuperComputers\AppData\Local\Programs\Python\Python312\python.exe -m pytest tests/test_live_space_playwright.py
```

*(Note: `test_live_space_playwright.py` and `test_search_e2e.py` hit live remote endpoints; keep unit-only runs separate when offline.)*

---

## 8. Backlog & Next Steps for Future Sessions

*(Completed on `2026-12-03`: bicommunal auto-sync in `src/sync_incremental.py` for North + `parliament.cy` + local RTX 3060 NLLB-200 FP16 translation, `KC:13` ingestion, and synchronized HF Dataset `README.md` card.)*

1. **Monitor Google Search Console Indexing (`1–2 weeks`):**
   * Track `Indexing → Pages` progress from the `704` sitemap URLs (including `/donem/KC-13`), verify `Enhancements` (`Dataset`, `Person`, `FAQPage`), and review Search Performance queries.
2. **Enrich `space_static/mp_bios.json` for Republic of Cyprus (`KC`) MPs:**
   * Currently most biographies cover Turkish Cypriot MPs; adding structured bios for major `KC` speakers (`Glafkos Klerides`, `Vasos Lisaridis`, `Annita Dimitriu`, etc.) will enrich both `/konusmaci/<slug>` Edge-SSR pages and `get_speaker_profile` WebMCP results.
3. **Optional Granular SSR Deep-Links:**
   * Consider adding lightweight Edge-SSR metadata or canonical support for `/birlesim/<doc_id>` or top search/theme landing pages if GSC search impressions warrant finer granularity beyond the current `704` hub pages.
