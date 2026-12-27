import argparse
import collections
import glob
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts.update_data import (
    AR_RE, DATA_PATH, ID_RE, LINE_RE, SOURCES_PATH, clean_text, load_lines, save_lines, validate_lines, bump_db_version,
)
from scripts.deep_enrich import (
    DUMP_PATH, META_DIR, JUNK_TITLE_RE, build_line, existing_ts_keys, load_state,
)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def norm_time(v):
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).strip()
    if s.isdigit():
        return int(s)
    parts = s.split(":")
    try:
        parts = [float(p) for p in parts if p != ""]
    except ValueError:
        return -1
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return int(sec)


def first_of(d, *keys):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return ""


def chapter_fields(c):
    return {
        "q_en": str(first_of(c, "q_en", "en", "question_en", "english", "question_english") or "").strip(),
        "q_ur": str(first_of(c, "q_ur", "urdu", "question_ur", "question_urdu", "urdu_question") or "").strip(),
        "q_ar": str(first_of(c, "q_ar", "ar", "arabic", "question_ar", "question_arabic") or "").strip(),
        "q_rom": str(first_of(c, "q_rom", "roman", "question_rom", "question_roman", "roman_urdu",
                              "question", "q", "title") or "").strip(),
        "tags": c.get("tags") or [],
    }


def compose_left(f):
    parts = []
    if f["q_rom"]:
        parts.append(f["q_rom"])
    if f["q_en"]:
        parts.append(f["q_en"])
    if f["q_ur"] and AR_RE.search(f["q_ur"]):
        parts.append(f["q_ur"])
    if f["q_ar"] and AR_RE.search(f["q_ar"]):
        parts.append(f["q_ar"])
    return clean_text(" | ".join(parts))


def rebuild_line(old_line, f):
    m = LINE_RE.match(old_line)
    if not m:
        return None
    href_m = re.search(r'<a href="([^"]+)"', old_line)
    if not href_m:
        return None
    inner = m.group(2)
    tab = inner.find("\t")
    right = inner[tab + 1:] if tab != -1 else ""
    left = compose_left(f)
    if not left:
        return None
    return f'<a href="{href_m.group(1)}">{html.escape(left, quote=False)}\t{right}</a>'


def parse_file(path):
    text = open(path, "r", encoding="utf-8-sig").read()
    text = re.sub(r'^[^{\[]*', '', text)
    text = re.sub(r'[^}\]]*$', '', text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path}: invalid JSON ({e})")
    if isinstance(data, dict):
        for key in ("videos", "results", "data", "tasks"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
        else:
            data = [data]
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        vid = str(first_of(item, "video_id", "id", "videoId", "video") or "").strip()
        if not re.match(r'^[\w-]{11}$', vid):
            continue
        chs = item.get("chapters") or item.get("segments") or item.get("timestamps") or []
        parsed = []
        for c in chs:
            if not isinstance(c, dict):
                continue
            t = norm_time(first_of(c, "t", "start", "start_sec", "seconds", "time", "start_seconds", "timestamp"))
            if t < 0:
                continue
            f = chapter_fields(c)
            parsed.append({"t": t, **f})
        if parsed:
            out.append({"video_id": vid, "chapters": parsed})
    return out


_DUMP_CACHE = None


def channel_info(vid, lines_lookup):
    global _DUMP_CACHE
    p = os.path.join(META_DIR, vid + ".json")
    if os.path.exists(p):
        try:
            m = json.load(open(p, "r", encoding="utf-8"))
            return m.get("channel") or "", m.get("title") or ""
        except Exception:
            pass
    if _DUMP_CACHE is None and os.path.exists(DUMP_PATH):
        dump = json.load(open(DUMP_PATH, "r", encoding="utf-8"))
        _DUMP_CACHE = {}
        for block in dump.values():
            for e in block.get("entries", []):
                if e.get("id") and e["id"] not in _DUMP_CACHE:
                    _DUMP_CACHE[e["id"]] = (e.get("channel") or "", e.get("title") or "")
    return _DUMP_CACHE.get(vid, ("", ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", required=True, help="glob or comma list of Gemini JSON files")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--update", action="store_true", help="near-existing chapters: rebuild with all 4 languages")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    paths = []
    for part in args.files.split(","):
        part = part.strip()
        if not part:
            continue
        if os.path.isdir(part):
            part = os.path.join(part, "*.json")
        matched = glob.glob(part, recursive=True) if any(ch in part for ch in "*?[") else [part]
        paths.extend(matched)
    paths = sorted(set(paths))
    if not paths:
        raise SystemExit("no input files matched")

    cfg = json.load(open(SOURCES_PATH, "r", encoding="utf-8"))
    lines = load_lines(DATA_PATH)
    near = collections.defaultdict(set)
    line_pos = collections.defaultdict(list)
    for i, l in enumerate(lines):
        m = ID_RE.search(l)
        if not m:
            continue
        tm = re.search(r'(?:&amp;|&)t=(\d+)s', l)
        if tm:
            sec = int(tm.group(1))
            near[m.group(1)].add(sec)
            line_pos[(m.group(1), sec)].append(i)

    new_lines = []
    updates = []
    stats = collections.Counter()
    for path in paths:
        for item in parse_file(path):
            vid = item["video_id"]
            chs_sorted = sorted(item["chapters"], key=lambda c: c["t"])
            for c in chs_sorted:
                label_rom = c["q_rom"] or c["q_en"]
                if label_rom and JUNK_TITLE_RE.search(label_rom):
                    stats["junk_dropped"] += 1
                    continue
                left = compose_left(c)
                if not left:
                    stats["empty_label"] += 1
                    continue
                hit = next((e for e in near.get(vid, ()) if abs(c["t"] - e) <= 2), None)
                if hit is not None:
                    if args.update and all([c["q_en"], c["q_ur"], c["q_ar"], c["q_rom"]]):
                        for pos in line_pos.get((vid, hit), ()):
                            rebuilt = rebuild_line(lines[pos], c)
                            if rebuilt and rebuilt != lines[pos]:
                                updates.append((pos, rebuilt))
                                stats["updated"] += 1
                    else:
                        stats["dup_or_near_existing"] += 1
                    continue
                urdu = c["q_ur"] if AR_RE.search(c["q_ur"]) else ""
                latin = c["q_rom"] or c["q_en"] or ""
                extra_en = c["q_en"] if (c["q_en"] and c["q_rom"]) else ""
                latin_full = " | ".join(x for x in (latin, extra_en) if x)
                ur_parts = " | ".join(x for x in (c["q_ur"], c["q_ar"]) if AR_RE.search(x))
                ch, sess = channel_info(vid, lines)
                line = build_line(vid, c["t"], latin_full, ur_parts, ch, sess[:80])
                if line in new_lines:
                    stats["dup_line"] += 1
                    continue
                new_lines.append(line)
                near[vid].add(c["t"])
                stats["accepted"] += 1
        stats[f"file:{os.path.basename(path)}"] += 1

    print("stats:", {k: v for k, v in stats.items() if not k.startswith("file:")})
    if args.dry_run or not args.write:
        for l in (new_lines[:8] + [u[1] for u in updates[:4]]):
            print(l[:230])
        print(f"dry_run: would add {len(new_lines)} lines, update {len(updates)} lines")
        return
    changed = len(new_lines) + len(updates)
    if updates:
        for pos, rebuilt in updates:
            lines[pos] = rebuilt
    if new_lines:
        lines = lines + new_lines
    if changed:
        if not validate_lines(lines, cfg):
            print("validation failed; nothing written")
            sys.exit(1)
        save_lines(DATA_PATH, lines)
        print(f"saved {DATA_PATH} ({len(lines)} lines, +{len(new_lines)} new, ~{len(updates)} updated)")
        bump_db_version()
    else:
        print("no changes to add")


if __name__ == "__main__":
    main()
