import collections
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts.update_data import NEG_RE, QA_RE, ID_RE, SOURCES_PATH, DATA_PATH, fetch_source

CACHE_PATH = os.path.join(ROOT, "scripts", "cache", "source_dump.json")


def load_data_ids():
    ids = set()
    base = set()
    for l in open(DATA_PATH, "r", encoding="utf-8"):
        m = ID_RE.search(l)
        if m:
            ids.add(m.group(1))
            if "&amp;t=" not in l and "&t=" not in l:
                base.add(m.group(1))
    return ids, base


def main():
    cfg = json.load(open(SOURCES_PATH, "r", encoding="utf-8"))
    excluded_channels = set(cfg.get("excluded_channels", []))
    excluded_ids = set(cfg.get("excluded_ids", []))
    present, base_only = load_data_ids()
    dump = {}
    if os.path.exists(CACHE_PATH):
        dump = json.load(open(CACHE_PATH, "r", encoding="utf-8"))
    fresh = False
    todo = [s for s in cfg["sources"] if s["key"] not in dump or "--refresh" in sys.argv]
    print(f"sources: {len(cfg['sources'])} total, {len(todo)} to fetch")
    with ThreadPoolExecutor(4) as ex:
        for src, rows, err in ex.map(fetch_source, todo):
            if err and not rows:
                print(f"source_error {src['key']}: {err}")
            entries = []
            for x in rows:
                vid = x.get("id") or ""
                if not re.match(r'^[\w-]{11}$', vid):
                    continue
                entries.append({
                    "id": vid,
                    "title": x.get("title") or "",
                    "duration": x.get("duration") or 0,
                    "channel": x.get("channel") or src["channel"],
                })
            dump[src["key"]] = {"url": src["url"], "qa_filter": bool(src.get("qa_filter")), "entries": entries}
            print(f"fetched {src['key']}: {len(entries)} videos")
            fresh = True
    if fresh:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        json.dump(dump, open(CACHE_PATH, "w", encoding="utf-8"), ensure_ascii=False)

    missing = []
    stats = collections.Counter()
    for key, block in dump.items():
        for e in block["entries"]:
            vid, title = e["id"], e["title"]
            if not title or title in ("[Private video]", "[Deleted video]"):
                stats["private_or_deleted"] += 1
                continue
            if vid in present:
                stats["present"] += 1
                continue
            if e["channel"] in excluded_channels or vid in excluded_ids:
                stats["excluded"] += 1
                continue
            t = re.sub(r'[\r\n\t]+', ' ', title).strip()
            if NEG_RE.search(t) or (block["qa_filter"] and not QA_RE.search(t)):
                stats["filtered"] += 1
                missing.append({**e, "source": key, "reason": "filtered"})
            else:
                stats["unfiltered_missing"] += 1
                missing.append({**e, "source": key, "reason": "unfiltered_missing"})
    long_missing = [e for e in missing if (e["duration"] or 0) >= 600]
    out = {"missing": missing, "stats": dict(stats)}
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    json.dump(out, open(os.path.join(os.path.dirname(CACHE_PATH), "missing_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\naudit: {dict(stats)}")
    print(f"missing_total={len(missing)} missing_long_10min+={len(long_missing)}")
    by_src = collections.Counter(e["source"] for e in long_missing)
    for k, v in by_src.most_common():
        print(f"  long_missing {k}: {v}")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    for e in sorted(long_missing, key=lambda x: -(x["duration"] or 0))[:25]:
        print(f"  {e['duration']//60}m {e['id']} [{e['reason']}] {e['title'][:90]}")


if __name__ == "__main__":
    main()
