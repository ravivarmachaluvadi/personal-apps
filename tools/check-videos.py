"""Asks YouTube whether every video that Dumbbell Dojo links to is still there. Needs the internet, so it is not part of the other checks.

    python tools/check-videos.py          one line for each video that is gone
    python tools/check-videos.py --all    every video with its channel and title

It uses YouTube's public title lookup (oembed): a deleted or private video has no title. Run it once in a while.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def links():
    t = open(os.path.join(ROOT, 'site', 'dumbbell-dojo.html'), encoding='utf-8').read()
    out = {}
    for ex, v in re.findall(r"^(\w+):\{(?:page:\{[^}]*\},)?video:\{url:'https://www\.youtube\.com/watch\?v=([\w-]{11})'", t, re.M):
        out.setdefault(v, []).append(ex)
    for ex, v in re.findall(r"^  (\w+):\['([\w-]{11})','", t[t.index('/* Videos only, chosen'):t.index('REFS.wmcgill')], re.M):
        out.setdefault(v, []).append(ex)
    return out


def look(v):
    u = 'https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=' + v
    try:
        d = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20))
        return True, '%s: %s' % (d['author_name'], d['title'])
    except urllib.error.HTTPError as e:
        return (False if e.code in (400, 401, 403, 404) else None), 'YouTube answers %d' % e.code
    except Exception as e:                       # no internet is not a missing video
        return None, str(e)[:80]


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    vids = links()
    with ThreadPoolExecutor(3) as pool:
        res = dict(zip(vids, pool.map(look, vids)))
    for v, (ok, what) in res.items():
        if ok is not True or '--all' in sys.argv:
            print('%-7s %s  %s  %s' % ({True: 'ok', False: 'GONE', None: 'unknown'}[ok], v, ', '.join(vids[v]), what))
    gone, unknown = sum(r[0] is False for r in res.values()), sum(r[0] is None for r in res.values())
    print('%d videos for %d exercises: %d gone, %d could not be asked' % (len(vids), sum(map(len, vids.values())), gone, unknown))
    sys.exit(1 if gone or unknown or not vids else 0)


if __name__ == '__main__':
    main()
