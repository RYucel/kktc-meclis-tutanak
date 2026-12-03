"""Stateless bicommunal incremental sync for KKTC Meclisi + Cyprus Parliament (parliament.cy) minutes.

1. Crawls live KKTC archives (evrakcm.gov.ct.tr + cm.gov.ct.tr/Tutanaklar) and parliament.cy current term.
2. Reads existing doc_ids & KC sitting keys/URLs directly from Hugging Face Hub Parquet.
3. If no new files exist -> exits in ~15 seconds without downloading large files or committing.
4. If new files exist -> downloads ONLY new files, parses speakers (and translates new Greek KC
   turns locally via NLLB-200 FP16 + quality gate), merges into sorted Parquet files,
   regenerates README.md + all 4 Space JSON indices + touched terms_cache shards, and pushes to HF Hub.
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import ssl
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from bs4 import BeautifulSoup

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

# Avoid XetHub CAS hangs on Windows when syncing large Parquet files
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
from huggingface_hub import HfApi, hf_hub_download

# Ensure sibling imports work when invoked as `python src/sync_incremental.py`
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from analyze_topics import build_speaker_topics, build_topics_index
from crawl_manifest import ROOT_REL, crawl_subtree, list_folder_all_pages
from cy_modern import (
    PeriodSpeakerResolver,
    extract_header_meta,
    extract_sitting_pages,
    harvest_attendance_with_parties,
    parse_sitting,
    parse_toc_date,
)
from cy_parse import strip_accents
from cy_translate import has_greek, lookup_translation
from cy_translate_nllb import translate_speeches_with_nllb
from extract_text import clean_word_text, detect_magic, extract_docx, extract_pdf
from ole_doc_fallback import extract_ole_doc_text
from optimize_for_wasm import EXTRA_SEARCH_ALIASES, build_terms_index, export_term_shards
from parse_speakers import parse_document
from speaker_index import stats_from_parquet
from speaker_resolution import load_rosters, resolve_records

DATASET_REPO = os.environ.get("KKTC_DATASET_REPO", "stevevaius/KKTC_Meclis_Tutanak")
SPACE_REPO = os.environ.get("KKTC_SPACE_REPO", "stevevaius/KKTC-Meclis-Tutanak-Arama")

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

_TR_FOLD = str.maketrans(
    {
        "Ç": "c", "ç": "c", "Ğ": "g", "ğ": "g", "İ": "i", "I": "i", "ı": "i",
        "Ö": "o", "ö": "o", "Ş": "s", "ş": "s", "Ü": "u", "ü": "u",
        "Â": "a", "â": "a", "Î": "i", "î": "i", "Û": "u", "û": "u",
    }
)


def fold_ascii(s: str) -> str:
    s = s.translate(_TR_FOLD).lower().replace("\u0307", "")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", s)).strip()


_ROMAN_NUM = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8,
    "IX": 9, "X": 10, "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15,
}


def _session_key(local_rel_path: str) -> tuple[str, str] | None:
    """Normalize a doc's folder + session token (e.g. 'B57' or 'OB3') to prevent duplicates
    across evrakcm.gov.ct.tr and cm.gov.ct.tr/Tutanaklar even if extensions/spacing differ.
    """
    parts = local_rel_path.replace("\\", "/").split("/")
    if len(parts) < 2:
        return None
    folder = parts[0].lower()
    m_fy = re.search(r"d0*(\d+)y0*(\d+)", folder)
    fkey = f"d{int(m_fy.group(1))}y{int(m_fy.group(2))}" if m_fy else folder
    stem = Path(parts[-1]).stem.upper()
    m_ob = re.search(r"\bO\.?\s*B\.?\s*[-_]?\s*0*(\d+)\b", stem)
    if m_ob:
        return (fkey, f"OB{int(m_ob.group(1))}")
    m_b = re.search(r"(?:^|[^A-Z])B[-_\s]*0*(\d+)\b", stem)
    if m_b:
        return (fkey, f"B{int(m_b.group(1))}")
    return None


def crawl_cm_tutanaklar() -> list[dict]:
    """Fetch current-year sessions from cm.gov.ct.tr/Tutanaklar (often updated earlier than evrakcm)."""
    url = "https://cm.gov.ct.tr/Tutanaklar"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 KKTC-Tutanak-Sync/1.0"})
    html = urllib.request.urlopen(req, timeout=25, context=SSL_CTX).read().decode("utf-8", errors="replace")
    soup = BeautifulSoup(html, "html.parser")

    sel = soup.find("select", id=re.compile("DropDownList"))
    selected_opt = sel.find("option", selected=True) if sel else None
    sel_text = selected_opt.get_text(" ", strip=True) if selected_opt else ""
    m_dy = re.search(r"D[ÖO]NEM\s+([IVX]+|\d+)\s*,\s*Y[Iİ]L\s+(\d+)", sel_text, re.I)
    if not m_dy:
        return []
    d_raw = m_dy.group(1).upper()
    donem = _ROMAN_NUM.get(d_raw, int(d_raw) if d_raw.isdigit() else None)
    yil = int(m_dy.group(2))
    if not donem:
        return []
    top_folder = f"Dönem {donem} Yıl {yil}(d{donem:02d}y{yil:02d})"

    base_form: dict[str, str] = {}
    for inp in soup.find_all("input", attrs={"type": "hidden"}):
        if inp.get("name"):
            base_form[inp["name"]] = inp.get("value", "")
    if sel and sel.get("name") and selected_opt:
        base_form[sel["name"]] = selected_opt.get("value", "")

    tbl = soup.find("table", id=re.compile("GridView"))
    if not tbl:
        return []

    records: list[dict] = []
    for tr in tbl.find_all("tr")[1:]:
        tds = tr.find_all("td")
        if len(tds) < 3:
            continue
        label = tds[0].get_text(" ", strip=True)
        inp = tds[2].find("input", attrs={"type": "image"})
        if not inp or not inp.get("name"):
            continue
        alt = (inp.get("alt") or "").strip()
        ext = Path(alt).suffix.lstrip(".").lower() or "pdf"
        m_num = re.search(r"(\d+)", label)
        if not m_num:
            continue
        num = int(m_num.group(1))
        is_ob = "olağanüstü" in label.lower() or "olaganustu" in label.lower()
        filename = f"OB{num}.{ext}" if is_ob else f"B{num}.{ext}"
        local_rel = f"{top_folder}/{filename}"
        post_form = {**base_form, f"{inp['name']}.x": "15", f"{inp['name']}.y": "15"}
        records.append(
            {
                "rel_path": f"/Tutanaklar/{alt or filename}",
                "local_rel_path": local_rel,
                "download_url": url,
                "filename": filename,
                "ext": ext,
                "top_folder": top_folder,
                "subpath": top_folder,
                "meclis": "KKTC",
                "donem": donem,
                "yasama_yili": yil,
                "_postback_url": url,
                "_postback_form": post_form,
            }
        )
    return records


def crawl_live_manifest() -> list[dict]:
    top_folders, root_files = list_folder_all_pages(ROOT_REL)
    all_records: list[dict] = []
    for f in root_files:
        filename = f.rsplit("/", 1)[-1]
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        all_records.append(
            {
                "rel_path": f,
                "local_rel_path": filename,
                "download_url": f"https://evrakcm.gov.ct.tr{f}",
                "filename": filename,
                "ext": ext,
                "top_folder": "",
                "subpath": "",
                "meclis": "UNKNOWN",
                "donem": None,
                "yasama_yili": None,
            }
        )
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for recs in ex.map(crawl_subtree, top_folders):
            all_records.extend(recs)

    # Secondary source: cm.gov.ct.tr/Tutanaklar (current legislative year, often ahead of evrakcm)
    seen_paths = {r["local_rel_path"].lower() for r in all_records}
    seen_keys = {k for r in all_records if (k := _session_key(r["local_rel_path"])) is not None}
    try:
        cm_recs = crawl_cm_tutanaklar()
        added_cm = 0
        for r in cm_recs:
            sk = _session_key(r["local_rel_path"])
            if r["local_rel_path"].lower() in seen_paths or (sk is not None and sk in seen_keys):
                continue
            all_records.append(r)
            seen_paths.add(r["local_rel_path"].lower())
            if sk is not None:
                seen_keys.add(sk)
            added_cm += 1
        if added_cm:
            print(f"      Secondary source (cm.gov.ct.tr/Tutanaklar): +{added_cm} sessions ahead of evrakcm")
    except Exception as e:
        print(f"      [WARN] Secondary source cm.gov.ct.tr/Tutanaklar skipped: {e}")

    all_records.sort(key=lambda r: r["local_rel_path"].lower())
    return all_records


def _hf_download_with_retry(repo_id: str, filename: str, repo_type: str = "dataset", retries: int = 3) -> str:
    last_err = None
    for attempt in range(retries):
        try:
            return hf_hub_download(repo_id=repo_id, filename=filename, repo_type=repo_type)
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "xet" in msg or "cas" in msg:
                os.environ["HF_HUB_DISABLE_XET"] = "1"
                try:
                    from huggingface_hub import constants as _hf_const
                    _hf_const.HF_HUB_DISABLE_XET = True
                except Exception:
                    pass
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"hf_hub_download failed for {repo_id}/{filename}: {last_err}")


def _norm_cy_url(url: str | None) -> str:
    if not url:
        return ""
    base = url.split("#", 1)[0].strip()
    return urllib.parse.unquote(base).rstrip("/")


CY_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
CY_CURRENT_TERM_URL = (
    "https://www.parliament.cy/el/"
    + urllib.parse.quote(
        "αρχείο/πρακτικά-συνεδριάσεων-ολομέλειας8529/"
        "πρακτικά-συνεδριάσεων-ολομέλειας-τρέχουσας-βουλευτικής-περιόδου",
        safe="/:",
    )
)
_CY_SKIP_PDF_TOKENS = ("ΚΑΝΟΝΙΣΜΟΣ", "KΑΝΟΝΙΣΜΟΣ", "ΕΚΛΟΓΗΣ")
_CY_LATIN_TO_EL = str.maketrans(
    {"A": "Α", "B": "Β", "E": "Ε", "Z": "Ζ", "H": "Η", "I": "Ι", "K": "Κ", "M": "Μ", "N": "Ν", "O": "Ο", "P": "Ρ", "T": "Τ", "X": "Χ"}
)
_CY_NUMERALS = {
    "Α": 1, "Β": 2, "Γ": 3, "Δ": 4, "Ε": 5, "ΣΤ": 6, "Ζ": 7, "Η": 8,
    "Θ": 9, "Ι": 10, "ΙΑ": 11, "ΙΒ": 12, "ΙΓ": 13, "ΙΔ": 14, "ΙΕ": 15,
}
_CY_SYNODOS = {"Α": 1, "Β": 2, "Γ": 3, "Δ": 4, "Ε": 5, "ΣΤ": 6}


def _to_el_upper(s: str) -> str:
    return strip_accents(s).upper().translate(_CY_LATIN_TO_EL)


def parse_cy_period_label(label: str, url_unquoted: str = "") -> dict:
    """Parse `(donem, yasama_yili, birlesim, iso_date)` from a parliament.cy link label/filename."""
    lbl_clean = label.strip()
    stem = Path(url_unquoted).stem if url_unquoted else ""
    iso_date = parse_toc_date(lbl_clean) or parse_toc_date(stem)

    donem = None
    yy = None
    birlesim = None

    for candidate in (lbl_clean, stem):
        up = _to_el_upper(candidate)
        # Compact sitting prefix e.g. "ΙΓΑ 1", "ΙΓΑ02-24.9.2026", "ΙΓΑ΄3 ημ."
        compact = re.sub(r"[΄'’]", "", up)
        m_cmp = re.match(r"^(Ι[ΑΒΓΔΕ]|ΣΤ|[ΑΒΓΔΕΖΗΘΙ])(ΣΤ|[ΑΒΓΔΕ])?(?=\s|[0-9_-]|$)", compact)
        if m_cmp:
            donem = donem or _CY_NUMERALS.get(m_cmp.group(1))
            if yy is None and m_cmp.group(2):
                yy = _CY_SYNODOS.get(m_cmp.group(2))
            rest = compact[m_cmp.end() :]
            # Remove dates before extracting sitting number
            rest_nodate = re.sub(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}", " ", rest)
            m_b = re.search(r"\b0*(\d{1,3})\b", rest_nodate)
            if m_b and birlesim is None:
                birlesim = int(m_b.group(1))

        if donem is None:
            m_per = re.search(r"\b(Ι[ΑΒΓΔΕ]|ΣΤ|[ΑΒΓΔΕΖΗΘΙ])\s*ΒΟΥΛΕΥΤΙΚ", compact)
            if m_per:
                donem = _CY_NUMERALS.get(m_per.group(1))
        if yy is None:
            m_syn = re.search(r"ΣΥΝΟΔΟΣ\s+(ΣΤ|[ΑΒΓΔΕ])\b", compact)
            if m_syn:
                yy = _CY_SYNODOS.get(m_syn.group(1))
            elif "ΕΚΤΑΚΤ" in compact:
                yy = 6

    return {
        "donem": donem,
        "yasama_yili": yy,
        "birlesim": birlesim,
        "iso_date": iso_date,
    }


def extract_cy_links_from_html(html: str, base_url: str = CY_CURRENT_TERM_URL) -> tuple[list[dict], list[str]]:
    """Extract plenary sitting PDF records and depth-1 child subpage URLs from a parliament.cy page."""
    soup = BeautifulSoup(html, "html.parser")
    pdfs: list[dict] = []
    seen_pdf_urls: set[str] = set()
    child_pages: list[str] = []
    seen_child: set[str] = set()
    base_unq = urllib.parse.unquote(base_url).rstrip("/")

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith("#"):
            continue
        abs_raw = urllib.parse.urljoin(base_url, href)
        parts = urllib.parse.urlsplit(abs_raw)
        encoded_path = urllib.parse.quote(urllib.parse.unquote(parts.path), safe="/:")
        abs_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, encoded_path, parts.query, ""))
        unq = _norm_cy_url(abs_url)
        label = a.get_text(" ", strip=True)

        if "/images/media/redirectfile/" in unq and ".pdf" in unq.lower():
            if any(tok in _to_el_upper(unq) or tok in _to_el_upper(label) for tok in _CY_SKIP_PDF_TOKENS):
                continue
            if unq in seen_pdf_urls:
                continue
            seen_pdf_urls.add(unq)
            meta = parse_cy_period_label(label, unq)
            pdfs.append(
                {
                    "title": label,
                    "url": abs_url,
                    "norm_url": unq,
                    "file": Path(unq).name,
                    **meta,
                }
            )
        elif (
            parts.netloc.endswith("parliament.cy")
            and "πρακτικά-συνεδριάσεων-ολομέλειας-τρέχουσας-βουλευτικής-περιόδου/" in unq
            and len(unq) > len(base_unq) + 1
            and ".pdf" not in unq.lower()
            and unq not in seen_child
        ):
            seen_child.add(unq)
            child_pages.append(abs_url)

    return pdfs, child_pages


def _fetch_cy_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": CY_UA})
    return urllib.request.urlopen(req, timeout=25, context=SSL_CTX).read().decode("utf-8", errors="replace")


def crawl_parliament_cy_current() -> list[dict]:
    """Crawl current-term plenary sitting PDFs from parliament.cy (including depth-1 session subfolders)."""
    html = _fetch_cy_html(CY_CURRENT_TERM_URL)
    pdfs, child_pages = extract_cy_links_from_html(html, CY_CURRENT_TERM_URL)
    seen_urls = {r["norm_url"] for r in pdfs}
    for sub_url in child_pages[:20]:
        try:
            sub_html = _fetch_cy_html(sub_url)
            sub_pdfs, _ = extract_cy_links_from_html(sub_html, sub_url)
            for r in sub_pdfs:
                if r["norm_url"] not in seen_urls:
                    seen_urls.add(r["norm_url"])
                    pdfs.append(r)
        except Exception as e:
            print(f"      [WARN] parliament.cy child page skipped ({sub_url}): {e}")
    return pdfs


def ingest_new_cy_sittings(
    new_cy_recs: list[dict],
    raw_dir: Path,
    model_dir: Path,
    cache_path: Path = Path("data/cy_translations/cache.jsonl"),
    write_cache_path: Path = Path("data/cy_translations/cache_nllb.jsonl"),
) -> tuple[list[dict], list[dict]]:
    """Download, extract, resolve MPs, parse, and NLLB-translate newly published parliament.cy PDFs."""
    if not new_cy_recs:
        return [], []
    if not (model_dir / "model.bin").exists():
        print(f"      [WARN] NLLB model not found at {model_dir}; skipping {len(new_cy_recs)} new KC sitting(s) to avoid untranslated Greek.")
        return [], []

    kc_dir = raw_dir / "kc"
    kc_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[tuple[dict, list[str], str, int, int | None, int | None, str, int]] = []
    harvested_by_donem: dict[int, list[str]] = defaultdict(list)
    day_seq: dict[tuple[int, str], int] = defaultdict(int)

    for idx, rec in enumerate(new_cy_recs, start=1):
        fname = f"kc_{idx:03d}_{re.sub(r'[^A-Za-z0-9_.-]+', '_', rec['file'])[-80:]}"
        fpath, _sha, _sz = download_temp_file(
            {
                "local_rel_path": f"kc/{fname}",
                "download_url": rec["url"],
                "_headers": {"User-Agent": CY_UA},
            },
            raw_dir,
        )
        with fpath.open("rb") as fh:
            if fh.read(5) != b"%PDF-":
                raise ValueError(f"Non-PDF response for {rec['url']}")
        pages, tsrc = extract_sitting_pages(fpath)
        if tsrc == "pdf_empty" or sum(len(p.strip()) for p in pages) < 100:
            print(f"      [WARN] Empty/scanned KC PDF skipped (needs OCR): {rec['file']}")
            continue

        page0 = pages[0] if pages else ""
        hdr_head = "\n".join(page0.splitlines()[:25])
        hdr_meta = parse_cy_period_label(hdr_head, rec["file"])
        yy_hdr, birl_hdr = extract_header_meta(page0, rec["file"])

        donem = rec.get("donem") or hdr_meta.get("donem")
        if donem is None:
            raise ValueError(f"Could not determine KC donem for {rec['file']} ({rec['title']})")
        iso_date = rec.get("iso_date") or parse_toc_date(hdr_head)
        if not iso_date:
            raise ValueError(f"Could not determine sitting date for {rec['file']} ({rec['title']})")
        yy = rec.get("yasama_yili") or hdr_meta.get("yasama_yili") or yy_hdr
        birlesim = birl_hdr or rec.get("birlesim")

        day_seq[(donem, iso_date)] += 1
        seq = day_seq[(donem, iso_date)]
        for pair, _party in harvest_attendance_with_parties(pages):
            harvested_by_donem[donem].append(pair)
        extracted.append((rec, pages, tsrc, donem, yy, birlesim, iso_date, seq))
        print(
            f"      [KC {idx}/{len(new_cy_recs)}] {rec['title'] or rec['file']} -> "
            f"KC:{donem} date={iso_date} birl={birlesim} pages={len(pages)} ({tsrc})"
        )

    if not extracted:
        return [], []

    resolvers = {
        d: PeriodSpeakerResolver(d, pairs)
        for d, pairs in harvested_by_donem.items()
    }
    raw_docs: list[dict] = []
    raw_speeches: list[dict] = []
    doc_to_speeches: dict[str, list[dict]] = defaultdict(list)

    for rec, pages, tsrc, donem, yy, birlesim, iso_date, seq in extracted:
        resv = resolvers.get(donem) or PeriodSpeakerResolver(donem, [])
        doc_row, sp_rows = parse_sitting(
            pages=pages,
            text_source=tsrc,
            donem=donem,
            iso_date=iso_date,
            seq_in_day=seq,
            file_title=rec["file"],
            source_url=rec["url"],
            resolver=resv,
            trans_cache={},
            forced_yy=yy,
        )
        if birlesim and doc_row.get("birlesim") != birlesim:
            doc_row["birlesim"] = birlesim
            for sp in sp_rows:
                sp["birlesim"] = birlesim
        raw_docs.append(doc_row)
        raw_speeches.extend(sp_rows)
        doc_to_speeches[doc_row["doc_id"]] = sp_rows

    print(f"      Translating {len(raw_speeches):,} new KC turns via NLLB-200...")
    trans_cache, _done = translate_speeches_with_nllb(
        raw_speeches,
        cache_path=cache_path,
        write_cache_path=write_cache_path,
        model_dir=model_dir,
        beam_size=2,
    )

    missing_tr = 0
    for sp in raw_speeches:
        if has_greek(sp["text"]):
            tr = lookup_translation(sp["text"], trans_cache)
            if not tr:
                missing_tr += 1
            sp["text_tr"] = tr
    if missing_tr:
        raise RuntimeError(f"Aborted KC sync: {missing_tr} Greek speech turns failed NLLB translation validation")

    # Rebuild full doc text including [Türkçe Çeviri]: blocks
    for doc_row in raw_docs:
        blocks = []
        for sp in doc_to_speeches[doc_row["doc_id"]]:
            if sp.get("text_tr"):
                blocks.append(f"{sp['speaker_raw']}:\n{sp['text']}\n[Türkçe Çeviri]:\n{sp['text_tr']}")
            else:
                blocks.append(f"{sp['speaker_raw']}:\n{sp['text']}")
        doc_text = "\n\n".join(blocks)
        doc_row["text"] = doc_text
        doc_row["char_count"] = len(doc_text)

    return raw_docs, raw_speeches


def fetch_existing_doc_index(
    dataset_repo: str,
) -> tuple[set[str], set[tuple[int | None, str, int | None]], set[str]]:
    """Read existing doc_ids + KC `(donem, tarih, birlesim)` & normalized URLs from Hub Parquet."""
    docs_url = f"https://huggingface.co/datasets/{dataset_repo}/resolve/main/data/documents.parquet"
    con = duckdb.connect(":memory:")
    try:
        try:
            con.execute("INSTALL httpfs; LOAD httpfs;")
            rows = con.execute(
                "SELECT doc_id, meclis, donem, tarih, birlesim, source_url FROM read_parquet(?)",
                [docs_url],
            ).fetchall()
        except Exception:
            p = _hf_download_with_retry(dataset_repo, "data/documents.parquet", repo_type="dataset")
            rows = con.execute(
                "SELECT doc_id, meclis, donem, tarih, birlesim, source_url FROM read_parquet(?)",
                [p],
            ).fetchall()
        doc_ids: set[str] = set()
        kc_keys: set[tuple[int | None, str, int | None]] = set()
        kc_urls: set[str] = set()
        for doc_id, meclis, donem, tarih, birlesim, source_url in rows:
            if doc_id:
                doc_ids.add(doc_id)
            if meclis == "KC":
                if tarih:
                    kc_keys.add((int(donem) if donem is not None else None, str(tarih), int(birlesim) if birlesim is not None else None))
                nu = _norm_cy_url(source_url)
                if nu:
                    kc_urls.add(nu)
        return doc_ids, kc_keys, kc_urls
    finally:
        con.close()


def fetch_existing_doc_ids(dataset_repo: str) -> set[str]:
    """Read ONLY the doc_id column from Hub Parquet."""
    return fetch_existing_doc_index(dataset_repo)[0]


def download_temp_file(rec: dict, out_dir: Path, retries: int = 4) -> tuple[Path, str, int]:
    dest = out_dir / Path(*rec["local_rel_path"].split("/"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_err = None
    post_form = rec.get("_postback_form")
    url = rec.get("_postback_url") or rec["download_url"]
    extra_hdrs = rec.get("_headers") or {"User-Agent": "Mozilla/5.0 KKTC-Tutanak-Sync/1.0"}
    for attempt in range(retries):
        try:
            if post_form:
                data = urllib.parse.urlencode(post_form).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=data,
                    headers={
                        **extra_hdrs,
                        "Content-Type": "application/x-www-form-urlencoded",
                    },
                )
            else:
                req = urllib.request.Request(url, headers=extra_hdrs)
            h = hashlib.sha256()
            total = 0
            with urllib.request.urlopen(req, timeout=60, context=SSL_CTX) as resp, dest.open("wb") as fh:
                while True:
                    chunk = resp.read(1 << 17)
                    if not chunk:
                        break
                    fh.write(chunk)
                    h.update(chunk)
                    total += len(chunk)
            if total == 0:
                raise ValueError("Empty download")
            return dest, h.hexdigest(), total
        except Exception as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Download failed for {rec['local_rel_path']}: {last_err}")


def extract_any_linux(path: Path, ext: str) -> dict:
    """Pure-Python cross-platform extraction for .docx, .pdf, .doc (OLE2), and .rtf."""
    magic = detect_magic(path)
    if magic == "zip_docx":
        return extract_docx(path)
    if magic == "pdf":
        return extract_pdf(path)
    if magic == "ole_doc":
        raw = extract_ole_doc_text(path)
        cleaned = clean_word_text(raw)
        return {
            "text": cleaned,
            "pages": None,
            "page_count": None,
            "text_source": "doc_ole_fallback",
            "total_chars": len(cleaned),
            "empty_pages": 0,
            "image_pages": 0,
        }
    if magic == "rtf" or ext == "rtf":
        raw = path.read_bytes().decode("cp1254", errors="replace")
        # Minimal RTF text strip fallback
        txt = re.sub(r"\\[a-z]+\d*\s?", " ", raw)
        txt = re.sub(r"[{}]", "", txt)
        cleaned = clean_word_text(txt)
        return {
            "text": cleaned,
            "pages": None,
            "page_count": None,
            "text_source": "rtf",
            "total_chars": len(cleaned),
            "empty_pages": 0,
            "image_pages": 0,
        }
    raise ValueError(f"Unsupported file format magic={magic} ext={ext}")


def canonicalize_new_turns(new_speeches: list[dict], existing_speakers_parquet: str):
    """Canonicalize new turns against the existing high-frequency speaker roster."""
    con = duckdb.connect(":memory:")
    spk_rows = con.execute(
        "SELECT speaker_name, speech_count FROM read_parquet(?) WHERE speech_count >= 5",
        [existing_speakers_parquet],
    ).fetchall()
    con.close()

    folded_to_canon: dict[str, str] = {}
    spaceless_to_canon: dict[str, list[str]] = defaultdict(list)
    for nm, _cnt in sorted(spk_rows, key=lambda x: -x[1]):
        fk = fold_ascii(nm)
        if fk and fk not in folded_to_canon:
            folded_to_canon[fk] = nm
        if " " in fk and len(fk.replace(" ", "")) >= 8:
            spaceless_to_canon[fk.replace(" ", "")].append(nm)
    spaceless_unique = {k: v[0] for k, v in spaceless_to_canon.items() if len(set(v)) == 1}
    canon_items = list(folded_to_canon.items())

    # Pass 1: within-doc single-word surname resolution
    by_doc = defaultdict(list)
    for s in new_speeches:
        s["speaker_name_parsed"] = s["speaker_name"]
        s["canon_method"] = "exact"
        by_doc[s["doc_id"]].append(s)

    for turns in by_doc.values():
        surname_map = defaultdict(set)
        for t in turns:
            if t["speaker_role"] == "milletvekili_bakan" and len(t["speaker_name"].split()) >= 2:
                fp = fold_ascii(t["speaker_name"]).split()
                if len(fp) >= 2:
                    surname_map[fp[-1]].add(t["speaker_name"])
        for t in turns:
            if t["speaker_role"] == "milletvekili_bakan" and len(t["speaker_name"].split()) == 1:
                fw = fold_ascii(t["speaker_name"])
                cands = list(surname_map.get(fw, ()))
                if len(cands) == 1:
                    t["speaker_name"] = cands[0]
                    t["canon_method"] = "doc_surname"

    # Pass 2: match against existing canonical roster
    for s in new_speeches:
        nm = s["speaker_name"]
        fk = fold_ascii(nm)
        if not fk:
            continue
        if fk in folded_to_canon:
            target = folded_to_canon[fk]
            if target != nm:
                s["speaker_name"] = target
                if s["canon_method"] == "exact":
                    s["canon_method"] = "diacritic_fold"
            continue
        ns = fk.replace(" ", "")
        if ns in spaceless_unique:
            s["speaker_name"] = spaceless_unique[ns]
            s["canon_method"] = "spaceless_exact"
            continue
        words = fk.split()
        if 2 <= len(words) <= 4:
            best_score, second_score, best_target = 0.0, 0.0, None
            for c_fk, c_nm in canon_items:
                if abs(len(c_fk) - len(fk)) > 4:
                    continue
                ratio = SequenceMatcher(None, fk, c_fk).ratio()
                if ratio > best_score:
                    second_score = best_score
                    best_score = ratio
                    best_target = c_nm
                elif ratio > second_score:
                    second_score = ratio
            if best_target and best_score >= 0.88 and (best_score - second_score >= 0.04 or best_score >= 0.93):
                s["speaker_name"] = best_target
                s["canon_method"] = "fuzzy_global"


def rebuild_speakers_and_card(
    con: duckdb.DuckDBPyConnection,
    sp_path: Path,
    doc_path: Path,
    spk_out: Path,
    readme_out: Path,
    index_out: Path,
    dataset_repo: str,
    extra_aliases: dict[str, set[str]] | None = None,
):
    """Rebuild speakers.parquet, HF Dataset README.md, and Static Space speakers_index.json via DuckDB."""
    # Rebuild speakers.parquet cleanly from speeches.parquet
    con.execute(
        f"""
        COPY (
            WITH base AS (
                SELECT speaker_name,
                       COUNT(*)::BIGINT AS speech_count,
                       SUM(word_count)::BIGINT AS word_count,
                       COUNT(DISTINCT doc_id)::BIGINT AS doc_count,
                       MIN(tarih) AS first_date,
                       MAX(tarih) AS last_date,
                       list_sort(list_distinct(list(meclis) FILTER (WHERE meclis IS NOT NULL))) AS meclisler,
                       list_sort(list_distinct(list(donem) FILTER (WHERE donem IS NOT NULL))) AS donemler,
                       list_distinct(list(speaker_title) FILTER (WHERE speaker_title IS NOT NULL))[:15] AS titles,
                       list_distinct(list(constituency) FILTER (WHERE constituency IS NOT NULL))[:5] AS constituencies,
                       list_distinct(list(speaker_name_parsed) FILTER (WHERE speaker_name_parsed IS NOT NULL))[:20] AS raw_variants
                FROM read_parquet('{sp_path.as_posix()}')
                GROUP BY speaker_name
            )
            SELECT * FROM base
            ORDER BY speech_count DESC, speaker_name ASC
        ) TO '{spk_out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)
        """
    )

    # Stats for README.md and speakers_index.json
    st_row = con.execute(
        f"SELECT COUNT(*), COUNT(DISTINCT doc_id), SUM(word_count), SUM(char_count), MIN(tarih), MAX(tarih) FROM read_parquet('{sp_path.as_posix()}')"
    ).fetchone()
    total_docs = con.execute(f"SELECT COUNT(*) FROM read_parquet('{doc_path.as_posix()}')").fetchone()[0]
    total_spk = con.execute(f"SELECT COUNT(*) FROM read_parquet('{spk_out.as_posix()}')").fetchone()[0]

    by_meclis_doc = dict(
        con.execute(f"SELECT meclis, COUNT(*) FROM read_parquet('{doc_path.as_posix()}') GROUP BY 1").fetchall()
    )
    by_meclis_sp = dict(
        con.execute(f"SELECT meclis, COUNT(*) FROM read_parquet('{sp_path.as_posix()}') GROUP BY 1").fetchall()
    )
    by_src = con.execute(
        f"SELECT text_source, COUNT(*) AS c FROM read_parquet('{doc_path.as_posix()}') GROUP BY 1 ORDER BY c DESC"
    ).fetchall()
    top20 = con.execute(
        f"SELECT speaker_name, speech_count, word_count, first_date, last_date FROM read_parquet('{spk_out.as_posix()}') LIMIT 20"
    ).fetchall()

    meclis_names = {
        "KKTC": "KKTC Cumhuriyet Meclisi (Dönem 1–10)",
        "KTFD": "Kıbrıs Türk Federe Meclisi (1976–1983)",
        "KTY": "Kıbrıs Türk Yönetimi Meclisi (1967–1975)",
        "KTFD_KM": "KTFD Kurucu Meclisi (1975–1976)",
        "KKTC_KM": "KKTC Kurucu Meclisi (1983–1985)",
        "KKTC_ARA": "KKTC Aradönem (1983)",
        "KC": "Kıbrıs Cumhuriyeti Temsilciler Meclisi (1960–2026+)",
        "TCM": "Türk Cemaat Meclisi (1963)",
    }
    rows_md = [
        f"| `{code}` | {meclis_names.get(code, code)} | {d_cnt:,} | {by_meclis_sp.get(code, 0):,} |"
        for code, d_cnt in sorted(by_meclis_doc.items(), key=lambda x: -x[1])
    ]
    top_spk_md = [
        f"| {r[0]} | {r[1]:,} | {r[2]:,} | {r[3] or '—'} – {r[4] or '—'} |"
        for r in top20
    ]

    card = f"""---
language:
- tr
- el
license: cc-by-4.0
task_categories:
- text-retrieval
- text-generation
pretty_name: Kıbrıs Meclis Tutanakları (KKTC & Kıbrıs Cumhuriyeti, 1960–2026)
size_categories:
- 1M<n<10M
configs:
- config_name: speeches
  default: true
  data_files:
  - split: train
    path: data/speeches.parquet
- config_name: documents
  data_files:
  - split: train
    path: data/documents.parquet
- config_name: speakers
  data_files:
  - split: train
    path: data/speakers.parquet
---

# Kıbrıs Meclis Tutanakları (1960–2026, İki Toplumlu Açık Veri Seti)

Kuzey Kıbrıs Türk Cumhuriyeti (KKTC) Cumhuriyet Meclisi ile öncül Kıbrıs Türk meclislerinin (`1963–2026`) ve Kıbrıs Cumhuriyeti Temsilciler Meclisi'nin (`1960–2026`, tüm dönemler) resmî tutanaklarının **konuşmacı bazlı (speaker-turn)** yapılandırılmış iki dilli (`text` + NLLB-200 Türkçe `text_tr`) Parquet veri seti.

* **Canlı Arama & Karşılaştırma Uygulaması:** [kktcmeclisarsivi.org](https://kktcmeclisarsivi.org) · [HF Space](https://huggingface.co/spaces/{SPACE_REPO})
* **Kaynaklar:** [KKTC Meclis Evrak Arşivi](https://evrakcm.gov.ct.tr/siteler/belgeler/tutanaklar/Shared%20Documents/Forms/Belge%20Grntleme.aspx) · [cm.gov.ct.tr/Tutanaklar](https://cm.gov.ct.tr/Tutanaklar) · [parliament.cy](https://www.parliament.cy)
* **Toplam Birleşim:** {total_docs:,}
* **Toplam Konuşma Bloğu (Turn):** {st_row[0]:,}
* **Benzersiz Konuşmacı (Normalize):** {total_spk:,}
* **Toplam Kelime / Karakter:** {st_row[2]:,} kelime · {st_row[3]:,} karakter
* **Tarih Aralığı (bulunanlar):** `{st_row[4]}` – `{st_row[5]}`

## Meclis Dağılımı

| Kod | Meclis | Belge | Konuşma Bloğu |
|---|---|---:|---:|
{chr(10).join(rows_md)}

## Metin Kaynağı Dağılımı

{", ".join(f"`{k}`: {v:,}" for k, v in by_src)}

## Alt Veri Setleri (Configs)

1. **`speeches` (varsayılan):** Her satır tek bir konuşmacı sözüdür (`speech_id`, `doc_id`, `meclis`, `donem`, `yasama_yili`, `birlesim`, `oturum`, `tarih`, `turn_index`, `speaker_name`, `speaker_name_parsed`, `speaker_raw`, `speaker_role`, `speaker_title`, `constituency`, `modifiers`, `canon_method`, `text`, `text_tr`, `char_count`, `word_count`, `text_source`, `source_file`, `source_url`). Yunanca `KC` tutanaklarında `text` özgün Yunanca metni, `text_tr` ise NLLB-200 Türkçe çevirisini içerir.
2. **`documents`:** Belge düzeyinde tam metin ve meta veriler.
3. **`speakers`:** Konuşmacı dizini (konuşma sayısı, kelime sayısı, aktif tarih aralığı, unvanlar ve seçim bölgeleri).

## Konuşmacı Kimlik Çözümleme (`canon_method`)

Ham etiket her zaman `speaker_name_parsed` sütununda korunur; `speaker_name` çözümlenmiş kimliktir. `canon_method` değeri hangi kuralın uygulandığını gösterir:

* `exact`, `diacritic_fold`, `spaceless_exact`, `doc_surname`, `doc_prefix`, `middle_initial`, `fuzzy_period`, `fuzzy_global`: belge içi ve dönem bazlı kanonikleştirme (1. ve 2. geçiş)
* `anchor_merge`: aynı kişinin bölünmüş kayıtlarının birleştirilmesi (ör. `Osman N. Örek` → `Osman Örek`)
* `anchor_exact` / `anchor_fuzzy`: unvan, OCR öneki veya bitişik yazım temizlendikten sonra resmî listedeki ya da güçlü kanıtlı bir kimliğe eşleme (ör. `Başbakandr . Dervişeroğlu` → `Derviş Eroğlu`); kişinin o yıl ±2 içinde aktif olması şarttır
* `token_temporal` / `surname_temporal`: OCR ile bozulmuş ad/soyadın, o yıl aktif tek kişiye eşlenmesi
* `multi_person`: iki kişinin adını taşıyan etiketler (ör. `Kutlu Evren, Ünal Üstel`) hiçbir kişiye atanmaz; başkan/katip sözleri genel makam etiketine düşer
* `role_title`: OCR bozuk makam etiketlerinin tek biçime indirilmesi (ör. `Îkînci Başkan` → `İkinci Başkan`)
* `cy_*`: Kıbrıs Cumhuriyeti Temsilciler Meclisi dönemsel vekil listesi ve yoklama cetveli eşleştirmesi (`cy_roster_exact`, `cy_roster_match`, `cy_chair_named`, `cy_translit_full`)

## En Çok Söz Alan 20 Konuşmacı

| Konuşmacı | Konuşma | Kelime | Tarih Aralığı |
|---|---:|---:|---|
{chr(10).join(top_spk_md)}

## Örnek Kullanım (Python)

```python
from datasets import load_dataset

ds = load_dataset("{dataset_repo}", "speeches", split="train")
erhurman = ds.filter(lambda x: x["speaker_name"] == "Tufan Erhürman")
print(len(erhurman), erhurman[0]["tarih"], erhurman[0]["text"][:200])
```

## Lisans ve Atıf

Orijinal tutanak belgelerinin hakları **KKTC Cumhuriyet Meclisi** (`evrakcm.gov.ct.tr`, `cm.gov.ct.tr`) ve **Kıbrıs Cumhuriyeti Temsilciler Meclisi**'ne (`parliament.cy`) aittir. Bu veri seti arşiv, araştırma ve konuşmacı bazlı iki toplumlu arama amacıyla derlenmiştir; yapılandırma, ayrıştırma, normalizasyon ve Türkçe çeviri katmanı **CC BY 4.0** ile paylaşılmıştır.
"""
    readme_out.write_text(card, encoding="utf-8")

    # Rebuild compact speakers_index.json for Static Space (shared builder keeps search aliases
    # and verified/role flags in sync with optimize_for_wasm.py)
    from speaker_index import build_speaker_entries

    speakers_list, spk_summary = build_speaker_entries(
        con, sp_path.as_posix(), spk_out.as_posix(), extra_aliases=extra_aliases
    )

    from datetime import datetime, timezone
    latest_row = con.execute(
        f"""
        SELECT tarih, meclis, donem, yasama_yili, birlesim, doc_id, source_url
        FROM read_parquet('{doc_path.as_posix()}')
        WHERE tarih IS NOT NULL
        ORDER BY tarih DESC, doc_id DESC
        LIMIT 1
        """
    ).fetchone()

    index_payload = {
        "stats": {
            "speeches": int(st_row[0]),
            "docs": int(st_row[1]),
            "total_docs": int(total_docs),
            "words": int(st_row[2] or 0),
            "min_date": st_row[4],
            "max_date": st_row[5],
            "speakers": len(speakers_list),
            "speakers_verified": spk_summary["speakers_verified"],
            "verified_turn_share": spk_summary["verified_turn_share"],
            "latest_date": latest_row[0] if latest_row else st_row[5],
            "latest_meclis": latest_row[1] if latest_row else "KKTC",
            "latest_donem": int(latest_row[2]) if (latest_row and latest_row[2] is not None) else None,
            "latest_yasama_yili": int(latest_row[3]) if (latest_row and latest_row[3] is not None) else None,
            "latest_birlesim": int(latest_row[4]) if (latest_row and latest_row[4] is not None) else None,
            "latest_doc_id": latest_row[5] if latest_row else None,
            "latest_source_url": latest_row[6] if latest_row else None,
            "synced_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        },
        "speakers": speakers_list,
    }
    index_out.write_text(json.dumps(index_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="Incremental bicommunal sync of KKTC & Cyprus Parliament minutes to Hugging Face.")
    ap.add_argument("--dataset-repo", default=DATASET_REPO)
    ap.add_argument("--space-repo", default=SPACE_REPO)
    ap.add_argument("--dry-run", action="store_true", help="Run full pipeline without uploading to HF Hub")
    ap.add_argument("--skip-north", action="store_true", help="Skip evrakcm.gov.ct.tr / cm.gov.ct.tr crawl")
    ap.add_argument("--skip-cy", action="store_true", help="Skip parliament.cy current-term crawl")
    ap.add_argument("--model-dir", default=".tmp/models/nllb-1.3B-fp16", help="Local CTranslate2 NLLB-200 FP16 model directory")
    ap.add_argument(
        "--simulate-drop",
        type=int,
        default=0,
        help="Testing flag: pretend the newest N docs are missing (implies --dry-run)",
    )
    args = ap.parse_args()
    if args.simulate_drop > 0:
        args.dry_run = True

    t0 = time.perf_counter()
    print("[1/6] Crawling live parliamentary archives (KKTC & parliament.cy)...")
    live_records = [] if args.skip_north else crawl_live_manifest()
    if not args.skip_north:
        print(f"      Live KKTC files (evrakcm + cm.gov.ct.tr): {len(live_records):,}")

    cy_records: list[dict] = []
    if not args.skip_cy:
        try:
            cy_records = crawl_parliament_cy_current()
            print(f"      Live parliament.cy current-term PDFs: {len(cy_records):,}")
        except Exception as e:
            print(f"      [WARN] parliament.cy crawl skipped: {e}")

    print(f"[2/6] Checking existing doc_ids on Hugging Face ({args.dataset_repo})...")
    existing_ids, existing_kc_keys, existing_kc_urls = fetch_existing_doc_index(args.dataset_repo)
    print(f"      Existing docs in HF dataset: {len(existing_ids):,}")

    if args.simulate_drop > 0:
        docx_ids = sorted(i for i in existing_ids if i.lower().endswith(".docx"))
        dropped = set(docx_ids[-args.simulate_drop :])
        existing_ids -= dropped
        print(f"      [SIMULATE-DROP] Pretending {len(dropped)} docs are new: {sorted(dropped)}")

    existing_keys = {k for i in existing_ids if (k := _session_key(i)) is not None}
    new_records = [
        r for r in live_records
        if r["local_rel_path"] not in existing_ids
        and ((sk := _session_key(r["local_rel_path"])) is None or sk not in existing_keys)
    ]

    new_cy_records: list[dict] = []
    for r in cy_records:
        if r["norm_url"] in existing_kc_urls:
            continue
        if (
            r.get("donem") is not None
            and r.get("iso_date")
            and r.get("birlesim") is not None
            and (int(r["donem"]), r["iso_date"], int(r["birlesim"])) in existing_kc_keys
        ):
            continue
        new_cy_records.append(r)

    print(f"      New KKTC files detected: {len(new_records)} | New parliament.cy PDFs detected: {len(new_cy_records)}")

    if not new_records and not new_cy_records:
        print(f"Up to date! Zero new files found. Exiting cleanly in {time.perf_counter() - t0:.1f}s.")
        return

    with tempfile.TemporaryDirectory(prefix="kktc_sync_") as tmp_str:
        tmp = Path(tmp_str)
        raw_dir = tmp / "raw"
        out_hf = tmp / "hf_upload"
        (out_hf / "data").mkdir(parents=True, exist_ok=True)

        print(f"[3/6] Extracting KKTC ({len(new_records)}) & parliament.cy ({len(new_cy_records)}) new sittings...")
        new_kktc_docs: list[dict] = []
        new_kktc_speeches: list[dict] = []
        errors: list[str] = []
        for idx, rec in enumerate(new_records, start=1):
            try:
                fpath, sha, sz = download_temp_file(rec, raw_dir)
                ext_res = extract_any_linux(fpath, rec["ext"])
                extracted_doc = {
                    "local_rel_path": rec["local_rel_path"],
                    "filename": rec["filename"],
                    "ext": rec["ext"],
                    "meclis": rec["meclis"],
                    "donem": rec["donem"],
                    "yasama_yili": rec["yasama_yili"],
                    "top_folder": rec["top_folder"],
                    "download_url": rec["download_url"],
                    "sha256": sha,
                    "size_bytes": sz,
                    **ext_res,
                }
                doc_rec, turns = parse_document(extracted_doc)
                new_kktc_docs.append(doc_rec)
                new_kktc_speeches.extend(turns)
                print(
                    f"      [KKTC {idx}/{len(new_records)}] {rec['local_rel_path']} -> "
                    f"date={doc_rec['tarih']} turns={len(turns)}"
                )
            except Exception as e:
                errors.append(f"{rec['local_rel_path']}: {e}")
                print(f"      [ERR] {rec['local_rel_path']}: {e}")

        if new_records and not new_kktc_docs:
            raise RuntimeError(f"All {len(new_records)} new KKTC files failed: {errors}")

        new_kc_docs: list[dict] = []
        new_kc_speeches: list[dict] = []
        if new_cy_records:
            new_kc_docs, new_kc_speeches = ingest_new_cy_sittings(
                new_cy_records,
                raw_dir=raw_dir,
                model_dir=Path(args.model_dir),
            )
            # Filter any PDF whose parsed (donem, tarih, birlesim) already existed under another URL
            filtered_kc_docs = []
            dropped_kc_doc_ids = set()
            for d in new_kc_docs:
                k = (d.get("donem"), d.get("tarih"), d.get("birlesim"))
                if d["doc_id"] in existing_ids or k in existing_kc_keys:
                    dropped_kc_doc_ids.add(d["doc_id"])
                else:
                    filtered_kc_docs.append(d)
            if dropped_kc_doc_ids:
                new_kc_docs = filtered_kc_docs
                new_kc_speeches = [s for s in new_kc_speeches if s["doc_id"] not in dropped_kc_doc_ids]

        if not new_kktc_docs and not new_kc_docs:
            print(f"Up to date! No actionable new sittings after parsing. Exiting in {time.perf_counter() - t0:.1f}s.")
            return

        print(f"[4/6] Downloading existing Parquet files from {args.dataset_repo}...")
        old_sp_path = _hf_download_with_retry(args.dataset_repo, "data/speeches.parquet", repo_type="dataset")
        old_doc_path = _hf_download_with_retry(args.dataset_repo, "data/documents.parquet", repo_type="dataset")
        old_spk_path = _hf_download_with_retry(args.dataset_repo, "data/speakers.parquet", repo_type="dataset")

        print(
            f"[5/6] Canonicalizing {len(new_kktc_speeches):,} KKTC + {len(new_kc_speeches):,} KC turns & merging Parquet files..."
        )
        if new_kktc_speeches:
            canonicalize_new_turns(new_kktc_speeches, old_spk_path)
            _con_stats = duckdb.connect(":memory:")
            res_report = resolve_records(
                new_kktc_speeches, load_rosters(), base_stats=stats_from_parquet(_con_stats, old_sp_path)
            )
            _con_stats.close()
            if res_report["method_counts"]:
                print(f"      Speaker resolution on new KKTC turns: {res_report['method_counts']}")
            by_doc_spks = defaultdict(set)
            for s in new_kktc_speeches:
                by_doc_spks[s["doc_id"]].add(s["speaker_name"])
            for d in new_kktc_docs:
                d["konusmacilar"] = sorted(by_doc_spks.get(d["doc_id"], set()))

        new_docs = new_kktc_docs + new_kc_docs
        new_speeches = new_kktc_speeches + new_kc_speeches

        # Match exact PyArrow schemas of existing Parquet files
        old_sp_schema = pa.schema([f.with_nullable(True) for f in pq.read_schema(old_sp_path)])
        old_doc_schema = pq.read_schema(old_doc_path)
        if "text_tr" in old_sp_schema.names:
            for s in new_speeches:
                s.setdefault("text_tr", None)

        sp_rows = [{k: s.get(k) for k in old_sp_schema.names} for s in new_speeches]
        doc_rows = [{k: d.get(k) for k in old_doc_schema.names} for d in new_docs]

        new_sp_tmp = tmp / "new_speeches.parquet"
        new_doc_tmp = tmp / "new_documents.parquet"
        pq.write_table(pa.Table.from_pylist(sp_rows, schema=old_sp_schema), new_sp_tmp)
        pq.write_table(pa.Table.from_pylist(doc_rows, schema=old_doc_schema), new_doc_tmp)

        merged_sp = out_hf / "data/speeches.parquet"
        merged_doc = out_hf / "data/documents.parquet"
        merged_spk = out_hf / "data/speakers.parquet"
        readme_out = out_hf / "README.md"
        index_out = tmp / "speakers_index.json"

        con = duckdb.connect(":memory:")
        new_doc_ids_sql = ", ".join("'" + d["doc_id"].replace("'", "''") + "'" for d in new_docs)

        # Merge + deduplicate by doc_id (so re-running never duplicates!) + sort for WASM range pruning
        con.execute(
            f"""
            COPY (
                SELECT * FROM (
                    SELECT * FROM read_parquet('{Path(old_sp_path).as_posix()}')
                    WHERE doc_id NOT IN ({new_doc_ids_sql})
                    UNION ALL BY NAME
                    SELECT * FROM read_parquet('{new_sp_tmp.as_posix()}')
                )
                ORDER BY speaker_name ASC, tarih DESC NULLS LAST, turn_index ASC
            ) TO '{merged_sp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 32768)
            """
        )
        con.execute(
            f"""
            COPY (
                SELECT * FROM (
                    SELECT * FROM read_parquet('{Path(old_doc_path).as_posix()}')
                    WHERE doc_id NOT IN ({new_doc_ids_sql})
                    UNION ALL
                    SELECT * FROM read_parquet('{new_doc_tmp.as_posix()}')
                )
                ORDER BY doc_id ASC
            ) TO '{merged_doc.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 128)
            """
        )

        rebuild_speakers_and_card(
            con, merged_sp, merged_doc, merged_spk, readme_out, index_out, args.dataset_repo,
            extra_aliases={k: set(v) for k, v in EXTRA_SEARCH_ALIASES.items()},
        )
        terms_out = tmp / "terms_index.json"
        spk_cnt_map = {
            r[0]: int(r[1])
            for r in con.execute(f"SELECT speaker_name, speech_count FROM read_parquet('{merged_spk.as_posix()}')").fetchall()
        }
        rosters_path = SRC_DIR.parent / "data" / "official_rosters.json"
        terms_payload = build_terms_index(con, merged_sp.as_posix(), spk_cnt_map, rosters_path)
        terms_out.write_text(json.dumps(terms_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        topics_out = tmp / "topics_index.json"
        topics_payload = build_topics_index(con, merged_sp.as_posix())
        topics_out.write_text(json.dumps(topics_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        spk_topics_out = tmp / "speaker_topics.json"
        spk_topics_payload = build_speaker_topics(con, merged_sp.as_posix())
        spk_topics_out.write_text(json.dumps(spk_topics_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        # Refresh only the affected per-term Parquet shards so term/topic queries stay instant
        touched_terms = {(d["meclis"], d["donem"]) for d in new_docs}
        export_term_shards(con, merged_sp.as_posix(), out_hf / "terms_cache", only_terms=touched_terms)

        new_total_sp = con.execute(f"SELECT COUNT(*) FROM read_parquet('{merged_sp.as_posix()}')").fetchone()[0]
        new_total_doc = con.execute(f"SELECT COUNT(*) FROM read_parquet('{merged_doc.as_posix()}')").fetchone()[0]
        con.close()

        print(
            f"      Merged totals: {new_total_doc:,} docs, {new_total_sp:,} speeches | "
            f"speeches={merged_sp.stat().st_size/(1024*1024):.1f} MB, "
            f"index={index_out.stat().st_size/1024:.1f} KB, "
            f"terms={terms_out.stat().st_size/1024:.1f} KB, "
            f"topics={topics_out.stat().st_size/1024:.1f} KB"
        )

        if args.dry_run:
            print(f"[6/6] DRY-RUN complete in {time.perf_counter() - t0:.1f}s (no upload performed).")
            return

        print(f"[6/6] Uploading updates to HF Dataset ({args.dataset_repo}) and Space ({args.space_repo})...")
        api = HfApi()
        msg = (
            f"Auto-sync: +{len(new_kktc_docs)} KKTC / +{len(new_kc_docs)} KC minutes "
            f"(+{len(new_speeches):,} speech turns)"
        )
        api.upload_folder(
            folder_path=str(out_hf),
            repo_id=args.dataset_repo,
            repo_type="dataset",
            commit_message=msg,
        )
        api.upload_file(
            path_or_fileobj=str(index_out),
            path_in_repo="speakers_index.json",
            repo_id=args.space_repo,
            repo_type="space",
            commit_message=msg,
        )
        api.upload_file(
            path_or_fileobj=str(terms_out),
            path_in_repo="terms_index.json",
            repo_id=args.space_repo,
            repo_type="space",
            commit_message=msg,
        )
        api.upload_file(
            path_or_fileobj=str(topics_out),
            path_in_repo="topics_index.json",
            repo_id=args.space_repo,
            repo_type="space",
            commit_message=msg,
        )
        api.upload_file(
            path_or_fileobj=str(spk_topics_out),
            path_in_repo="speaker_topics.json",
            repo_id=args.space_repo,
            repo_type="space",
            commit_message=msg,
        )
        print(f"SYNC UPLOADED SUCCESSFULLY in {time.perf_counter() - t0:.1f}s!")


if __name__ == "__main__":
    main()
