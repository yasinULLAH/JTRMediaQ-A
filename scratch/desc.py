import json, subprocess
from concurrent.futures import ThreadPoolExecutor
r = [json.loads(l) for l in open('scratch/pl.jsonl', encoding='utf-8')]
def get(x):
    for _ in range(3):
        p = subprocess.run(['yt-dlp','--no-update','--skip-download','--print','%(description)s','https://www.youtube.com/watch?v='+x['id']], capture_output=True)
        d = p.stdout.decode('utf-8','ignore').strip()
        if p.returncode == 0:
            return x['id'], d
    return x['id'], None
with ThreadPoolExecutor(8) as ex:
    res = dict(ex.map(get, r))
json.dump(res, open('scratch/desc.json','w',encoding='utf-8'), ensure_ascii=False)
print(len(res), sum(1 for v in res.values() if v is None))
