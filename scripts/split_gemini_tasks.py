import argparse
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts.update_data import DATA_PATH, ID_RE

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

GEMINI_DIR = os.path.join(ROOT, "gemini")


def ts_counts():
    counts = Counter()
    for l in open(DATA_PATH, "r", encoding="utf-8"):
        m = ID_RE.search(l)
        if m and "t=" in l:
            counts[m.group(1)] += 1
    return counts


def done_ids(dirs):
    done = set()
    ledger = os.path.join(GEMINI_DIR, "done_ids.txt")
    if os.path.exists(ledger):
        for line in open(ledger, "r", encoding="utf-8"):
            v = line.strip()
            if len(v) == 11:
                done.add(v)
    for d in dirs:
        d = d.strip()
        if not d or not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            base, ext = os.path.splitext(f)
            if ext.lower() == ".json" and len(base) == 11:
                done.add(base)
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=os.path.join(GEMINI_DIR, "gemini_tasks.json"))
    ap.add_argument("--done-dirs", default="")
    ap.add_argument("--parts", type=int, default=3)
    ap.add_argument("--min-ts", type=int, default=25)
    ap.add_argument("--fresh", action="store_true", help="ignore data.AM coverage filter")
    args = ap.parse_args()

    tasks = json.load(open(args.tasks, "r", encoding="utf-8"))
    counts = {} if args.fresh else ts_counts()
    done = done_ids(args.done_dirs.split(",") if args.done_dirs else [])

    remaining = []
    skipped_done = skipped_covered = 0
    for t in tasks:
        vid = t.get("video_id") or ""
        if vid in done:
            skipped_done += 1
            continue
        if counts.get(vid, 0) >= args.min_ts:
            skipped_covered += 1
            continue
        remaining.append(t)

    remaining.sort(key=lambda t: -(t.get("duration_sec") or 0))
    buckets = [[] for _ in range(args.parts)]
    loads = [0.0] * args.parts
    for t in remaining:
        i = loads.index(min(loads))
        buckets[i].append(t)
        loads[i] += (t.get("duration_sec") or 0)

    for i, bucket in enumerate(buckets, 1):
        out_tasks = os.path.join(GEMINI_DIR, f"gemini_tasks_{i}.json")
        json.dump(bucket, open(out_tasks, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"part {i}: {len(bucket)} videos, {loads[i - 1] / 3600:.1f} h -> gemini_tasks_{i}.json")
    print(f"remaining={len(remaining)} skipped_already_done={skipped_done} skipped_well_covered={skipped_covered}")


if __name__ == "__main__":
    main()
