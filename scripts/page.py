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

from builds import Page  # noqa: E402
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


def main():
    folder = Path(os.environ["P11LAB_REPORT_DIR"])
    found = read(folder / "ci.json")
    if not found.get("builds"):
        return
    try:
        expected = json.loads(os.environ.get("P11LAB_EXPECTED") or "[]")
    except ValueError:
        expected = []
    names = [str(one) for one in expected] if isinstance(expected, list) else []
    folders = reports(os.environ.get("P11LAB_DOWNLOADS"), os.environ.get("P11LAB_REPORTS", ""))
    page = Page(
        found,
        folders,
        names,
        os.environ.get("P11LAB_SUMMARY") == "full",
        os.environ.get("P11LAB_REPORT_ONLY") == "true",
    )
    (folder / "summary.md").write_text(page.text(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
