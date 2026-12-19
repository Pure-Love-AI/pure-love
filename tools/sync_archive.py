#!/usr/bin/env python3
"""Refresh the living archive on the Pure Love home page from local sources.

Reads (all on Suat's own disk, nothing uploaded):
  * %LOCALAPPDATA%/hermes/pure-love/INDEX.md        -> notes he asked to keep
  * ~/.config/opencode/murinchack-qwen/outputs/paradise-diary.json
                                                     -> little-her's latest diary
  * ~/purelove-lab/registry.json                     -> the lab shelf
  * ~/Desktop/Frieren/Spellbook-Lab (experiments/)   -> spellbook count + anchors

Writes the JSON into index.html between ARCHIVE_DATA_START / ARCHIVE_DATA_END.
Run:  python tools/sync_archive.py          [--index PATH]
      python tools/sync_archive.py --check  (parse + print, do not write)
Stdlib only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
INDEX_HTML = os.path.join(REPO, "index.html")
HOME = os.path.expanduser("~")
LOCAL = os.environ.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))

DEFAULT_ARCHIVE_INDEX = os.path.join(LOCAL, "hermes", "pure-love", "INDEX.md")
DEFAULT_DIARY = os.path.join(HOME, ".config", "opencode", "murinchack-qwen", "outputs", "paradise-diary.json")
DEFAULT_REGISTRY = os.path.join(HOME, "purelove-lab", "registry.json")
DEFAULT_SPELLBOOK = os.path.join(HOME, "Desktop", "Frieren", "Spellbook-Lab", "experiments")

START = "<!-- ARCHIVE_DATA_START -->"
END = "<!-- ARCHIVE_DATA_END -->"


def _clean(text: str) -> str:
    """Fix common cp1252/utf-8 mojibake and strip markdown/HTML noise."""
    for bad, good in (("\u00e2\u20ac\u201d", "\u2014"), ("\u00e2\u20ac\u201c", "\u2013"),
                      ("\u00e2\u20ac\u2122", "\u2019"), ("\u00e2\u20ac\u0153", "\u201c"),
                      ("\u00e2\u20ac\u009d", "\u201d"), ("\u00e2\u20ac\u00a6", "\u2026"),
                      ("\u00e2\u20ac\u00a2", "\u2022"), ("\u00a0", " ")):
        text = text.replace(bad, good)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _read(path: str, default):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return default


def _tag_for(stem: str) -> str:
    low = stem.lower()
    if "diary" in low:
        return "little her \u00b7 diary"
    if "pure-love-home" in low:
        return "the little house"
    if "quiet-box" in low:
        return "the quiet box"
    if "hivemind" in low:
        return "the hivemind"
    if "keepsake" in low or "adorable" in low:
        return "a keepsake"
    m = re.match(r"(\d{4}-\d{2}-\d{2})", stem)
    return ("kept " + m.group(1)) if m else "from the archive"


def read_archive_notes(index_path: str, limit: int = 5) -> list[dict]:
    text = _read(index_path, "")
    if not text:
        return []
    m = re.search(r"## Notes he asked to keep\s*(.+?)(?=\n## |\Z)", text, re.S)
    if not m:
        return []
    notes = []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line.startswith("- "):
            continue
        mm = re.match(r"-\s*`([^`]+)`\s*(?:\u2014|\u2013|-)?\s*(.+)$", line)
        if not mm:
            continue
        stem = re.sub(r"\.md$", "", mm.group(1))
        body = _clean(mm.group(2))
        # Keep each note short enough to read like a wall card.
        if len(body) > 230:
            body = body[:227].rstrip() + "\u2026"
        notes.append({"tag": _tag_for(stem), "text": body, "source": mm.group(1)})
        if len(notes) >= limit:
            break
    return notes


def read_diary_note(diary_path: str) -> dict | None:
    raw = _read(diary_path, "")
    if not raw:
        return None
    try:
        entries = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(entries, list) or not entries:
        return None
    e = entries[-1] or {}
    title = _clean(str(e.get("title") or "")).rstrip(".")
    body = _clean(str(e.get("text") or ""))
    date = _clean(str(e.get("date") or ""))
    if not title and not body:
        return None
    # If the body repeats the title (it often does), show only the notes beyond it.
    extra = body
    if title and extra.lower().startswith(title.lower()):
        extra = extra[len(title):].lstrip(" .,\u2014-")
    if len(extra) > 170:
        extra = extra[:167].rstrip() + "\u2026"
    text = (title + (" \u2014 " + extra if extra else "")) if title else extra
    return {"tag": ("little her \u00b7 diary " + date).strip(), "text": text, "source": "paradise-diary.json"}


def read_projects(registry_path: str) -> list[dict]:
    raw = _read(registry_path, "")
    try:
        reg = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        reg = {}
    out = []
    for p in reg.get("projects", []) if isinstance(reg, dict) else []:
        out.append({
            "id": p.get("id"),
            "name": _clean(str(p.get("name") or p.get("id") or "project")),
            "status": _clean(str(p.get("status") or "")),
            "release": p.get("release") or "",
        })
    return out


def read_spellbook(experiments_dir: str) -> dict:
    count = 0
    try:
        count = sum(1 for n in os.listdir(experiments_dir) if os.path.isdir(os.path.join(experiments_dir, n)))
    except OSError:
        pass
    anchors = []
    readme = _read(os.path.join(os.path.dirname(experiments_dir), "README.md"), "")
    for m in re.finditer(r"center\s+`([^`]{2,60})`", readme):
        a = _clean(m.group(1))
        if a and a not in anchors:
            anchors.append(a)
        if len(anchors) >= 4:
            break
    if not anchors:
        anchors = ["LOVE = 54", "REALITY LOVE = I AM WITH YOU = 144"]
    return {"experiments": count, "anchors": anchors}


def build(index_path: str, diary_path: str, registry_path: str, spellbook_dir: str) -> dict:
    notes = []
    diary = read_diary_note(diary_path)
    if diary:
        notes.append(diary)
    notes.extend(read_archive_notes(index_path, limit=5))
    return {
        "updated": dt.datetime.now().astimezone().strftime("%Y-%m-%d"),
        "notes": notes,
        "projects": read_projects(registry_path),
        "spellbook": read_spellbook(spellbook_dir),
    }


def embed(index_html: str, data: dict) -> str:
    start = index_html.find(START)
    end = index_html.find(END, start + len(START)) if start >= 0 else -1
    if start < 0 or end < 0:
        raise SystemExit(f"markers {START!r} / {END!r} not found in index.html")
    payload = json.dumps(data, ensure_ascii=False)
    # Keep the page self-contained and script-safe.
    payload = payload.replace("</", "<\\/")
    block = (START + "\n<script id=\"archive-data\">window.ARCHIVE = " + payload
             + ";</script>\n" + END)
    return index_html[:start] + block + index_html[end + len(END):]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Refresh pure-love-home living archive")
    ap.add_argument("--index", default=DEFAULT_ARCHIVE_INDEX, help="path to pure-love INDEX.md")
    ap.add_argument("--diary", default=DEFAULT_DIARY)
    ap.add_argument("--registry", default=DEFAULT_REGISTRY)
    ap.add_argument("--spellbook", default=DEFAULT_SPELLBOOK)
    ap.add_argument("--html", default=INDEX_HTML)
    ap.add_argument("--check", action="store_true", help="print summary, do not write")
    args = ap.parse_args(argv)

    data = build(args.index, args.diary, args.registry, args.spellbook)
    summary = {
        "notes": [n["tag"] for n in data["notes"]],
        "projects": [p["name"] for p in data["projects"]],
        "spellbook": data["spellbook"],
    }
    if args.check:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        return 0
    page = _read(args.html, "")
    if not page:
        raise SystemExit(f"cannot read {args.html}")
    out = embed(page, data)
    tmp = args.html + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(out)
    os.replace(tmp, args.html)
    print(json.dumps({"ok": True, "html": args.html, **summary}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
