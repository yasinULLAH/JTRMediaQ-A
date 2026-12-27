# JTRMediaQ&A

Client-side Urdu / English / Roman-Urdu regex search app (`index.html`, `vid.html`) backed by `data.AM`, indexing public Deobandi / Hanafi fatwa, fiqh, and masail Q&A YouTube videos.

## Architecture & Rules
- `data.AM`: UTF-8 **without BOM**, LF line endings, one entry per line matching:
  `<a href="https://www.youtube.com/watch?v=VIDEO_ID">Title\tOptional Urdu or Channel</a>`
  Timestamped chapter entries use `&amp;t=SECONDSs`.
  Always escape `<`, `>`, `&` in anchor text (`html.escape(..., quote=False)`).
- `index.html`: caches `data.AM` in `localforage` (IndexedDB `JTRMediaQA`, store `jtr_media_qa`) keyed by `localStorage.jtr_media_qa_db`. Other `localStorage` keys are also namespaced (`jtr_media_qa_loada`, `jtr_media_qa_searchT`) to avoid colliding with other `localhost` apps. Whenever `data.AM` is updated, bump `localStorage.jtr_media_qa_db="N"` and `localStorage.jtr_media_qa_db!="N"` (use `--bump-db` on `scripts/update_data.py`). Keep `encodeURIComponent` when passing `video` and `ytube` to `vid.html`.
- `vid.html`: uses `URLSearchParams` and embeds `youtube-nocookie.com/embed/VIDEO_ID` (with `start=SECONDS` when `&t=SECONDSs` is present) instead of redirecting to the full YouTube page; keeps local `file://D:/...` `.mp4` fallback only when opened via `file:`.
- **Content scope**: authentic Deobandi / Hanafi fatwa, fiqh, and masail Q&A only. Exclude Barelvi channels and off-topic playlists/videos (list exclusions in `scripts/sources.json`). Generic whole-episode/session titles (`Episode #`, `Live Masail Session`, `Fiqhour - Date`, `Deeni Rehnumai Part #`) are included **only** as per-question timestamped chapter entries (`&amp;t=SECONDSs`), never as bare links. Keep specific clips and timestamped chapter Q&As only.
- **Bot checks**: do **not** attempt to bypass YouTube's `"Sign in to confirm you're not a bot"` gate. `oembed` (`--check`) and `yt-dlp --flat-playlist` (`--sync`) work without triggering it. For full video descriptions and timestamped chapter Q&As (`--enrich`), require either a YouTube Data API v3 key (`--api-key` / `YOUTUBE_API_KEY`) or a user-exported `--cookies` file.
- **Preferences**: no comments in code unless explicitly asked; no automated browser testing unless explicitly asked; stop any background processes and delete temp files before finishing.

## Maintenance Commands
Source playlists and channels live in `scripts/sources.json`. Maintenance logic lives in `scripts/update_data.py`; long-session tooling lives in `scripts/audit_missing.py`, `scripts/deep_enrich.py`, `scripts/export_for_gemini.py`, `scripts/split_gemini_tasks.py`, and `scripts/import_gemini.py`.

Check all existing links (oEmbed), pull any new clips from all configured playlists/channels, validate format, and bump `index.html`'s cache version if anything changed:
```powershell
python scripts/update_data.py --check --sync --validate --bump-db
```

Dry run (report dead links and newly arrived videos without modifying files):
```powershell
python scripts/update_data.py --check --sync --validate --dry-run
```

Validate `data.AM` only:
```powershell
python scripts/update_data.py --validate
```

Enrich Urdu question lines and expand timestamped Q&A chapters from video descriptions (requires API key or cookies):
```powershell
python scripts/update_data.py --enrich --api-key YOUR_KEY --validate --bump-db
python scripts/update_data.py --enrich --cookies cookies.txt --validate --bump-db
```

## Long-Session Timestamping Workflow (the "remaining videos" pipeline)
Goal: every long (>= 10 min) fatwa/fiqha/masail session ends up in `data.AM` as exact per-question `&amp;t=SECONDSs` entries with **four text fields**: Roman-Urdu, English, Urdu script, and Arabic script.

1. **Audit** — inventory every source video against `data.AM` (durations from `yt-dlp --flat-playlist`), classify why each is missing:
   ```powershell
   python scripts/audit_missing.py            # caches source dump to scripts/cache/, writes missing_report.json
   ```
   Only videos whose title matches `QA_RE` or a session pattern (`SESSION_TITLE_RE`) are targets; bayans, dars, events, ceremonies stay excluded.
2. **Auto-enrich (chapters)** — for targets that have YouTube chapters/key-moments, entries are generated automatically:
   ```powershell
   python scripts/deep_enrich.py --mode missing --write    # videos missing from data.AM
   python scripts/deep_enrich.py --mode partial --write    # existing videos with incomplete chapters
   ```
   Flags: `--workers 3` (parallel), `--fresh` (ignore resume state), `--limit N`, `--ids v1,v2`, `--sources key1,key2`, `--min-dur 600`, `--with-captions` (transcript-based segmentation fallback for chapter-less videos, throttled by YouTube 429s). The script stops/resumes safely via `scripts/cache/deep_enrich_state.json`; meta is cached per video under `scripts/cache/video_meta/`. Junk chapters (Intro/Ads/recitations/announcements/tour dates) are filtered by `JUNK_TITLE_RE`; generic session base lines are replaced by their chapters unless `--keep-base`.
3. **Gemini handoff** (for videos with no chapters/captions — old streams, Deeni Rehnumai, Jatrabari): export the remaining targets and hand them to Gemini's agentic computer task:
   ```powershell
   python scripts/export_for_gemini.py --scope all-targets --out gemini/gemini_tasks.json
   python scripts/split_gemini_tasks.py --parts 5 --done-dirs "gemini/gemini_out"
   ```
   `PROMPT_FOR_GEMINI.txt` is the single shared prompt (it references per-video JSON outputs). The split files `gemini_tasks_1..N.json` are duration-balanced; each Gemini account works one file; `--done-dirs` excludes videos whose `<video_id>.json` already exists plus videos already well-covered (>= 25 timestamps in `data.AM`).
4. **Gemini output contract** — one `<video_id>.json` per video:
   ```json
   {"video_id": "...", "url": "...", "duration_sec": 1182, "chapters": [
     {"t": 22, "q_en": "...", "q_ur": "...", "q_ar": "...", "q_rom": "...", "tags": ["..."]}]}
   ```
   `t` = integer seconds, ascending; ALL FOUR question fields required (`q_en` English, `q_ur` Urdu/Perso-Arabic script — or the channel's own script for Pashto/Bengali channels, `q_ar` Arabic translation, `q_rom` Roman-Urdu ASCII). Empty `chapters` array when a video has no qualifying segments.
5. **Import back** — merge Gemini outputs into `data.AM`, validate, bump DB:
   ```powershell
   python scripts/import_gemini.py --files "gemini/gemini_out/*.json" --write
   python scripts/import_gemini.py --files <folder>/*.json --write --update   # rebuild existing entries with all 4 languages
   ```
   Dedup: skips chapters within ±2s of an existing timestamp for the same video; drops junk labels; `--update` replaces an existing entry's text only when the JSON has all four fields. Accepts `HH:MM:SS`, `MM:SS`, or integer seconds.
6. **Pending**: the first 197 Gemini-imported videos (2,653 entries) have Roman+Urdu only — re-run them later with the 4-field prompt and `--update` to add English + Arabic.

## Bot-Check / Network Notes (learned the hard way)
- `yt-dlp` full metadata works without cookies on this connection using `--extractor-args "youtube:player_client=android_vr"`; that client also returns chapters/key-moments.
- Caption (timedtext) downloads require TLS impersonation: install `curl-cffi==0.14.0` (0.17+ is unsupported by yt-dlp 2026.07). Even then YouTube 429-throttles timedtext — caption passes must be small and infrequent.
- Never bypass the "Sign in to confirm you're not a bot" gate; `deep_enrich.py` pauses 30s per block and aborts after 8 consecutive blocks, saving resume state.
- `oembed` checks and `--flat-playlist` remain bot-safe.

## Notes
- `yt-dlp` must be on `PATH` for `--sync`. Use Python 3.10+.
- When editing `scripts/sources.json`, keep JTR / AL Mufti Online short-clip sources before full-episode playlists so shorter/cleaner titles win during deduplication.
- Preserve existing rich Urdu + Mufti lines in `data.AM` when running `--sync` (dedup keeps existing lines first).
- `scripts/cache/`, `gemini/*.json`, and `__pycache__/` are git-ignored; `gemini/PROMPT_FOR_GEMINI.txt` and the maintenance scripts are tracked.
- Chapter entry format (matches `parseEntryLine` in `index.html`): `Roman | English | Urdu | Arabic\tChannel | Session Title` with `&amp;t=SECONDSs` in the href; Urdu text is HTML-escaped (`html.escape(..., quote=False)`); UTF-8 without BOM, LF endings.
- As of 2026-12-27: `data.AM` contains **35,356** bilingual/multilingual fatwa/masla entries across **13,151** unique videos (`localStorage.jtr_media_qa_db="8"`); 2,653 entries imported from the first Gemini batch (197 videos); 2,663 sessions queued across `gemini_tasks_1..5.json` for the multi-account Gemini run; 330 long videos already well-covered (>= 25 chapters) and excluded from the queue.

---

## 🤲 Dua for Acceptance | دعائے قبولیت

> **وَإِذْ يَرْفَعُ إِبْرَاهِيمُ الْقَوَاعِدَ مِنَ الْبَيْتِ وَإِسْمَاعِيلُ رَبَّنَا تَقَبَّلْ مِنَّا ۖ إِنَّكَ أَنتَ السَّمِيعُ الْعَلِيمُ**
>
> *"Wa idh yarfa'u Ibrāhīmu al-qawā'ida mina al-bayti wa Ismā'īl, Rabbana taqabbal minnā innaka anta as-Samī'u al-'Alīm."*
>
> **Translation:** "And [mention] when Ibrāhīm was raising the foundations of the House and Ismā'īl, [saying], 'Our Lord, accept [this] from us. Indeed, You are the Hearing, the Knowing.'" — **Surah Al-Baqarah 2:127**

**Urdu:** اے اللہ! ہماری اس محنت اور خدمت کو ہم سے قبول فرما، بے شک تو خوب سننے والا اور خوب جاننے والا ہے۔ یا اللہ! اس پروجیکٹ کو ہمارے لیے ذخیرۂ آخرت بنا اور ہماری اس کاوش کو قبولِ عام و تام سے نواز۔ آمین ثم آمین یا رب العالمین۔

**Dua:** *Allāhumma taqabbal minnā hādhihi al-khidmah, wa-j'alhā dhukhran lanā wa 'ilman nāfi'an wa ṣadaqatan jāriyatan, bi-qabūlin 'āmm tāmm, innaka anta as-Samī'u al-'Alīm. Āmīn.*

> *"Our Lord, accept this from us. Indeed, You are the Hearing, the Knowing."* — **Surah Al-Baqarah 2:127**
