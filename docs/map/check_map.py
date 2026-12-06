"""Check that the project map (docs/map/map.js) is consistent and covers the code.

Run from the repository root: `python docs/map/check_map.py`. Exit code 1 lists every problem.
Standard library only, so it runs in any stack's CI.
"""

import fnmatch
import json
import re
from pathlib import Path
from typing import Any

MAP_FILE = Path("docs/map/map.js")
ADR_DIR = Path("docs/adr")
STATUSES = {"done", "doing", "todo", "error", "planned"}
BLOCK_STATUSES = {"done", "doing", "todo"}
MAX_BLOCKS = 7
NOT_BUILT = {"todo", "planned"}  # files may not exist yet: the map is drawn before the code
COMPONENT_FIELDS = ("id", "title", "tech", "status", "summary", "what", "why", "how")
LIST_FIELDS = ("adrs", "issues", "files")
ADR_FIELDS = ("file", "title", "decision", "why")


def load_map(path: Path) -> dict[str, Any]:  # Any: JSON document
    text = path.read_text(encoding="utf-8").strip()
    match = re.fullmatch(r"window\.PROJECT_MAP\s*=\s*(\{.*\})\s*;?", text, re.DOTALL)
    if match is None:
        raise ValueError(f"{path} must be `window.PROJECT_MAP = {{...}};` with JSON inside")
    data: dict[str, Any] = json.loads(match.group(1))  # Any: JSON document
    return data


def covered(file: str, paths: list[str]) -> bool:
    return any(file == p or (p.endswith("/") and file.startswith(p)) for p in paths)


def check(data: dict[str, Any], root: Path) -> list[str]:  # Any: JSON document
    errors: list[str] = []
    phases = {p["id"] for p in data["phases"]}
    layers = [*data["layers"], data["foundation"]]
    components = [c for layer in layers for c in layer["components"]]
    ids = [c["id"] for c in components]
    errors += [f"duplicate component id: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    adrs = data.get("adrs", {})

    for layer in data["layers"]:
        if layer["phase"] not in phases:
            errors.append(f"layer {layer['id']}: unknown phase {layer['phase']}")
    for c in components:
        name = f"component {c.get('id')}"
        errors += [f"{name}: missing {f}" for f in COMPONENT_FIELDS if not c.get(f)]
        if c.get("status") not in STATUSES:
            errors.append(f"{name}: invalid status {c.get('status')}")
        for f in LIST_FIELDS:
            if not isinstance(c.get(f), list):
                errors.append(f"{name}: {f} must be a list")
        errors += [f"{name}: unknown ADR {a}" for a in c.get("adrs") or [] if a not in adrs]
        if c.get("status") not in NOT_BUILT:
            files = c.get("files") or []
            errors += [f"{name}: missing path {p}" for p in files if not (root / p).exists()]
        if "blocks" in c:
            blocks = c["blocks"]
            if not isinstance(blocks, list) or not (1 <= len(blocks) <= MAX_BLOCKS):
                errors.append(f"{name}: blocks must be a list of 1..{MAX_BLOCKS} items")
            else:
                for idx, b in enumerate(blocks):
                    bname = f"{name} block[{idx}]"
                    if not isinstance(b, dict):
                        errors.append(f"{bname}: must be an object")
                        continue
                    if not isinstance(b.get("title"), str) or not b["title"].strip():
                        errors.append(f"{bname}: missing title")
                    if b.get("status") not in BLOCK_STATUSES:
                        errors.append(f"{bname}: invalid status {b.get('status')}")
                    if "issue" in b and (
                        isinstance(b["issue"], bool)
                        or not isinstance(b["issue"], int)
                        or b["issue"] <= 0
                    ):
                        errors.append(f"{bname}: issue must be a positive integer")

    known = set(ids)
    refs = [(k["from"], "link") for k in data["links"]] + [(k["to"], "link") for k in data["links"]]
    refs += [(s["at"], f"flow {f['id']}") for f in data.get("flows", []) for s in f["steps"]]
    errors += [f"{where}: unknown component {ref}" for ref, where in refs if ref not in known]

    for number, adr in adrs.items():
        errors += [f"ADR {number}: missing {f}" for f in ADR_FIELDS if not adr.get(f)]
        if adr.get("file") and not (root / ADR_DIR / adr["file"]).exists():
            errors.append(f"ADR {number}: missing file {adr['file']}")
    if (root / ADR_DIR).is_dir():
        for file in sorted((root / ADR_DIR).glob("[0-9][0-9][0-9][0-9]-*.md")):
            number = file.name[:4]
            if number != "0000" and number not in adrs:
                errors.append(f"ADR {number} is not in the map (adrs)")

    for doc in data.get("docs", []):
        if doc.get("kind") != "adrs" and not isinstance(doc.get("sections"), list):
            errors.append(f"doc {doc.get('id')}: sections must be a list")
        if not (root / doc["source"]).exists():
            errors.append(f"doc {doc['id']}: missing source {doc['source']}")

    paths = [p for c in components for p in c.get("files") or []]
    rules = data.get("coverage", {})
    for pattern in rules.get("include", []):
        for file in sorted(root.glob(pattern)):
            rel = file.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, ex) for ex in rules.get("exclude", [])):
                continue
            if file.is_file() and not covered(rel, paths):
                errors.append(f"not in the map: {rel} (add it to a component's files)")
    return errors


def main() -> int:
    errors = check(load_map(MAP_FILE), Path("."))
    for error in errors:
        print(f"map: {error}")
    print("map: ok" if not errors else f"map: {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
