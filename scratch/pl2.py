import subprocess, json
def run(url):
    p = subprocess.run(["yt-dlp","--no-update","--flat-playlist","--dump-json",url],capture_output=True)
    return [json.loads(l) for l in p.stdout.decode('utf-8').splitlines() if l.strip()]
r = run("https://www.youtube.com/playlist?list=PLRNN80ImysR-8dSdWCRSWcYntEuXmw2D4")
open('scratch/pl2.jsonl','w',encoding='utf-8').write('\n'.join(json.dumps(x,ensure_ascii=False) for x in r))
print(len(r), r[0]['playlist_title'], r[0]['playlist_channel'], r[0]['playlist_channel_id'])
for x in r[:3]: print(x['id'], x['title'], x['channel'])
cid = r[0]['playlist_channel_id']
ch = run("https://www.youtube.com/channel/%s/playlists" % cid)
for x in ch: print(x.get('id'), x.get('title'), x.get('url'))
json.dump(ch, open('scratch/chplaylists.json','w',encoding='utf-8'), ensure_ascii=False)
