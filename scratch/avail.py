import re, json, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
txt = open('data.AM', encoding='utf-8').read()
ids = list(dict.fromkeys(re.findall(r'v=([\w-]{11})', txt)))
def chk(i):
    u = 'https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=' + i
    try:
        urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20).read()
        return i, 'ok'
    except urllib.error.HTTPError as e:
        return i, e.code
    except Exception as e:
        return i, 'err'
with ThreadPoolExecutor(8) as ex:
    res = dict(ex.map(chk, ids))
json.dump(res, open('scratch/avail.json', 'w'))
import collections
print(collections.Counter(res.values()))
