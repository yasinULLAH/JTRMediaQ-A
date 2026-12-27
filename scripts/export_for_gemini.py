import argparse
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts.update_data import DATA_PATH, ID_RE, QA_RE
from scripts.deep_enrich import (
    DUMP_PATH, STATE_PATH, META_DIR, SESSION_TITLE_RE, load_state,
)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

OUT_DIR = os.path.join(ROOT, "gemini")


def load_data():
    lines = open(DATA_PATH, "r", encoding="utf-8").read().splitlines()
    seen = set()
    ts = Counter()
    base_title = {}
    for l in lines:
        m = ID_RE.search(l)
        if not m:
            continue
        seen.add(m.group(1))
        if "t=" in l:
            ts[m.group(1)] += 1
        else:
            base_title[m.group(1)] = l
    return seen, ts, base_title


def dump_infos():
    infos = {}
    if os.path.exists(DUMP_PATH):
        dump = json.load(open(DUMP_PATH, "r", encoding="utf-8"))
        for key, block in dump.items():
            for e in block.get("entries", []):
                vid = e.get("id") or ""
                if vid and vid not in infos:
                    infos[vid] = {
                        "title": e.get("title") or "",
                        "channel": e.get("channel") or "",
                        "duration": e.get("duration") or 0,
                    }
    return infos


def meta_info(vid):
    p = os.path.join(META_DIR, vid + ".json")
    if os.path.exists(p):
        try:
            m = json.load(open(p, "r", encoding="utf-8"))
            return {"title": m.get("title") or "", "channel": m.get("channel") or "",
                    "duration": m.get("duration") or 0}
        except Exception:
            return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=["no-chapters", "all-targets", "ids"], default="no-chapters")
    ap.add_argument("--ids", default="")
    ap.add_argument("--max", type=int, default=0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    seen, ts, base_title = load_data()
    infos = dump_infos()
    state = load_state()
    tasks = []

    if args.scope == "ids":
        for vid in [x.strip() for x in args.ids.split(",") if x.strip()]:
            info = meta_info(vid) or infos.get(vid) or {}
            tasks.append({"video_id": vid, **info})
    elif args.scope == "all-targets":
        for vid, di in infos.items():
            if (di.get("duration") or 0) < 600:
                continue
            t = di.get("title") or ""
            if vid not in seen:
                if not (QA_RE.search(t) or SESSION_TITLE_RE.search(t)):
                    continue
            else:
                if ts.get(vid, 0) == 0:
                    bt = base_title.get(vid, "")
                    if not (QA_RE.search(t) or SESSION_TITLE_RE.search(t) or QA_RE.search(bt)):
                        continue
            mi = meta_info(vid) or {}
            tasks.append({
                "video_id": vid,
                "title": mi.get("title") or t,
                "channel": mi.get("channel") or di.get("channel") or "",
                "duration_sec": mi.get("duration") or di.get("duration") or 0,
                "existing_timestamps": ts.get(vid, 0),
            })
    else:
        for vid, rec in state.get("done", {}).items():
            if rec.get("status") != "no_chapters":
                continue
            mi = meta_info(vid) or infos.get(vid) or {}
            tasks.append({
                "video_id": vid,
                "title": rec.get("title") or mi.get("title") or "",
                "channel": mi.get("channel") or "",
                "duration_sec": mi.get("duration") or 0,
                "existing_timestamps": ts.get(vid, 0),
            })

    if args.max:
        tasks = tasks[:args.max]
    for t in tasks:
        t["url"] = "https://www.youtube.com/watch?v=" + t["video_id"]
        t.setdefault("title", "")
        t.setdefault("channel", "")
        t.setdefault("duration_sec", 0)
        t.setdefault("existing_timestamps", 0)

    out_path = args.out or os.path.join(OUT_DIR, "gemini_tasks.json")
    json.dump(tasks, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"wrote {out_path}: {len(tasks)} videos")
    missing = [t for t in tasks if t["existing_timestamps"] == 0]
    print(f"  without any timestamps yet: {len(missing)}")


if __name__ == "__main__":
    main()
