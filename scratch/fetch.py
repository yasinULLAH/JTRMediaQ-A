import subprocess, json, sys
out = subprocess.run(["yt-dlp","--no-update","--flat-playlist","--dump-json","https://www.youtube.com/playlist?list=PLRNN80ImysR9AK6gGL-M3QqBQ21boSk0X"],capture_output=True)
open('scratch/pl.jsonl','wb').write(out.stdout)
r=[json.loads(l) for l in out.stdout.decode('utf-8').splitlines() if l.strip()]
print(len(r), r[0].keys())
for x in r[:5]+r[-3:]: print(x['id'],'|',x['title'],'|',x.get('availability'),'|',x.get('description'))
import collections
print(collections.Counter(x['title'] for x in r if x['title'].startswith('[')))
