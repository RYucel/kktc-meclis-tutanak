"""Unit tests for Turkish translation validation (`detect_translation_defect` / `is_valid_turkish_translation`)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cy_translate import detect_translation_defect, is_valid_turkish_translation  # noqa: E402

SAMPLE_GREEK = (
    "Κυρία Πρόεδρε, εντός της Ζώνης του Σένγκεν υπάρχουν είκοσι έξι χώρες, "
    "είκοσι δύο κράτη μέλη της Ευρωπαϊκής Ένωσης και τέσσερις από τον Ευρωπαϊκό Οικονομικό Χώρο."
)


def test_rejects_plain_greeklish_regression():
    tr = (
        "Kyria Proedre, sti Zoni tou Sengen, pou, os gnorizete auti ti stigmi, einai eikosi eksi chores, "
        "eikosi dyo krati meli tis Evropaikis Enosis ki tessaris apo ton Evropaiko Oikonomiko Choro."
    )
    assert detect_translation_defect(SAMPLE_GREEK, tr) in ("greeklish", "para_greeklish")
    assert not is_valid_turkish_translation(SAMPLE_GREEK, tr)


def test_rejects_macron_romanized_greeklish():
    tr = (
        "Entime kyrie Proedre, entima melē tēs Boulēs. Prin ē archesō tēn anagnōsin tēs koinēs ektheseōs "
        "tēs Nomikēs Epitropēs kai tēs Epitropēs epi tōn Dēmosiokonomikōn."
    )
    assert detect_translation_defect(SAMPLE_GREEK, tr) in ("greeklish_accented", "greeklish")
    assert not is_valid_turkish_translation(SAMPLE_GREEK, tr)


def test_rejects_acute_accented_greeklish():
    tr = (
        "Kýrie Prédre, dileádi na ypothíso óti to gegónos óti eksakolíi to Panepistímio Kiprou na paravái "
        "ti sýntagma íne elleípsis tis kyvernisis kai tis voulis."
    )
    assert detect_translation_defect(SAMPLE_GREEK, tr) is not None
    assert not is_valid_turkish_translation(SAMPLE_GREEK, tr)


def test_rejects_mixed_turkish_and_greeklish_paragraph():
    tr = (
        "Sayın Başkan, sayın hanımlar ve beyler, 2003 devlet bütçesi ve Annan Planı hakkında görüşlerimi sunuyorum.\n\n"
        "Pardir olopu, den mpori na apodothun efthines stin kyvernisi gia tis epiptosis kai, epomenos, "
        "tin ikinotitas tis na antimetopisi ton antagwnismo tis Evropaikis Enosis kai tou laou."
    )
    assert detect_translation_defect(SAMPLE_GREEK, tr) in ("para_greeklish", "greeklish")
    assert not is_valid_turkish_translation(SAMPLE_GREEK, tr)


def test_rejects_english_translation_of_greek():
    tr = (
        "Mr. President, dear colleagues, the subject we are discussing is the granting by the Licensing "
        "Authority of temporary permits for the operation of private schools and we should have a vote."
    )
    assert detect_translation_defect(SAMPLE_GREEK, tr) == "english"
    assert not is_valid_turkish_translation(SAMPLE_GREEK, tr)


def test_accepts_valid_turkish_with_loanwords_and_ton():
    tr = (
        "Sayın Başkan, Schengen Bölgesi içinde bildiğiniz üzere yirmi altı ülke vardır; bunların yirmi ikisi "
        "Avrupa Birliği üyesidir ve dördü Avrupa Ekonomik Alanı içerisindedir. Geçen yıl Limasol limanından "
        "beş bin ton yük taşındı. Tarihsel belgelerde Enosis sloganı da anılmaktadır; Sayın René ve José ile "
        "yapılan toplantıda bu konu kapsamlı şekilde ele alınmıştır."
    )
    assert detect_translation_defect(SAMPLE_GREEK, tr) is None
    assert is_valid_turkish_translation(SAMPLE_GREEK, tr)


def test_allows_non_greek_turkish_source_passthrough():
    src = "Sayın Başkan, bu yasa tasarısı hakkında söz almış bulunuyorum."
    assert is_valid_turkish_translation(src, src)
