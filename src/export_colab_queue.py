"""Export uncached Greek speech chunks into a compact `.jsonl.gz` queue for Colab Pro / Kaggle GPU translation."""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from cy_translate import _PRIORITY_KW_RE, chunk_hash, has_greek, load_cache, split_greek_chunks


def build_queue(
    speeches_paths: list[Path],
    cache_path: Path,
    out_path: Path,
    priority_first: bool = False,
) -> tuple[int, int]:
    """Collect unique uncached Greek chunks across `speeches_paths` and write `{"h", "text"}` JSONL(.gz)."""
    cache = load_cache(cache_path)
    records: list[dict] = []
    for sp_path in speeches_paths:
        for ln in sp_path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                records.append(json.loads(ln))

    if priority_first:
        def _prio_key(rec: dict) -> int:
            role = rec.get("speaker_role") or ""
            txt = rec.get("text") or ""
            is_kw = bool(_PRIORITY_KW_RE.search(txt))
            if is_kw and role == "milletvekili_bakan":
                return 0
            if is_kw and role != "metin":
                return 1
            if role == "milletvekili_bakan":
                return 2
            if is_kw:
                return 3
            if role in ("baskan", "gecici_baskan", "katip"):
                return 4
            return 5

        records.sort(key=_prio_key)

    seen: set[str] = set()
    items: list[tuple[str, str]] = []
    for rec in records:
        txt = rec.get("text") or ""
        if not has_greek(txt):
            continue
        for ch in split_greek_chunks(txt):
            if not has_greek(ch):
                continue
            h = chunk_hash(ch)
            if h not in cache and h not in seen:
                seen.add(h)
                items.append((h, ch))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if out_path.suffix == ".gz" else open
    with opener(out_path, "wt", encoding="utf-8") as fh:
        for h, ch in items:
            fh.write(json.dumps({"h": h, "text": ch}, ensure_ascii=False) + "\n")

    return len(cache), len(items)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--speeches", nargs="+", required=True, help="One or more speeches.jsonl files")
    ap.add_argument("--cache", default="data/cy_translations/cache.jsonl")
    ap.add_argument("--out", default="data/colab_queue.jsonl.gz")
    ap.add_argument("--priority-first", action="store_true")
    args = ap.parse_args()

    out_path = Path(args.out)
    cached_n, todo_n = build_queue(
        speeches_paths=[Path(p) for p in args.speeches],
        cache_path=Path(args.cache),
        out_path=out_path,
        priority_first=args.priority_first,
    )
    mb = out_path.stat().st_size / (1024 * 1024)
    print(f"Exported {todo_n:,} unique uncached chunks (cache={cached_n:,}) -> {out_path} ({mb:.2f} MB)")


if __name__ == "__main__":
    main()
