"""Re-pack speeches.parquet (sorted by speaker_name, tarih DESC) and documents.parquet (sorted by doc_id)
with small row groups for instant HTTP Range-Request zone-map pruning in DuckDB-WASM,
and build compact space_static/speakers_index.json + space_static/terms_index.json
for 0ms autocomplete, speaker dossiers, and term-by-term MP browsing.
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb

HF_DATA = Path("data/hf_dataset/data")
STATIC_SPACE = Path("space_static")
OFFICIAL_ROSTERS_PATH = Path("data/official_rosters.json")
CANON_REPORT_PATH = Path("data/parsed/canonicalization_report.json")
STATIC_SPACE.mkdir(parents=True, exist_ok=True)

_TR_FOLD = str.maketrans(
    {
        "Ç": "c", "ç": "c", "Ğ": "g", "ğ": "g", "İ": "i", "I": "i", "ı": "i",
        "Ö": "o", "ö": "o", "Ş": "s", "ş": "s", "Ü": "u", "ü": "u",
        "Â": "a", "â": "a", "Î": "i", "î": "i", "Û": "u", "û": "u",
    }
)

_CLEAN_NAME_RE = re.compile(r"^[A-ZÇĞİÖŞÜa-zçğıöşüâîûÂÎÛ.\-\s]+$")
_GENERIC_SKIP = {
    "meclis baskani", "gecici baskan", "katip", "gecici katip", "baskan",
    "baskan yardimcisi", "baskan vekili", "divan katibi", "basbakan",
    "meclis reisi", "reis", "reis vekili", "reisi",
    "sesler", "siralardan", "salondan", "milletvekilleri",
    "bir milletvekili", "bazi milletvekilleri", "oturum baskani",
    "tesbit edilemiyen bir milletvekili", "tespit edilemeyen bir milletvekili",
}

# Known spelling aliases for search discoverability (canonical -> extra folded search tokens)
EXTRA_SEARCH_ALIASES = {
    "Yasemi Öztürk": ["yasemin ozturk"],
    "Hüseyin Çavuş": ["huseyin cavus kelle"],
    "İzlem Gürçağ Altuğra": ["izlem gurcag"],
    "Resmiye Eroğlu Canaltay": ["resmiye canaltay"],
    "Sıla Usar İncirli": ["sila usar"],
    "Rauf Raif Denktaş": ["rauf denktas"],
    "Ferdi Sabit Soyer": ["ferdi soyer"],
    "Erol Kazım Andaç": ["erol andac"],
    # Republic of Cyprus (KC) international/Greek transliteration aliases
    "Glafkos Klerides": ["glafcos clerides", "glafkos kliridis"],
    "Spiros Kiprianu": ["spyros kyprianou", "spiros kyprianou"],
    "Tasos Papadopulos": ["tassos papadopoulos", "tasos papadopoulos"],
    "Dimitris Hristofyas": ["demetris christofias", "dimitris christofias", "hristofias"],
    "Nikos Anastasiadis": ["nicos anastasiades", "nikos anastasiades"],
    "Andros Kiprianu": ["andros kyprianou"],
    "Averof Neofitu": ["averof neophytou", "averof neofytou"],
    "Nikolas Papadopulos": ["nicholas papadopoulos", "nikolas papadopoulos"],
    "Dimitris Silluris": ["demetris syllouris", "dimitris syllouris"],
    "Yanakis Omiru": ["yiannakis omirou", "giannakis omirou"],
    "Vasos Lisaridis": ["vassos lyssarides", "vasos lyssarides"],
    "Aleksis Galanos": ["alexis galanos"],
    "Alekos Mihailidis": ["alecos michaelides", "alekos michaelides"],
    "Markos Kiprianu": ["marcos kyprianou", "markos kyprianou"],
    "Yorgos Lillikas": ["giorgos lillikas", "george lillikas"],
    "Marinos Sizopulos": ["marinos sizopoulos"],
    "Yorgos Perdikis": ["giorgos perdikis", "george perdikis"],
    "Annita Dimitriu": ["annita demetriou", "annita dimitriou"],
    "İrini Haralambidu": ["irene charalambides", "eirini charalambidou"],
    "Hristiana Erotokritu": ["christiana erotokritou"],
    "Eleni Mavru": ["eleni mavrou"],
    "Andrula Vasiliu": ["androulla vassiliou"],
    "Eleni Teoharus": ["eleni theocharous"],
    "Stefanos Stefanu": ["stefanos stefanou"],
    "Nikos Katsuridis": ["nicos katsourides", "nikos katsouridis"],
    "Nikos Tornaritis": ["nicos tornaritis"],
    "Prodromos Prodromu": ["prodromos prodromou"],
    "Takis Hacıdimitriu": ["takis hadjidemetriou"],
    "Con Potamitis": ["yangos potamitis", "yiangos potamitis", "yorgos potamitis"],
    "Marios Karoyan": ["marios garoyian", "marios karoyian"],
    "Adamos Adamu": ["adamos adamou"],
    "Hristos Purguridis": ["christos pourgourides", "hristos pourgourides"],
    "Hristos Hristu": ["christos christou"],
    "Yorgos Vasiliu": ["george vassiliou", "giorgos vassiliou"],
    "Aleksis Galanos": ["alexis galanos"],
    "Keti Kleridu": ["katie clerides", "kaiti kliridou"],
    "Avraam Andoniu": ["avraam antoniou"],
    "Nikos Sampson": ["nicos sampson"],
    "Mihalakis Savvidis": ["michalakis savvides", "mihalakis savvides"],
}

# Ordered newest -> oldest for the UI term switcher
TERM_CATALOG = [
    ("KKTC", 11, "KKTC 11. Dönem", "2026–2031", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 10, "KKTC 10. Dönem", "2022–2026", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 9, "KKTC 9. Dönem", "2018–2022", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 8, "KKTC 8. Dönem", "2013–2018", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 7, "KKTC 7. Dönem", "2009–2013", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 6, "KKTC 6. Dönem", "2005–2009", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 5, "KKTC 5. Dönem", "2003–2005", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 4, "KKTC 4. Dönem", "1998–2003", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 3, "KKTC 3. Dönem", "1993–1998", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 2, "KKTC 2. Dönem", "1990–1993", "KKTC Cumhuriyet Meclisi"),
    ("KKTC", 1, "KKTC 1. Dönem", "1985–1990", "KKTC Cumhuriyet Meclisi"),
    ("KKTC_KM", 1, "KKTC Kurucu Meclisi", "1983–1985", "Kurucu & Geçiş Meclisleri"),
    ("KKTC_ARA", None, "KKTC Aradönem", "1983", "Kurucu & Geçiş Meclisleri"),
    ("KTFD", 2, "KTFD 2. Dönem", "1981–1983", "Kıbrıs Türk Federe Devleti"),
    ("KTFD", 1, "KTFD 1. Dönem", "1976–1981", "Kıbrıs Türk Federe Devleti"),
    ("KTFD_KM", 1, "KTFD Kurucu Meclisi", "1975–1976", "Kıbrıs Türk Federe Devleti"),
    ("KTY", 2, "KTY 2. Dönem", "1970–1975", "Kıbrıs Türk Yönetimi"),
    ("KTY", 1, "KTY 1. Dönem", "1967–1970", "Kıbrıs Türk Yönetimi"),
    ("TCM", None, "Türk Cemaat Meclisi", "1963", "1960–1963 Tarihsel Meclisler"),
    ("KC", 13, "Kıbrıs Cumhuriyeti · ΙΓ΄ Dönem", "2026–2031", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 12, "Kıbrıs Cumhuriyeti · ΙΒ΄ Dönem", "2021–2026", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 11, "Kıbrıs Cumhuriyeti · ΙΑ΄ Dönem", "2016–2021", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 10, "Kıbrıs Cumhuriyeti · Ι΄ Dönem", "2011–2016", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 9, "Kıbrıs Cumhuriyeti · Θ΄ Dönem", "2006–2011", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 8, "Kıbrıs Cumhuriyeti · Η΄ Dönem", "2001–2006", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 7, "Kıbrıs Cumhuriyeti · Ζ΄ Dönem", "1996–2001", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 6, "Kıbrıs Cumhuriyeti · ΣΤ΄ Dönem", "1991–1996", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 5, "Kıbrıs Cumhuriyeti · Ε΄ Dönem", "1985–1991", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 4, "Kıbrıs Cumhuriyeti · Δ΄ Dönem", "1981–1985", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 3, "Kıbrıs Cumhuriyeti · Γ΄ Dönem", "1976–1981", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", 2, "Kıbrıs Cumhuriyeti · Β΄ Dönem", "1970–1976", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
    ("KC", None, "Kıbrıs Cumhuriyeti · Α΄ Dönem", "1960–1970", "Kıbrıs Cumhuriyeti Temsilciler Meclisi"),
]


def fold_ascii(s: str) -> str:
    s = s.translate(_TR_FOLD).lower().replace("\u0307", "")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", s)).strip()


def is_displayable_person(name: str) -> bool:
    if not name or len(name) < 5 or len(name) > 52:
        return False
    if not _CLEAN_NAME_RE.match(name):
        return False
    words = name.split()
    if not (2 <= len(words) <= 4):
        return False
    if any(len(w.rstrip(".")) < 2 and not w.endswith(".") for w in words):
        return False
    if len(words[-1].rstrip(".")) <= 2:
        return False
    f = fold_ascii(name)
    if f in _GENERIC_SKIP:
        return False
    if any(
        f.endswith(" " + kw) or f == kw
        for kw in ("bakani", "baskani", "baskan", "katip", "milletvekili", "sozcusu", "komitesi", "bakanligi", "uyesi", "yok", "yardimcisi", "vekili")
    ):
        return False
    if any(f.startswith(pfx) for pfx in ("sayin ", "madde ", "kisim ", "bolum ", "milletvekilleri")):
        return False
    return True


def build_terms_index(
    con: duckdb.DuckDBPyConnection,
    sp_path: str,
    global_speaker_counts: dict[str, int],
    official_rosters_path: Path = OFFICIAL_ROSTERS_PATH,
) -> dict:
    """Build term-by-term MP & speaker directory combining official KKTC 1-10 rosters with parsed archive stats."""
    official_rosters = {}
    if official_rosters_path.exists():
        official_rosters = json.loads(official_rosters_path.read_text(encoding="utf-8"))

    # Global folded -> canonical lookup (highest speech count wins)
    global_by_fold: dict[str, str] = {}
    global_list: list[tuple[str, str, int]] = []
    for nm, cnt in sorted(global_speaker_counts.items(), key=lambda kv: -kv[1]):
        fn = fold_ascii(nm)
        if fn and fn not in global_by_fold:
            global_by_fold[fn] = nm
        global_list.append((nm, fn, cnt))

    # Term summary stats
    term_totals: dict[tuple, tuple[int, int, str | None, str | None]] = {}
    for m, d, docs, turns, mn, mx in con.execute(
        f"""
        SELECT meclis, donem, COUNT(DISTINCT doc_id), COUNT(*), MIN(tarih), MAX(tarih)
        FROM read_parquet('{sp_path}')
        GROUP BY 1, 2
        """
    ).fetchall():
        term_totals[(m, d)] = (int(docs), int(turns), mn, mx)

    # Per-term speaker aggregates (separating floor/rostrum turns from presiding/clerk turns)
    sp_cols = {
        r[0]
        for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{sp_path}')").fetchall()
    }
    has_role = "speaker_role" in sp_cols
    floor_turns_expr = (
        "COUNT(*) FILTER (WHERE speaker_role = 'milletvekili_bakan')"
        if has_role
        else "COUNT(*)"
    )
    chair_turns_expr = (
        "COUNT(*) FILTER (WHERE speaker_role IN ('baskan', 'gecici_baskan', 'katip'))"
        if has_role
        else "0::BIGINT"
    )
    floor_words_expr = (
        "COALESCE(SUM(word_count) FILTER (WHERE speaker_role = 'milletvekili_bakan'), 0)"
        if has_role
        else "COALESCE(SUM(word_count), 0)"
    )
    floor_docs_expr = (
        "COUNT(DISTINCT doc_id) FILTER (WHERE speaker_role = 'milletvekili_bakan')"
        if has_role
        else "COUNT(DISTINCT doc_id)"
    )

    per_term_rows: dict[tuple, list[dict]] = {}
    rows = con.execute(
        f"""
        SELECT meclis, donem, speaker_name,
               COUNT(*) AS turns,
               {floor_turns_expr} AS floor_turns,
               {chair_turns_expr} AS chair_turns,
               SUM(word_count) AS words,
               {floor_words_expr} AS floor_words,
               COUNT(DISTINCT doc_id) AS docs,
               {floor_docs_expr} AS floor_docs,
               MODE(constituency) FILTER (WHERE constituency IS NOT NULL) AS const,
               MODE(speaker_title) FILTER (
                   WHERE speaker_title IS NOT NULL
                     AND speaker_title NOT IN ('Meclis Başkanı','Katip','Geçici Başkan','Geçici Katip')
               ) AS title
        FROM read_parquet('{sp_path}')
        GROUP BY 1, 2, 3
        ORDER BY floor_turns DESC, turns DESC
        """
    ).fetchall()
    for m, d, nm, turns, floor_turns, chair_turns, words, floor_words, docs, floor_docs, const, title in rows:
        per_term_rows.setdefault((m, d), []).append(
            {
                "n": nm,
                "f": fold_ascii(nm),
                "s": int(turns),
                "fs": int(floor_turns or 0),
                "cs": int(chair_turns or 0),
                "w": int(words or 0),
                "fw": int(floor_words or 0),
                "d": int(docs),
                "fd": int(floor_docs or 0),
                "c": const or "",
                "t": title or "",
            }
        )

    def match_official_to_speaker(off_name: str, term_spks: list[dict]) -> tuple[dict | None, str]:
        fn = fold_ascii(off_name)
        toks = fn.split()
        exact_sp = None
        for sp in term_spks:
            if sp["f"] == fn:
                exact_sp = sp
                break
        # 2. Token subset / first+last / Turkish surname suffix variant (-oglu / -ogullari) in this term
        cands = []
        if len(toks) >= 2:
            for sp in term_spks:
                st = sp["f"].split()
                if len(st) < 2:
                    continue
                same_first_sur_prefix = (
                    toks[0] == st[0]
                    and len(toks[-1]) >= 5
                    and len(st[-1]) >= 5
                    and (toks[-1].startswith(st[-1][:6]) or st[-1].startswith(toks[-1][:6]))
                )
                if (
                    all(t in st for t in toks)
                    or all(t in toks for t in st)
                    or (toks[0] == st[0] and toks[-1] == st[-1])
                    or same_first_sur_prefix
                ):
                    cands.append(sp)
            cands.sort(key=lambda x: -x["s"])
        if exact_sp is not None:
            # Prefer a dominant alias in the same term if the exact spelling is only a <=5-turn stray variant
            if cands and cands[0] is not exact_sp and exact_sp["s"] <= 5 and cands[0]["s"] >= max(20, exact_sp["s"] * 10):
                return cands[0], cands[0]["n"]
            return exact_sp, exact_sp["n"]
        if cands:
            return cands[0], cands[0]["n"]
        # 3. No speeches in THIS term -> resolve to global canonical speaker name if they spoke in other terms
        if fn in global_by_fold:
            return None, global_by_fold[fn]
        if len(toks) >= 2:
            for gnm, gfn, _ in global_list:
                gt = gfn.split()
                if len(gt) >= 2 and (
                    all(t in gt for t in toks)
                    or (toks[0] == gt[0] and toks[-1] == gt[-1])
                ):
                    return None, gnm
        return None, off_name

    def non_member_note(title: str) -> str:
        """Label for someone who spoke in a term with a complete official roster but was not on it."""
        t = fold_ascii(title or "")
        if "muavin" in t or "cumhurbaskan" in t:
            return "Üye değil (cumhurbaşkanlığı makamı)"
        if "bakan" in t:
            return "Bakan, milletvekili değil"
        return "Resmi üye listesinde yok"

    known_keys = {(m, d) for m, d, *_ in TERM_CATALOG}
    extra_entries = []
    for (m, d), (dcnt, _tcnt, mn, mx) in sorted(term_totals.items(), key=lambda kv: (kv[0][0], -(kv[0][1] or 0))):
        if (m, d) in known_keys or dcnt == 0:
            continue
        yrs = f"{mn[:4]}–{mx[:4]}" if (mn and mx) else (mn[:4] if mn else "")
        if m == "KC":
            lbl = f"Kıbrıs Cumhuriyeti · {d}. Dönem" if d is not None else "Kıbrıs Cumhuriyeti"
            grp = "Kıbrıs Cumhuriyeti Temsilciler Meclisi"
        else:
            lbl = f"{m} {d}. Dönem" if d is not None else m
            grp = "KKTC Cumhuriyet Meclisi" if m == "KKTC" else m
        extra_entries.append((m, d, lbl, yrs, grp))

    extended_catalog = [e for e in extra_entries if e[0] != "KC"] + [
        e for e in TERM_CATALOG if e[0] != "KC"
    ] + [e for e in extra_entries if e[0] == "KC"] + [
        e for e in TERM_CATALOG if e[0] == "KC"
    ]

    terms_out = []
    for meclis, donem, label, years, group_label in extended_catalog:
        key_tuple = (meclis, donem)
        docs_cnt, turns_cnt, min_d, max_d = term_totals.get(key_tuple, (0, 0, None, None))
        if docs_cnt == 0 and ((meclis == "KC" and (donem or 0) >= 13) or (meclis == "KKTC" and (donem or 0) >= 11)):
            continue
        term_id = f"{meclis}:{donem}" if donem is not None else meclis
        term_spks = per_term_rows.get(key_tuple, [])
        off_entry = official_rosters.get(term_id)

        members = []
        used_names = set()

        if off_entry and off_entry.get("members"):
            # Official roster term (KKTC D1-D10)
            for om in off_entry["members"]:
                matched, canon_nm = match_official_to_speaker(om["name"], term_spks)
                if canon_nm in used_names:
                    continue
                used_names.add(canon_nm)
                s_term = matched["s"] if matched else 0
                fs_term = matched["fs"] if matched else 0
                cs_term = matched["cs"] if matched else 0
                w_term = matched["w"] if matched else 0
                fw_term = matched["fw"] if matched else 0
                d_term = matched["d"] if matched else 0
                fd_term = matched["fd"] if matched else 0
                title = om.get("title") or ((matched["t"] if matched else "") or "")
                note = om.get("note", "") or ""
                if term_id == "KKTC:2" and om.get("party") == "DMP" and s_term == 0 and not note:
                    note = "1990 DMP Meclis boykotu nedeniyle bu dönemde konuşma kaydı yok"
                members.append(
                    {
                        "n": canon_nm,
                        "o": 1,
                        "p": om.get("party", ""),
                        "c": om.get("constituency", "") or (matched["c"] if matched else ""),
                        "t": title,
                        "s": s_term,
                        "fs": fs_term,
                        "cs": cs_term,
                        "ts": int(global_speaker_counts.get(canon_nm, s_term)),
                        "w": w_term,
                        "fw": fw_term,
                        "d": d_term,
                        "fd": fd_term,
                        "nt": note,
                    }
                )
            # Optional official outside-parliament ministers (e.g. KKTC:11 Mürüde Çelikağ)
            for em in off_entry.get("external_ministers", []):
                matched, canon_nm = match_official_to_speaker(em["name"], term_spks)
                if canon_nm in used_names:
                    continue
                used_names.add(canon_nm)
                s_term = matched["s"] if matched else 0
                members.append(
                    {
                        "n": canon_nm,
                        "o": 0,
                        "p": em.get("party", ""),
                        "c": em.get("constituency", "") or (matched["c"] if matched else ""),
                        "t": em.get("title", "") or (matched["t"] if matched else ""),
                        "s": s_term,
                        "fs": matched["fs"] if matched else 0,
                        "cs": matched["cs"] if matched else 0,
                        "ts": int(global_speaker_counts.get(canon_nm, s_term)),
                        "w": matched["w"] if matched else 0,
                        "fw": matched["fw"] if matched else 0,
                        "d": matched["d"] if matched else 0,
                        "fd": matched["fd"] if matched else 0,
                        "nt": em.get("note", "Bakan, milletvekili değil"),
                    }
                )
            # Also add significant non-roster speakers in this term (e.g. external Ministers, President, by-election MPs).
            # Partial rosters (pre-1985, rebuilt from biographies) miss some members, so keep the looser
            # historical thresholds there and never label anyone "not a member".
            partial = bool(off_entry.get("partial"))
            min_turns = 1 if docs_cnt <= 5 else (2 if docs_cnt <= 40 else 3)
            for sp in term_spks:
                if sp["n"] in used_names:
                    continue
                if not is_displayable_person(sp["n"]):
                    continue
                keep = (sp["s"] >= min_turns or sp["d"] >= 2) if partial else (sp["s"] >= 8 and sp["d"] >= 2)
                if keep:
                    used_names.add(sp["n"])
                    members.append(
                        {
                            "n": sp["n"],
                            "o": 0,
                            "p": "",
                            "c": sp["c"],
                            "t": sp["t"],
                            "s": sp["s"],
                            "fs": sp["fs"],
                            "cs": sp["cs"],
                            "ts": int(global_speaker_counts.get(sp["n"], sp["s"])),
                            "w": sp["w"],
                            "fw": sp["fw"],
                            "d": sp["d"],
                            "fd": sp["fd"],
                            "nt": "" if partial else non_member_note(sp["t"]),
                        }
                    )
        else:
            # 1960-1985 historical terms: derived cleanly from parsed speeches
            min_turns = 1 if docs_cnt <= 5 else (2 if docs_cnt <= 40 else 3)
            min_docs = 1 if docs_cnt <= 40 else 2
            for sp in term_spks:
                if not is_displayable_person(sp["n"]):
                    continue
                if sp["s"] < min_turns and sp["d"] < min_docs:
                    continue
                if docs_cnt > 40 and sp["d"] < 2 and sp["s"] < 6:
                    continue
                used_names.add(sp["n"])
                members.append(
                    {
                        "n": sp["n"],
                        "o": 0,
                        "p": "",
                        "c": sp["c"],
                        "t": sp["t"],
                        "s": sp["s"],
                        "fs": sp["fs"],
                        "cs": sp["cs"],
                        "ts": int(global_speaker_counts.get(sp["n"], sp["s"])),
                        "w": sp["w"],
                        "fw": sp["fw"],
                        "d": sp["d"],
                        "fd": sp["fd"],
                        "nt": "",
                    }
                )

        # Sort: official MPs first (by floor speech count desc, then total speech count desc, then name)
        members.sort(key=lambda x: (-x["o"], -x["fs"], -x["s"], x["n"]))
        terms_out.append(
            {
                "id": term_id,
                "meclis": meclis,
                "donem": donem,
                "label": label,
                "years": years,
                "group": group_label,
                "docs": docs_cnt,
                "speeches": turns_cnt,
                "min_date": min_d,
                "max_date": max_d,
                "official": bool(off_entry),
                "partial": bool(off_entry and off_entry.get("partial")),
                "members": members,
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "terms": terms_out,
    }


def main():
    t0 = time.perf_counter()
    con = duckdb.connect(":memory:")

    sp_in = str(HF_DATA / "speeches.parquet")
    sp_tmp = str(HF_DATA / "speeches_sorted.parquet")
    doc_in = str(HF_DATA / "documents.parquet")
    doc_tmp = str(HF_DATA / "documents_sorted.parquet")
    spk_in = str(HF_DATA / "speakers.parquet")

    print("1. Sorting speeches.parquet by (speaker_name, tarih DESC, turn_index ASC) with row_group_size=32768...")
    con.execute(
        f"""
        COPY (
            SELECT * FROM read_parquet('{sp_in}')
            ORDER BY speaker_name ASC, tarih DESC NULLS LAST, turn_index ASC
        ) TO '{sp_tmp}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 32768)
        """
    )
    os.replace(sp_tmp, sp_in)
    print(f"   Done ({Path(sp_in).stat().st_size / (1024*1024):.1f} MB) in {time.perf_counter() - t0:.1f}s")

    print("2. Sorting documents.parquet by doc_id with row_group_size=128...")
    t1 = time.perf_counter()
    con.execute(
        f"""
        COPY (
            SELECT * FROM read_parquet('{doc_in}')
            ORDER BY doc_id ASC
        ) TO '{doc_tmp}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 128)
        """
    )
    os.replace(doc_tmp, doc_in)
    print(f"   Done ({Path(doc_in).stat().st_size / (1024*1024):.1f} MB) in {time.perf_counter() - t1:.1f}s")

    # Verify zone-map pruning row groups
    rg_info = con.execute(
        f"SELECT COUNT(DISTINCT row_group_id) FROM parquet_metadata('{sp_in}')"
    ).fetchone()[0]
    print(f"   speeches.parquet row groups: {rg_info}")

    print("3. Building compact space_static/speakers_index.json + space_static/terms_index.json...")
    st_row = con.execute(
        f"SELECT COUNT(*), COUNT(DISTINCT doc_id), SUM(word_count), MIN(tarih), MAX(tarih) FROM read_parquet('{sp_in}')"
    ).fetchone()
    total_all_docs = con.execute(f"SELECT COUNT(*) FROM read_parquet('{doc_in}')").fetchone()[0]
    latest_row = con.execute(
        f"""
        SELECT tarih, meclis, donem, yasama_yili, birlesim, doc_id, source_url
        FROM read_parquet('{doc_in}')
        WHERE tarih IS NOT NULL
        ORDER BY tarih DESC, doc_id DESC
        LIMIT 1
        """
    ).fetchone()

    # Load dedup aliases from canonicalization report if present
    dedup_aliases: dict[str, set[str]] = {}
    if CANON_REPORT_PATH.exists():
        rep = json.loads(CANON_REPORT_PATH.read_text(encoding="utf-8"))
        for canon_nm, items in rep.get("roster_dedup_merges", {}).items():
            for raw_item in items:
                alias_nm = re.sub(r"\s*\[[^\]]+\]$", "", raw_item).strip()
                fa = fold_ascii(alias_nm)
                if fa:
                    dedup_aliases.setdefault(canon_nm, set()).add(fa)
    for canon_nm, extra_list in EXTRA_SEARCH_ALIASES.items():
        for fa in extra_list:
            dedup_aliases.setdefault(canon_nm, set()).add(fa)

    from speaker_index import build_speaker_entries

    speakers_list, spk_summary = build_speaker_entries(
        con, sp_in, spk_in, extra_aliases={k: set(v) for k, v in dedup_aliases.items()}
    )
    global_speaker_counts: dict[str, int] = {e["n"]: e["s"] for e in speakers_list}
    print(
        f"   Speakers: {spk_summary['speakers_verified']:,} verified, {spk_summary['speakers_role_labels']:,} role labels, "
        f"{spk_summary['speakers_plausible']:,} plausible, {spk_summary['speakers_unverified']:,} unmatched "
        f"(verified turn share {spk_summary['verified_turn_share']:.2%})"
    )

    index_payload = {
        "stats": {
            "speeches": int(st_row[0]),
            "docs": int(st_row[1]),
            "total_docs": int(total_all_docs),
            "words": int(st_row[2] or 0),
            "min_date": st_row[3],
            "max_date": st_row[4],
            "speakers": len(speakers_list),
            "speakers_verified": spk_summary["speakers_verified"],
            "verified_turn_share": spk_summary["verified_turn_share"],
            "latest_date": latest_row[0] if latest_row else st_row[4],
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
    out_json = STATIC_SPACE / "speakers_index.json"
    out_json.write_text(json.dumps(index_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"   Wrote {out_json} ({out_json.stat().st_size / 1024:.1f} KB)")

    terms_payload = build_terms_index(con, sp_in, global_speaker_counts)
    out_terms = STATIC_SPACE / "terms_index.json"
    out_terms.write_text(json.dumps(terms_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    total_term_members = sum(len(t["members"]) for t in terms_payload["terms"])
    print(
        f"   Wrote {out_terms} ({out_terms.stat().st_size / 1024:.1f} KB, "
        f"{len(terms_payload['terms'])} terms, {total_term_members} term-member entries)"
    )

    from analyze_topics import build_speaker_topics, build_topics_index
    topics_payload = build_topics_index(con, sp_in)
    out_topics = STATIC_SPACE / "topics_index.json"
    out_topics.write_text(json.dumps(topics_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"   Wrote {out_topics} ({out_topics.stat().st_size / 1024:.1f} KB, "
        f"{len(topics_payload['topics'])} topics, {len(topics_payload['concepts'])} concepts)"
    )

    spk_topics_payload = build_speaker_topics(con, sp_in)
    out_spk_topics = STATIC_SPACE / "speaker_topics.json"
    out_spk_topics.write_text(json.dumps(spk_topics_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"   Wrote {out_spk_topics} ({out_spk_topics.stat().st_size / 1024:.1f} KB, "
        f"{len(spk_topics_payload['speakers'])} speakers)"
    )

    print("4. Exporting per-term Parquet shards to data/hf_dataset/terms_cache/ for fast term/topic queries...")
    t_sh = time.perf_counter()
    export_term_shards(con, sp_in, HF_DATA.parent / "terms_cache")
    print(f"   Exported term shards in {time.perf_counter() - t_sh:.1f}s")


def term_shard_filename(meclis: str, donem: int | None) -> str:
    return f"{meclis}_{donem}.parquet" if donem is not None else f"{meclis}.parquet"


def export_term_shards(
    con: duckdb.DuckDBPyConnection,
    sp_path: str,
    out_dir: Path,
    only_terms: set[tuple[str, int | None]] | None = None,
):
    out_dir.mkdir(parents=True, exist_ok=True)
    if only_terms is not None:
        targets = sorted(only_terms, key=lambda kv: (kv[0], kv[1] or 0))
    else:
        targets = [(m, d) for m, d, *_ in TERM_CATALOG]
        known = set(targets)
        for m, d in con.execute(f"SELECT DISTINCT meclis, donem FROM read_parquet('{sp_path}')").fetchall():
            if (m, d) not in known:
                targets.append((m, d))
                known.add((m, d))
    for meclis, donem in targets:
        fname = term_shard_filename(meclis, donem)
        out_p = (out_dir / fname).as_posix()
        where = f"meclis = '{meclis}' AND donem = {donem}" if donem is not None else f"meclis = '{meclis}' AND donem IS NULL"
        con.execute(
            f"""
            COPY (
                SELECT * FROM read_parquet('{sp_path}')
                WHERE {where}
                ORDER BY tarih DESC NULLS LAST, turn_index ASC
            ) TO '{out_p}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 32768)
            """
        )


if __name__ == "__main__":
    main()
