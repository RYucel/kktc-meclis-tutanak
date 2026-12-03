"""Unit tests for bicommunal auto-sync (`parliament.cy` crawler, long-TOC parser, and updated HF card)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cy_modern import PeriodSpeakerResolver, harvest_attendance_with_parties, parse_sitting
from sync_incremental import (
    CY_CURRENT_TERM_URL,
    extract_cy_links_from_html,
    parse_cy_period_label,
    rebuild_speakers_and_card,
)


def test_parse_cy_period_label_variants() -> None:
    r1 = parse_cy_period_label("ΙΓΑ 1 - 17.09.2026")
    assert r1 == {"donem": 13, "yasama_yili": 1, "birlesim": 1, "iso_date": "2026-09-17"}

    r2 = parse_cy_period_label("ΙΓΑ02-24.9.2026")
    assert r2 == {"donem": 13, "yasama_yili": 1, "birlesim": 2, "iso_date": "2026-09-24"}

    r3 = parse_cy_period_label("ΙΓΑ΄3 ημ. 08.10.2026")
    assert r3 == {"donem": 13, "yasama_yili": 1, "birlesim": 3, "iso_date": "2026-10-08"}

    # Latin 'I' + Greek 'Γ' lookalike + Έκτακτη
    r4 = parse_cy_period_label("IΓ΄ Βουλευτική Περίοδος - Έκτακτη 1 - 12.11.2026")
    assert r4["donem"] == 13
    assert r4["yasama_yili"] == 6
    assert r4["iso_date"] == "2026-11-12"


def test_extract_cy_links_from_html_filters_boilerplate_and_finds_children() -> None:
    html = """
    <html><body><main>
      <a href="/images/media/redirectfile/K%CE%91%CE%9D%CE%9F%CE%9D%CE%99%CE%A3%CE%9C%CE%9F%CE%A3.pdf">Κανονισμός</a>
      <a href="/images/media/redirectfile/%CE%9F%20%CF%80%CE%B5%CF%81%CE%AF%20%CE%95%CE%BA%CE%BB%CE%BF%CE%B3%CE%AE%CF%82.pdf">Εκλογικός νόμος</a>
      <a href="/images/media/redirectfile/%CE%99%CE%93%CE%911.pdf">ΙΓΑ 1 - 17.09.2026</a>
      <a href="/images/media/redirectfile/%CE%99%CE%93%CE%9102-24.9.2026.pdf">ΙΓΑ02-24.9.2026</a>
      <a href="/el/%CE%B1%CF%81%CF%87%CE%B5%CE%AF%CE%BF/%CF%80%CF%81%CE%B1%CE%BA%CF%84%CE%B9%CE%BA%CE%AC-%CF%83%CF%85%CE%BD%CE%B5%CE%B4%CF%81%CE%B9%CE%AC%CF%83%CE%B5%CF%89%CE%BD-%CE%BF%CE%BB%CE%BF%CE%BC%CE%AD%CE%BB%CE%B5%CE%B9%CE%B1%CF%828529/%CF%80%CF%81%CE%B1%CE%BA%CF%84%CE%B9%CE%BA%CE%AC-%CF%83%CF%85%CE%BD%CE%B5%CE%B4%CF%81%CE%B9%CE%AC%CF%83%CE%B5%CF%89%CE%BD-%CE%BF%CE%BB%CE%BF%CE%BC%CE%AD%CE%BB%CE%B5%CE%B9%CE%B1%CF%82-%CF%84%CF%81%CE%AD%CF%87%CE%BF%CF%85%CF%83%CE%B1%CF%82-%CE%B2%CE%BF%CF%85%CE%BB%CE%B5%CF%85%CF%84%CE%B9%CE%BA%CE%AE%CF%82-%CF%80%CE%B5%CF%81%CE%B9%CF%8C%CE%B4%CE%BF%CF%85/%CF%83%CF%8D%CE%BD%CE%BF%CE%B4%CE%BF%CF%82-%CE%B1">Σύνοδος Α΄</a>
    </main></body></html>
    """
    pdfs, children = extract_cy_links_from_html(html, CY_CURRENT_TERM_URL)
    assert len(pdfs) == 2
    assert [p["birlesim"] for p in pdfs] == [1, 2]
    assert len(children) == 1
    assert "σύνοδος-α" in children[0] or "%CF%83%CF%8D%CE%BD%CE%BF%CE%B4%CE%BF%CF%82" in children[0]


def test_long_toc_418_pages_stops_at_closing_and_harvests_attendance() -> None:
    pages = []
    for pno in range(1, 419):
        if pno == 1:
            pages.append(
                "IΓ΄ ΒΟΥΛΕΥΤΙΚΗ ΠΕΡΙΟΔΟΣ - ΣΥΝΟΔΟΣ Α΄\n"
                "Συνεδρίαση 17ης Σεπτεμβρίου 2026\n"
                "Αρ. 1\n"
                "ΠΡΟΕΔΡΟΣ:\n(ΑΝΝΙΤΑ ΔΗΜΗΤΡΙΟΥ)\nΚηρύσσω την έναρξη.\n"
            )
        elif pno == 400:
            pages.append(
                "ΠΡΟΕΔΡΟΣ:\nΛύεται η συνεδρία.\n(Ώρα λήξης: 19.30)\n"
                "ΠΑΡΟΝΤΕΣ:\nΔΗΣΥ\nΔημητρίου Αννίτα\nΔίπλαρος Ευθύμιος\n"
            )
        elif pno == 401:
            pages.append("ΠΕΡΙΕΧΟΜΕΝΑ\nΘέμα TOC_SHOULD_NOT_APPEAR\n")
        else:
            pages.append(f"Σελίδα {pno} - Περιεχόμενο συνεδρίας ή ευρετήριο TOC_LEAK_{pno}\n")

    att = harvest_attendance_with_parties(pages)
    names = [pair for pair, _pty in att]
    assert "ΔΗΜΗΤΡΙΟΥ ΑΝΝΙΤΑ" in names
    assert "ΔΙΠΛΑΡΟΣ ΕΥΘΥΜΙΟΣ" in names

    resv = PeriodSpeakerResolver(13, names)
    doc_row, speeches = parse_sitting(
        pages=pages,
        text_source="pdf_digital",
        donem=13,
        iso_date="2026-09-17",
        seq_in_day=1,
        file_title="ΙΓΑ1.pdf",
        source_url="https://www.parliament.cy/images/media/redirectfile/test.pdf",
        resolver=resv,
    )
    assert doc_row["donem"] == 13
    assert doc_row["birlesim"] == 1
    all_text = "\n".join(s["text"] for s in speeches)
    assert "TOC_SHOULD_NOT_APPEAR" not in all_text
    assert "TOC_LEAK_418" not in all_text


def test_rebuild_speakers_and_card_has_bicommunal_1960_2026_metadata(tmp_path: Path) -> None:
    sp_path = tmp_path / "speeches.parquet"
    doc_path = tmp_path / "documents.parquet"
    spk_out = tmp_path / "speakers.parquet"
    readme_out = tmp_path / "README.md"
    index_out = tmp_path / "speakers_index.json"

    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "speech_id": "s1",
                    "doc_id": "d1",
                    "meclis": "KC",
                    "donem": 13,
                    "yasama_yili": 1,
                    "birlesim": 1,
                    "oturum": 1,
                    "tarih": "2026-09-17",
                    "turn_index": 0,
                    "speaker_raw": "ΠΡΟΕΔΡΟΣ",
                    "speaker_name": "Annita Dimitriu",
                    "speaker_role": "baskan",
                    "speaker_title": "Meclis Başkanı",
                    "constituency": None,
                    "modifiers": "Yunanca",
                    "text_source": "pdf_digital",
                    "source_file": "IGA1.pdf",
                    "source_url": "https://www.parliament.cy/test.pdf",
                    "text": "Καλησπέρα.",
                    "text_tr": "İyi akşamlar.",
                    "char_count": 10,
                    "word_count": 1,
                    "speaker_name_parsed": "ΠΡΟΕΔΡΟΣ",
                    "canon_method": "cy_chair_named",
                }
            ]
        ),
        sp_path,
    )
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "doc_id": "d1",
                    "meclis": "KC",
                    "donem": 13,
                    "yasama_yili": 1,
                    "birlesim": 1,
                    "tarih": "2026-09-17",
                    "oturum_sayisi": 1,
                    "konusma_sayisi": 1,
                    "konusmacilar": ["Annita Dimitriu"],
                    "baskanlar": ["Annita Dimitriu"],
                    "text": "test",
                    "char_count": 4,
                    "page_count": 10,
                    "text_source": "pdf_digital",
                    "source_file": "IGA1.pdf",
                    "source_url": "https://www.parliament.cy/test.pdf",
                    "sha256": None,
                }
            ]
        ),
        doc_path,
    )

    con = duckdb.connect(":memory:")
    rebuild_speakers_and_card(
        con,
        sp_path,
        doc_path,
        spk_out,
        readme_out,
        index_out,
        "stevevaius/KKTC_Meclis_Tutanak",
    )
    con.close()

    card = readme_out.read_text(encoding="utf-8")
    assert "1960–2026" in card
    assert "1960–1964" not in card
    assert "kktcmeclisarsivi.org" in card
    assert "parliament.cy" in card
    assert "\n- el\n" in card
    idx = json.loads(index_out.read_text(encoding="utf-8"))
    assert idx["stats"]["speeches"] == 1
