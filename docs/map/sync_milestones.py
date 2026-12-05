"""Refresh the milestone counts saved in docs/map/map.js from GitHub, using the `gh` CLI.

Run from the repository root: `python docs/map/sync_milestones.py`. The viewer reads the
counts live from GitHub when it can (public repo); the saved values are its fallback, for a
private repo or offline use. Run this when a milestone closes.
"""

import json
import re
import subprocess
from pathlib import Path
from typing import Any

MAP_FILE = Path("docs/map/map.js")
PREFIX = "window.PROJECT_MAP = "


def match(
    milestone: dict[str, Any], github: list[dict[str, Any]]
) -> dict[str, Any] | None:  # Any: JSON
    wanted = f"{milestone['id']} {milestone['title']}"
    for item in github:
        if item["title"] == wanted or item["title"].startswith(f"{milestone['id']} "):
            return item
    return None


def sync(data: dict[str, Any], github: list[dict[str, Any]]) -> list[str]:  # Any: JSON
    changes: list[str] = []
    for milestone in data["milestones"]:
        item = match(milestone, github)
        if item is None:
            changes.append(f"{milestone['id']}: not found on GitHub (kept)")
            continue
        closed, total = item["closed_issues"], item["closed_issues"] + item["open_issues"]
        if (milestone["closed"], milestone["total"]) != (closed, total):
            changes.append(
                f"{milestone['id']}: {milestone['closed']}/{milestone['total']} -> {closed}/{total}"
            )
            milestone["closed"], milestone["total"] = closed, total
    return changes


def main() -> int:
    text = MAP_FILE.read_text(encoding="utf-8")
    found = re.fullmatch(r"window\.PROJECT_MAP\s*=\s*(\{.*\})\s*;?\s*", text, re.DOTALL)
    if found is None:
        print(f"{MAP_FILE} must be `{PREFIX}{{...}};` with JSON inside")
        return 1
    data: dict[str, Any] = json.loads(found.group(1))  # Any: JSON document
    repo = re.search(r"github\.com/([^/]+/[^/#?]+)", data["repo"])
    if repo is None:
        print("map repo is not a GitHub URL")
        return 1
    output = subprocess.run(
        ["gh", "api", f"repos/{repo.group(1)}/milestones?state=all&per_page=100"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    changes = sync(data, json.loads(output))
    MAP_FILE.write_text(
        PREFIX + json.dumps(data, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
        newline="\n",
    )
    print("\n".join(changes) or "milestones already in sync")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
