import json, subprocess
res = json.load(open('scratch/avail.json'))
bad = [i for i, v in res.items() if v != 'ok']
import random
random.seed(1)
for i in random.sample(bad, 6) + random.sample([i for i,v in res.items() if v=='ok'], 2):
    p = subprocess.run(['yt-dlp','--no-update','--skip-download','--print','%(title)s|%(availability)s','https://www.youtube.com/watch?v='+i], capture_output=True)
    print(i, res[i], p.stdout.decode('utf-8','ignore').strip()[:80], '|', p.stderr.decode('utf-8','ignore').strip().splitlines()[-1][:120] if p.stderr.strip() else '')
