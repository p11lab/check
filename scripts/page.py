"""Make the summary of a run from the files of pkcs11-check.

What cannot be shown here keeps the summary that pkcs11-check made.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Python runs with -I, so it does not look in the folder of this file.
sys.path.insert(0, str(Path(__file__).parent))

from shared import read  # noqa: E402


def reports(downloads, lines):
    """The folder of each build. An ID that two reports have belongs to none of them."""
    folders = [Path(line.strip()) for line in lines.splitlines() if line.strip()]
    if downloads:
        folders += [Path(downloads), *sorted(Path(downloads).glob("*/"))]
    found = {}
    for folder in folders:
        name = (read(folder / "ci.json").get("facts") or {}).get("variant_id")
        if name:
            found[name] = None if name in found else folder
    return {name: folder for name, folder in found.items() if folder}


def several(found, folders, whole, only):
    from builds import Page

    try:
        expected = json.loads(os.environ.get("P11LAB_EXPECTED") or "[]")
    except ValueError:
        expected = []
    names = [str(one) for one in expected] if isinstance(expected, list) else []
    return Page(found, folders, names, whole, only).text()


def single(found, folder, folders, whole, only):
    """A comparison of one report has its results in the folder of that report."""
    if not (folder / "results.json").is_file() and len(folders) == 1:
        folder = next(iter(folders.values()))
    try:
        from single import page_of
    except ImportError as exc:
        print(f"This version of pkcs11-check keeps its own page ({exc}).")
        return None
    older = {}
    for kind in ("baseline", "since"):
        given, place = found.get(kind) or {}, os.environ.get(f"P11LAB_{kind.upper()}_DIR")
        if given.get("status") == "compared" and place and Path(place).is_dir():
            older.setdefault(given.get("name") or kind, Path(place))
    return page_of(found, folder, older, whole, only)


def main():
    folder = Path(os.environ["P11LAB_REPORT_DIR"])
    found = read(folder / "ci.json")
    folders = reports(os.environ.get("P11LAB_DOWNLOADS"), os.environ.get("P11LAB_REPORTS", ""))
    whole = os.environ.get("P11LAB_SUMMARY") == "full"
    only = os.environ.get("P11LAB_REPORT_ONLY") == "true"
    if found.get("builds"):
        text = several(found, folders, whole, only)
    else:
        text = single(found, folder, folders, whole, only)
    if text:
        (folder / "summary.md").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
