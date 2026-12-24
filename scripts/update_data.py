import argparse
import collections
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(ROOT, "data.AM")
INDEX_PATH = os.path.join(ROOT, "index.html")
SOURCES_PATH = os.path.join(ROOT, "scripts", "sources.json")

LINE_RE = re.compile(r'^<a href="https://www\.youtube\.com/watch\?v=([\w-]{11})(?:&amp;t=\d+s|&t=\d+s)?">(.+)</a>$')
ID_RE = re.compile(r'v=([\w-]{11})')
TS_LINE_RE = re.compile(r'^\s*(?:\[\s*)?(\d{1,2}:\d{2}(?::\d{2})?)(?:\s*\])?\s*[-–—:|).\]]*\s*(.+?)\s*$')
AR_RE = re.compile(r'[\u0600-\u06FF\u0900-\u097F\u0980-\u09FF]')
QA_RE = re.compile(
    r'(?:\bq\s*&\s*a\b|fiqhour|masail|masa.?il|masayel|sawal|jawab|question|answer|'
    r'fatwa|fatawa|\bfiqh\b|halal|haram|jaiz|najaiz|permissible|ruling|nikah|talaq|'
    r'divorce|iddat|zakat|namaz|salah|wuzu|wudu|ghusl|\broza\b|fasting|qurbani|'
    r'sacrifice|hajj|umrah|miras|inheritance|\briba\b|\bsood\b|interest|crypto|'
    r'mortgage|sharia|ask mufti|islamic finance|xstock|invest|trading|'
    r'سوال|جواب|فتوی|فتوٰی|فتاوی|مسائل|مسئلہ|حکم|احکام|جائز|ناجائز|حلال|حرام|مکروہ|'
    r'پوښت|ځواب|لمونځ|روژه|روژی|زکات|نکاح|طلاق|قربانی|وضو|غسل|نماز|'
    r'सवाल|जवाब|फतवा|फ़तवा|मसाइल|मसअला|हुक्म|जायज़|जायज|नाजायज|हलाल|हराम|नमाज़|नमाज|रोज़ा|ज़कात|निकाह|तलाक|कुर्बानी|'
    r'প্রশ্ন|উত্তর|ফতোয়া|ফতুয়া|মাসায়েল|মাসআলা|হুকুম|জায়েজ|নাজায়েজ|হালাল|হারাম|নামাজ|রোজা|যাকাত|নিকাহ|তালাক|কুরবানি|হজ্জ|পর্দা|সুদ)',
    re.I,
)
NEG_RE = re.compile(
    r'(?:welfare clinic|ration ki taqseem|hospital|flood relief|darse?\s*[-]?\s*bukhari|'
    r'\bnaat\b|\bnazm\b|manqabat|\bhamd\b|\btilawat\b|\bkalam\b|^img\s*\d+|'
    r'\bvlog\b|documentary|trailer|teaser|donate|appeal|fundrais|ishq.*nabi|'
    r'jab zulm|qawali|qawwali|waqia|battle of|history of|taraweeh live|'
    r'dars[\s-]*e[\s-]*ma.?arif|dora[\s-]*e[\s-]*tafseer|khatam[\s-]*e[\s-]*bukhari)',
    re.I,
)


def clean_text(s):
    s = re.sub(r'[\r\n\t]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def load_lines(path):
    raw = open(path, "r", encoding="utf-8").read().lstrip("\ufeff")
    return [l.strip() for l in raw.splitlines() if l.strip()]


def save_lines(path, lines):
    open(path, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")


def check_oembed(vid):
    url = "https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=" + vid
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            if resp.status == 200:
                return vid, "ok"
            return vid, str(resp.status)
    except urllib.error.HTTPError as e:
        return vid, str(e.code)
    except Exception:
        return vid, "err"


def check_existing(lines, workers):
    ids = []
    seen = set()
    for l in lines:
        m = ID_RE.search(l)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            ids.append(m.group(1))
    statuses = {}
    with ThreadPoolExecutor(workers) as ex:
        for vid, st in ex.map(check_oembed, ids):
            statuses[vid] = st
    counts = collections.Counter(statuses.values())
    print("oembed_check:", dict(counts))
    kept = []
    dropped_dead = 0
    dropped_err = 0
    for l in lines:
        m = ID_RE.search(l)
        if not m:
            continue
        st = statuses.get(m.group(1))
        if st == "ok":
            kept.append(l)
        elif st in ("401", "403", "404"):
            dropped_dead += 1
        else:
            dropped_err += 1
            kept.append(l)
    print(f"check_existing: input={len(lines)} kept={len(kept)} removed_dead={dropped_dead} kept_on_network_err={dropped_err}")
    return kept, dropped_dead


def fetch_source(src):
    p = subprocess.run(
        ["yt-dlp", "--no-update", "--flat-playlist", "--dump-json", src["url"]],
        capture_output=True,
    )
    rows = []
    for raw in p.stdout.decode("utf-8", "ignore").splitlines():
        raw = raw.strip()
        if raw:
            try:
                rows.append(json.loads(raw))
            except json.JSONDecodeError:
                pass
    err = ""
    if p.returncode != 0 and p.stderr.strip():
        err = p.stderr.decode("utf-8", "ignore").strip().splitlines()[-1][:140]
    return src, rows, err


def sync_sources(lines, cfg, workers):
    excluded_channels = set(cfg.get("excluded_channels", []))
    excluded_ids = set(cfg.get("excluded_ids", []))
    seen = set()
    for l in lines:
        m = ID_RE.search(l)
        if m:
            seen.add(m.group(1))
    added = []
    stats = collections.Counter()
    skipped = collections.Counter()
    with ThreadPoolExecutor(min(workers, 6)) as ex:
        results = list(ex.map(fetch_source, cfg["sources"]))
    for src, rows, err in results:
        if err and not rows:
            print(f"source_error {src['key']}: {err}")
        for x in rows:
            vid = x.get("id")
            if not vid or not re.match(r'^[\w-]{11}$', vid):
                skipped["bad_id"] += 1
                continue
            title = x.get("title")
            if not title or title in ("[Private video]", "[Deleted video]"):
                skipped["private_or_deleted"] += 1
                continue
            ch = x.get("channel") or src["channel"]
            if ch in excluded_channels or vid in excluded_ids:
                skipped["excluded"] += 1
                continue
            if vid in seen:
                skipped["duplicate"] += 1
                continue
            t = clean_text(title)
            if NEG_RE.search(t) or (src.get("qa_filter") and not QA_RE.search(t)):
                skipped["filtered"] += 1
                continue
            seen.add(vid)
            t_esc = html.escape(t, quote=False)
            ch_esc = html.escape(ch, quote=False)
            if ch.lower() not in t.lower():
                line = f'<a href="https://www.youtube.com/watch?v={vid}">{t_esc}\t{ch_esc}</a>'
            else:
                line = f'<a href="https://www.youtube.com/watch?v={vid}">{t_esc}</a>'
            added.append(line)
            stats[src["key"]] += 1
    print(f"sync_sources: added={len(added)} skipped={dict(skipped)}")
    for k, v in stats.items():
        print(f"  {k}: {v}")
    return lines + added, len(added)


def parse_timestamp_seconds(ts):
    parts = [int(p) for p in ts.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return 0


def extract_chapters(desc):
    if not desc:
        return []
    out = []
    for raw in desc.splitlines():
        m = TS_LINE_RE.match(raw)
        if not m:
            continue
        label = clean_text(m.group(2))
        if len(label) < 4 or "http" in label.lower():
            continue
        out.append((parse_timestamp_seconds(m.group(1)), label))
    return out if len(out) >= 2 else []


def extract_urdu_first(desc):
    if not desc:
        return ""
    for line in desc.splitlines()[:4]:
        line = line.strip()
        if line and AR_RE.search(line) and not line.startswith("#") and "http" not in line.lower():
            return clean_text(line)
    return ""


def fetch_descriptions_api(ids, api_key):
    out = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        params = urllib.parse.urlencode({
            "part": "snippet",
            "id": ",".join(chunk),
            "key": api_key,
        })
        url = "https://www.googleapis.com/youtube/v3/videos?" + params
        with urllib.request.urlopen(url, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for item in data.get("items", []):
            out[item["id"]] = item.get("snippet", {}).get("description", "")
    return out


def fetch_descriptions_ytdlp(ids, cookies_path, workers):
    def one(vid):
        cmd = ["yt-dlp", "--no-update", "--skip-download", "--print", "%(description)s"]
        if cookies_path:
            cmd += ["--cookies", cookies_path]
        cmd.append("https://www.youtube.com/watch?v=" + vid)
        p = subprocess.run(cmd, capture_output=True)
        if p.returncode != 0:
            err = p.stderr.decode("utf-8", "ignore")
            return vid, None, "Sign in to confirm" in err
        return vid, p.stdout.decode("utf-8", "ignore").strip(), False

    out = {}
    blocked = False
    with ThreadPoolExecutor(min(workers, 4)) as ex:
        for vid, desc, is_blocked in ex.map(one, ids):
            if is_blocked:
                blocked = True
            if desc is not None:
                out[vid] = desc
    if blocked:
        print("yt-dlp_warning: YouTube returned bot check; stopping enrichment with fetched subset")
    return out


def enrich_descriptions(lines, api_key, cookies_path, workers):
    ids = []
    seen = set()
    for l in lines:
        m = ID_RE.search(l)
        if m and m.group(1) not in seen:
            seen.add(m.group(1))
            ids.append(m.group(1))
    if api_key:
        descs = fetch_descriptions_api(ids, api_key)
    else:
        descs = fetch_descriptions_ytdlp(ids, cookies_path, workers)
    existing_keys = set(lines)
    new_chapters = []
    urdu_enriched = 0
    out = []
    for l in lines:
        m = LINE_RE.match(l)
        if not m:
            out.append(l)
            continue
        vid, inner = m.group(1), m.group(2)
        if "&amp;t=" in l or "&t=" in l:
            out.append(l)
            continue
        d = descs.get(vid, "")
        if d and not AR_RE.search(inner):
            uq = extract_urdu_first(d)
            if uq:
                inner = f"{inner} | {html.escape(uq, quote=False)}"
                l = f'<a href="https://www.youtube.com/watch?v={vid}">{inner}</a>'
                urdu_enriched += 1
        out.append(l)
        for sec, label in extract_chapters(d):
            ch_line = f'<a href="https://www.youtube.com/watch?v={vid}&amp;t={sec}s">{html.escape(label, quote=False)}\t{html.escape(clean_text(re.sub(r"<.*?>", "", html.unescape(inner))).split("|")[0][:80], quote=False)}</a>'
            if ch_line not in existing_keys:
                existing_keys.add(ch_line)
                new_chapters.append(ch_line)
    print(f"enrich_descriptions: fetched={len(descs)} urdu_enriched={urdu_enriched} chapter_entries_added={len(new_chapters)}")
    return out + new_chapters, urdu_enriched + len(new_chapters)


def validate_lines(lines, cfg):
    excluded_ids = set(cfg.get("excluded_ids", []))
    bad = []
    ids = []
    base_keys = set()
    dups = 0
    priv = 0
    excl = 0
    for idx, l in enumerate(lines, 1):
        m = LINE_RE.match(l)
        if not m:
            bad.append((idx, l[:120]))
            continue
        vid = m.group(1)
        tm = re.search(r'(?:&amp;|&)t=(\d+)s', l)
        key = (vid, tm.group(1) if tm else "")
        if key in base_keys:
            dups += 1
        base_keys.add(key)
        ids.append(vid)
        if "[Private video]" in l or "[Deleted video]" in l:
            priv += 1
        if vid in excluded_ids:
            excl += 1
    print(f"validate: lines={len(lines)} unique_video_ids={len(set(ids))} bad={len(bad)} dups={dups} priv={priv} excluded={excl}")
    for idx, sample in bad[:5]:
        print(f"  bad line {idx}: {sample}")
    return len(bad) == 0 and dups == 0 and priv == 0 and excl == 0


def bump_db_version():
    txt = open(INDEX_PATH, "r", encoding="utf-8").read()
    m = re.search(r'localStorage\.jtr_media_qa_db="(\d+)"', txt)
    if not m:
        print("bump_db: localStorage.jtr_media_qa_db assignment not found")
        return False
    old_v = int(m.group(1))
    new_v = str(old_v + 1)
    txt2 = txt.replace(f'localStorage.jtr_media_qa_db="{old_v}"', f'localStorage.jtr_media_qa_db="{new_v}"')
    txt2 = txt2.replace(f'localStorage.jtr_media_qa_db!="{old_v}"', f'localStorage.jtr_media_qa_db!="{new_v}"')
    if txt2 != txt:
        open(INDEX_PATH, "w", encoding="utf-8", newline="").write(txt2)
        print(f"bump_db: {old_v} -> {new_v}")
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--enrich", action="store_true")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--bump-db", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--api-key", default=os.environ.get("YOUTUBE_API_KEY", ""))
    ap.add_argument("--cookies", default="")
    args = ap.parse_args()

    if not any([args.check, args.sync, args.enrich, args.validate]):
        args.check = True
        args.sync = True
        args.validate = True

    cfg = json.load(open(SOURCES_PATH, "r", encoding="utf-8"))
    lines = load_lines(DATA_PATH)
    changed = 0

    if args.check:
        lines, dead = check_existing(lines, args.workers)
        changed += dead

    if args.sync:
        lines, added = sync_sources(lines, cfg, args.workers)
        changed += added

    if args.enrich:
        if not args.api_key and not args.cookies:
            print("enrich skipped: pass --api-key KEY (or YOUTUBE_API_KEY) or --cookies FILE to avoid YouTube bot checks")
        else:
            lines, enr = enrich_descriptions(lines, args.api_key, args.cookies, args.workers)
            changed += enr

    ok = True
    if args.validate:
        ok = validate_lines(lines, cfg)

    if not args.dry_run and changed > 0:
        save_lines(DATA_PATH, lines)
        print(f"saved {DATA_PATH} ({len(lines)} lines, {os.path.getsize(DATA_PATH)} bytes)")
        if args.bump_db:
            bump_db_version()
    elif args.dry_run:
        print(f"dry_run: no files written (pending changes={changed})")
    else:
        print("no changes needed")

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
