"""Extract, repair, parse, and build modern & 1977-1979 Republic of Cyprus (parliament.cy) plenary minutes.

Handles three distinct PDF generations from `parliament.cy`:
1. 1977-1979 (`KC:3`, Γ΄ Περίοδος): Polytonic Greek with embedded FineReader OCR (`HiddenHorzOCR`)
   plus Tesseract `ell` OCR fallback for scanned-only sittings.
2. 2002-2004 (`KC:8`, Η΄ Περίοδος): Clean born-digital Modern Greek PDFs.
3. 2015-2017 (`KC:10` Ι΄ Περίοδος & `KC:11` ΙΑ΄ Περίοδος): Word-2007 TrueType `Identity-H` PDFs with
   corrupted `/ToUnicode` CMaps — repaired losslessly in memory from embedded `/FontFile2` `cmap` tables.

Outputs KKTC-compatible `documents.jsonl`, `speeches.jsonl`, `rosters.json`, `aliases.json`, and `summary.json`.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

from cy_parse import script_of, shape, strip_accents as _cy_strip_accents
from cy_translate import load_cache, lookup_translation

_GREEK_LOOKALIKE_TRANS = str.maketrans({
    "\u2206": "Δ",  # MATHEMATICAL INCREMENT -> GREEK CAPITAL DELTA
    "\u2126": "Ω",  # OHM SIGN -> GREEK CAPITAL OMEGA
    "\u00b5": "μ",  # MICRO SIGN -> GREEK SMALL MU
    "\u03f4": "Θ",  # GREEK CAPITAL THETA SYMBOL
    "\u03d1": "θ",  # GREEK THETA SYMBOL
    "\u03d5": "φ",  # GREEK PHI SYMBOL
    "\u03d6": "π",  # GREEK PI SYMBOL
    "\u03f1": "ρ",  # GREEK RHO SYMBOL
    "\u03f5": "ε",  # GREEK LUNATE EPSILON SYMBOL
})


def normalize_greek_pdf_text(text: str) -> str:
    """Normalize mathematical/symbol Greek lookalikes (e.g. U+2206 ∆, U+2126 Ω) emitted by older PDF generators."""
    return text.translate(_GREEK_LOOKALIKE_TRANS)


def strip_accents(text: str) -> str:
    return _cy_strip_accents(normalize_greek_pdf_text(text))

pymupdf.TOOLS.mupdf_display_errors(False)

FOLDER = "Kıbrıs Cumhuriyeti Temsilciler Meclisi"
LANG_LABEL = {"el": "Yunanca", "tr": "Türkçe", "mixed": "Yunanca/Türkçe"}
TEXT_LABEL = "Tutanak Metni"

# Explicit canonical overrides so well-known Greek Cypriot leaders & returning 1960-64 MPs
# match standard Turkish historiography AND link across 1960-64 / 1977-79 / 2002-04 / 2015-17 careers.
CANONICAL_NAME_OVERRIDES: dict[str, str] = {
    # Returning 1960-64 MPs & 1977-79 leaders (exact match to cy_parse.GREEK_MEMBERS where applicable)
    "ΚΛΗΡΙΔΗΣ ΓΛΑΥΚΟΣ": "Glafkos Klerides",
    "ΚΥΠΡΙΑΝΟΥ ΣΠΥΡΟΣ": "Spiros Kiprianu",
    "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ": "Vasos Lisaridis",
    "ΠΑΠΑΪΩΑΝΝΟΥ ΕΖΕΚΙΑΣ": "Ezekias Papayoannu",
    "ΠΑΠΑΙΩΑΝΝΟΥ ΕΖΕΚΙΑΣ": "Ezekias Papayoannu",
    "ΖΙΑΡΤΙΔΗΣ ΑΝΔΡΕΑΣ": "Andreas Ziartidis",
    "ΓΙΑΓΚΟΥ ΑΝΔΡΕΑΣ": "Andreas Yangu",
    "ΠΑΡΑΣΚΕΥΑΪΔΗΣ ΦΕΙΔΙΑΣ": "Fidias Paraskevaidis",
    "ΠΑΡΑΣΚΕΥΑΙΔΗΣ ΦΕΙΔΙΑΣ": "Fidias Paraskevaidis",
    "ΠΟΣΚΩΤΗΣ ΣΤΑΥΡΟΣ": "Stavros Poskotis",
    "ΠΟΤΑΜΙΤΗΣ ΓΙΑΓΚΟΣ": "Con Potamitis",
    "ΠΟΤΑΜΙΤΗΣ ΙΩΑΝΝΗΣ": "Con Potamitis",
    "ΜΙΧΑΗΛΙΔΗΣ ΧΑΜΠΗΣ": "Haralambos Mihailidis",
    "ΜΙΧΑΗΛΙΔΗΣ ΧΑΡΑΛΑΜΠΟΣ": "Haralambos Mihailidis",
    "ΜΙΧΑΗΛΙΔΗΣ ΑΛΕΚΟΣ": "Alekos Mihailidis",
    "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ": "Tasos Papadopulos",
    "ΠΑΠΑΔΟΠΟΥΛΛΟΣ ΤΑΣΣΟΣ": "Tasos Papadopulos",
    "ΓΑΛΑΝΟΣ ΑΛΕΞΗΣ": "Aleksis Galanos",
    "ΛΑΔΑΣ ΓΕΩΡΓΙΟΣ": "Yorgos Ladas",
    "ΛΑΔΑΣ ΓΙΩΡΓΟΣ": "Yorgos Ladas",
    "ΧΑΤΖΗΔΗΜΗΤΡΙΟΥ ΤΑΚΗΣ": "Takis Hacıdimitriu",
    "ΧΡΙΣΤΟΦΙΔΗΣ ΧΡΙΣΤΟΦΟΡΟΣ": "Hristoforos Hristofidis",
    "ΑΜΠΙΖΑΣ ΣΤΑΥΡΟΣ": "Stavros Ambizas",
    "ΦΑΝΤΗΣ ΑΝΔΡΕΑΣ": "Andreas Fandis",
    "ΤΟΥΜΑΖΗΣ ΑΝΤΩΝΗΣ": "Antonis Tumazis",
    "ΑΣΤΖΙΑΝ ΑΝΤΡΑΝΙΚ": "Antranik Aşciyan",
    "ΠΑΥΛΑΚΗΣ ΠΑΥΛΟΣ": "Pavlos Pavlakis",
    "ΝΕΜΙΤΣΑΣ ΤΑΚΗΣ": "Takis Nemitsas",
    "ΔΗΜΗΤΡΙΟΥ ΜΙΣΙΑΟΥΛΗ ΣΤΕΛΛΑ": "Stella Dimitriu Misiauli",
    "ΚΟΥΚΟΥΜΑ ΚΟΥΤΡΑ ΣΚΕΥΗ": "Skevi Kukuma Kutra",
    # 2001-2006 & 2011-2021 party leaders, presidents, speakers, prominent MPs
    "ΧΡΙΣΤΟΦΙΑΣ ΔΗΜΗΤΡΗΣ": "Dimitris Hristofyas",
    "ΑΝΑΣΤΑΣΙΑΔΗΣ ΝΙΚΟΣ": "Nikos Anastasiadis",
    "ΚΥΠΡΙΑΝΟΥ ΑΝΤΡΟΣ": "Andros Kiprianu",
    "ΚΥΠΡΙΑΝΟΥ ΑΝΔΡΕΑΣ": "Andreas Kiprianu",
    "ΚΥΠΡΙΑΝΟΥ ΜΑΡΚΟΣ": "Markos Kiprianu",
    "ΝΕΟΦΥΤΟΥ ΑΒΕΡΩΦ": "Averof Neofitu",
    "ΠΑΠΑΔΟΠΟΥΛΟΣ ΝΙΚΟΛΑΣ": "Nikolas Papadopulos",
    "ΣΥΛΛΟΥΡΗΣ ΔΗΜΗΤΡΗΣ": "Dimitris Silluris",
    "ΟΜΗΡΟΥ ΓΙΑΝΝΑΚΗΣ": "Yanakis Omiru",
    "ΚΑΡΟΓΙΑΝ ΜΑΡΙΟΣ": "Marios Karoyan",
    "ΛΙΛΛΗΚΑΣ ΓΙΩΡΓΟΣ": "Yorgos Lillikas",
    "ΣΙΖΟΠΟΥΛΟΣ ΜΑΡΙΝΟΣ": "Marinos Sizopulos",
    "ΠΕΡΔΙΚΗΣ ΓΙΩΡΓΟΣ": "Yorgos Perdikis",
    "ΚΑΤΣΟΥΡΙΔΗΣ ΝΙΚΟΣ": "Nikos Katsuridis",
    "ΤΟΡΝΑΡΙΤΗΣ ΝΙΚΟΣ": "Nikos Tornaritis",
    "ΠΡΟΔΡΟΜΟΥ ΠΡΟΔΡΟΜΟΣ": "Prodromos Prodromu",
    "ΜΑΥΡΟΥ ΕΛΕΝΗ": "Eleni Mavru",
    "ΒΑΣΙΛΕΙΟΥ ΑΝΔΡΟΥΛΑ": "Andrula Vasiliu",
    "ΘΕΟΧΑΡΟΥΣ ΕΛΕΝΗ": "Eleni Teoharus",
    "ΔΗΜΗΤΡΙΟΥ ΑΝΝΙΤΑ": "Annita Dimitriu",
    "ΔΗΜΗΤΡΙΟΥ ΔΗΜΗΤΡΗΣ": "Dimitris Dimitriu",
    "ΔΗΜΗΤΡΙΟΥ ΠΑΝΑΓΙΩΤΗΣ": "Panayotis Dimitriu",
    "ΧΑΡΑΛΑΜΠΙΔΟΥ ΕΙΡΗΝΗ": "İrini Haralambidu",
    "ΕΡΩΤΟΚΡΙΤΟΥ ΧΡΙΣΤΙΑΝΑ": "Hristiana Erotokritu",
    "ΕΡΩΤΟΚΡΙΤΟΥ ΡΙΚΚΟΣ": "Rikkos Erotokritu",
    "ΣΤΕΦΑΝΟΥ ΣΤΕΦΑΝΟΣ": "Stefanos Stefanu",
    "ΔΑΜΙΑΝΟΥ ΑΡΙΣΤΟΣ": "Aristos Damianu",
    "ΛΟΥΚΑΪΔΗΣ ΓΙΩΡΓΟΣ": "Yorgos Lukaidis",
    "ΛΟΥΚΑΙΔΗΣ ΓΙΩΡΓΟΣ": "Yorgos Lukaidis",
    "ΚΟΥΛΙΑΣ ΖΑΧΑΡΙΑΣ": "Zaharias Kulias",
    "ΑΔΑΜΟΥ ΑΔΑΜΟΣ": "Adamos Adamu",
    "ΜΑΤΣΑΚΗΣ ΜΑΡΙΟΣ": "Marios Matsakis",
    "ΠΟΥΡΓΟΥΡΙΔΗΣ ΧΡΗΣΤΟΣ": "Hristos Purguridis",
    "ΠΟΥΡΓΟΥΡΙΔΗΣ ΧΡΙΣΤΟΣ": "Hristos Purguridis",
    "ΚΛΗΡΙΔΗΣ ΧΡΙΣΤΟΣ": "Hristos Klerides",
    "ΚΛΗΡΙΔΟΥ ΚΑΙΤΗ": "Keti Kleridu",
    "ΚΛΗΡΙΔΗ ΚΑΙΤΗ": "Keti Kleridu",
    "ΧΡΙΣΤΟΥ ΧΡΙΣΤΟΣ": "Hristos Hristu",
    "ΧΡΙΣΤΟΥ ΑΝΔΡΕΑΣ": "Andreas Hristu",
    "ΘΕΟΠΕΜΠΤΟΥ ΧΑΡΑΛΑΜΠΟΣ": "Haralambos Teopemptu",
    "ΜΥΛΩΝΑΣ ΠΑΥΛΟΣ": "Pavlos Milonas",
    "ΘΕΟΛΟΓΟΥ ΑΝΝΑ": "Anna Teologu",
    "ΧΡΥΣΟΣΤΟΜΟΥ ΑΡΙΣΤΟΣ": "Aristos Hrisostomu",
    "ΦΥΤΤΗΣ ΣΟΦΟΚΛΗΣ": "Sofoklis Fittis",
    "ΜΑΧΤΕΣΙΑΝ ΒΑΡΤΚΕΣ": "Vartkes Mahtesyan",
    "ΚΑΛΑΪΤΖΙΑΝ ΠΕΤΡΟΣ": "Petros Kalayciyan",
    "ΚΑΛΑΙΤΖΙΑΝ ΠΕΤΡΟΣ": "Petros Kalayciyan",
    "ΑΤΤΑΛΙΔΟΥ ΑΛΕΞΑΝΔΡΑ": "Aleksandra Attalidu",
    "ΓΕΩΡΓΙΑΔΗΣ ΧΑΡΗΣ": "Haris Yeoryiadis",
    "ΤΣΙΡΙΔΟΥ ΦΩΤΕΙΝΗ": "Fotini Tsiridu",
    "ΤΡΥΦΩΝΙΔΗΣ ΑΛΕΚΟΣ": "Alekos Trifonidis",
    "ΟΡΦΑΝΙΔΟΥ ΣΑΒΙΑ": "Savia Orfanidu",
    "ΔΙΠΛΑΡΟΣ ΕΥΘΥΜΙΟΣ": "Efthimios Diplaros",
    "ΠΑΠΑΔΟΥΡΗΣ ΣΤΑΥΡΟΣ": "Stavros Papaduris",
    "ΑΛΑΜΠΡΙΤΗΣ ΠΡΟΔΡΟΜΟΣ": "Prodromos Alambritis",
    # 1960-1970 (A' Donem) & 1970-1976 (B' Donem) Greek Cypriot MPs matching cy_parse.GREEK_MEMBERS
    "ΣΑΒΒΙΔΗΣ ΜΙΧΑΛΑΚΗΣ": "Mihalakis Savvidis",
    "ΣΑΒΒΙΔΗΣ ΜΙΧΑΛΗΣ": "Mihalakis Savvidis",
    "ΣΑΜΨΩΝ ΝΙΚΟΣ": "Nikos Sampson",
    "ΣΤΥΛΙΑΝΟΥ ΠΕΤΡΟΣ": "Petros Stilyanu",
    "ΤΟΜΠΑΖΟΣ ΓΕΩΡΓΙΟΣ": "Yorgos Tombazos",
    "ΤΟΜΠΑΖΟΣ ΓΙΩΡΓΟΣ": "Yorgos Tombazos",
    "ΚΟΣΙΗΣ ΝΙΚΟΣ": "Nikos Koşis",
    "ΚΟΣΗΣ ΝΙΚΟΣ": "Nikos Koşis",
    "ΔΗΜΗΤΡΙΑΔΗΣ ΛΕΛΛΟΣ": "Lellos Dimitriadis",
    "ΧΑΤΖΗΧΑΡΟΣ ΧΑΡΙΔΗΜΟΣ": "Haridimos Hacıharos",
    "ΦΑΝΟΣ ΚΩΝΣΤΑΝΤΙΝΟΣ": "Konstantinos Fanos",
    "ΓΙΑΜΑΚΗΣ ΙΩΣΗΦ": "Yosif Yamakis",
    "ΠΑΠΑΔΟΠΟΥΛΛΟΣ ΑΝΔΡΕΑΣ": "Andreas Papadopulos",
    "ΠΑΠΑΔΟΠΟΥΛΟΣ ΑΝΔΡΕΑΣ": "Andreas Papadopulos",
    "ΑΝΑΣΤΑΣΙΑΔΗΣ ΑΝΤΩΝΙΟΣ": "Antonios Anastasiadis",
    "ΦΡΑΓΚΟΣ ΑΙΜΙΛΙΟΣ": "Emilios Frangos",
    "ΜΙΧΑΗΛΙΔΗΣ ΧΡΙΣΤΟΔΟΥΛΟΣ": "Hristodulos Mihailidis",
    "ΡΟΔΟΣΘΕΝΟΥΣ ΛΕΥΚΙΟΣ": "Lefkios Rodostenus",
    "ΜΙΧΑΗΛΙΔΗΣ ΣΤΕΛΙΟΣ": "Stelyos Mihailidis",
    "ΠΑΝΑΓΙΔΗΣ ΔΑΦΝΙΣ": "Dafnis Panayidis",
    "ΠΑΥΛΟΥ ΠΑΥΛΟΣ": "Pavlos Pavlu",
    "ΑΓΓΕΛΙΔΗΣ ΝΙΚΟΣ": "Nikos Angelidis",
    "ΧΡΙΣΤΟΔΟΥΛΙΔΗΣ ΚΩΣΤΑΣ": "Kostas Hristodulidis",
    "ΚΑΡΣΕΡΑΣ ΑΝΔΡΕΑΣ": "Andreas Karseras",
    "ΣΑΝΤΗΣ ΓΕΩΡΓΙΟΣ": "Yorgos Santis",
    "ΤΟΥΜΑΖΗΣ ΠΑΝΑΓΙΩΤΗΣ": "Panayotis Tumazis",
    "ΓΙΑΝΝΑΚΗΣ ΣΩΤΗΡΗΣ": "Sotiris Yannakis",
    "ΤΖΙΡΚΩΤΗΣ ΓΕΩΡΓΙΟΣ": "Yorgos Cirkotis",
    "ΔΗΜΗΤΡΙΑΔΗΣ ΧΡΥΣΗΣ": "Hrisis Dimitriadis",
    "ΙΩΑΝΝΙΔΗΣ ΓΕΩΡΓΙΟΣ": "Yorgos Yoannidis",
    "ΝΙΚΟΛΑΪΔΗΣ ΗΡΟΔΟΤΟΣ": "İrodotos Nikolaidis",
    "ΝΙΚΟΛΑΙΔΗΣ ΗΡΟΔΟΤΟΣ": "İrodotos Nikolaidis",
    "ΣΙΒΙΤΑΝΙΔΗΣ ΠΑΝΙΚΟΣ": "Panikos Sivitanidis",
}

# English/international spellings for 0ms autocomplete discoverability in speakers_index.json
INTERNATIONAL_ALIASES: dict[str, list[str]] = {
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
}

# Known non-speaker structural headings in modern & 1977-79 minutes
NON_SPEAKER_PREFIXES = (
    "ΗΜΕΡΗΣΙΑ ΔΙΑΤΑΞ",
    "ΠΕΡΙΕΧΟΜΕΝΑ",
    "ΠΑΡΟΝΤΕΣ",
    "ΑΠΟΝΤΕΣ",
    "ΚΕΦΑΛΑΙΟ",
    "ΕΚΘΕΣΗ",
    "ΕΚΘΕΣΙΣ",
    "ΜΗ ΜΕΛΗ",
    "ΑΝΤΙΠΡΟΣΩΠΟΙ ΘΡΗΣΚΕΥΤΙΚΩΝ",
    "ΘΕΜΑ",
    "ΕΡΩΤΗΣΗ",
    "ΕΡΩΤΗΣΙΣ",
    "ΑΠΑΝΤΗΣΗ",
    "ΑΠΑΝΤΗΣΙΣ",
    "ΣΗΜΕΙΩΣΗ",
    "ΣΗΜΕΙΩΣΙΣ",
    "ΠΙΝΑΚΑΣ",
    "ΠΑΡΑΡΤΗΜΑ",
    "ΝΟΜΟΣΧΕΔΙ",
    "ΠΡΟΤΑΣΗ ΝΟΜΟΥ",
    "ΠΡΟΤΑΣΙΣ ΝΟΜΟΥ",
    "ΚΑΤΑΘΕΣΗ",
    "ΚΑΤΑΘΕΣΙΣ",
    "ΣΥΝΟΛΟ",
    "ΤΑΞΕΩΣ",
    "ΙΚΕΦΑΛΑΙΟΝ",
    "ΦΥΣΙΚΩΝ ΠΟΡΩΝ",
)

# Garbage words captured in OCR attendance scans that are NOT person names
_ROSTER_BAD_SUBSTR = (
    "ΒΟΥΛΕΥΤ", "ΠΑΡΟΝΤ", "ΑΠΟΝΤ", "ΑΔΕΙΑ", "ΕΙΔΙΚ", "ΑΡΡΩΣΤ", "ΑΣΘΕΝ",
    "ΔΙΚΑΙΟΛΟΓ", "ΕΞΩΤΕΡΙΚ", "ΥΠΗΡΕΣ", "ΑΝΤΙΠΡΟΣΩΠ", "ΟΜΑΔ", "ΚΑΤΑΘΕΣ",
    "ΝΟΜΟΣΧΕΔ", "ΕΠΙΤΡΟΠ", "ΦΥΣΙΚ", "ΡΥΘΜΙΣ", "ΠΕΡΙΕΧΟΜ", "ΣΥΝΕΔΡ",
    "ΚΕΦΑΛΑΙ", "ΕΚΘΕΣ", "ΥΠΟΥΡΓ", "ΠΡΟΕΔΡ", "ΓΡΑΜΜΑΤ", "ΤΜΗΜ", "ΔΗΜΟΚΡΑΤ",
    "ΤΥΠΟΓΡΑΦ", "ΛΕΥΚΩΣ", "ΑΜΜΟΧΩΣΤ", "ΛΕΜΕΣ", "ΛΑΡΝΑΚ", "ΚΕΡΥΝ", "ΠΑΦΟ",
)

_VOICELESS = set("πτκφθχσςξψΠΤΚΦΘΧΣΞΨ")
_FRONT_VOWELS = set("εέιίηήυύϊΐϋΰΕΈΙΊΗΉΥΎΪΫ")


def clean_greek_token(s: str) -> str:
    """Normalize OCR-corrupted Greek word to clean uppercase Modern Greek letters."""
    # Fix common 1977 FineReader polytonic/Latin look-alike glitches inside Greek words
    s = (
        s.replace("ϊ", "Ι").replace("ϋ", "Υ").replace("ΐ", "Ι").replace("ΰ", "Υ")
        .replace("!Ξ", "Ξ").replace("ί:", "Σ").replace("c:", "ς").replace("r", "τ")
    )
    out = []
    for ch in strip_accents(s):
        u = ch.upper()
        if "Α" <= u <= "Ω":
            out.append(u)
        elif ch in (" ", "-"):
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def transliterate_greek_word(word: str) -> str:
    """Deterministic Modern Greek -> Turkish phonetic transliteration for a single capitalized word."""
    w = strip_accents(word.strip()).upper()
    w = re.sub(r"[^Α-Ω]", "", w)
    if not w:
        return ""
    # Prefix Χατζη- -> Hacı- (matches 1960-64 Hacıharos convention)
    out: list[str] = []
    i = 0
    if w.startswith("ΧΑΤΖΗ") and len(w) > 6:
        out.append("hacı")
        i = 5
    n = len(w)
    while i < n:
        rem = w[i:]
        nxt = w[i + 2] if i + 2 < n else ""
        if rem.startswith("ΟΥ"):
            out.append("u")
            i += 2
            continue
        if rem.startswith("ΑΙ"):
            out.append("e")
            i += 2
            continue
        if rem.startswith(("ΕΙ", "ΟΙ")):
            out.append("i")
            i += 2
            continue
        if rem.startswith("ΑΥ"):
            out.append("af" if (not nxt or nxt in _VOICELESS) else "av")
            i += 2
            continue
        if rem.startswith("ΕΥ"):
            out.append("ef" if (not nxt or nxt in _VOICELESS) else "ev")
            i += 2
            continue
        if rem.startswith("ΜΠ"):
            out.append("b" if i == 0 else "mb")
            i += 2
            continue
        if rem.startswith("ΝΤ"):
            out.append("d" if i == 0 else "nd")
            i += 2
            continue
        if rem.startswith(("ΓΚ", "ΓΓ")):
            out.append("g" if i == 0 else "ng")
            i += 2
            continue
        if rem.startswith("ΤΣ"):
            out.append("ts")
            i += 2
            continue
        if rem.startswith("ΤΖ"):
            out.append("c")
            i += 2
            continue
        if rem.startswith(("ΓΙ", "ΓΥ")) and nxt and nxt in "ΑΕΗΙΟΥΩ":
            out.append("y")
            i += 2
            continue
        ch = w[i]
        nxt1 = w[i + 1] if i + 1 < n else ""
        # Deduplicate geminate consonants except λ/ν/ρ where double l/n is standard (Lillikas, Silluris, Yannakis, Annita)
        if nxt1 == ch and ch in "ΚΜΠΣΤΦΧ":
            i += 1
            continue
        if ch == "Γ":
            out.append("y" if nxt1 in "ΕΗΙΥ" else "g")
        elif ch == "Θ":
            out.append("t")
        elif ch == "Δ":
            out.append("d")
        elif ch == "Β":
            out.append("v")
        elif ch == "Χ":
            out.append("h")
        elif ch == "Φ":
            out.append("f")
        elif ch == "Ξ":
            out.append("ks")
        elif ch == "Ψ":
            out.append("ps")
        elif ch == "Ζ":
            out.append("z")
        elif ch == "Σ":
            out.append("s")
        elif ch == "Κ":
            out.append("k")
        elif ch == "Λ":
            out.append("l")
        elif ch == "Μ":
            out.append("m")
        elif ch == "Ν":
            out.append("n")
        elif ch == "Π":
            out.append("p")
        elif ch == "Ρ":
            out.append("r")
        elif ch == "Τ":
            out.append("t")
        elif ch == "Α":
            out.append("a")
        elif ch == "Ε":
            out.append("e")
        elif ch in ("Η", "Ι", "Υ"):
            out.append("i")
        elif ch in ("Ο", "Ω"):
            out.append("o")
        i += 1
    raw = "".join(out)
    if not raw:
        return ""
    first = "İ" if raw[0] == "i" else raw[0].upper()
    return first + raw[1:]


def greek_fullname_to_turkish(surname_first_el: str) -> str:
    """Convert Greek 'Surname FirstName' (as printed in attendance rolls) into canonical 'FirstName Surname'."""
    cleaned = clean_greek_token(surname_first_el)
    if cleaned in CANONICAL_NAME_OVERRIDES:
        return CANONICAL_NAME_OVERRIDES[cleaned]
    parts = [p for p in cleaned.split() if len(p) >= 2]
    if len(parts) < 2:
        return transliterate_greek_word(cleaned)
    # Attendance lists print: Surname [SecondSurname] FirstName
    first_el = parts[-1]
    sur_el = " ".join(parts[:-1])
    rev_key = f"{sur_el} {first_el}"
    if rev_key in CANONICAL_NAME_OVERRIDES:
        return CANONICAL_NAME_OVERRIDES[rev_key]
    # Check if already FirstName Surname order
    fwd_key = f"{parts[0]} {' '.join(parts[1:])}"
    if fwd_key in CANONICAL_NAME_OVERRIDES:
        return CANONICAL_NAME_OVERRIDES[fwd_key]
    first_tr = transliterate_greek_word(first_el)
    sur_tr = " ".join(transliterate_greek_word(p) for p in parts[:-1])
    return f"{first_tr} {sur_tr}".strip()


def needs_tounicode_repair(sample_text: str) -> bool:
    if "\u03a2" in sample_text:
        return True
    return any(
        tok in sample_text
        for tok in ("ΒΟΤΛ", "Πξαθ", "Πραθηηθ", "ΠΡΟΒΑΡ", "ΠΡΟΔΓΡ", "ΓΡΏΜΜ", "΢ΤΝΟ", "Αληηπξνζ")
    )


def fix_broken_tounicode(doc: pymupdf.Document) -> int:
    """Rebuild broken Word-2007 Type0 `/ToUnicode` streams in memory from embedded `/FontFile2` TTF `cmap`."""
    fixed = 0
    seen_tu: set[int] = set()
    for xref in range(1, doc.xref_length()):
        obj = doc.xref_object(xref)
        if "/Subtype /Type0" not in obj or "/ToUnicode" not in obj:
            continue
        m_tu = re.search(r"/ToUnicode\s+(\d+)\s+0\s+R", obj)
        m_df = re.search(r"/DescendantFonts\s+(\d+)\s+0\s+R", obj)
        if not m_tu or not m_df:
            continue
        tu_xref = int(m_tu.group(1))
        if tu_xref in seen_tu:
            continue
        df_arr = doc.xref_object(int(m_df.group(1)))
        m_cid = re.search(r"(\d+)\s+0\s+R", df_arr)
        if not m_cid:
            continue
        cid_obj = doc.xref_object(int(m_cid.group(1)))
        m_fd = re.search(r"/FontDescriptor\s+(\d+)\s+0\s+R", cid_obj)
        if not m_fd:
            continue
        fd_obj = doc.xref_object(int(m_fd.group(1)))
        m_ff = re.search(r"/FontFile2\s+(\d+)\s+0\s+R", fd_obj)
        if not m_ff:
            continue
        ttf_bytes = doc.xref_stream(int(m_ff.group(1)))
        fnt = pymupdf.Font(fontbuffer=ttf_bytes)
        gid_to_uni: dict[int, int] = {}
        for cp in range(0x0020, 0x2200):
            if 0x0370 <= cp <= 0x03FF or cp < 0x0370 or cp >= 0x1F00:
                g = fnt.has_glyph(cp)
                if g and g not in gid_to_uni:
                    gid_to_uni[g] = cp
        # Ensure standard Modern Greek block wins over technical symbols (Δ vs ∆, μ vs µ, Ω vs Ω)
        for cp in range(0x0384, 0x03CF):
            g = fnt.has_glyph(cp)
            if g:
                gid_to_uni[g] = cp
        if not gid_to_uni:
            continue
        lines = [
            "/CIDInit /ProcSet findresource begin",
            "12 dict begin",
            "begincmap",
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
            "/CMapName /Adobe-Identity-UCS def",
            "/CMapType 2 def",
            "1 begincodespacerange",
            "<0000> <FFFF>",
            end_cs := "endcodespacerange",
        ]
        _ = end_cs
        items = sorted(gid_to_uni.items())
        for idx in range(0, len(items), 100):
            chunk = items[idx : idx + 100]
            lines.append(f"{len(chunk)} beginbfchar")
            for gid, cp in chunk:
                lines.append(f"<{gid:04X}> <{cp:04X}>")
            lines.append("endbfchar")
        lines += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
        doc.update_stream(tu_xref, "\n".join(lines).encode("ascii"))
        seen_tu.add(tu_xref)
        fixed += 1
    return fixed


def extract_sitting_pages(pdf_path: Path, ocr_root: Path | None = None) -> tuple[list[str], str]:
    """Return `(pages_text, text_source)` for one sitting PDF."""
    doc = pymupdf.open(pdf_path)
    n_pages = len(doc)
    sample = "\n".join(doc[i].get_text("text") for i in range(min(4, n_pages)))
    if len(sample.strip()) < 100:
        doc.close()
        if ocr_root is not None:
            pdir = ocr_root / pdf_path.stem
            if pdir.exists():
                pages = []
                for pno in range(1, n_pages + 1):
                    pf = pdir / f"p{pno:04d}.txt"
                    pages.append(pf.read_text(encoding="utf-8") if pf.exists() else "")
                if sum(len(x.strip()) for x in pages) >= 100:
                    return pages, "pdf_tesseract_ell"
        return ["" for _ in range(n_pages)], "pdf_empty"

    if needs_tounicode_repair(sample):
        nfix = fix_broken_tounicode(doc)
        if nfix > 0:
            raw_bytes = doc.tobytes()
            doc.close()
            doc = pymupdf.open("pdf", raw_bytes)
            pages = [doc[i].get_text("text") for i in range(len(doc))]
            doc.close()
            return pages, "pdf_tounicode_repaired"

    # Distinguish 1977-79 FineReader OCR layer from native digital Unicode PDF
    fonts0 = doc.get_page_fonts(0) if n_pages else []
    is_hidden_ocr = any("HiddenHorzOCR" in str(f) for f in fonts0)
    pages = [doc[i].get_text("text") for i in range(n_pages)]
    doc.close()
    return pages, ("pdf_embedded_ocr" if is_hidden_ocr else "pdf_digital")


def determine_donem(period_folder: str, iso_date: str) -> int:
    if period_folder == "denktas_makarios_1977_1979":
        return 3
    if period_folder == "annan_2002_2004":
        return 8
    # May 22, 2016 legislative election -> 11th House (ΙΑ΄ Περίοδος) convened June 2, 2016
    return 10 if iso_date < "2016-06-01" else 11


_SYNODOS_MAP = {"Α": 1, "A": 1, "Β": 2, "B": 2, "Γ": 3, "Δ": 4, "Ε": 5, "E": 5, "ΣΤ": 6}


def extract_header_meta(first_page_text: str, file_title: str) -> tuple[int | None, int | None]:
    """Extract `(yasama_yili, birlesim_no)` from page 1 header or original filename."""
    head = "\n".join(first_page_text.splitlines()[:20])
    yy = None
    m_syn = re.search(r"ΣΥΝΟΔΟΣ\s+([ΑΒΓΔΕAΒBΕEΣΤ]{1,2})[΄'’\b\s]", strip_accents(head).upper())
    if m_syn:
        yy = _SYNODOS_MAP.get(m_syn.group(1))
    elif "ΕΚΤΑΚΤ" in strip_accents(head).upper() or "EKTAKTH" in head.upper():
        yy = 6
    birl = None
    m_ar = re.search(r"(?:Αρ\.|Άρ\.|AR\.|[ΙI][Α-ΩA-Z]?[΄'’])\s*(\d{1,3})\b", head + "\n" + file_title, re.I)
    if m_ar:
        birl = int(m_ar.group(1))
    return yy, birl


_END_SITTING_RE = re.compile(r"[\(\[]?\s*['’΄]?Ώρα\s+λή[ξζ!Ι][εη]\w*", re.I)
_TOC_RE = re.compile(r"^\s*ΠΕΡΙΕΧΟΜΕΝΑ\s*$")


def harvest_attendance_names(pages: list[str]) -> list[str]:
    """Extract raw Greek 'Surname FirstName' pairs from the post-sitting attendance roll."""
    tail_win = max(12, min(45, len(pages) // 5 + 8))
    tail = "\n".join(pages[max(0, len(pages) - tail_win) :])
    m_end = _END_SITTING_RE.search(tail)
    if not m_end:
        return []
    att = tail[m_end.end() :]
    m_toc = re.search(r"\bΠΕΡΙΕΧΟΜΕΝΑ\b", att)
    if m_toc:
        att = att[: m_toc.start()]
    found: list[str] = []
    # Match Greek Title-Case 2-word (or 3-word compound surname) sequences
    pat = re.compile(
        r"\b([Α-ΩΆ-ΏἈ-῿][α-ωά-ώἀ-ῷϊϋΐΰ]{2,20}\s+[Α-ΩΆ-ΏἈ-῿][α-ωά-ώἀ-ῷϊϋΐΰ]{2,20}(?:\s+(?:Στέλλα|Σκεύη))?)\b"
    )
    for ln in att.splitlines():
        s = re.sub(r"\s+", " ", ln.strip())
        for m in pat.finditer(s):
            raw_pair = m.group(1)
            up = clean_greek_token(raw_pair)
            if len(up.split()) not in (2, 3):
                continue
            if any(bad in up for bad in _ROSTER_BAD_SUBSTR):
                continue
            found.append(up)
    return found


class PeriodSpeakerResolver:
    """Resolves Greek floor labels (`Γ. ΠΕΡΔΙΚΗΣ`, `ΑΝΤΡΟΣ ΚΥΠΡΙΑΝΟΥ`, `ΠΡΟΕΔΡΟΣ`) per parliamentary period."""

    def __init__(self, donem: int, roster_el_pairs: list[str]):
        self.donem = donem
        self.members_canon: list[str] = []
        self.by_exact_el: dict[str, str] = {}
        # (surname_shape, first_initial_shape, full_first_shape, canonical_tr)
        self.shapes: list[tuple[str, str, str, str]] = []

        # Seed with overrides active in all/specific periods + harvested attendance pairs
        seed_pairs = list(roster_el_pairs)
        if donem == 1:
            seed_pairs.extend([
                "ΚΛΗΡΙΔΗΣ ΓΛΑΥΚΟΣ", "ΣΑΒΒΙΔΗΣ ΜΙΧΑΛΑΚΗΣ", "ΣΤΥΛΙΑΝΟΥ ΠΕΤΡΟΣ", "ΤΟΜΠΑΖΟΣ ΓΕΩΡΓΙΟΣ",
                "ΚΟΣΙΗΣ ΝΙΚΟΣ", "ΔΗΜΗΤΡΙΑΔΗΣ ΛΕΛΛΟΣ", "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ", "ΧΑΤΖΗΧΑΡΟΣ ΧΑΡΙΔΗΜΟΣ",
                "ΦΑΝΟΣ ΚΩΝΣΤΑΝΤΙΝΟΣ", "ΓΙΑΜΑΚΗΣ ΙΩΣΗΦ", "ΖΙΑΡΤΙΔΗΣ ΑΝΔΡΕΑΣ", "ΠΑΠΑΪΩΑΝΝΟΥ ΕΖΕΚΙΑΣ",
                "ΠΑΠΑΔΟΠΟΥΛΛΟΣ ΑΝΔΡΕΑΣ", "ΑΝΑΣΤΑΣΙΑΔΗΣ ΑΝΤΩΝΙΟΣ", "ΦΡΑΓΚΟΣ ΑΙΜΙΛΙΟΣ",
                "ΜΙΧΑΗΛΙΔΗΣ ΧΡΙΣΤΟΔΟΥΛΟΣ", "ΡΟΔΟΣΘΕΝΟΥΣ ΛΕΥΚΙΟΣ", "ΜΙΧΑΗΛΙΔΗΣ ΣΤΕΛΙΟΣ",
                "ΠΟΤΑΜΙΤΗΣ ΙΩΑΝΝΗΣ", "ΠΑΝΑΓΙΔΗΣ ΔΑΦΝΙΣ", "ΠΑΥΛΟΥ ΠΑΥΛΟΣ", "ΑΓΓΕΛΙΔΗΣ ΝΙΚΟΣ",
                "ΧΡΙΣΤΟΔΟΥΛΙΔΗΣ ΚΩΣΤΑΣ", "ΚΑΡΣΕΡΑΣ ΑΝΔΡΕΑΣ", "ΣΑΝΤΗΣ ΓΕΩΡΓΙΟΣ", "ΤΟΥΜΑΖΗΣ ΠΑΝΑΓΙΩΤΗΣ",
                "ΜΙΧΑΗΛΙΔΗΣ ΧΑΡΑΛΑΜΠΟΣ", "ΓΙΑΝΝΑΚΗΣ ΣΩΤΗΡΗΣ", "ΤΖΙΡΚΩΤΗΣ ΓΕΩΡΓΙΟΣ", "ΠΟΣΚΩΤΗΣ ΣΤΑΥΡΟΣ",
                "ΔΗΜΗΤΡΙΑΔΗΣ ΧΡΥΣΗΣ", "ΙΩΑΝΝΙΔΗΣ ΓΕΩΡΓΙΟΣ", "ΝΙΚΟΛΑΪΔΗΣ ΗΡΟΔΟΤΟΣ",
                "ΣΙΒΙΤΑΝΙΔΗΣ ΠΑΝΙΚΟΣ", "ΓΙΑΓΚΟΥ ΑΝΔΡΕΑΣ", "ΠΑΡΑΣΚΕΥΑΪΔΗΣ ΦΕΙΔΙΑΣ",
                "ΚΥΠΡΙΑΝΟΥ ΣΠΥΡΟΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΦΑΝΤΗΣ ΑΝΔΡΕΑΣ", "ΛΑΔΑΣ ΓΕΩΡΓΙΟΣ",
            ])
        elif donem == 2:
            seed_pairs.extend([
                "ΚΛΗΡΙΔΗΣ ΓΛΑΥΚΟΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ", "ΠΑΠΑΪΩΑΝΝΟΥ ΕΖΕΚΙΑΣ",
                "ΖΙΑΡΤΙΔΗΣ ΑΝΔΡΕΑΣ", "ΦΑΝΤΗΣ ΑΝΔΡΕΑΣ", "ΜΙΧΑΗΛΙΔΗΣ ΧΑΡΑΛΑΜΠΟΣ", "ΠΑΡΑΣΚΕΥΑΪΔΗΣ ΦΕΙΔΙΑΣ",
                "ΛΑΔΑΣ ΓΕΩΡΓΙΟΣ", "ΧΡΙΣΤΟΦΙΔΗΣ ΧΡΙΣΤΟΦΟΡΟΣ", "ΔΗΜΗΤΡΙΟΥ ΠΑΝΑΓΙΩΤΗΣ", "ΕΥΔΟΚΑΣ ΤΑΚΗΣ",
                "ΡΟΔΟΣΘΕΝΟΥΣ ΛΕΥΚΙΟΣ", "ΚΟΣΗΣ ΝΙΚΟΣ", "ΧΑΤΖΗΚΑΚΟΥ ΚΩΣΤΑΣ", "ΠΟΤΑΜΙΤΗΣ ΓΙΑΓΚΟΣ",
                "ΠΟΣΚΩΤΗΣ ΣΤΑΥΡΟΣ", "ΤΟΥΜΑΖΗΣ ΑΝΤΩΝΗΣ", "ΠΑΥΛΑΚΗΣ ΠΑΥΛΟΣ", "ΝΕΜΙΤΣΑΣ ΤΑΚΗΣ",
                "ΣΑΒΒΙΔΗΣ ΜΙΧΑΛΑΚΗΣ", "ΣΑΜΨΩΝ ΝΙΚΟΣ",
            ])
        elif donem == 3:
            seed_pairs.extend([
                "ΚΥΠΡΙΑΝΟΥ ΣΠΥΡΟΣ", "ΜΙΧΑΗΛΙΔΗΣ ΑΛΕΚΟΣ", "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ",
                "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΓΑΛΑΝΟΣ ΑΛΕΞΗΣ", "ΠΟΤΑΜΙΤΗΣ ΓΙΑΓΚΟΣ",
                "ΧΑΤΖΗΔΗΜΗΤΡΙΟΥ ΤΑΚΗΣ", "ΠΑΠΑΪΩΑΝΝΟΥ ΕΖΕΚΙΑΣ", "ΖΙΑΡΤΙΔΗΣ ΑΝΔΡΕΑΣ",
                "ΓΙΑΓΚΟΥ ΑΝΔΡΕΑΣ", "ΠΑΡΑΣΚΕΥΑΪΔΗΣ ΦΕΙΔΙΑΣ", "ΠΟΣΚΩΤΗΣ ΣΤΑΥΡΟΣ",
                "ΑΜΠΙΖΑΣ ΣΤΑΥΡΟΣ", "ΧΡΙΣΤΟΦΙΔΗΣ ΧΡΙΣΤΟΦΟΡΟΣ", "ΜΙΧΑΗΛΙΔΗΣ ΧΑΜΠΗΣ",
                "ΛΑΔΑΣ ΓΕΩΡΓΙΟΣ", "ΦΑΝΤΗΣ ΑΝΔΡΕΑΣ", "ΤΟΥΜΑΖΗΣ ΑΝΤΩΝΗΣ",
                "ΑΣΤΖΙΑΝ ΑΝΤΡΑΝΙΚ", "ΠΑΥΛΑΚΗΣ ΠΑΥΛΟΣ", "ΝΕΜΙΤΣΑΣ ΤΑΚΗΣ",
            ])
        elif donem == 4:
            seed_pairs.extend([
                "ΛΑΔΑΣ ΓΕΩΡΓΙΟΣ", "ΚΛΗΡΙΔΗΣ ΓΛΑΥΚΟΣ", "ΠΑΠΑΪΩΑΝΝΟΥ ΕΖΕΚΙΑΣ", "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ",
                "ΓΑΛΑΝΟΣ ΑΛΕΞΗΣ", "ΑΝΑΣΤΑΣΙΑΔΗΣ ΝΙΚΟΣ", "ΧΑΤΖΗΔΗΜΗΤΡΙΟΥ ΤΑΚΗΣ", "ΖΙΑΡΤΙΔΗΣ ΑΝΔΡΕΑΣ",
                "ΦΑΝΤΗΣ ΑΝΔΡΕΑΣ", "ΜΑΤΣΗΣ ΓΙΑΝΝΑΚΗΣ", "ΑΝΤΩΝΙΟΥ ΑΒΡΑΑΜ", "ΡΟΛΑΝΔΗΣ ΝΙΚΟΣ",
                "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΜΑΡΚΙΔΗΣ ΑΛΕΚΟΣ", "ΟΜΗΡΟΥ ΓΙΑΝΝΑΚΗΣ",
            ])
        elif donem == 5:
            seed_pairs.extend([
                "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ", "ΚΛΗΡΙΔΗΣ ΓΛΑΥΚΟΣ", "ΚΥΠΡΙΑΝΟΥ ΣΠΥΡΟΣ", "ΠΑΠΑΪΩΑΝΝΟΥ ΕΖΕΚΙΑΣ",
                "ΧΡΙΣΤΟΦΙΑΣ ΔΗΜΗΤΡΗΣ", "ΓΑΛΑΝΟΣ ΑΛΕΞΗΣ", "ΑΝΑΣΤΑΣΙΑΔΗΣ ΝΙΚΟΣ", "ΧΑΤΖΗΔΗΜΗΤΡΙΟΥ ΤΑΚΗΣ",
                "ΡΟΛΑΝΔΗΣ ΝΙΚΟΣ", "ΜΑΤΣΗΣ ΓΙΑΝΝΑΚΗΣ", "ΖΙΑΡΤΙΔΗΣ ΑΝΔΡΕΑΣ", "ΕΥΣΤΑΘΙΟΥ ΕΥΣΤΑΘΙΟΣ",
                "ΑΝΤΩΝΙΟΥ ΑΒΡΑΑΜ", "ΑΓΑΠΙΟΥ ΓΙΑΝΝΑΚΗΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΜΟΥΣΙΟΥΤΤΑΣ ΝΙΚΟΣ",
                "ΧΑΤΖΗΓΙΑΝΝΗΣ ΣΟΦΟΚΛΗΣ", "ΜΑΡΚΙΔΗΣ ΑΛΕΚΟΣ", "ΟΜΗΡΟΥ ΓΙΑΝΝΑΚΗΣ", "ΦΑΝΤΗΣ ΑΝΔΡΕΑΣ",
                "ΠΑΠΑΠΕΤΡΟΥ ΜΙΧΑΛΗΣ", "ΠΡΕΝΤΖΑΣ ΡΕΝΟΣ",
            ])
        elif donem == 6:
            seed_pairs.extend([
                "ΓΑΛΑΝΟΣ ΑΛΕΞΗΣ", "ΚΛΗΡΙΔΗΣ ΓΛΑΥΚΟΣ", "ΚΥΠΡΙΑΝΟΥ ΣΠΥΡΟΣ", "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ",
                "ΧΡΙΣΤΟΦΙΑΣ ΔΗΜΗΤΡΗΣ", "ΑΝΑΣΤΑΣΙΑΔΗΣ ΝΙΚΟΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΟΜΗΡΟΥ ΓΙΑΝΝΑΚΗΣ",
                "ΡΟΛΑΝΔΗΣ ΝΙΚΟΣ", "ΧΑΤΖΗΔΗΜΗΤΡΙΟΥ ΤΑΚΗΣ", "ΜΑΤΣΗΣ ΓΙΑΝΝΑΚΗΣ", "ΠΟΥΡΓΟΥΡΙΔΗΣ ΧΡΙΣΤΟΣ",
                "ΣΥΛΛΟΥΡΗΣ ΔΗΜΗΤΡΗΣ", "ΜΟΥΣΙΟΥΤΤΑΣ ΝΙΚΟΣ", "ΚΑΤΣΟΥΡΙΔΗΣ ΝΙΚΟΣ", "ΔΗΜΗΤΡΙΟΥ ΠΑΝΑΓΙΩΤΗΣ",
                "ΚΛΗΡΙΔΟΥ ΚΑΙΤΗ", "ΧΡΙΣΤΟΥ ΑΝΔΡΕΑΣ", "ΑΝΤΩΝΙΟΥ ΑΒΡΑΑΜ", "ΑΓΑΠΙΟΥ ΓΙΑΝΝΑΚΗΣ",
            ])
        elif donem == 7:
            seed_pairs.extend([
                "ΚΥΠΡΙΑΝΟΥ ΣΠΥΡΟΣ", "ΧΡΙΣΤΟΦΙΑΣ ΔΗΜΗΤΡΗΣ", "ΑΝΑΣΤΑΣΙΑΔΗΣ ΝΙΚΟΣ", "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ",
                "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΟΜΗΡΟΥ ΓΙΑΝΝΑΚΗΣ", "ΚΑΤΣΟΥΡΙΔΗΣ ΝΙΚΟΣ", "ΜΑΤΣΑΚΗΣ ΜΑΡΙΟΣ",
                "ΚΛΗΡΙΔΟΥ ΚΑΙΤΗ", "ΚΛΗΡΙΔΗΣ ΧΡΙΣΤΟΣ", "ΝΕΟΦΥΤΟΥ ΑΒΕΡΩΦ", "ΠΡΟΔΡΟΜΟΥ ΠΡΟΔΡΟΜΟΣ",
                "ΒΑΣΙΛΕΙΟΥ ΑΝΔΡΟΥΛΑ", "ΘΕΟΧΑΡΟΥΣ ΕΛΕΝΗ", "ΠΟΥΡΓΟΥΡΙΔΗΣ ΧΡΙΣΤΟΣ", "ΣΥΛΛΟΥΡΗΣ ΔΗΜΗΤΡΗΣ",
            ])
        elif donem == 8:
            seed_pairs.extend(["ΧΡΙΣΤΟΦΙΑΣ ΔΗΜΗΤΡΗΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΤΑΣΣΟΣ", "ΑΝΑΣΤΑΣΙΑΔΗΣ ΝΙΚΟΣ", "ΛΥΣΣΑΡΙΔΗΣ ΒΑΣΟΣ"])
        elif donem == 9:
            seed_pairs.extend([
                "ΧΡΙΣΤΟΦΙΑΣ ΔΗΜΗΤΡΗΣ", "ΚΑΡΟΓΙΑΝ ΜΑΡΙΟΣ", "ΑΝΑΣΤΑΣΙΑΔΗΣ ΝΙΚΟΣ", "ΝΕΟΦΥΤΟΥ ΑΒΕΡΩΦ",
                "ΚΥΠΡΙΑΝΟΥ ΑΝΤΡΟΣ", "ΟΜΗΡΟΥ ΓΙΑΝΝΑΚΗΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΝΙΚΟΛΑΣ", "ΠΕΡΔΙΚΗΣ ΓΙΩΡΓΟΣ",
                "ΣΥΛΛΟΥΡΗΣ ΔΗΜΗΤΡΗΣ", "ΚΟΥΛΙΑΣ ΖΑΧΑΡΙΑΣ", "ΤΟΡΝΑΡΙΤΗΣ ΝΙΚΟΣ",
            ])
        elif donem == 10:
            seed_pairs.extend(["ΟΜΗΡΟΥ ΓΙΑΝΝΑΚΗΣ", "ΝΕΟΦΥΤΟΥ ΑΒΕΡΩΦ", "ΚΥΠΡΙΑΝΟΥ ΑΝΤΡΟΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΝΙΚΟΛΑΣ", "ΣΥΛΛΟΥΡΗΣ ΔΗΜΗΤΡΗΣ", "ΠΕΡΔΙΚΗΣ ΓΙΩΡΓΟΣ"])
        elif donem == 11:
            seed_pairs.extend([
                "ΣΥΛΛΟΥΡΗΣ ΔΗΜΗΤΡΗΣ", "ΑΔΑΜΟΥ ΑΔΑΜΟΣ", "ΝΕΟΦΥΤΟΥ ΑΒΕΡΩΦ", "ΚΥΠΡΙΑΝΟΥ ΑΝΤΡΟΣ",
                "ΠΑΠΑΔΟΠΟΥΛΟΣ ΝΙΚΟΛΑΣ", "ΔΗΜΗΤΡΙΟΥ ΑΝΝΙΤΑ", "ΣΙΖΟΠΟΥΛΟΣ ΜΑΡΙΝΟΣ", "ΠΕΡΔΙΚΗΣ ΓΙΩΡΓΟΣ",
                "ΧΡΙΣΤΟΥ ΧΡΙΣΤΟΣ", "ΚΟΥΛΙΑΣ ΖΑΧΑΡΙΑΣ", "ΣΤΕΦΑΝΟΥ ΣΤΕΦΑΝΟΣ",
            ])
        elif donem == 12:
            seed_pairs.extend([
                "ΔΗΜΗΤΡΙΟΥ ΑΝΝΙΤΑ", "ΚΟΥΛΙΑΣ ΖΑΧΑΡΙΑΣ", "ΝΕΟΦΥΤΟΥ ΑΒΕΡΩΦ", "ΣΤΕΦΑΝΟΥ ΣΤΕΦΑΝΟΣ",
                "ΠΑΠΑΔΟΠΟΥΛΟΣ ΝΙΚΟΛΑΣ", "ΧΡΙΣΤΟΥ ΧΡΙΣΤΟΣ", "ΣΙΖΟΠΟΥΛΟΣ ΜΑΡΙΝΟΣ", "ΚΑΡΟΓΙΑΝ ΜΑΡΙΟΣ",
                "ΘΕΟΠΕΜΠΤΟΥ ΧΑΡΑΛΑΜΠΟΣ", "ΑΤΤΑΛΙΔΟΥ ΑΛΕΞΑΝΔΡΑ", "ΛΟΥΚΑΪΔΗΣ ΓΙΩΡΓΟΣ", "ΔΑΜΙΑΝΟΥ ΑΡΙΣΤΟΣ",
                "ΧΑΡΑΛΑΜΠΙΔΟΥ ΕΙΡΗΝΗ", "ΕΡΩΤΟΚΡΙΤΟΥ ΧΡΙΣΤΙΑΝΑ", "ΓΕΩΡΓΙΑΔΗΣ ΧΑΡΗΣ", "ΤΟΡΝΑΡΙΤΗΣ ΝΙΚΟΣ",
                "ΔΙΠΛΑΡΟΣ ΕΥΘΥΜΙΟΣ", "ΤΣΙΡΙΔΟΥ ΦΩΤΕΙΝΗ", "ΤΡΥΦΩΝΙΔΗΣ ΑΛΕΚΟΣ",
            ])
        elif donem == 13:
            seed_pairs.extend([
                "ΔΗΜΗΤΡΙΟΥ ΑΝΝΙΤΑ", "ΣΤΕΦΑΝΟΥ ΣΤΕΦΑΝΟΣ", "ΠΑΠΑΔΟΠΟΥΛΟΣ ΝΙΚΟΛΑΣ", "ΧΡΙΣΤΟΥ ΧΡΙΣΤΟΣ",
                "ΚΑΡΟΓΙΑΝ ΜΑΡΙΟΣ", "ΔΑΜΙΑΝΟΥ ΑΡΙΣΤΟΣ", "ΛΟΥΚΑΪΔΗΣ ΓΙΩΡΓΟΣ", "ΧΑΡΑΛΑΜΠΙΔΟΥ ΕΙΡΗΝΗ",
                "ΕΡΩΤΟΚΡΙΤΟΥ ΧΡΙΣΤΙΑΝΑ", "ΓΕΩΡΓΙΑΔΗΣ ΧΑΡΗΣ", "ΤΟΡΝΑΡΙΤΗΣ ΝΙΚΟΣ", "ΔΙΠΛΑΡΟΣ ΕΥΘΥΜΙΟΣ",
                "ΤΣΙΡΙΔΟΥ ΦΩΤΕΙΝΗ", "ΤΡΥΦΩΝΙΔΗΣ ΑΛΕΚΟΣ", "ΑΤΤΑΛΙΔΟΥ ΑΛΕΞΑΝΔΡΑ", "ΟΡΦΑΝΙΔΟΥ ΣΑΒΙΑ",
                "ΑΛΑΜΠΡΙΤΗΣ ΠΡΟΔΡΟΜΟΣ", "ΠΑΠΑΔΟΥΡΗΣ ΣΤΑΥΡΟΣ", "ΚΟΥΛΙΑΣ ΖΑΧΑΡΙΑΣ",
            ])

        seen_canon: set[str] = set()
        for pair in seed_pairs:
            up = clean_greek_token(pair)
            toks = up.split()
            if len(toks) < 2:
                continue
            sur_el, first_el = " ".join(toks[:-1]), toks[-1]
            canon = greek_fullname_to_turkish(up)
            if not canon or len(canon.split()) < 2:
                continue
            self.by_exact_el[f"{first_el} {sur_el}"] = canon
            self.by_exact_el[f"{sur_el} {first_el}"] = canon
            self.shapes.append((shape(sur_el), shape(first_el[:1]), shape(first_el), canon))
            if canon not in seen_canon:
                seen_canon.add(canon)
                self.members_canon.append(canon)

    def default_president(self, iso_date: str) -> str:
        if self.donem == 1:
            return "Glafkos Klerides"
        if self.donem == 2:
            # Glafkos Klerides (1970-1976), briefly Tasos Papadopulos acting Jul-Sep 1976
            return "Glafkos Klerides" if iso_date < "1976-07-22" else "Tasos Papadopulos"
        if self.donem == 3:
            # Spiros Kiprianu became acting President of the Republic Aug 3, 1977; Alekos Mihailidis elected Speaker Sep 1977
            return "Spiros Kiprianu" if iso_date < "1977-09-01" else "Alekos Mihailidis"
        if self.donem == 4:
            return "Yorgos Ladas"
        if self.donem == 5:
            return "Vasos Lisaridis"
        if self.donem == 6:
            return "Aleksis Galanos"
        if self.donem == 7:
            return "Spiros Kiprianu"
        if self.donem == 8:
            return "Dimitris Hristofyas"
        if self.donem == 9:
            # Dimitris Hristofyas became President of the Republic Feb 28, 2008; Marios Karoyan elected Speaker Mar 7, 2008
            return "Dimitris Hristofyas" if iso_date < "2008-03-01" else "Marios Karoyan"
        if self.donem == 10:
            return "Yanakis Omiru"
        if self.donem == 11:
            # Dimitris Silluris resigned Oct 15, 2020; Adamos Adamu elected Speaker Oct 23, 2020
            return "Dimitris Silluris" if iso_date <= "2020-10-15" else "Adamos Adamu"
        if self.donem == 12:
            return "Annita Dimitriu"
        if self.donem == 13:
            return "Annita Dimitriu"
        return "Meclis Başkanı"

    def resolve_person_token(self, raw_label: str) -> tuple[str, str]:
        """Resolve an MP/Chair name expression like `Γ. ΠΕΡΔΙΚΗΣ` or `ΑΝΤΡΟΣ ΚΥΠΡΙΑΝΟΥ` -> `(canon_name, method)`."""
        up = clean_greek_token(raw_label)
        if up in self.by_exact_el:
            return self.by_exact_el[up], "roster_exact"
        # Rescue unambiguous 1977 left-margin OCR truncations
        if self.donem == 3:
            if up in ("ΑΜΙΤΗΣ", "ΠΟΤΑΜΙΤΗΣ"):
                return "Con Potamitis", "ocr_trunc"
            if up in ("ΙΖΑΣ", "ΠΙΖΑΣ", "ΑΜΠΙΖΑΣ"):
                return "Stavros Ambizas", "ocr_trunc"
            if up in ("ΩΑΝΝΟΥ", "ΙΩΑΝΝΟΥ", "ΠΑΠΑΙΩΑΝΝΟΥ"):
                return "Ezekias Papayoannu", "ocr_trunc"
        sh_toks = shape(raw_label).split()
        if not sh_toks:
            return raw_label.strip(), "raw"
        if len(sh_toks) >= 3 and len(sh_toks[0]) <= 2:
            # Join OCR-split surname fragments after short initial (`ΣΤ. ΑΜΠ ΙΖΑΣ` -> `ΑΜΠΙΖΑΣ`, `Ε. ΠΑΠΑ ' Ι'ΩΑΝΝΟΥ` -> `ΠΑΠΑΙΩΑΝΝΟΥ`)
            first_sh = sh_toks[0]
            sur_sh = "".join(sh_toks[1:])
        else:
            sur_sh = sh_toks[-1]
            first_sh = sh_toks[0] if len(sh_toks) > 1 else ""
        init_sh = first_sh[:1] if first_sh else ""

        # Disambiguate initial-only `Α. ΚΥΠΡΙΑΝΟΥ` in KC:10 / KC:11 (where Andros Kiprianu is printed `ΑΝΤΡΟΣ ΚΥΠΡΙΑΝΟΥ`)
        if self.donem in (10, 11) and len(first_sh) == 1 and init_sh == "A" and sur_sh == shape("ΚΥΠΡΙΑΝΟΥ"):
            for _gs_s, _gs_i, _gs_f, canon in self.shapes:
                if canon == "Andreas Kiprianu":
                    return "Andreas Kiprianu", "roster_disambig"

        scored: list[tuple[float, str]] = []
        for gs_sur, gs_init, gs_first, canon in self.shapes:
            r_sur = 1.0 if sur_sh == gs_sur else difflib.SequenceMatcher(None, sur_sh, gs_sur).ratio()
            if r_sur < 0.82:
                continue
            bonus = 0.0
            if len(first_sh) >= 3:
                r_first = difflib.SequenceMatcher(None, first_sh, gs_first).ratio()
                if r_first >= 0.80:
                    bonus = 0.12
                elif init_sh != gs_init:
                    bonus = -0.15
            elif init_sh:
                bonus = 0.06 if init_sh == gs_init else -0.10
            scored.append((r_sur + bonus, canon))
        if scored:
            scored.sort(key=lambda x: -x[0])
            if scored[0][0] >= 0.84:
                return scored[0][1], "roster_match"

        # Fallback: transliterate Greek tokens directly if clean Greek name
        el_toks = [t for t in re.split(r"[\s.]+", up) if t]
        if len(el_toks) >= 2 and len(el_toks[-1]) >= 4:
            sur_tr = transliterate_greek_word(el_toks[-1])
            if len(el_toks[0]) >= 3:
                first_tr = transliterate_greek_word(el_toks[0])
                return f"{first_tr} {sur_tr}", "translit_full"
            init_tr = transliterate_greek_word(el_toks[0])[:1]
            if init_tr:
                return f"{init_tr}. {sur_tr}", "translit_init"
        return re.sub(r"\s+", " ", raw_label).strip(" :;.-—()"), "raw"


_SPEAKER_LINE_RE = re.compile(r"^([A-ZΑ-ΩΆ-ΏἈ-῿a-zα-ωά-ώἀ-ῷϊϋΐΰ .,'’\-]{3,68}?)\s*[:;]\s*$")
_PAREN_PERSON_RE = re.compile(r"^\(\s*([Α-ΩΆ-ΏA-Z .,'’\-]{4,42})\s*\)[\s.:;]*$")


def classify_speaker_line(
    line: str,
    next_nonempty_line: str,
    resolver: PeriodSpeakerResolver,
    iso_date: str,
    active_chair: str | None,
) -> tuple[str, str, str | None, str, bool, str | None] | None:
    """Inspect `line` (and `next_nonempty_line` for `(Δ. ΧΡΙΣΤΟΦΙΑΣ)`).

    Returns `(speaker_name, speaker_role, speaker_title, method, consume_next_line, new_active_chair)` or `None`.
    """
    s = line.strip()
    if not s:
        return None
    m = _SPEAKER_LINE_RE.match(s)
    if not m:
        return None
    raw_lab = m.group(1).strip()
    # Must be predominantly uppercase on speaker header lines (avoids matching normal prose ending in `:` like `Παρόντες:` or `είπε τα εξής:`)
    letters = [c for c in raw_lab if c.isalpha()]
    if len(letters) < 3 or len(raw_lab.split()) > 8:
        return None
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
    up_clean = clean_greek_token(raw_lab)

    # Non-spoken structural sections (`Παρόντες:`, `ΚΕΦΑΛΑΙΟ ΠΡΩΤΟ:`, etc.)
    if any(up_clean.startswith(pfx) for pfx in NON_SPEAKER_PREFIXES):
        return TEXT_LABEL, "metin", None, "section", False, active_chair

    if upper_ratio < 0.72:
        return None

    sh = shape(raw_lab)
    sh_nospace = sh.replace(" ", "")

    # Check optional parenthetical person on the next line, e.g. `(Δ. ΧΡΙΣΤΟΦΙΑΣ)`
    paren_person = None
    m_p = _PAREN_PERSON_RE.match(next_nonempty_line.strip()) if next_nonempty_line else None
    if m_p:
        cand_in = m_p.group(1).strip()
        cand_letters = [c for c in cand_in if c.isalpha()]
        if cand_letters and (sum(1 for c in cand_letters if c.isupper()) / len(cand_letters)) >= 0.85:
            if "." in cand_in or len(cand_in.split()) >= 2:
                paren_person = cand_in

    up_nospace = up_clean.replace(" ", "")

    # Clerk (`ΓΡΑΜΜΑΤΕΑΣ` / `ΓΡΑΜΜΑΤΕΥΣ` / OCR `ΤΕΥΣ` / truncated `*ΜΑΤΕΥΣ`) / Quaestor (`ΚΟΣΜΗΤΟΡΑΣ`) / Gallery (`ΑΚΡΟΑΤΗΣ`)
    if (
        sh_nospace in ("TPAMMATEAZ", "TPAMMATEYZ", "TEYZ", "TPAMMATEIA")
        or (len(up_nospace) <= 12 and up_nospace.endswith(("ΜΑΤΕΥΣ", "ΑΤΕΥΣ")))
        or difflib.SequenceMatcher(None, sh_nospace, "TPAMMATEAZ").ratio() >= 0.78
        or difflib.SequenceMatcher(None, sh_nospace, "TPAMMATEYZ").ratio() >= 0.78
    ):
        return "Katip", "katip", "Katip", "role", bool(paren_person), active_chair
    if up_clean in ("ΚΟΣΜΗΤΟΡΑΣ", "ΚΟΣΜΗΤΩΡ") or up_clean.startswith("ΚΟΣΜΗΤΟΡΑΣ "):
        return "İdare Amiri", "katip", "İdare Amiri", "role", bool(paren_person), active_chair
    if up_clean in ("ΑΚΡΟΑΤΗΣ", "ΑΚΡΟΑΤΡΙΑ"):
        return "Dinleyici", "milletvekili_bakan", None, "role", False, active_chair
    if up_clean == "ΑΚΡΟΑΤΕΣ":
        return "Dinleyiciler", "milletvekili_bakan", None, "role", False, active_chair

    # President of the House (`ΠΡΟΕΔΡΟΣ` + 1977 Latin-OCR `nPOEb.POL` + left-margin truncated `*ΕΔΡΟΣ`)
    if (
        sh_nospace == "HPOEAPOZ"
        or up_nospace in ("ΕΔΡΟΣ", "ΔΡΟΣ", "ΡΟΣ", "ΛΡΟΣ", "ΞΔΡΟΣ", "ΟΕΔΡΟΣ", "ΡΟΕΔΡΟΣ")
        or difflib.SequenceMatcher(None, sh_nospace, "HPOEAPOZ").ratio() >= 0.82
        or raw_lab.upper().startswith("NPOE")
    ):
        if paren_person:
            nm, _ = resolver.resolve_person_token(paren_person)
            return nm, "baskan", "Meclis Başkanı", "chair_named", True, nm
        if resolver.donem >= 13 and active_chair:
            return active_chair, "baskan", "Meclis Başkanı", "chair_carried", False, active_chair
        pres = resolver.default_president(iso_date)
        return pres, "baskan", "Meclis Başkanı", "chair_default", False, pres

    # Acting / Deputy Chair (`ΠΡΟΕΔΡΕΥΩΝ` / `ΠΡΟΕΔΡΕΥΟΥΣΑ` / OCR `Ρ ΕΥΩΝ` / truncated `*ΡΕΥΩΝ`)
    if (
        sh_nospace.startswith("HPOEAPEY")
        or sh_nospace in ("PEYON", "EYON")
        or (len(up_nospace) <= 12 and up_nospace.endswith(("ΡΕΥΩΝ", "ΔΡΕΥΩΝ")))
        or difflib.SequenceMatcher(None, sh_nospace, "HPOEAPEYON").ratio() >= 0.78
    ):
        if paren_person:
            nm, _ = resolver.resolve_person_token(paren_person)
            return nm, "gecici_baskan", "Geçici Başkan", "deputy_chair_named", True, nm
        if active_chair:
            return active_chair, "gecici_baskan", "Geçici Başkan", "deputy_chair_carried", False, active_chair
        return "Geçici Başkan", "gecici_baskan", "Geçici Başkan", "role", False, active_chair

    # Unidentified MP(s) (`ΒΟΥΛΕΥΤΗΣ` / `ΒΟΥΛΕΥΤΡΙΑ` / `ΒΟΥΛΕΥΤΕΣ` / `ΒΟΥΛΕΥΤΑΙ` / `ΒΟΥΛΕΥΤΡΙΕΣ`)
    if sh_nospace in ("BOYAEΥTHZ", "BOYAEYTHZ") or up_clean in ("ΒΟΥΛΕΥΤΗΣ", "ΒΟΥΛΕΥΤΡΙΑ"):
        return "Bir Milletvekili", "milletvekili_bakan", None, "role", False, active_chair
    if sh_nospace in ("BOYAEYTEZ", "BOYAEYTAI") or up_clean in ("ΒΟΥΛΕΥΤΕΣ", "ΒΟΥΛΕΥΤΑΙ", "ΒΟΥΛΕΥΤΡΙΕΣ"):
        return "Milletvekilleri", "milletvekili_bakan", None, "role", False, active_chair

    # Ministers / Deputy Ministers (`ΥΠΟΥΡΓΟΣ ...` / `ΥΦΥΠΟΥΡΓΟΣ ...`)
    if up_clean.startswith("ΥΠΟΥΡΓΟΣ") or up_clean.startswith("ΥΦΥΠΟΥΡΓΟΣ"):
        title_tr = "Müsteşar / Bakan Yardımcısı" if up_clean.startswith("ΥΦΥΠΟΥΡΓΟΣ") else "Bakan"
        if paren_person:
            nm, mth = resolver.resolve_person_token(paren_person)
            return nm, "milletvekili_bakan", title_tr, f"minister_{mth}", True, active_chair
        return title_tr, "milletvekili_bakan", title_tr, "role", False, active_chair

    # Regular MP (`Γ. ΠΕΡΔΙΚΗΣ:`, `ΑΝΤΡΟΣ ΚΥΠΡΙΑΝΟΥ:`)
    nm, mth = resolver.resolve_person_token(raw_lab)
    return nm, "milletvekili_bakan", None, mth, False, active_chair


def parse_sitting(
    pages: list[str],
    text_source: str,
    donem: int,
    iso_date: str,
    seq_in_day: int,
    file_title: str,
    source_url: str,
    resolver: PeriodSpeakerResolver,
    trans_cache: dict[str, str] | None = None,
    page_offset: int = 0,
    forced_yy: int | None = None,
) -> tuple[dict, list[dict]]:
    """Parse one sitting's extracted pages into `(doc_row, speech_rows)`."""
    trans_cache = trans_cache or {}
    pages = [normalize_greek_pdf_text(p) for p in pages]
    yy_hdr, birlesim_hdr = extract_header_meta(pages[0] if pages else "", file_title)
    yy = forced_yy if forced_yy is not None else yy_hdr
    birlesim = birlesim_hdr or seq_in_day
    suffix = f" ({birlesim}. birleşim)" if birlesim_hdr else (f" (#{seq_in_day})" if seq_in_day > 1 else "")
    if seq_in_day > 1 and birlesim_hdr:
        suffix = f" ({birlesim}. birleşim #{seq_in_day})"
    doc_id = f"{FOLDER}/Dönem {donem} - {iso_date}{suffix}"
    dslug = f"KC_D{donem}_{iso_date.replace('-', '')}_{seq_in_day:02d}"

    # Flatten `(page_no, line)` stopping cleanly at `(Ώρα λήξεως / λήξης ...)` or `ΠΕΡΙΕΧΟΜΕΝΑ`
    tail_win = max(12, min(45, len(pages) // 5 + 8))
    flat: list[tuple[int, str]] = []
    ended = False
    for p_idx, ptxt in enumerate(pages, start=1):
        if ended:
            break
        for raw_ln in ptxt.splitlines():
            s = raw_ln.rstrip()
            if _TOC_RE.match(s) and p_idx > max(1, len(pages) - tail_win):
                ended = True
                break
            if _END_SITTING_RE.search(s) and p_idx >= max(1, len(pages) - tail_win):
                flat.append((p_idx, s))
                ended = True
                break
            if re.fullmatch(r"\s*\d{1,5}\s*", s):
                continue
            flat.append((p_idx, s))

    turns_raw: list[dict] = []
    cur_raw = None
    cur_name = None
    cur_role = None
    cur_title = None
    cur_method = None
    cur_page = 1
    active_chair: str | None = None
    body: list[str] = []

    def flush() -> None:
        nonlocal body
        txt = "\n".join(body)
        txt = re.sub(r"(\w)[-‐­]\n(\w)", r"\1\2", txt)
        txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
        if cur_name and txt:
            turns_raw.append({
                "page": cur_page,
                "speaker_raw": cur_raw,
                "speaker_name": cur_name,
                "speaker_role": cur_role,
                "speaker_title": cur_title,
                "canon_method": f"cy_{cur_method}",
                "text": txt,
                "lang": script_of(txt),
            })
        body = []

    idx = 0
    n_lines = len(flat)
    while idx < n_lines:
        pno, ln = flat[idx]
        # Peek next non-empty line on same/next page for `(Δ. ΧΡΙΣΤΟΦΙΑΣ)`
        nxt_ln = ""
        nxt_idx = idx + 1
        while nxt_idx < min(n_lines, idx + 4):
            if flat[nxt_idx][1].strip():
                nxt_ln = flat[nxt_idx][1]
                break
            nxt_idx += 1

        cls = classify_speaker_line(ln, nxt_ln, resolver, iso_date, active_chair)
        if cls is not None:
            flush()
            nm, role, title, mth, consume_nxt, active_chair = cls
            cur_raw = ln.strip().rstrip(":;").strip()
            if consume_nxt and nxt_ln:
                cur_raw = f"{cur_raw} {nxt_ln.strip()}"
                idx = nxt_idx + 1
            else:
                idx += 1
            cur_name, cur_role, cur_title, cur_method, cur_page = nm, role, title, mth, pno
            continue

        if cur_name is not None:
            body.append(ln)
        idx += 1
    flush()

    # Fallback if a very short procedural sitting had no speaker colon matched
    if not turns_raw:
        all_txt = "\n\n".join(p.strip() for p in pages if p.strip()).strip()
        if all_txt:
            turns_raw.append({
                "page": 1,
                "speaker_raw": TEXT_LABEL,
                "speaker_name": TEXT_LABEL,
                "speaker_role": "metin",
                "speaker_title": None,
                "canon_method": "cy_fallback_doc",
                "text": all_txt,
                "lang": script_of(all_txt),
            })

    speeches: list[dict] = []
    doc_blocks: list[str] = []
    for t_i, t in enumerate(turns_raw):
        page = (t["page"] or 1) + page_offset
        tr = lookup_translation(t["text"], trans_cache) if trans_cache else None
        surl = f"{source_url}#page={page}" if page else source_url
        speeches.append({
            "doc_id": doc_id,
            "meclis": "KC",
            "donem": donem,
            "yasama_yili": yy,
            "birlesim": birlesim,
            "oturum": 1,
            "tarih": iso_date,
            "speaker_raw": t["speaker_raw"],
            "speaker_name": t["speaker_name"],
            "speaker_role": t["speaker_role"],
            "speaker_title": t["speaker_title"],
            "constituency": None,
            "modifiers": LANG_LABEL.get(t["lang"] or "", "Yunanca"),
            "text_source": text_source,
            "source_file": file_title,
            "source_url": surl,
            "text": t["text"],
            "text_tr": tr,
            "char_count": len(t["text"]),
            "word_count": len(t["text"].split()),
            "turn_index": t_i,
            "speech_id": f"{dslug}#o1#t{t_i:04d}",
            "speaker_name_parsed": t["speaker_raw"],
            "canon_method": t["canon_method"],
        })
        if tr:
            doc_blocks.append(f"{t['speaker_raw']}:\n{t['text']}\n[Türkçe Çeviri]:\n{tr}")
        else:
            doc_blocks.append(f"{t['speaker_raw']}:\n{t['text']}")

    full_doc_text = "\n\n".join(doc_blocks)
    people = sorted({
        s["speaker_name"] for s in speeches
        if s["speaker_role"] == "milletvekili_bakan"
        and s["speaker_name"] not in ("Bir Milletvekili", "Milletvekilleri", "Bakan", TEXT_LABEL)
    })
    chairs = sorted({s["speaker_name"] for s in speeches if s["speaker_role"] in ("baskan", "gecici_baskan")})
    doc_row = {
        "doc_id": doc_id,
        "meclis": "KC",
        "donem": donem,
        "yasama_yili": yy,
        "birlesim": birlesim,
        "tarih": iso_date,
        "oturum_sayisi": 1,
        "konusma_sayisi": len(speeches),
        "konusmacilar": people,
        "baskanlar": chairs,
        "text": full_doc_text,
        "char_count": len(full_doc_text),
        "page_count": len(pages),
        "text_source": text_source,
        "source_file": file_title,
        "source_url": f"{source_url}#page={page_offset + 1}",
        "sha256": None,
    }
    return doc_row, speeches


_PARTY_HEADER_MAP = {
    "ΔΗΣΥ": "DİSİ",
    "ΔΗΜΟΚΡΑΤΙΚΟΣ ΣΥΝΑΓΕΡΜΟΣ": "DİSİ",
    "ΑΚΕΛ": "AKEL",
    "ΔΗΚΟ": "DİKO",
    "ΔΗΜΟΚΡΑΤΙΚΟ ΚΟΜΜΑ": "DİKO",
    "ΕΛΑΜ": "ELAM",
    "ΕΔΕΚ": "EDEK",
    "ΚΙΝΗΜΑ ΣΟΣΙΑΛΔΗΜΟΚΡΑΤΩΝ": "EDEK",
    "ΔΗΠΑ": "DİPA",
    "ΕΥΡΩΚΟ": "EVROKO",
    "ΕΥΡΩΠΑΙΚΟ ΚΟΜΜΑ": "EVROKO",
    "ΣΥΜΜΑΧΙΑ ΠΟΛΙΤΩΝ": "Vatandaşlar İttifakı",
    "ΚΙΝΗΜΑ ΑΛΛΗΛΕΓΓΥΗ": "Dayanışma Hareketi",
    "ΑΛΛΗΛΕΓΓΥΗ": "Dayanışma Hareketi",
    "ΚΙΝΗΜΑ ΟΙΚΟΛΟΓΩΝ": "Ekologlar",
    "ΟΙΚΟΛΟΓΩΝ": "Ekologlar",
    "ΑΝΕΞΑΡΤΗΤΟΙ": "Bağımsız",
    "ΑΝΕΞΑΡΤΗΤΟΣ": "Bağımsız",
}


def harvest_attendance_with_parties(pages: list[str]) -> list[tuple[str, str]]:
    """Extract `(CLEAN_EL_PAIR, party_tr)` from post-sitting attendance rolls (party-grouped in modern terms)."""
    tail_win = max(12, min(45, len(pages) // 5 + 8))
    tail = normalize_greek_pdf_text("\n".join(pages[max(0, len(pages) - tail_win) :]))
    m_end = _END_SITTING_RE.search(tail)
    if not m_end:
        return []
    att = tail[m_end.end() :]
    pat = re.compile(
        r"\b([Α-ΩΆ-ΏἈ-῿][α-ωά-ώἀ-ῷϊϋΐΰ]{2,20}\s+[Α-ΩΆ-ΏἈ-῿][α-ωά-ώἀ-ῷϊϋΐΰ]{2,20}(?:\s+(?:Στέλλα|Σκεύη))?)\b"
    )
    found: list[tuple[str, str]] = []
    cur_party = ""
    for ln in att.splitlines():
        s = re.sub(r"\s+", " ", ln.strip())
        if not s:
            continue
        up_ln = re.sub(r"[^Α-Ω]+", " ", strip_accents(s).upper()).strip()
        if any(tok in up_ln for tok in ("ΠΕΡΙΕΧΟΜΕΝΑ", "ΑΠΟΝΤΕΣ", "ΑΠΟΥΣΙΑΖΟΝΤΕΣ")):
            break
        matched_party = False
        for k, v in _PARTY_HEADER_MAP.items():
            if up_ln == k or up_ln.startswith(k + " ") or (len(k) >= 8 and k in up_ln):
                cur_party = v
                matched_party = True
                break
        if matched_party:
            continue
        if "ΘΡΗΣΚΕΥΤΙΚ" in up_ln:
            cur_party = ""
            continue
        for m in pat.finditer(s):
            up = clean_greek_token(m.group(1))
            if len(up.split()) not in (2, 3):
                continue
            if up in ("ΝΕΕΣ ΔΥΝΑΜΕΙΣ", "ΔΗΜΟΚΡΑΤΙΚΗ ΠΑΡΑΤΑΞΗ"):
                continue
            if any(bad in up for bad in _ROSTER_BAD_SUBSTR):
                continue
            found.append((up, cur_party))
    return found


_GR_MONTH_STEMS = (
    ("ΙΑΝΟΥΑΡ", 1), ("ΦΕΒΡΟΥΑΡ", 2), ("ΜΑΡΤ", 3), ("ΑΠΡΙΛ", 4), ("ΜΑΙ", 5),
    ("ΙΟΥΝ", 6), ("ΙΟΥΛ", 7), ("ΑΥΓΟΥΣΤ", 8), ("ΣΕΠΤΕΜΒΡ", 9), ("ΟΚΤΩΒΡ", 10),
    ("ΝΟΕΜΒΡ", 11), ("ΔΕΚΕΜΒΡ", 12),
)
_SKIP_TOC_RE = re.compile(
    r"(?:ΣΕΛΙΔΑ\s*Α|SELIDA|SAMPLE|Binder\d|Πρακτικά\s+της\s+Βουλής|Παρόντες|"
    r"appendixes|part\s*[12]|^«|Βουλευτική\s+Περίοδος|Ερώτηση\s+με\s+αρ|ΠΑΡΑΡΤΗΜΑ|^\d+\s*\(\d+\)\s*$)",
    re.I,
)


def parse_toc_date(title: str) -> str | None:
    """Parse a sitting ISO date from a parliament.cy consolidated PDF bookmark title."""
    s = title.replace("\u200e", "").replace("\u200f", "").strip()
    # Skip full-session range headers like "13.09.2019 - 31.07.2020" or "03.10.1996 - 31.07.1997"
    if len(re.findall(r"(?<!\d)\d{1,2}\.\d{1,2}\.(?:(?:19|20)\d{2}|\d{2})(?!\d)", s)) >= 2:
        return None
    # ISO YYYY-MM-DD (e.g. "praktiko2008-10-23")
    m_iso = re.search(r"(?<!\d)((?:19|20)\d{2})-(\d{2})-(\d{2})(?!\d)", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 1 <= d <= 31 and 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    # DD.MM.YYYY / DD.MM.YY / DD.0MM.YYYY / DD.MM-YYYY (reject 3-digit filing codes like 23.11.007)
    m = re.search(r"(?<!\d)(\d{1,2})[./](0?\d{1,2})[./-](\d{2}|\d{4})(?!\d)", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 1900 if y >= 50 else 2000
        if 1 <= d <= 31 and 1 <= mo <= 12 and 1960 <= y <= 2035:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    # Compact DDMMYYYY or DDMM.YYYY (e.g. "ΙΓ 01-05092013", "0707.2016")
    m2 = re.search(r"(?<!\d)(\d{2})(\d{2})\.?((?:19|20)\d{2})(?!\d)", s)
    if m2:
        d, mo, y = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        if 1 <= d <= 31 and 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    # Greek month name (e.g. "Έκτακτη συνεδρίαση 3ης Ιανουαρίου 2018", "3ης Οκτωβρίου 1996")
    up = strip_accents(s).upper()
    m3 = re.search(r"(\d{1,2})(?:ΗΣ|Η|ΟΥ|ΑΣ|Α)?\s+([Α-Ω]+)\s+((?:19|20)\d{2})", up)
    if m3:
        d, mon_s, y = int(m3.group(1)), m3.group(2), int(m3.group(3))
        for stem, mo in _GR_MONTH_STEMS:
            if mon_s.startswith(stem) and 1 <= d <= 31:
                return f"{y:04d}-{mo:02d}-{d:02d}"
    return None


def extract_volume_date_bounds(label: str) -> tuple[str | None, str | None]:
    """Extract `(min_iso, max_iso)` session date bounds from a volume label like `(03.10.1996 - 31.07.1997)`."""
    hits = re.findall(r"(\d{1,2})\.(\d{1,2})\.((?:19|20)\d{2})", label)
    if len(hits) >= 2:
        d1, m1, y1 = int(hits[0][0]), int(hits[0][1]), int(hits[0][2])
        d2, m2, y2 = int(hits[-1][0]), int(hits[-1][1]), int(hits[-1][2])
        return f"{y1:04d}-{m1:02d}-{d1:02d}", f"{y2:04d}-{m2:02d}-{d2:02d}"
    return None, None


def extract_consolidated_sittings(
    doc: pymupdf.Document,
    vol_min_date: str | None = None,
    vol_max_date: str | None = None,
) -> list[tuple[str, int, int, str]]:
    """Extract sorted `(title, start_0idx, end_0idx_excl, iso_date)` sitting spans from a consolidated PDF's TOC."""
    n_total = len(doc)
    raw_entries: list[tuple[int, str, str]] = []
    seen_start: set[int] = set()
    for _lvl, title_raw, pg_1 in doc.get_toc():
        if pg_1 < 1 or pg_1 > n_total:
            continue
        title = title_raw.replace("\u200e", "").replace("\u200f", "").strip()
        if _SKIP_TOC_RE.search(title):
            continue
        start_0 = pg_1 - 1
        if start_0 in seen_start:
            continue
        iso_date = parse_toc_date(title)
        out_of_bounds = bool(
            iso_date
            and vol_min_date
            and vol_max_date
            and (iso_date < vol_min_date or iso_date > vol_max_date)
        )
        if not iso_date or out_of_bounds:
            # Fallback/verify against the first 25 lines of the sitting start page (fixes bookmark typos like 17.12.2021 -> 17.12.2020)
            pg_head = normalize_greek_pdf_text("\n".join(doc[start_0].get_text("text").splitlines()[:25]))
            hdr_date = parse_toc_date(pg_head)
            if hdr_date:
                iso_date = hdr_date
        if not iso_date:
            continue
        seen_start.add(start_0)
        raw_entries.append((start_0, title, iso_date))
    raw_entries.sort(key=lambda x: x[0])
    out: list[tuple[str, int, int, str]] = []
    for i, (start_0, title, iso_date) in enumerate(raw_entries):
        end_0 = max(start_0 + 1, raw_entries[i + 1][0]) if (i + 1) < len(raw_entries) else n_total
        out.append((title, start_0, end_0, iso_date))
    return out


_FUZZY_OCR_MONTHS = (
    (r"ΙΑΝ|ΙΑΝΟ|ΙΑΜΟ", 1), (r"ΦΕΒ|ΦΕΒΡ", 2), (r"ΜΑΡΤ", 3), (r"ΑΠΡΙΛ|ΑΠΡ", 4),
    (r"ΜΑ['’΄\"\s]*[ΙΪΊΓ]?ΟΥ|ΜΑ[ΙΪΊ]", 5), (r"ΙΟΥΝ", 6), (r"ΙΟΥΛ|ΙΟΥΑ", 7), (r"ΑΥΓΟ|ΑΥΓ", 8),
    (r"ΣΕΠΤ", 9), (r"Ο[ΚΧΠ]Τ[ΩΟ]Β", 10), (r"ΝΟΕΜ", 11), (r"ΔΕΚΕΜ|ΛΕΚΕΜ", 12),
)


def _fix_ocr_years(s: str) -> str:
    return re.sub(r"[ΙΊlL|\[\]]\s*9([6-9]\d)", r"19\1", s)


def parse_ocr_sitting_date(head_ocr: str, head_emb: str, vmin: str | None, vmax: str | None) -> str | None:
    """Robustly parse sitting ISO date from OCR'd + embedded PDF headers within `[vmin, vmax]`."""
    ocr_fixed = _fix_ocr_years(head_ocr)
    emb_fixed = _fix_ocr_years(head_emb)
    ocr_top6 = "\n".join([l.strip() for l in ocr_fixed.splitlines() if l.strip()][:6])
    emb_top6 = "\n".join([l.strip() for l in emb_fixed.splitlines() if l.strip()][:6])
    for txt in (ocr_top6, emb_top6, ocr_fixed, emb_fixed):
        d = parse_toc_date(txt)
        if d and (not vmin or d >= vmin) and (not vmax or d <= vmax):
            return d
    if not (vmin and vmax):
        return None
    y_min, y_max = int(vmin[:4]), int(vmax[:4])
    for txt in (ocr_fixed, emb_fixed):
        for ln in txt.splitlines()[:18]:
            up = strip_accents(ln).upper()
            mo, m_pos = None, -1
            for pat, mnum in _FUZZY_OCR_MONTHS:
                mm = re.search(pat, up)
                if mm:
                    mo, m_pos = mnum, mm.start()
                    break
            if mo is None:
                continue
            left = up[max(0, m_pos - 16) : m_pos]
            left_d = (
                left.replace("Ί", "1").replace("Ι", "1").replace("L", "1").replace("|", "1")
                .replace("Τ", "7").replace("Θ", "9").replace("Δ", "5").replace("Ο", "0").replace("Β", "8")
            )
            md = re.search(r"(\d{1,2})\s*(?:ΗΣ|Η|ΑΣ|Α|ΟΥ)?\s*$", left_d) or re.search(r"(\d{1,2})", left_d)
            if not md:
                continue
            day = int(md.group(1))
            if not (1 <= day <= 31):
                continue
            m_yr = re.search(r"(19[6-9]\d)", up)
            yr = int(m_yr.group(1)) if m_yr else (y_min if mo >= 9 else y_max)
            cand = f"{yr:04d}-{mo:02d}-{day:02d}"
            if vmin <= cand <= vmax:
                return cand
    return None


def extract_ocr_volume_sittings(
    ocr_pages: list[str],
    doc: pymupdf.Document,
    vol_min_date: str | None = None,
    vol_max_date: str | None = None,
) -> list[tuple[str, int, int, str]]:
    """Split a scanned-with-Tesseract-OCR consolidated volume into sittings via top-of-page headers."""
    n_total = len(ocr_pages)
    # Pad bounds by ~15 days for safety
    vmin = vol_min_date[:8] + "01" if vol_min_date else None
    vmax = vol_max_date[:8] + "31" if vol_max_date else None
    raw: list[tuple[int, str | None]] = []
    for i, ptxt in enumerate(ocr_pages):
        if i == 0:
            continue
        top_lines = [l.strip() for l in ptxt.splitlines() if l.strip()][:10]
        if not top_lines:
            continue
        # Case A: Banner-style sitting headers (A_Z..A_I, B_A..B_F, KC:3..KC:7)
        is_page_num0 = bool(re.fullmatch(r"[\d\.\-\|]{2,6}", top_lines[0]) and int(re.sub(r"\D", "", top_lines[0]) or "0") >= 10)
        head_ocr = "\n".join(top_lines)
        up = strip_accents(head_ocr).upper()
        has_banner = ("ΠΡΑΚΤΙΚ" in up or "ΡΑΚΤΙΚ" in up) and any(
            k in up for k in ("ΣΥΝΟΔ", "ΣΥΝΟΛ", "ΣΥΝΟΑ", "ΒΟΥΛΕΥΤ", "ΑΝΤΙΠΡΟΣΩΠ")
        )
        has_start = bool(re.search(r"ΣΥ[ΝΜ]+Ε[ΔΛ]Ρ|ΣUΝΕ|ΩΡΑ\s*\.?\s*[^\n]{0,6}ΕΝΑΡ|ΕΝΑΡΞ[ΕΗ]", up))
        case_a = has_banner and has_start and not is_page_num0
        # Case B: Compact 1964-1966 Gazette-style headers (A_E, A_ST) where line 0 is a page number
        top6_raw = [strip_accents(l) for l in top_lines[:6]]
        has_syn_hdr = any(re.search(r"ΣΥ[ΝΜ]+Ε[ΔΛ]ΡΙΑΣ[ΙΊ1]?Σ?", l) for l in top6_raw)
        top6_up = "\n".join(l.upper() for l in top6_raw)
        has_ora_start = bool(re.search(r"ΩΡΑ\s*\.?\s*[^\n]{0,6}(?:ΕΝΑΡ|ΝΑΡΞ)", top6_up))
        case_b = has_syn_hdr and has_ora_start
        if case_a or case_b:
            head_emb = "\n".join(doc[i].get_text("text").splitlines()[:18]) if i < len(doc) else ""
            dt = parse_ocr_sitting_date(head_ocr, head_emb, vmin, vmax)
            raw.append((i, dt))
    # Fill any rare missing OCR date from preceding sitting date (+1 day fallback so chronology stays exact)
    out: list[tuple[str, int, int, str]] = []
    last_dt = vol_min_date or "1996-10-01"
    for idx, (start_0, dt) in enumerate(raw):
        iso_date = dt or last_dt
        last_dt = iso_date
        end_0 = max(start_0 + 1, raw[idx + 1][0]) if (idx + 1) < len(raw) else n_total
        out.append((f"OCR_SITTING_{idx + 1:02d}", start_0, end_0, iso_date))
    return out


def build_consolidated_period(
    vol_dir: Path,
    donem: int,
    out_dir: Path,
    translations_path: Path | None = None,
) -> dict:
    """Split & parse consolidated multi-sitting `parliament.cy` PDFs (TOC bookmarks or Tesseract OCR JSON) into JSONL."""
    out_dir.mkdir(parents=True, exist_ok=True)
    vols = json.loads((vol_dir / "manifest.json").read_text(encoding="utf-8"))
    trans_cache = load_cache(translations_path) if (translations_path and translations_path.exists()) else {}

    page_cache_dir = out_dir / "_pages_cache"
    page_cache_dir.mkdir(parents=True, exist_ok=True)

    extracted: list[tuple[dict, str, int, int, int, list[str], str]] = []  # (vol, iso_date, seq, start_p0, yy, pages, tsrc)
    roster_counts: Counter = Counter()
    party_votes: dict[str, Counter] = defaultdict(Counter)
    day_seq: dict[str, int] = defaultdict(int)

    for v in vols:
        pdf_path = Path(v["pdf_path"]) if v.get("pdf_path") else (vol_dir / f"{v['code']}.pdf")
        doc = pymupdf.open(pdf_path)
        n_total = len(doc)
        vmin, vmax = extract_volume_date_bounds(v.get("label", ""))

        ocr_pages: list[str] | None = None
        if v.get("ocr_json") and Path(v["ocr_json"]).exists():
            ocr_pages = json.loads(Path(v["ocr_json"]).read_text(encoding="utf-8"))["pages"]
            tsrc = "pdf_ocr_tesseract_ell"
            sittings_meta = extract_ocr_volume_sittings(ocr_pages, doc, vol_min_date=vmin, vol_max_date=vmax)
        else:
            # Sample evenly across the ENTIRE consolidated PDF + TOC start pages so mid-volume broken ToUnicode is never missed
            step = max(1, n_total // 40)
            probe_idx = set(range(0, n_total, step))
            for _lvl, _t, pg_1 in doc.get_toc():
                if 1 <= pg_1 <= n_total:
                    probe_idx.add(pg_1 - 1)
            tsrc = "pdf_digital"
            if any(needs_tounicode_repair(doc[i].get_text("text")) for i in sorted(probe_idx)):
                nfix = fix_broken_tounicode(doc)
                if nfix > 0:
                    raw_bytes = doc.tobytes()
                    doc.close()
                    doc = pymupdf.open("pdf", raw_bytes)
                    tsrc = "pdf_tounicode_repaired"
            sittings_meta = extract_consolidated_sittings(doc, vol_min_date=vmin, vol_max_date=vmax)

        for title_raw, start_0, end_0, iso_date in sittings_meta:
            day_seq[iso_date] += 1
            seq = day_seq[iso_date]
            cache_file = page_cache_dir / f"D{donem}_{iso_date}_{seq:02d}.json"
            use_cache = False
            if cache_file.exists():
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                # Invalidate stale cache if volume now needed ToUnicode repair or OCR source changed
                if not (tsrc == "pdf_tounicode_repaired" and cached.get("text_source") != "pdf_tounicode_repaired"):
                    if not (tsrc == "pdf_ocr_tesseract_ell" and cached.get("text_source") != "pdf_ocr_tesseract_ell"):
                        if not any("\u03a2" in p for p in cached["pages"][:3]):
                            pages = [normalize_greek_pdf_text(p) for p in cached["pages"]]
                            tsrc_use = cached["text_source"]
                            use_cache = True
            if not use_cache:
                if ocr_pages is not None:
                    pages = [normalize_greek_pdf_text(ocr_pages[p_i]) for p_i in range(start_0, end_0)]
                else:
                    pages = [normalize_greek_pdf_text(doc[p_i].get_text("text")) for p_i in range(start_0, end_0)]
                tsrc_use = tsrc
                cache_file.write_text(
                    json.dumps({"pages": pages, "text_source": tsrc_use}, ensure_ascii=False),
                    encoding="utf-8",
                )
            for pair, pty in harvest_attendance_with_parties(pages):
                roster_counts[pair] += 1
                if pty:
                    party_votes[pair][pty] += 1
            extracted.append((v, iso_date, seq, start_0, int(v["yy"]), pages, tsrc_use))
        doc.close()
        print(f"  [Consolidated {v['code']}] {len(sittings_meta)} sittings ({n_total} pages)", flush=True)

    valid_pairs = [pair for pair, cnt in roster_counts.most_common() if cnt >= 3]
    resolver = PeriodSpeakerResolver(donem, valid_pairs)

    # Map canonical name -> top party vote
    canon_party: dict[str, str] = {}
    for pair in valid_pairs:
        if party_votes.get(pair):
            canon_party[greek_fullname_to_turkish(pair)] = party_votes[pair].most_common(1)[0][0]
    if donem == 12:
        canon_party.setdefault("Annita Dimitriu", "DİSİ")

    docs: list[dict] = []
    speeches: list[dict] = []
    for v, iso_date, seq, start_0, yy, pages, tsrc_use in extracted:
        doc_row, sp_rows = parse_sitting(
            pages=pages,
            text_source=tsrc_use,
            donem=donem,
            iso_date=iso_date,
            seq_in_day=seq,
            file_title=f"{v['label']}.pdf",
            source_url=v["url"],
            resolver=resolver,
            trans_cache=trans_cache,
            page_offset=start_0,
            forced_yy=yy,
        )
        docs.append(doc_row)
        speeches.extend(sp_rows)

    for name, rows in (("documents", docs), ("speeches", speeches)):
        with (out_dir / f"{name}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    roster_export = {
        f"KC:{donem}": {
            "meclis": "KC",
            "donem": donem,
            "partial": True,
            "source": "https://www.parliament.cy",
            "members": [
                {"name": nm, "constituency": "", "party": canon_party.get(nm, ""), "note": ""}
                for nm in resolver.members_canon
            ],
        }
    }
    (out_dir / "rosters.json").write_text(json.dumps(roster_export, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "donem": donem,
        "documents": len(docs),
        "speeches": len(speeches),
        "translated_speeches": sum(1 for s in speeches if s.get("text_tr")),
        "min_date": min((d["tarih"] for d in docs if d.get("tarih")), default=None),
        "max_date": max((d["tarih"] for d in docs if d.get("tarih")), default=None),
        "roles": dict(Counter(s["speaker_role"] for s in speeches)),
        "methods": dict(Counter(s["canon_method"] for s in speeches)),
        "roster_count": len(resolver.members_canon),
        "roster_with_party": sum(1 for nm in resolver.members_canon if canon_party.get(nm)),
        "top_speakers": Counter(s["speaker_name"] for s in speeches).most_common(15),
        "top_unresolved_raw": Counter(s["speaker_name"] for s in speeches if s["canon_method"] == "cy_raw").most_common(20),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def build_modern_archive(
    modern_dir: Path,
    ocr_root: Path,
    out_dir: Path,
    translations_path: Path | None = None,
    merge_cy_build: Path | None = None,
) -> dict:
    """Extract & parse all 378 modern/1977-79 sittings, optionally merging 1960-64 `data/cy_build`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    idx_rows = [
        json.loads(ln)
        for ln in (modern_dir / "local_index.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    trans_cache = load_cache(translations_path) if (translations_path and translations_path.exists()) else {}

    # Pass 1: extract/load cached pages & harvest official attendance rosters per period
    page_cache_dir = out_dir / "_pages_cache"
    page_cache_dir.mkdir(parents=True, exist_ok=True)

    extracted: list[tuple[dict, int, int, list[str], str]] = []
    roster_counts: dict[int, Counter] = defaultdict(Counter)
    day_seq: dict[tuple[int, str], int] = defaultdict(int)

    for i, rec in enumerate(idx_rows, start=1):
        donem = determine_donem(rec["period"], rec["date"])
        day_seq[(donem, rec["date"])] += 1
        seq = day_seq[(donem, rec["date"])]
        pdf_path = modern_dir / rec["local"]
        cache_file = page_cache_dir / f"D{donem}_{rec['date']}_{seq:02d}.json"
        if cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            pages, tsrc = cached["pages"], cached["text_source"]
        else:
            pages, tsrc = extract_sitting_pages(pdf_path, ocr_root=ocr_root)
            if tsrc != "pdf_empty":
                cache_file.write_text(
                    json.dumps({"pages": pages, "text_source": tsrc}, ensure_ascii=False),
                    encoding="utf-8",
                )
        for pair in harvest_attendance_names(pages):
            roster_counts[donem][pair] += 1
        extracted.append((rec, donem, seq, pages, tsrc))
        if i % 50 == 0 or i == len(idx_rows):
            print(f"  [Pass 1/2] Extracted {i}/{len(idx_rows)} PDFs...", flush=True)

    # Keep pairs seen in >= 3 sittings (filters out 1-off OCR noise in 1977-79)
    resolvers: dict[int, PeriodSpeakerResolver] = {}
    rosters_export: dict[str, dict] = {}
    period_meta = {
        3: ("Γ΄ Dönem (1976–1981)", "1976–1981"),
        8: ("Η΄ Dönem (2001–2006)", "2001–2006"),
        10: ("Ι΄ Dönem (2011–2016)", "2011–2016"),
        11: ("ΙΑ΄ Dönem (2016–2021)", "2016–2021"),
    }
    for donem in (3, 8, 10, 11):
        min_freq = 4 if donem == 3 else 3
        valid_pairs = [pair for pair, cnt in roster_counts[donem].most_common() if cnt >= min_freq]
        resolvers[donem] = PeriodSpeakerResolver(donem, valid_pairs)
        lbl, yrs = period_meta[donem]
        rosters_export[f"KC:{donem}"] = {
            "label": f"Kıbrıs Cumhuriyeti Temsilciler Meclisi · {lbl}",
            "years": yrs,
            "partial": True,
            "members": [{"name": nm, "party": "", "constituency": ""} for nm in resolvers[donem].members_canon],
        }

    # Pass 2: parse all sittings with period-aware MP resolvers
    docs: list[dict] = []
    speeches: list[dict] = []
    for rec, donem, seq, pages, tsrc in extracted:
        doc_row, sp_rows = parse_sitting(
            pages=pages,
            text_source=tsrc,
            donem=donem,
            iso_date=rec["date"],
            seq_in_day=seq,
            file_title=rec["file"],
            source_url=rec["url"],
            resolver=resolvers[donem],
            trans_cache=trans_cache,
        )
        docs.append(doc_row)
        speeches.extend(sp_rows)

    # Optionally prepend 1960-64 `data/cy_build` rows so a single `--add-dir` updates all KC terms together
    if merge_cy_build and (merge_cy_build / "documents.jsonl").exists():
        base_docs = [json.loads(x) for x in (merge_cy_build / "documents.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        base_sp = [json.loads(x) for x in (merge_cy_build / "speeches.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        docs = base_docs + docs
        speeches = base_sp + speeches

    for name, rows in (("documents", docs), ("speeches", speeches)):
        with (out_dir / f"{name}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    (out_dir / "rosters.json").write_text(json.dumps(rosters_export, ensure_ascii=False, indent=2), encoding="utf-8")

    by_donem_docs = Counter(d["donem"] for d in docs)
    by_donem_sp = Counter(s["donem"] for s in speeches)
    by_donem_tr = Counter(s["donem"] for s in speeches if s.get("text_tr"))
    by_role = Counter(s["speaker_role"] for s in speeches if s["donem"] is not None)
    by_method = Counter(s["canon_method"] for s in speeches if s["donem"] is not None)
    unresolved = Counter(s["speaker_name"] for s in speeches if s["canon_method"] == "cy_raw").most_common(30)

    summary = {
        "documents": len(docs),
        "speeches": len(speeches),
        "translated_speeches": sum(1 for s in speeches if s.get("text_tr")),
        "docs_by_donem": {str(k): v for k, v in sorted(by_donem_docs.items(), key=lambda x: (x[0] or 0))},
        "speeches_by_donem": {str(k): v for k, v in sorted(by_donem_sp.items(), key=lambda x: (x[0] or 0))},
        "translated_by_donem": {str(k): v for k, v in sorted(by_donem_tr.items(), key=lambda x: (x[0] or 0))},
        "modern_roles": dict(by_role),
        "modern_methods": dict(by_method),
        "roster_counts": {k: len(v["members"]) for k, v in rosters_export.items()},
        "top_unresolved_raw": unresolved,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modern-dir", default="data/cy_raw/modern")
    ap.add_argument("--consolidated-dir", default="", help="Optional consolidated-volume folder with manifest.json")
    ap.add_argument("--donem", type=int, default=12, help="Donem number when using --consolidated-dir")
    ap.add_argument("--ocr-root", default="data/cy_pages/modern_1977_79")
    ap.add_argument("--out", default="data/cy_modern_build")
    ap.add_argument("--translations", default="data/cy_translations/cache.jsonl")
    ap.add_argument("--merge-cy-build", default="", help="Optional path to 1960-64 data/cy_build to merge")
    args = ap.parse_args()

    if args.consolidated_dir:
        summary = build_consolidated_period(
            vol_dir=Path(args.consolidated_dir),
            donem=args.donem,
            out_dir=Path(args.out),
            translations_path=Path(args.translations) if args.translations else None,
        )
    else:
        summary = build_modern_archive(
            modern_dir=Path(args.modern_dir),
            ocr_root=Path(args.ocr_root),
            out_dir=Path(args.out),
            translations_path=Path(args.translations) if args.translations else None,
            merge_cy_build=Path(args.merge_cy_build) if args.merge_cy_build else None,
        )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
