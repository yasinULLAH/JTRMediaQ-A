import argparse
import collections
import html
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts.update_data import (
    AR_RE, DATA_PATH, ID_RE, LINE_RE, QA_RE, SOURCES_PATH, clean_text, extract_chapters,
    load_lines, save_lines, validate_lines, bump_db_version,
)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CACHE_DIR = os.path.join(ROOT, "scripts", "cache")
META_DIR = os.path.join(CACHE_DIR, "video_meta")
CAPS_DIR = os.path.join(CACHE_DIR, "captions")
STATE_PATH = os.path.join(CACHE_DIR, "deep_enrich_state.json")
DUMP_PATH = os.path.join(CACHE_DIR, "source_dump.json")

JUNK_TITLE_RE = re.compile(
    r'^(intro|outro|ads?|sponsors?|subscribe|live now|welcome|starting soon|announcements?|'
    r'promo|trailer|credits|recap|opening|closing|break|pause|bismillah)\b.{0,60}$|'
    r'\b(bayan\s+(in|at|ka|k)|jumma(h)?\s+bayan|juma\s+khutba|khutba(h)?\b|khitab|'
    r'taqreeb|taqreer|ijlas|ijlaas|jalsa|conference|seminar|graduation|'
    r'course|admission|exam\b|schedule|timings?|tour\s+dates?|raabta|contact|'
    r'whatsapp\s+number|new\s+channel|dua\s+manga|recitation|tilawat|tarana|naat\b|hamd\b|'
    r'qirat|award|certificate|distribution|payam|khitab|'
    r'\bentry\b|\barrival\b|\bvisits?\b|prais\w*|'
    r'امتحان|کورس|دورہ|دورے|خطاب|تقریب|اجلاس|جلسہ|رابطہ|شیڈول|تلاوت|ترانہ|نعت|حمد|خطاب)',
    re.I,
)
DATE_EVENT_RE = re.compile(
    r'\b\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|'
    r'\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b.{0,20}\b(20\d\d)\b', re.I)
Q_START_UR = re.compile(r'(?:^|[\s،۔])(?:اگل[ےئ]?\s*سوال|اپ[کک]ا?\s*سوال|آپ\s*کا\s*سوال|سوال\s*یہ\s*ہے|سوالات|سوال|سؤال)')
Q_START_RO = re.compile(r'(?:^|[\s,.])(?:agla\s+sawal|apka\s+sawal|ap\s+ka\s+sawal|sawal\s+yeh?|sawal|saval|next\s+question|question\s+is)', re.I)
Q_HINT_RE = re.compile(r'(\?|کیا\b|حکم\b|بتائیں|بتائے|جائز|ناجائز|حرام|حلال|فتوی|فتوا|مسئلہ|مسائل|جواب|kya\b|hukm|hukum|jaiz|najaiz|halal|haram|fatwa|masla|masail|\?)', re.I)
SESSION_TITLE_RE = re.compile(
    r'live\s*masail|masail\s*session|aap\s*k[ei]\s*masail|deeni\s*rehnumai|fiqhour|'
    r'episode\s*#|live\s*session|live\s*transmission|\blive\b.*\bq&a\b|q&a.*\blive\b|'
    r'ep\s*:?\s*\d+|سوال\s*جواب|نشست|لائیو|مسائل', re.I)
GENERIC_BASE_RE = re.compile(
    r'live\s*masail|masail\s*session|aap\s*k[ei]\s*masail|deeni\s*rehnumai|fiqhour|'
    r'episode\s*#|live\s*session|live\s*transmission|سوال\s*جواب|نشست|لائیو', re.I)


class Blocked(Exception):
    pass


def ensure_dirs():
    for d in (CACHE_DIR, META_DIR, CAPS_DIR):
        os.makedirs(d, exist_ok=True)


def load_state():
    if os.path.exists(STATE_PATH):
        try:
            return json.load(open(STATE_PATH, "r", encoding="utf-8"))
        except Exception:
            pass
    return {"done": {}}


def save_state(st):
    json.dump(st, open(STATE_PATH, "w", encoding="utf-8"), ensure_ascii=False)


def fetch_meta(vid, cookies):
    p = os.path.join(META_DIR, vid + ".json")
    if os.path.exists(p):
        try:
            return json.load(open(p, "r", encoding="utf-8"))
        except Exception:
            pass
    cmd = ["yt-dlp", "--no-update", "--skip-download", "--no-warnings", "--socket-timeout", "20",
           "--extractor-retries", "2",
           "--extractor-args", "youtube:player_client=android_vr",
           "--dump-single-json", "https://www.youtube.com/watch?v=" + vid]
    if cookies:
        cmd += ["--cookies", cookies]
    for attempt in range(2):
        proc = subprocess.run(cmd, capture_output=True, timeout=150)
        err = proc.stderr.decode("utf-8", "ignore")
        if "Sign in to confirm" not in err:
            break
        time.sleep(30)
    else:
        raise Blocked(vid)
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        meta = json.loads(proc.stdout.decode("utf-8", "ignore"))
    except json.JSONDecodeError:
        return None
    slim = {
        "id": vid,
        "title": meta.get("title") or "",
        "channel": meta.get("channel") or meta.get("uploader") or "",
        "duration": meta.get("duration") or 0,
        "description": meta.get("description") or "",
        "chapters": meta.get("chapters") or [],
        "live": bool(meta.get("is_live")),
        "timestamp": meta.get("timestamp") or meta.get("release_timestamp") or 0,
    }
    json.dump(slim, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return slim


def chapter_list(meta):
    out = []
    for c in meta.get("chapters") or []:
        start = int(c.get("start_time") or 0)
        title = clean_text(str(c.get("title") or ""))
        end = int(c.get("end_time") or 0)
        if title:
            out.append((start, end, title))
    if len(out) >= 2:
        return out
    desc_ch = extract_chapters(meta.get("description") or "")
    if len(desc_ch) >= 2:
        res = []
        for i, (sec, label) in enumerate(desc_ch):
            nxt = desc_ch[i + 1][0] if i + 1 < len(desc_ch) else int(meta.get("duration") or 0)
            res.append((sec, nxt, label))
        return res
    return []


def ts_to_sec(ts):
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    try:
        parts = [float(p) for p in parts]
    except ValueError:
        return 0.0
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def parse_vtt(text):
    cues = []
    for block in text.split("\n\n"):
        blines = [l for l in block.splitlines() if l.strip()]
        for i, l in enumerate(blines):
            m = re.match(r'^(\d{1,2}:)?\d{1,2}:\d{2}[.,]\d{3}\s*-->', l)
            if m:
                start = ts_to_sec(m.group(0).split("-->")[0])
                body = []
                for sub in blines[i + 1:]:
                    if re.match(r'^\d+$', sub.strip()):
                        continue
                    body.append(sub)
                t = clean_text(re.sub(r'<[^>]+>', '', " ".join(body)))
                if t:
                    cues.append((start, t))
    return cues


def parse_json3(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    cues = []
    for ev in data.get("events", []):
        t = ev.get("tStartMs", 0) / 1000.0
        segs = ev.get("segs") or []
        line = clean_text("".join(s.get("utf8", "") for s in segs).replace("\u200b", " "))
        if line:
            cues.append((t, line))
    return cues


def fetch_captions(vid, cookies, langs=("ur", "hi", "en")):
    out = {}
    base = os.path.join(CAPS_DIR, vid)
    for lang in langs:
        found = [f for f in os.listdir(CAPS_DIR)
                 if f.startswith(vid + "." + lang + ".") and f.endswith((".vtt", ".json3"))]
        target = os.path.join(CAPS_DIR, found[0]) if found else None
        if target is None:
            cmd = ["yt-dlp", "--no-update", "--skip-download", "--no-warnings",
                   "--extractor-args", "youtube:player_client=android_vr",
                   "--write-auto-subs", "--write-subs", "--sub-langs", lang,
                   "--sub-format", "json3/vtt/best", "-o", base,
                   "https://www.youtube.com/watch?v=" + vid]
            if cookies:
                cmd += ["--cookies", cookies]
            proc = subprocess.run(cmd, capture_output=True, timeout=240)
            err = proc.stderr.decode("utf-8", "ignore")
            if "Sign in to confirm" in err:
                raise Blocked(vid)
            if "429" in err:
                raise Blocked("ratelimit:" + vid)
            found = [f for f in os.listdir(CAPS_DIR)
                     if f.startswith(vid + "." + lang + ".") and f.endswith((".vtt", ".json3"))]
            if not found:
                continue
            target = os.path.join(CAPS_DIR, found[0])
        text = open(target, "r", encoding="utf-8", errors="ignore").read()
        cues = parse_json3(text) if target.endswith(".json3") else parse_vtt(text)
        if cues:
            out[lang] = cues
    return out


def segment_text(cues, t0, t1):
    return clean_text(" ".join(t for (s, t) in cues if t0 - 1.5 <= s < t1))


def urdu_snippet(cues, t0, span=35.0, maxlen=110):
    if not cues:
        return ""
    window = [(s, t) for (s, t) in cues if t0 - 1.5 <= s <= t0 + span]
    if not window:
        near = [c for c in cues if c[0] <= t0]
        window = near[-3:] if near else []
    qm = None
    for s, t in window:
        if Q_START_UR.search(t):
            qm = s
            break
    if qm is not None and qm >= t0 - 1.5:
        window = [(s, t) for s, t in window if s >= qm - 0.5]
    text = clean_text(" ".join(t for _, t in window))
    if len(text) > maxlen:
        cut = text[:maxlen]
        stop = max(cut.rfind("،"), cut.rfind(" "))
        text = cut[:stop].strip() if stop > 40 else cut.strip()
    return text.strip(" ،۔-")


def urdu_quality_ok(sn):
    if not sn or len(sn) < 25:
        return False
    words = [w for w in re.split(r'\s+', sn) if w]
    if len(words) < 4:
        return False
    if Q_HINT_RE.search(sn) or Q_START_UR.search(sn):
        return True
    return len(words) >= 6


def desc_urdu_labels(meta):
    labels = {}
    for sec, label in extract_chapters(meta.get("description") or ""):
        if AR_RE.search(label):
            labels[sec] = clean_text(label)
    return labels


def is_qa_chapter(title, caps, t0, t1):
    if JUNK_TITLE_RE.search(title):
        return False
    if DATE_EVENT_RE.search(title) and not Q_HINT_RE.search(title):
        return False
    if Q_HINT_RE.search(title):
        return True
    if caps:
        for lang, cues in caps.items():
            seg = segment_text(cues, t0, min(t1 or t0 + 30, t0 + 30))
            if seg and (Q_START_UR.search(seg) or Q_START_RO.search(seg)):
                return True
    if t1 and (t1 - t0) < 12:
        return False
    return True


def build_line(vid, sec, latin, urdu, channel, sess):
    left = clean_text(latin)
    if urdu and AR_RE.search(urdu):
        left = (left + " | " + urdu) if left else urdu
    left = html.escape(left, quote=False)
    right = html.escape(clean_text(((channel + " | " + sess) if sess else channel))[:110], quote=False)
    return f'<a href="https://www.youtube.com/watch?v={vid}&amp;t={sec}s">{left}\t{right}</a>'


def existing_ts_keys(lines):
    keys = set()
    for l in lines:
        m = ID_RE.search(l)
        if not m:
            continue
        tm = re.search(r'(?:&amp;|&)t=(\d+)s', l)
        if tm:
            keys.add((m.group(1), tm.group(1)))
    return keys


def gather_targets(cfg, lines, dump, args):
    excluded_ids = set(cfg.get("excluded_ids", []))
    excluded_channels = set(cfg.get("excluded_channels", []))
    src_filter = set(s.strip() for s in args.sources.split(",") if s.strip()) if args.sources else None
    targets = {}
    if args.ids:
        for vid in args.ids.split(","):
            vid = vid.strip()
            if vid:
                targets[vid] = {"reason": "manual"}
    dump_infos = {}
    for key, block in (dump or {}).items():
        if src_filter and key not in src_filter:
            continue
        qa_src = bool(block.get("qa_filter")) or bool(re.search(r'stream|sess|masail|qa\b', key, re.I))
        for e in block.get("entries", []):
            vid = e.get("id") or ""
            if not re.match(r'^[\w-]{11}$', vid):
                continue
            if vid not in dump_infos and e.get("duration"):
                dump_infos[vid] = {"duration": e["duration"], "title": e.get("title") or "",
                                   "source": key, "qa_src": qa_src}
    if args.mode in ("missing", "all"):
        for vid, di in dump_infos.items():
            if di["duration"] < args.min_dur:
                continue
            if vid in {m.group(1) for m in (ID_RE.search(l) for l in lines) if m}:
                continue
            if vid in excluded_ids:
                continue
            title = di.get("title") or ""
            if not QA_RE.search(title) and not SESSION_TITLE_RE.search(title):
                continue
            targets.setdefault(vid, {"reason": "missing", **di})
    if args.mode in ("partial", "all"):
        ts_count = collections.Counter()
        seen_ids = set()
        base_title = {}
        for l in lines:
            m = ID_RE.search(l)
            if not m:
                continue
            seen_ids.add(m.group(1))
            if re.search(r'(?:&amp;|&)t=\d+s', l):
                ts_count[m.group(1)] += 1
            else:
                bm = LINE_RE.match(l)
                if bm:
                    base_title[m.group(1)] = html.unescape(bm.group(2))
        for vid in seen_ids:
            if src_filter and vid not in dump_infos:
                continue
            di = dump_infos.get(vid) or {}
            dur = di.get("duration") or 0
            if dur and dur < args.min_dur:
                continue
            if ts_count.get(vid, 0) >= args.partial_max_ts:
                continue
            if vid in excluded_ids:
                continue
            title = di.get("title") or base_title.get(vid) or ""
            if ts_count.get(vid, 0) == 0 and not QA_RE.search(title) and not SESSION_TITLE_RE.search(title):
                continue
            targets.setdefault(vid, {"reason": "partial", "duration": dur,
                                     "title": di.get("title") or title, "source": di.get("source"),
                                     "qa_src": di.get("qa_src", False), "ts_count": ts_count.get(vid, 0)})
    return targets


def clean_suffix(channel, sess):
    if not sess:
        return ""
    s = sess
    if channel and channel.lower() in s.lower():
        idx = s.lower().find(channel.lower())
        s = (s[:idx] + " " + s[idx + len(channel):])
    s = clean_text(s)
    s = re.sub(r'^[\s|\-–—]+|[\s|\-–—]+$', '', s)
    return s[:80]


def process_video(vid, info, args, existing_keys):
    meta = fetch_meta(vid, args.cookies)
    if not meta:
        return [], meta, "no_meta"
    if meta.get("live"):
        return [], meta, "live"
    chs = chapter_list(meta)
    caps = {}
    if args.with_captions and not chs:
        caps = fetch_captions(vid, args.cookies)
    added = []
    channel = meta.get("channel") or ""
    stats = collections.Counter()
    sess = clean_suffix(channel, clean_text(meta.get("title") or info.get("title") or ""))
    if chs:
        du = desc_urdu_labels(meta)
        for i, (t0, t1, title) in enumerate(chs):
            t1_next = chs[i + 1][0] if i + 1 < len(chs) else int(meta.get("duration") or t1 or 0)
            end = t1 if (t1 and t1 > t0) else t1_next
            if not is_qa_chapter(title, caps, t0, end):
                stats["chapter_dropped"] += 1
                continue
            if (vid, str(t0)) in existing_keys:
                stats["chapter_existing"] += 1
                continue
            urdu = ""
            if AR_RE.search(title):
                pass
            elif t0 in du:
                urdu = du[t0]
            elif caps:
                urdu = urdu_snippet(caps.get("ur") or caps.get("hi") or list(caps.values())[0], t0)
                if not urdu_quality_ok(urdu):
                    urdu = ""
            line = build_line(vid, t0, title, urdu, channel, sess)
            if line in added:
                stats["dup_line"] += 1
                continue
            added.append(line)
            existing_keys.add((vid, str(t0)))
        stats["chapters_seen"] += len(chs)
        status = "chapters"
    else:
        cues = caps.get("ur") or caps.get("hi") or caps.get("en") or (list(caps.values())[0] if caps else [])
        bounds = []
        if cues:
            last = -9999.0
            for s, t in cues:
                if Q_START_UR.search(t) or Q_START_RO.search(t):
                    if s - last >= 25:
                        bounds.append(s)
                        last = s
            bounds = [b for b in bounds if b >= 5]
        if bounds:
            dur_total = float(meta.get("duration") or 0)
            for j, t0 in enumerate(bounds):
                urdu = urdu_snippet(cues, t0, span=30)
                if not urdu_quality_ok(urdu):
                    continue
                if (vid, str(int(t0))) in existing_keys:
                    stats["chapter_existing"] += 1
                    continue
                line = build_line(vid, int(t0), "", urdu, channel, sess)
                if line in added:
                    stats["dup_line"] += 1
                    continue
                added.append(line)
                existing_keys.add((vid, str(int(t0))))
            stats["transcript_segments"] += len(bounds)
            status = "transcript" if added else "no_new"
        else:
            status = "no_chapters"
    return added, meta, (status if added or status in ("no_chapters", "no_new") else "no_new"), stats


def main():
    from concurrent.futures import ThreadPoolExecutor
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["missing", "partial", "all", "ids"], default="all")
    ap.add_argument("--ids", default="")
    ap.add_argument("--sources", default="")
    ap.add_argument("--min-dur", type=int, default=600)
    ap.add_argument("--partial-max-ts", type=int, default=999)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--cookies", default="")
    ap.add_argument("--with-captions", action="store_true")
    ap.add_argument("--keep-base", action="store_true")
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    ensure_dirs()
    cfg = json.load(open(SOURCES_PATH, "r", encoding="utf-8"))
    lines = load_lines(DATA_PATH)
    dump = {}
    if os.path.exists(DUMP_PATH):
        dump = json.load(open(DUMP_PATH, "r", encoding="utf-8"))
    targets = gather_targets(cfg, lines, dump, args)
    if not targets:
        print("no targets found")
        return
    print(f"targets={len(targets)}")
    state = load_state()
    if args.fresh:
        state = {"done": {}}
    existing_keys = existing_ts_keys(lines)
    base_lines_by_vid = collections.defaultdict(list)
    for l in lines:
        m = ID_RE.search(l)
        if m and not re.search(r'(?:&amp;|&)t=\d+s', l):
            base_lines_by_vid[m.group(1)].append(l)

    new_lines = []
    stats = collections.Counter()
    jobs = [(vid, info) for vid, info in targets.items()
            if args.fresh or not state["done"].get(vid)]
    if args.limit:
        jobs = jobs[:args.limit]
    print(f"jobs={len(jobs)}")
    consecutive_blocks = 0
    blocked_vids = []
    stopped = False

    def run_job(job):
        vid, info = job
        try:
            added, meta, status, vstats = process_video(vid, info, args, existing_keys)
            return vid, added, status, dict(vstats), None
        except Blocked as b:
            return vid, [], None, {}, "blocked:" + str(b)
        except Exception as e:
            return vid, [], None, {}, "err:" + str(e)[:110]

    idx = 0
    chunk = max(args.workers * 4, 12)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        while idx < len(jobs) and not stopped:
            part = jobs[idx:idx + chunk]
            idx += chunk
            for vid, added, status, vstats, err in ex.map(run_job, part):
                for k, v in vstats.items():
                    stats[k] += v
                if err:
                    if err.startswith("blocked"):
                        blocked_vids.append(vid)
                        consecutive_blocks += 1
                        continue
                    print(f"error {vid}: {err[4:]}")
                    stats["error"] += 1
                    state["done"][vid] = {"status": "error"}
                    continue
                consecutive_blocks = 0
                added_for_vid = len(added)
                if added_for_vid:
                    new_lines.extend(added)
                    stats["videos_enriched"] += 1
                    stats["entries_added"] += added_for_vid
                    state["done"][vid] = {"status": status, "added": added_for_vid}
                    if not args.keep_base and vid in base_lines_by_vid:
                        bl = base_lines_by_vid[vid][0]
                        bm = LINE_RE.match(bl)
                        bt = html.unescape(bm.group(2)) if bm else ""
                        if GENERIC_BASE_RE.search(bt) and "[?؟]" not in bt:
                            if bl in lines:
                                lines.remove(bl)
                                stats["base_removed"] += 1
                else:
                    state["done"][vid] = {"status": status}
                    stats[status] += 1
            save_state(state)
            done_ct = len(state["done"])
            print(f"progress: processed={done_ct} added={stats['entries_added']} blocked={len(blocked_vids)}")
            if consecutive_blocks >= 8:
                print("too many consecutive blocks; stopping batch (progress saved)")
                stopped = True

    if blocked_vids and not stopped:
        print(f"retrying {len(blocked_vids)} blocked videos sequentially after pause")
        time.sleep(45)
        retry_jobs = [(vid, targets[vid]) for vid in blocked_vids]
        for vid, added, status, vstats, err in map(run_job, retry_jobs):
            for k, v in vstats.items():
                stats[k] += v
            if err:
                print(f"still blocked/failed {vid}")
                continue
            added_for_vid = len(added)
            if added_for_vid:
                new_lines.extend(added)
                stats["videos_enriched"] += 1
                stats["entries_added"] += added_for_vid
                state["done"][vid] = {"status": status, "added": added_for_vid}
            else:
                state["done"][vid] = {"status": status}
                stats[status] += 1

    save_state(state)
    print("stats:", dict(stats))
    if args.dry_run or not args.write:
        for l in new_lines[:12]:
            print(l[:230])
        print(f"dry_run: would add {len(new_lines)} lines")
        return
    if new_lines:
        merged = lines + new_lines
        if not validate_lines(merged, cfg):
            print("validation failed; nothing written")
            sys.exit(1)
        save_lines(DATA_PATH, merged)
        print(f"saved {DATA_PATH} ({len(merged)} lines, +{len(new_lines)})")
        bump_db_version()
    else:
        print("no new lines to add")


if __name__ == "__main__":
    main()
