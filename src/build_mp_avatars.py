"""Extract & optimize official MP portrait avatars from cm.gov.ct.tr Word (.docx / .doc) bios.

Reads canonical MP entries from space_static/mp_bios.json, extracts embedded portrait images
from their official cm.gov.ct.tr .docx (word/media/*) and OLE2 .doc binaries, applies a
top-biased square portrait crop, compresses to 160x160 WebP under space_static/avatars/<slug>.webp,
and records `"img": "avatars/<slug>.webp"` in space_static/mp_bios.json.
"""

from __future__ import annotations

import concurrent.futures
import io
import json
import re
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageOps

SRC_DIR = Path(__file__).resolve().parent
ROOT = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from build_mp_bios import fetch_bytes  # noqa: E402

BIOS_PATH = ROOT / "space_static" / "mp_bios.json"
AVATARS_DIR = ROOT / "space_static" / "avatars"

_TR_SLUG = str.maketrans(
    {
        "Ç": "c", "ç": "c", "Ğ": "g", "ğ": "g", "İ": "i", "I": "i", "ı": "i",
        "Ö": "o", "ö": "o", "Ş": "s", "ş": "s", "Ü": "u", "ü": "u",
        "Â": "a", "â": "a", "Î": "i", "î": "i", "Û": "u", "û": "u",
    }
)


def slugify_tr(name: str) -> str:
    s = str(name or "").translate(_TR_SLUG).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _decode_candidate(blob: bytes) -> Image.Image | None:
    if len(blob) < 1500:
        return None
    try:
        im = Image.open(io.BytesIO(blob))
        im.load()
        im = ImageOps.exif_transpose(im)
        w, h = im.size
        if min(w, h) < 60:
            return None
        ratio = w / float(h)
        # Reject extreme banners/dividers; keep portrait & near-square photos
        if ratio < 0.42 or ratio > 2.2:
            return None
        return im.convert("RGB")
    except Exception:
        return None


def _carve_ole_images(raw: bytes) -> list[bytes]:
    blobs: list[bytes] = []
    # Carve PNGs (\x89PNG\r\n\x1a\n ... IEND + 4-byte CRC)
    pos = 0
    png_sig = b"\x89PNG\r\n\x1a\n"
    while True:
        start = raw.find(png_sig, pos)
        if start == -1:
            break
        end_marker = raw.find(b"IEND", start + 8)
        if end_marker == -1:
            break
        end = end_marker + 8
        blobs.append(raw[start:end])
        pos = end

    # Carve JPEGs (\xff\xd8\xff ... \xff\xd9)
    pos = 0
    jpg_sig = b"\xff\xd8\xff"
    while True:
        start = raw.find(jpg_sig, pos)
        if start == -1:
            break
        # Find next EOI after at least 1KB; try up to 400KB window
        end = raw.find(b"\xff\xd9", start + 512, min(len(raw), start + 600_000))
        if end == -1:
            pos = start + 3
            continue
        blobs.append(raw[start : end + 2])
        pos = end + 2

    return blobs


def extract_best_portrait(raw: bytes) -> Image.Image | None:
    """Extract the largest valid portrait image from a .docx ZIP or OLE2 .doc binary."""
    candidates: list[Image.Image] = []

    if raw[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                for info in zf.infolist():
                    if not info.filename.startswith("word/media/"):
                        continue
                    im = _decode_candidate(zf.read(info.filename))
                    if im is not None:
                        candidates.append(im)
        except Exception:
            pass
    else:
        for blob in _carve_ole_images(raw):
            im = _decode_candidate(blob)
            if im is not None:
                candidates.append(im)

    if not candidates:
        return None
    # Prefer the largest resolution portrait
    candidates.sort(key=lambda im: im.size[0] * im.size[1], reverse=True)
    return candidates[0]


def save_portrait_webp(im: Image.Image, out_path: Path, size: int = 160) -> int:
    """Top-biased square portrait crop + Lanczos resize -> crisp small WebP."""
    w, h = im.size
    side = min(w, h)
    left = (w - side) // 2
    # Keep head/face framed cleanly on vertical portraits (15% from top instead of 50% center)
    top = int((h - side) * 0.15) if h > w else 0
    cropped = im.crop((left, top, left + side, top + side))
    resized = cropped.resize((size, size), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    resized.save(out_path, format="WEBP", quality=82, method=6)
    return out_path.stat().st_size


def main() -> None:
    payload = json.loads(BIOS_PATH.read_text(encoding="utf-8"))
    bios: dict[str, dict] = payload.get("bios", {})
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)

    tasks = [(name, entry["url"]) for name, entry in bios.items() if entry.get("url")]
    print(f"Scanning {len(tasks)} official cm.gov.ct.tr bio documents for MP portraits...")

    def _worker(item: tuple[str, str]):
        name, url = item
        slug = slugify_tr(name)
        out_path = AVATARS_DIR / f"{slug}.webp"
        try:
            raw = fetch_bytes(url, timeout=25)
            im = extract_best_portrait(raw)
            if im is None:
                return name, None, 0, None
            nbytes = save_portrait_webp(im, out_path, size=160)
            return name, f"avatars/{slug}.webp", nbytes, None
        except Exception as exc:
            return name, None, 0, str(exc)

    found = 0
    total_bytes = 0
    errors = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        for name, rel, nbytes, err in ex.map(_worker, tasks):
            if rel:
                bios[name]["img"] = rel
                found += 1
                total_bytes += nbytes
            elif err:
                errors += 1

    payload["avatar_count"] = found
    BIOS_PATH.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"Extracted {found}/{len(tasks)} official MP portraits "
        f"({total_bytes / 1024:.1f} KB total WebP, avg {total_bytes / max(1, found) / 1024:.1f} KB, errors={errors})"
    )


if __name__ == "__main__":
    main()
