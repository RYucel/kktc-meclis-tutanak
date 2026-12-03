# Kıbrıs Meclis Tutanakları Arşivi (1960–2026+) — Açık Veri Seti & Sunucusuz Arama

* **Canlı Web Uygulaması (Özel Alan Adı):** https://kktcmeclisarsivi.org
* **Hugging Face Static Space:** https://huggingface.co/spaces/stevevaius/KKTC-Meclis-Tutanak-Arama
* **Açık Veri Seti (Hugging Face Hub, CC BY 4.0):** https://huggingface.co/datasets/stevevaius/KKTC_Meclis_Tutanak
* **LLM / Geliştirici Kod ve Fonksiyon Rehberi:** [AGENTS.md](AGENTS.md) · [llms.txt](https://kktcmeclisarsivi.org/llms.txt)

1960'tan günümüze **66+ yıllık kesintisiz iki toplumlu meclis arşivi**:
Kuzey Kıbrıs Türk Cumhuriyeti (KKTC) Cumhuriyet Meclisi ile öncül Kıbrıs Türk meclislerinin (`1963–2026`) **ve** Kıbrıs Cumhuriyeti Temsilciler Meclisi'nin (`1960–2026+`, `13/13` tüm yasama dönemleri — aktif `KC:13` `ΙΓ΄` dahil) resmî tutanaklarını (`evrakcm.gov.ct.tr`, `cm.gov.ct.tr/Tutanaklar` ve `parliament.cy`) tam otomatik biçimde indirir, konuşmacı bazlı (speaker-turn) ayrıştırır, Yunanca tutanakları NLLB-200 ile Türkçeye çevirir ve tarayıcı içi DuckDB-WASM ile sunar.

**Canlı Arşiv Kapsamı (`2026-12-03`):** **`1.761.331`** konuşma (`1.283.172` Kuzey + `478.159` Güney) · **`144,57M`** kelime · **`6.322`** tekil birleşim (`3.719` Kuzey + `2.603` Güney; `6.075` `documents.parquet` belgesi) · **`31`** yasama dönemi (`18` Kuzey + `13` Güney) · **`7.611`** konuşmacı kaydı (`704` doğrulanmış kişi, `%98,87` doğrulanmış konuşma payı) · **`20`** birleştirilmiş gündem konusu.

*(Tüm 30 Python modülünün fonksiyon haritası, Parquet/JSON şemaları ve operasyon kuralları için [AGENTS.md](AGENTS.md) dosyasına bakın.)*

---

## 1. Kuzey Meclisi Boru Hattı (`1963–2026`, `evrakcm.gov.ct.tr`)

1. `python src/crawl_manifest.py`
   SharePoint belge kütüphanesindeki tüm klasörleri tarar ve `data/manifest.jsonl` + `data/manifest_summary.json` dosyalarını üretir.
2. `python src/download_files.py`
   Tüm `.pdf`, `.doc`, `.docx` ve `.rtf` belgelerini kesintisiz/kaldığı yerden devam eden (resumable) yapıda `data/raw/` altına indirir ve SHA-256 doğrulaması yapar.
3. `python src/extract_text.py`
   * `.docx` -> doğrudan OpenXML ayrıştırma
   * `.doc` / `.rtf` -> MS Word COM + saf Python OLE2 (`src/ole_doc_fallback.py`, Word 6/95 & bozuk tablo kurtarma)
   * `.pdf` -> PyMuPDF (`fitz`) metin katmanı çıkarımı ve OCR kalite sınıflandırması (`pdf_digital`, `pdf_embedded_ocr`, `pdf_needs_ocr`)
4. `python src/parse_speakers.py`
   Oturum başlıklarını (`BAŞKAN: ...`, `KATİP: ...`), oturum içi kürsü devirlerini (`Başkanlık Kürsüsünü ... devreder`) ve tüm konuşmacı geçişlerini ayrıştırarak `data/parsed/documents.jsonl` ile `data/parsed/speeches.jsonl` dosyalarını üretir.
5. `python src/build_dataset.py`
   İki aşamalı konuşmacı kanonikleştirme (belge içi soyadı çözümleme + dönem/genel bulanık yazım düzeltme) ve ardından 3. geçiş (`src/speaker_resolution.py`) uygular; Hugging Face uyumlu Parquet dosyalarını (`data/hf_dataset/`) ve yerel SQLite FTS5 veritabanını (`data/search.db`) üretir.
6. `python src/search_cli.py`
   Konuşmacı adı, anahtar kelime, meclis, dönem ve tarih aralığına göre yerel anlık arama yapar.
7. `python src/upload_hf.py --repo-id <kullanici>/KKTC_Meclis_Tutanak`
   Üretilen veri setini Hugging Face Hub'a yükler.

---

## 2. Kıbrıs Cumhuriyeti Temsilciler Meclisi (`1960–2026+`, `13/13` Dönem) & Çeviri Hattı

* **`src/cy_parse.py` & `src/cy_modern.py`:** `1960–1964` tarihi dönemleri ile `1964–2026+` (`KC` / `KC:2` … `KC:13`) taranmış/dijital Temsilciler Meclisi tutanaklarını (`ell` OCR ve Word-2007 `/ToUnicode` CMap onarımı dahil) oturum ve konuşmacı bazında ayrıştırır, dönem vekil listeleri ve yoklama cetvelleriyle eşleştirir (`PeriodSpeakerResolver`).
* **`src/cy_translate_nllb.py` & `notebooks/colab_translate_nllb.ipynb`:** Yunanca konuşmaları **NLLB-200 (`1.3B` / CTranslate2 FP16)** ile yerel GPU'da (`RTX 3060`, `translate_speeches_with_nllb()`) veya Google Colab (`A100/L4`) / Kaggle (`2x T4`) üzerinde Türkçe çeviriye dönüştürür (`export_colab_queue.py` ile kuyruk paylaşımı).
* **`src/cy_translate.py` Kalite Kilidi:** `detect_translation_defect()` ve `is_valid_turkish_translation()` işlevleri çeviri önbelleğindeki olası Yunanca harf artığı, Greeklish veya çevrilmemiş İngilizce metinleri reddeder (`478.159` canlı KC konuşmasının tamamı sıfır kusurla doğrulandı).
* **`src/cy_build.py` & `src/reprocess_docs.py`:** Kuzey ve Güney tutanaklarını ortak şemada birleştirir (`speeches.parquet`, `documents.parquet`, `terms_cache/*.parquet`) ve Space JSON indekslerini atomik olarak günceller.

---

## 3. Cloudflare Edge-SSR, SEO, Analitik & WebMCP

* **`cloudflare/worker.js` & `cloudflare/wrangler.jsonc`:** Hugging Face Static Space önündeki Cloudflare Worker (`kktc-meclis-arsivi`):
  * **Edge-SSR (`HTMLRewriter`):** `/konusmaci/<slug>`, `/donem/<slug>`, `/karsilastir/<slug>` ve `/gundem/<slug>` rotaları için dinamik `<title>`, `<meta description>`, `<link rel="canonical">`, `Schema.org` JSON-LD (`Person`, `Dataset`, `CollectionPage`, `BreadcrumbList`) ve botlar için ön-işlenmiş `#seo-ssr-slot` HTML üretir; geçersiz slug'larda `404` döner.
  * **Site Haritası & Tarama:** `GET` ve `HEAD` destekli `/sitemap.xml` (**704** benzersiz kanonik URL, `caches.default` edge önbellekli) ve `/robots.txt`, ayrıca tek adımda `http://` / `www.` → `https://kktcmeclisarsivi.org` `301` yönlendirmesi.
  * **Çerezsiz Analitik:** `/api/event` uç noktasıyla Cloudflare Workers Analytics Engine (`meclis_events`) üzerinden anonim kullanım telemetrisi toplar.
* **`space_static/index.html` & `space_static/llms.txt`:**
  * Tarayıcı içi DuckDB-WASM motoru, 14 tarihsel karşılaştırma dönüm noktası, 20 konu kümesi ve `Schema.org` (`WebSite` + `Dataset` + `FAQPage`) işaretlemesi.
  * **W3C WebMCP (`document.modelContext` / `window.meclisMCP`):** Yapay zekâ tarayıcı ajanları için 5 salt-okunur araç (`search_speeches`, `compare_parliaments`, `get_speaker_profile`, `get_speech_context`, `list_archive_catalog`).

---

## 4. İki Toplumlu Otomatik Güncelleme (Windows Görev Zamanlayıcı)

[`scripts/run_sync.ps1`](scripts/run_sync.ps1), [`src/sync_incremental.py`](src/sync_incremental.py) betiğini haftada bir (Pazartesi 10:00, bilgisayar kapalıysa açıldığı ilk anda otomatik telafi edecek şekilde `StartWhenAvailable` ile) çalıştırır:
1. Hem **Kuzey** kaynaklarını (`evrakcm.gov.ct.tr` + `cm.gov.ct.tr/Tutanaklar`) hem de **Güney** güncel dönem sayfasını (`parliament.cy` — alt dönem/oturum klasörleri dahil) tarar ve Hugging Face'teki `documents.parquet` kaydıyla (`doc_id`, `(donem, tarih, birlesim)` ve normalize `source_url`) karşılaştırır.
2. Yeni tutanak yoksa temiz şekilde çıkar.
3. Yeni KKTC tutanakları varsa saf Python çıkarıcı + 3. geçiş konuşmacı çözümleme ile işler; yeni `parliament.cy` birleşimleri varsa `cy_modern.py` ile ayrıştırıp yerel **RTX 3060 + NLLB-200 FP16** (`translate_speeches_with_nllb`, `beam_size=2`) ile Türkçeye çevirir ve doğrulama kilidinden (`is_valid_turkish_translation`) geçirir (çevrilmemiş Yunanca kalırsa yüklemeyi durdurur).
4. `speeches.parquet`, `documents.parquet`, `speakers.parquet`, etkilenen `terms_cache/*.parquet` parçaları, güncel iki toplumlu Dataset `README.md` kartı ve 4 Space JSON indeksini (`speakers_index.json`, `terms_index.json`, `topics_index.json`, `speaker_topics.json`) Hugging Face'e otomatik yükler.

---

## 5. Hızlı Arama Örnekleri

```bash
# Konuşmacı ara
python src/search_cli.py --list-speakers "Erhürman"

# Belirli bir konuşmacının belirli bir konudaki sözlerini ara
python src/search_cli.py --speaker "Tufan Erhürman" --query "elektrik OR kib-tek" -n 10

# Tarih ve dönem filtresiyle arama
python src/search_cli.py --speaker "Derviş Eroğlu" --from-date 1985-01-01 --to-date 1995-12-31 --query "anayasa"
```

---

## 6. Konuşmacı Kimlik Çözümleme (3. Geçiş)

1960–1995 arası taranmış tutanaklarda OCR aynı kişiyi onlarca farklı yazımla üretir (`Başbakandr . Dervişeroğlu`, `Barbakan Dr Derviş Eroglu`, `Hakkı Attın` …) ve bazı etiketler iki kişiyi birden taşır (`Kutlu Evren, Ünal Üstel`). [`src/speaker_resolution.py`](src/speaker_resolution.py) bunları **önce doğruluk** ilkesiyle çözer:

* **Çapalar (anchor):** `data/official_rosters.json` üyeleri + en az 5 belgede tekrarlanan temiz adlar (≥100 söz, ya da 1983 öncesi unvan içi kimlikler için ≥40 söz). Tek oturumluk OCR çöpleri ve iki kişilik etiketler (`Mustafa Akıncı Hüseyin Özgürgün`) çapa olamaz.
* **Bölünmüş kimlik birleştirme:** baş harf farkı (`Osman N. Örek` = `Osman Örek`), eksik soyad (`Ümit Süleyman` → `Ümit Süleyman Onan`), kesik soyad (`Mustafa Hacıahmet` → `Mustafa Hacıahmetoğlu`), resmî listeyle doğrulanan düşmüş ilk ad (`Ersan Saner` → `Hamza Ersan Saner`) ve ilk harf hatası dahil 20 kat güçlü bir kimliğin OCR ikizi (`Haci T. Usar` → `Naci Talat Usar`, `Czker Özgür` → `Özker Özgür`). Çelişen baş harfler (`Mehmet A.` / `Mehmet B.`), kendi başına soyad olan kesikler (`Öztürk` ≠ `Öztürkler`) ve Denktaş ailesi gibi korunan soyadları asla birleştirilmez.
* **Kurtarma:** unvan/önek/bitişik yazım temizlenir; eşleşme ancak tek bir çapaya net farkla uyuyorsa **ve** o kişi ilgili yılda ±2 aktifse uygulanır.
* **Çok kişili etiketler** hiçbir kişiye atanmaz; başkan/katip sözleri genel makam etiketine düşer.

Yayındaki veri setine ham arşiv olmadan uygulamak için:

```bash
pip install -r requirements.txt                                   # rapidfuzz dahil (yoksa ~100x yavaş difflib yedeği)
python src/recanonicalize.py --from-hub                           # kuru çalıştırma: data/recanon/ + space_static/*.json + rapor
python src/recanonicalize.py --from-hub --upload --upload-ui      # rapor uygunsa Dataset + Space (indeksler + arayüz) tek seferde
```

Rapordaki (`data/parsed/speaker_resolution_report.json`) her eşleme (`from` → `to`, yöntem, söz sayısı) incelenebilir; ham etiket her zaman `speaker_name_parsed` sütununda kalır.

**Deploy güvenliği:** Space indeksleri her zaman Parquet ile birlikte üretilmelidir. `sync_incremental.py`, `recanonicalize.py` ve `reprocess_docs.py` indeksleri Parquet ile birlikte günceller. `src/deploy_space.py` varsayılan olarak yalnızca arayüz/doküman dosyalarını (`index.html`, `README.md`, `og-image.png`, `mp_bios.json`, `llms.txt`) yükler; `--with-indices` verilirse yerel `speakers_index.json` canlıdakinden eskiyse yüklemeyi reddeder.

**Arayüz:** `speakers_index.json` girdileri `v` (doğrulanmış kişi), `r` (makam etiketi) ve `p` (eşleşmeyen ama temiz, nadir gerçek isim; ör. `Fazıl Küçük`, `Emine Çolak`) bayraklarını taşır.

---

## 7. Testler

```powershell
.venv\Scripts\python.exe -m pytest `
  tests/test_speaker_resolution.py `
  tests/test_parser.py `
  tests/test_topics.py `
  tests/test_cy_modern.py `
  tests/test_cy_translate_hardening.py `
  tests/test_cy_translate_validation.py `
  tests/test_webmcp_and_wings.py `
  tests/test_sync_incremental_cy.py

node --check cloudflare/worker.js
```
