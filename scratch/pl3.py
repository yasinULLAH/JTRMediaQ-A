import subprocess, json
def run(url):
    p = subprocess.run(["yt-dlp","--no-update","--flat-playlist","--dump-json",url],capture_output=True)
    return [json.loads(l) for l in p.stdout.decode('utf-8').splitlines() if l.strip()]
cid = "UCF1-mFDYIYBXRmZ1Q_cVDHA"
src = {
 'short_clips': "https://www.youtube.com/playlist?list=PLRNN80ImysR9AK6gGL-M3QqBQ21boSk0X",
 'masail_reel': "https://www.youtube.com/playlist?list=PLRNN80ImysR-8dSdWCRSWcYntEuXmw2D4",
 'exclusive': "https://www.youtube.com/playlist?list=PLRNN80ImysR9RSzMy5zOnsZnKRxMA7sA_",
 'complete': "https://www.youtube.com/playlist?list=PLRNN80ImysR-EYVC1iKGp0eL8lmuwvtJe",
 'ch_videos': "https://www.youtube.com/channel/%s/videos" % cid,
 'ch_shorts': "https://www.youtube.com/channel/%s/shorts" % cid,
 'ch_streams': "https://www.youtube.com/channel/%s/streams" % cid,
}
allv = {}
for k, u in src.items():
    r = run(u)
    print(k, len(r), sum(1 for x in r if (x.get('duration') or 0) > 900), 'long')
    json.dump(r, open('scratch/src_%s.json' % k, 'w', encoding='utf-8'), ensure_ascii=False)
