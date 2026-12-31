#!/usr/bin/env python3
"""Derive the Form 59 fixtures for the 10-column layout from the 2026-12-31 captures.

Run from the repo root, with the captures somewhere gitignored::

    uv run python tests/services/sec/derive_r59_layout_2026_12_fixtures.py tmp/r59-layout-2026-12

The SEC changed the listing between 2026-10-07 and 2026-12-29: a tenth column, 3 dp prices on rows
that link a report, and an empty symbol for a merged-away company. Each source's sha256 is checked
against ``SOURCES`` before anything is written. Modes, as in ``derive_r59_fixtures.py``:

* **panel** / **verbatim**: a byte range of the response, or all of it.
* **assembled**: NOT a server response. The source page's own panel, with only the selected
  ``<tr>`` rows kept (each byte-for-byte what the server sent) and the stated count set to match.

Rerunning must produce a zero git diff.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from derive_r59_fixtures import ASSEMBLED, DEST, panel  # noqa: E402

BASE = "https://market.sec.or.th/public/idisc"
# file -> (sha256, the GET it answers)
SOURCES = {
    "th_txn_20260901_20260930.html": (
        "0645f6c3fa92886a82f8e295610bafa0e50526cbda1f7cbaa5f57bbcde441fe4",
        f"{BASE}/th/ViewMore/r59-2?DateType=1&DateFrom=20260901&DateTo=20260930",
    ),
    "en_20261220_20261229.html": (
        "02cf4856cd1d36db74b5d2472a4926cbb7250ab518c7fb327bdfeb480bfd4b8d",
        f"{BASE}/en/ViewMore/r59-2?DateType=2&DateFrom=20261220&DateTo=20261229",
    ),
    "th_txn_20180618.html": (
        "fb31bc6dd5a047e7deed0a99712a173cc75565304a80243fb9d0fb2a18327f11",
        f"{BASE}/th/ViewMore/r59-2?DateType=1&DateFrom=20180618&DateTo=20180618",
    ),
    "th_empty_20261231.html": (
        "8bde7b4b60809cd76618049a720edf0b3d64f797d3e11190711152192da9d063",
        f"{BASE}/th/ViewMore/r59-2?DateType=2&DateFrom=20270301&DateTo=20270301",
    ),
}
# The 28 September pairs again, by the same transIds: their detail reports are already fixtures.
SEP_PAIRS = next(selectors for name, _, selectors, _ in ASSEMBLED if name == "th_sep_pairs.html")
EN_ROWS = 12  # the first rows of the English page, plus every revoked one


def rows_of(html: str) -> list[str]:
    return [r for r in re.findall(r"<tr>.*?</tr>", html, re.DOTALL) if "<td" in r]


def assemble(html: str, keep: list[str]) -> str:
    """``html`` with only the ``keep`` rows, and its stated count set to their number."""
    rows = rows_of(html)
    start, end = html.index(rows[0]), html.index(rows[-1]) + len(rows[-1])
    page = html[:start] + "".join(keep) + html[end:]
    page, n = re.subn(rf"\b{len(rows):,}\b(?= (?:รายการ|record))", str(len(keep)), page)
    if n != 1:
        raise SystemExit(f"stated count {len(rows)} found {n} times, expected once")
    return page


def main(argv: list[str]) -> int:
    source_dir = Path(argv[1] if len(argv) > 1 else "tmp/r59-layout-2026-12")
    pages: dict[str, str] = {}
    for name, (sha, _) in SOURCES.items():
        raw = (source_dir / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise SystemExit(f"{name}: sha256 does not match SOURCES")
        pages[name] = raw.decode("utf-8")

    sep = panel(pages["th_txn_20260901_20260930.html"], "sep")
    by_tid = {m.group(1): r for r in rows_of(sep) if (m := re.search(r"transId=([\d_]+)&", r))}
    # CREDIT's October rows of the pairs fall outside a September window; the rest are all there.
    pairs = [by_tid[t] for t in SEP_PAIRS if t in by_tid]
    en = panel(pages["en_20261220_20261229.html"], "en")
    en_rows = rows_of(en)
    picked = en_rows[:EN_ROWS] + [r for r in en_rows[EN_ROWS:] if "line-through" in r]

    out = [
        ("th_txn_20260901_20260930.html", "th_10col_sep_pairs.html", assemble(sep, pairs),
         f"assembled ({len(pairs)} rows)"),
        ("en_20261220_20261229.html", "en_10col_202612.html", assemble(en, picked),
         f"assembled ({len(picked)} rows)"),
        ("th_txn_20180618.html", "th_10col_txn_20180618.html",
         panel(pages["th_txn_20180618.html"], "old"), "panel"),
        ("th_empty_20261231.html", "th_10col_empty.html", pages["th_empty_20261231.html"],
         "verbatim"),
    ]  # fmt: skip
    print("| Source | Source sha256 | Derived (`r59/`) | Derived sha256 | Bytes | Mode |")
    print("|---|---|---|---|---|---|")
    for source, name, text, mode in out:
        data = text.encode("utf-8")
        (DEST / name).write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        sha = SOURCES[source][0]
        print(f"| `{source}` | `{sha}` | `{name}` | `{digest}` | {len(data):,} | {mode} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
