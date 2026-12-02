# AGENTS.md — LLM & Agent Handoff Guide (`KKTC_Meclis_Tutanak`)

> Authoritative state, architecture, operational guardrails, and backlog for future AI sessions continuing this project.
> Last verified: **2026-12-02** (Git `main` @ `a70a605`).

---

## 1. Project Summary & Live Endpoints

A serverless, bicommunal open-data search engine and dataset covering **66 continuous years (`1960–2026`)** of parliamentary debates across **both** Cypriot legislatures:

* **North / Kıbrıs Türk Meclisleri (`1963–2026`):** Türk Cemaat Meclisi (`TCM`), Kıbrıs Türk Yönetimi (`KTY`), KTFD Kurucu Meclisi (`KTFD_KM`), KTFD Meclisi (`KTFD`), KKTC Kurucu Meclisi (`KKTC_KM`), KKTC Cumhuriyet Meclisi (`KKTC`, Terms `1–10`), and Ara Dönem (`KKTC_ARA`).
* **South / Kıbrıs Cumhuriyeti Temsilciler Meclisi (`1960–2026`, all `12/12` terms):** `KC` (`1960–1970` `Α΄`), `KC:2` (`1970–1976` `Β΄`) through `KC:12` (`2021–2026` `ΙΒ΄`), with verbatim Greek originals (`text`) and NLLB-200 Turkish translations (`text_tr`).

### Live URLs & Identifiers (Non-Secret)

| Resource | Identifier / URL |
| :--- | :--- |
| **Primary Web App** | https://kktcmeclisarsivi.org |
| **HF Static Space** | https://huggingface.co/spaces/stevevaius/KKTC-Meclis-Tutanak-Arama (`https://stevevaius-kktc-meclis-tutanak-arama.static.hf.space`) |
| **HF Dataset (CC BY 4.0)** | https://huggingface.co/datasets/stevevaius/KKTC_Meclis_Tutanak |
| **GitHub Repo** | https://github.com/RYucel/kktc-meclis-tutanak (`main`) |
| **Machine-Readable Summary** | https://kktcmeclisarsivi.org/llms.txt |
| **Sitemap / Robots** | https://kktcmeclisarsivi.org/sitemap.xml (`702` URLs) · https://kktcmeclisarsivi.org/robots.txt |
| **Cloudflare Worker** | `kktc-meclis-arsivi` (Account ID: `3adce1fdf3885b264010d2b5dcf69f79`, Zone ID: `cfa303c2ef1c015be1ecff408f99d755`) |
| **Cloudflare Analytics Engine** | Binding `ANALYTICS`, dataset `meclis_events`, RUM Site Tag `495dedd2a8ca4acbbd4bc84fed80f7d2` |
| **Google Search Console** | Submitted `https://kktcmeclisarsivi.org/sitemap.xml` on `2026-12-02` → `Status: Success`, `Discovered pages: 702` |

---

## 2. Verified Live Metrics (`2026-12-02`)

Queried live from `kktcmeclisarsivi.org/*.json` after commit `a70a605`:

* **Total speeches:** **`1,761,022`** (`1,283,172` North + `477,850` South / `KC`)
* **Total sittings (`documents.parquet`):** **`6,319`** (`3,719` North + `2,600` South)
* **Terms (`terms_index.json`):** **`30`** (`18` North + `12` South — `12/12` `KC` terms complete)
* **Speakers (`speakers_index.json`):** **`7,610`** total entries (`704` verified real persons)
* **Topics (`topics_index.json`):** **`20`** consolidated topics (+ `92` concepts) · **`14`** historical comparative milestones
* **Translation QA (`src/cy_translate.py` + live Hub audit):** `0` leftover Greek-script lines, `0` missing `text_tr` on Greek speeches, and `0` Greeklish/English NIM LLM defects remaining across all `477,850` `KC` speeches (`c7f4a34`). Early defective NIM LLM cache entries (`173` chunks / `268` speeches) were purged and cleanly re-translated via NLLB-200 FP16 (`beam_size=2`).

---

## 3. Repository Map

```text
├── AGENTS.md                        # This handoff guide
├── README.md                        # Main repository documentation (Turkish)
├── cloudflare/
│   ├── worker.js                    # Edge proxy, Edge-SSR HTMLRewriter SEO routes, /sitemap.xml, /robots.txt, /api/event
│   └── wrangler.jsonc               # Worker config (compatibility_date 2026-12-02, observability, ANALYTICS binding)
├── space_static/
│   ├── index.html                   # Serverless DuckDB-WASM UI, clean-path router, WebMCP (5 tools), Schema.org JSON-LD
│   ├── llms.txt                     # LLM/agent integration guide (WebMCP, JSON indices, Parquet URLs, SSR routes)
│   ├── README.md                    # Hugging Face Static Space card
│   ├── mp_bios.json                 # Official MP biographies
│   └── og-image.png                 # Social share image
├── src/
│   ├── crawl_manifest.py            # Crawl evrakcm.gov.ct.tr SharePoint library
│   ├── download_files.py            # Resumable downloader with SHA-256 verification
│   ├── extract_text.py              # DOCX/DOC/RTF/PDF text + OCR quality classification
│   ├── ole_doc_fallback.py          # Pure-Python OLE2 Word 6/95 & corrupted DOC fallback
│   ├── parse_speakers.py            # North speaker-turn & chair-handoff parser
│   ├── speaker_resolution.py        # 3rd-pass MP identity resolution against official_rosters.json
│   ├── speaker_index.py             # Generates speakers_index.json & terms_index.json
│   ├── analyze_topics.py            # Generates topics_index.json & speaker_topics.json
│   ├── build_dataset.py             # Builds HF Parquet files & local SQLite FTS5 search.db
│   ├── reprocess_docs.py            # Hub round-trip rebuilder for Parquet + Space indices + terms_cache/*.parquet
│   ├── recanonicalize.py            # Hub-based speaker re-canonicalization + atomic Space index publish
│   ├── cy_modern.py                 # Modern/scanned Cyprus Parliament (KC 1960–2026) downloader, OCR splitter & roster resolver
│   ├── cy_parse.py                  # Historic KC 1960–1964 parser
│   ├── cy_build.py                  # Merges KC speeches into unified KKTC dataset
│   ├── cy_translate.py              # Translation cache, chunking, detect_translation_defect(), is_valid_turkish_translation()
│   ├── cy_translate_nllb.py         # Local RTX 3060 CTranslate2 NLLB-200 FP16 translator
│   ├── export_colab_queue.py        # Exports untranslated chunks to JSONL for Colab/Kaggle GPU workers
│   ├── deploy_space.py              # Deploys Space UI/docs ONLY by default (never stale indices)
│   ├── sync_incremental.py          # Weekly incremental sync for new KKTC sittings
│   └── upload_hf.py                 # Uploads data/hf_dataset/ to HF Hub
├── notebooks/
│   └── colab_translate_nllb.ipynb   # Google Colab (A100/L4) & Kaggle (2x T4) NLLB-200 FP16 translator
├── scripts/
│   └── run_sync.ps1                 # Windows Task Scheduler weekly sync runner
└── tests/                           # Pytest unit, parser, translation validation, WebMCP & Playwright suites
```

---

## 4. Critical Operational Guardrails (Do Not Break)

1. **Space Index Safety (`src/deploy_space.py`):**
   * **NEVER run `python src/deploy_space.py --with-indices`** unless you just rebuilt all four `space_static/*.json` indices from the latest `speeches.parquet`. Local JSON indices may lag behind Hugging Face!
   * Live JSON indices (`speakers_index.json`, `terms_index.json`, `topics_index.json`, `speaker_topics.json`) are published atomically alongside Parquet updates by `reprocess_docs.py --from-hub --upload` or `recanonicalize.py --from-hub --upload --upload-ui`.
   * Default `deploy_space.py` uploads `index.html`, `README.md`, `og-image.png`, plus `mp_bios.json` and `llms.txt` if present.

2. **Cloudflare Worker Deployments (`cloudflare/worker.js` & `cloudflare/wrangler.jsonc`):**
   * When deploying via Cloudflare MCP `execute` (`PUT /accounts/3adce1fdf3885b264010d2b5dcf69f79/workers/scripts/kktc-meclis-arsivi`), **always preserve**:
     * `compatibility_date: "2026-12-02"`
     * `observability` (`enabled: true`, `logs.enabled: true`, `traces.enabled: true`)
     * `bindings`: `[{ type: "analytics_engine", name: "ANALYTICS", dataset: "meclis_events" }]`
   * Keep **`GET` and `HEAD`** handling intact for `/robots.txt`, `/sitemap.xml` (edge-cached in `caches.default`), and Edge-SSR routes (`/konusmaci/*`, `/donem/*`, `/karsilastir/*`, `/gundem/*`), plus single-hop 301 redirect for `http://` and `www.kktcmeclisarsivi.org` → `https://kktcmeclisarsivi.org`.
   * Before uploading via MCP `execute`, run `node --check cloudflare/worker.js` and verify byte length / SHA-256 against the uploaded blob.

3. **KC Translation Quality (`src/cy_translate.py`):**
   * **Do NOT bypass `detect_translation_defect()` or `is_valid_turkish_translation()`.**
   * Always translate untranslated Greek parliamentary chunks with **NLLB-200 (`facebook/nllb-200-distilled-1.3B` / CTranslate2 FP16)** via `src/cy_translate_nllb.py` (local RTX 3060) or `notebooks/colab_translate_nllb.ipynb` (Kaggle `GPU T4 x2` / Colab Pro), not free-form LLM APIs that can leak Greeklish transliterations or English meta-text.
   * Note on `reprocess_docs.py`: if re-synthesizing a term, make sure corresponding rows exist in `documents.parquet` so speaker turns are not duplicated or orphaned.

4. **Windows / PowerShell 5.1 Environment Quirks:**
   * **Project venv:** `.venv\Scripts\python.exe` (Python 3.12 — has DuckDB, CTranslate2, PyMuPDF, RapidFuzz, pytest).
   * **Playwright / Chromium:** installed under system Python (`C:\Users\SuperComputers\AppData\Local\Programs\Python\Python312\python.exe`, Chromium-1228).
   * **PowerShell 5.1 syntax:** never chain commands with `&&`; check `$LASTEXITCODE` explicitly and use `@' ... '@ | .venv\Scripts\python.exe -` for multiline Python snippets.
   * **Probing `kktcmeclisarsivi.org`:** Cloudflare Browser Integrity Check returns `HTTP 403 (error code: 1010)` for bare `Python-urllib` `User-Agent`. Always pass a standard browser or `Googlebot/2.1` `User-Agent` header when testing live URLs.
   * **Secrets hygiene:** Never write Hugging Face tokens, Cloudflare API tokens, or credentials into markdown, code, or git history.

---

## 5. Verification Commands

Run after code or Worker changes:

```powershell
# Core unit tests (runs in .venv)
.venv\Scripts\python.exe -m pytest `
  tests/test_speaker_resolution.py `
  tests/test_parser.py `
  tests/test_topics.py `
  tests/test_cy_modern.py `
  tests/test_cy_translate_hardening.py `
  tests/test_cy_translate_validation.py `
  tests/test_webmcp_and_wings.py

# Cloudflare Worker syntax check
node --check cloudflare/worker.js

# Live Space E2E / WebMCP (uses system Python with Playwright)
C:\Users\SuperComputers\AppData\Local\Programs\Python\Python312\python.exe -m pytest tests/test_live_space_playwright.py
```

*(Note: `test_live_space_playwright.py` and `test_search_e2e.py` hit live remote endpoints; keep unit-only runs separate when offline.)*

---

## 6. Backlog & Next Steps for Future Sessions

1. **Monitor Google Search Console Indexing (`1–2 weeks`):**
   * Track `Indexing → Pages` progress from the `702` discovered sitemap URLs, check `Enhancements` (`Dataset`, `Person`, `FAQPage`), and review Search Performance queries.
2. **Enrich `space_static/mp_bios.json` for Republic of Cyprus (`KC`) MPs:**
   * Currently most biographies cover Turkish Cypriot MPs; adding structured bios for major `KC` speakers (`Glafkos Klerides`, `Vasos Lisaridis`, `Annita Dimitriu`, etc.) will enrich both `/konusmaci/<slug>` Edge-SSR pages and `get_speaker_profile` WebMCP results.
3. **Extend Incremental Sync (`src/sync_incremental.py`) to New `KC:12` / `parliament.cy` Sittings:**
   * Currently weekly Task Scheduler sync checks `evrakcm.gov.ct.tr` (North). Extending incremental sync to also ingest newly published `2026+` sittings from `parliament.cy` (plus NLLB translation) keeps both parliamentary wings current automatically.
4. **Synchronize Hugging Face Dataset Card (`stevevaius/KKTC_Meclis_Tutanak/README.md`):**
   * Ensure the HF Dataset repo README reflects the final `1,761,022` speeches · `6,319` sittings · `1960–2026` bicommunal scope and Schema.org / citation metadata.
5. **Optional Granular SSR Deep-Links:**
   * Consider adding lightweight Edge-SSR metadata or canonical support for `/birlesim/<doc_id>` or top search/theme landing pages if GSC search impressions warrant finer granularity beyond the current `702` hub pages.
