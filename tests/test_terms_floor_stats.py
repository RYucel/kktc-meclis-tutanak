"""Unit tests for per-term floor (rostrum) vs chair/clerk speech statistics and dominant roster matching."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from optimize_for_wasm import build_terms_index


def test_build_terms_index_separates_floor_and_chair_turns(tmp_path: Path) -> None:
    rows = []
    # Presiding Speaker: 100 baskan turns + 5 milletvekili_bakan turns
    for i in range(100):
        rows.append({
            "meclis": "KKTC", "donem": 10, "doc_id": f"d{i % 10}", "tarih": "2024-01-10",
            "speaker_name": "Zorlu Töre", "speaker_role": "baskan", "word_count": 10,
            "constituency": "Lefkoşa", "speaker_title": "Meclis Başkanı",
        })
    for i in range(5):
        rows.append({
            "meclis": "KKTC", "donem": 10, "doc_id": f"d{i}", "tarih": "2024-01-10",
            "speaker_name": "Zorlu Töre", "speaker_role": "milletvekili_bakan", "word_count": 40,
            "constituency": "Lefkoşa", "speaker_title": None,
        })
    # Active floor MP: 40 milletvekili_bakan turns + 2 katip turns
    for i in range(40):
        rows.append({
            "meclis": "KKTC", "donem": 10, "doc_id": f"d{i % 8}", "tarih": "2024-02-10",
            "speaker_name": "Tufan Erhürman", "speaker_role": "milletvekili_bakan", "word_count": 100,
            "constituency": "Lefkoşa", "speaker_title": None,
        })
    for i in range(2):
        rows.append({
            "meclis": "KKTC", "donem": 10, "doc_id": "d0", "tarih": "2024-02-10",
            "speaker_name": "Tufan Erhürman", "speaker_role": "katip", "word_count": 5,
            "constituency": "Lefkoşa", "speaker_title": "Katip",
        })
    # Quiet MP: 1 milletvekili_bakan turn
    rows.append({
        "meclis": "KKTC", "donem": 10, "doc_id": "d1", "tarih": "2024-03-10",
        "speaker_name": "Kutlu Evren", "speaker_role": "milletvekili_bakan", "word_count": 25,
        "constituency": "Girne", "speaker_title": None,
    })

    sp_path = tmp_path / "speeches.parquet"
    pq.write_table(pa.Table.from_pylist(rows), sp_path)

    rosters_path = tmp_path / "rosters.json"
    rosters_path.write_text(json.dumps({
        "KKTC:10": {
            "members": [
                {"name": "Zorlu Töre", "party": "UBP", "constituency": "Lefkoşa"},
                {"name": "Tufan Erhürman", "party": "CTP", "constituency": "Lefkoşa"},
                {"name": "Kutlu Evren", "party": "UBP", "constituency": "Girne"},
                {"name": "Sessiz Vekil", "party": "DP", "constituency": "Güzelyurt"},
            ]
        }
    }), encoding="utf-8")

    con = duckdb.connect(":memory:")
    payload = build_terms_index(con, sp_path.as_posix(), {"Zorlu Töre": 105, "Tufan Erhürman": 42, "Kutlu Evren": 1}, rosters_path)
    con.close()

    d10 = next(t for t in payload["terms"] if t["id"] == "KKTC:10")
    by_name = {m["n"]: m for m in d10["members"]}

    # Ordered by floor speeches (fs) desc: Tufan (40) > Zorlu (5) > Kutlu (1) > Sessiz (0)
    assert [m["n"] for m in d10["members"]] == ["Tufan Erhürman", "Zorlu Töre", "Kutlu Evren", "Sessiz Vekil"]

    assert by_name["Zorlu Töre"]["s"] == 105
    assert by_name["Zorlu Töre"]["fs"] == 5
    assert by_name["Zorlu Töre"]["cs"] == 100
    assert by_name["Zorlu Töre"]["fw"] == 200
    assert by_name["Zorlu Töre"]["fd"] == 5

    assert by_name["Tufan Erhürman"]["s"] == 42
    assert by_name["Tufan Erhürman"]["fs"] == 40
    assert by_name["Tufan Erhürman"]["cs"] == 2
    assert by_name["Tufan Erhürman"]["fw"] == 4000
    assert by_name["Tufan Erhürman"]["fd"] == 8

    assert by_name["Sessiz Vekil"]["fs"] == 0
    assert by_name["Sessiz Vekil"]["cs"] == 0


def test_match_official_prefers_dominant_alias_over_stray_exact_variant(tmp_path: Path) -> None:
    rows = [
        {"meclis": "KKTC", "donem": 10, "doc_id": "d0", "tarih": "2024-01-01", "speaker_name": "Hüseyin Çavuş Kelle", "speaker_role": "milletvekili_bakan", "word_count": 20, "constituency": None, "speaker_title": None},
        {"meclis": "KKTC", "donem": 8, "doc_id": "d0", "tarih": "2015-01-01", "speaker_name": "Biray Hamzaoğlu", "speaker_role": "milletvekili_bakan", "word_count": 20, "constituency": None, "speaker_title": None},
    ]
    for i in range(60):
        rows.append({"meclis": "KKTC", "donem": 10, "doc_id": f"d{i % 5}", "tarih": "2024-01-02", "speaker_name": "Hüseyin Çavuş", "speaker_role": "milletvekili_bakan", "word_count": 50, "constituency": None, "speaker_title": None})
        rows.append({"meclis": "KKTC", "donem": 8, "doc_id": f"d{i % 5}", "tarih": "2015-01-02", "speaker_name": "Biray Hamzaoğulları", "speaker_role": "milletvekili_bakan", "word_count": 50, "constituency": None, "speaker_title": None})

    sp_path = tmp_path / "speeches.parquet"
    pq.write_table(pa.Table.from_pylist(rows), sp_path)
    rosters_path = tmp_path / "rosters.json"
    rosters_path.write_text(json.dumps({
        "KKTC:10": {"members": [{"name": "Hüseyin Çavuş Kelle", "party": "UBP", "constituency": "Gazimağusa"}]},
        "KKTC:8": {"members": [{"name": "Biray Hamzaoğlu", "party": "CTP", "constituency": "İskele"}]},
    }), encoding="utf-8")

    con = duckdb.connect(":memory:")
    payload = build_terms_index(con, sp_path.as_posix(), {"Hüseyin Çavuş": 60, "Biray Hamzaoğulları": 60}, rosters_path)
    con.close()

    d10 = next(t for t in payload["terms"] if t["id"] == "KKTC:10")
    d8 = next(t for t in payload["terms"] if t["id"] == "KKTC:8")
    assert d10["members"][0]["n"] == "Hüseyin Çavuş"
    assert d10["members"][0]["fs"] == 60
    assert d8["members"][0]["n"] == "Biray Hamzaoğulları"
    assert d8["members"][0]["fs"] == 60


def test_index_html_has_floor_leaderboard_controls() -> None:
    html = (ROOT / "space_static" / "index.html").read_text(encoding="utf-8")
    assert 'id="term-floor-leaderboard"' in html
    assert "function renderTermFloorLeaderboard" in html
    assert 'value="floor_desc"' in html
    assert 'value="floor_asc"' in html
    assert "openMemberSpeeches(row.dataset.lbMp, false, 'milletvekili_bakan')" in html
