# JTRMediaQ&A

Client-side Urdu / English / Roman-Urdu regex search app (`index.html`, `vid.html`) backed by `data.AM`, indexing public Deobandi / Hanafi fatwa, fiqh, and masail Q&A YouTube videos.

## Architecture & Rules
- `data.AM`: UTF-8 **without BOM**, LF line endings, one entry per line matching:
  `<a href="https://www.youtube.com/watch?v=VIDEO_ID">Title\tOptional Urdu or Channel</a>`
  Timestamped chapter entries use `&amp;t=SECONDSs`.
  Always escape `<`, `>`, `&` in anchor text (`html.escape(..., quote=False)`).
- `index.html`: caches `data.AM` in `localforage` (IndexedDB `JTRMediaQA`, store `jtr_media_qa`) keyed by `localStorage.jtr_media_qa_db`. Other `localStorage` keys are also namespaced (`jtr_media_qa_loada`, `jtr_media_qa_searchT`) to avoid colliding with other `localhost` apps. Whenever `data.AM` is updated, bump `localStorage.jtr_media_qa_db="N"` and `localStorage.jtr_media_qa_db!="N"` (use `--bump-db` on `scripts/update_data.py`). Keep `encodeURIComponent` when passing `video` and `ytube` to `vid.html`.
- `vid.html`: uses `URLSearchParams` and embeds `youtube-nocookie.com/embed/VIDEO_ID` (with `start=SECONDS` when `&t=SECONDSs` is present) instead of redirecting to the full YouTube page; keeps local `file://D:/...` `.mp4` fallback only when opened via `file:`.
- **Content scope**: authentic Deobandi / Hanafi fatwa, fiqh, and masail Q&A only. Exclude Barelvi channels and off-topic playlists/videos (list exclusions in `scripts/sources.json`). Avoid generic whole-episode/session titles (`Episode #`, `Live Masail Session`, `Fiqhour - Date`, `Deeni Rehnumai Part #`) without a specific masla — keep specific clips and timestamped chapter Q&As only.
- **Bot checks**: do **not** attempt to bypass YouTube's `"Sign in to confirm you're not a bot"` gate. `oembed` (`--check`) and `yt-dlp --flat-playlist` (`--sync`) work without triggering it. For full video descriptions and timestamped chapter Q&As (`--enrich`), require either a YouTube Data API v3 key (`--api-key` / `YOUTUBE_API_KEY`) or a user-exported `--cookies` file.
- **Preferences**: no comments in code unless explicitly asked; no automated browser testing unless explicitly asked; stop any background processes and delete temp files before finishing.

## Maintenance Commands
Source playlists and channels live in `scripts/sources.json`. Maintenance logic lives in `scripts/update_data.py`.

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

## Notes
- `yt-dlp` must be on `PATH` for `--sync`. Use Python 3.10+.
- When editing `scripts/sources.json`, keep JTR / AL Mufti Online short-clip sources before full-episode playlists so shorter/cleaner titles win during deduplication.
- Preserve existing rich Urdu + Mufti lines in `data.AM` when running `--sync` (dedup keeps existing lines first).
- As of 2026-12-24: `data.AM` contains **32,703** exact bilingual fatwa/masla entries (97.4% with Urdu + Latin across **12,965** unique public videos and 60 verified Deobandi sources; `localStorage.jtr_media_qa_db="7"`), with generic whole-episode titles, junk chapter labels, and translator `&lt;unk&gt;` tokens removed; validated with 0 bad lines, 0 duplicates, and 0 private/deleted entries.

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
