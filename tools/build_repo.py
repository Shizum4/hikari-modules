#!/usr/bin/env python3
"""Builds the Hikari module repo from the folder of hand-downloaded Mochy module posts.

Usage: python3 -I build_repo.py <modules-folder> <output-repo>

Only reads the zips (never extracts them to disk as-is): each kept module is rebuilt as a clean zip, so a
wrapper folder, junk files, odd paths or code are dropped before anything goes in the repo.
"""
import hashlib, io, json, os, re, shutil, sys, unicodedata, zipfile
from PIL import Image

SRC, OUT = sys.argv[1], sys.argv[2]
MODEXT = ('.zip', '.mochyymodule', '.zip_5')
IMGEXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif')
CODE_EXT = {'.apk', '.dex', '.so', '.jar', '.class', '.exe', '.dll', '.wasm', '.js', '.mjs', '.html', '.htm'}
MAX_ZIP = 40 * 1024 * 1024           # the app refuses bigger zips
MAX_UNZIPPED = 250 * 1024 * 1024
MAX_PREVIEWS = 8
EPOCH = 1420070400000                # discord snowflakes count from 2015-01-01

report = {'skipped': [], 'kept': []}


def snow_ms(msgid):
    return (int(msgid) >> 22) + EPOCH


def slugify(text):
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'module'


def clean_author(raw):
    a = (raw or '').strip()
    if not a or a.lower() in {'you', 'tú', 'tu', 'your-name', 'your name', 'custom', 'community', 'none', 'mochy community', 'mochy'}:
        return 'Community'
    return a[:80]


def folder_post_id(name):
    m = re.search(r'\[(\d+)\]\s*$', name)
    return m.group(1) if m else None


def webp_bytes(img, max_side, quality):
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    if img.mode not in ('RGB', 'RGBA'):
        img = img.convert('RGBA' if 'A' in img.mode or 'transparency' in img.info else 'RGB')
    buf = io.BytesIO()
    img.save(buf, 'WEBP', quality=quality, method=5)
    return buf.getvalue()


def to_webp_file(src, dest, max_side, quality):
    try:
        with Image.open(src) as img:
            img.seek(0)
            data = webp_bytes(img.copy(), max_side, quality)
    except Exception:
        return False
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, 'wb') as f:
        f.write(data)
    return True


def to_webp_bytes(raw, dest, max_side, quality):
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.seek(0)
            data = webp_bytes(img.copy(), max_side, quality)
    except Exception:
        return False
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, 'wb') as f:
        f.write(data)
    return True


def safe_member(name):
    if name.endswith('/'):
        return None
    parts = name.replace('\\', '/').split('/')
    if any(p in ('', '.', '..') for p in parts) or name.startswith('/') or ':' in parts[0]:
        return None
    return '/'.join(parts)


def inspect_zip(path):
    """returns (manifest dict, prefix to strip, members) or a reason string it can't be used"""
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        return 'not a zip'
    with z:
        names = [n for n in z.namelist() if safe_member(n)]
        names = [n for n in names if not n.startswith('__MACOSX/') and not n.endswith('.DS_Store')]
        cands = [n for n in names if n.split('/')[-1] == 'manifest.json' and n.count('/') <= 1]
        if not cands:
            return 'no manifest'
        cands.sort(key=lambda n: n.count('/'))
        mf = cands[0]
        prefix = mf[: -len('manifest.json')]
        try:
            m = json.loads(z.read(mf).decode('utf-8', 'replace'))
        except Exception:
            return 'bad manifest'
        if not isinstance(m, dict):
            return 'bad manifest'
        # a stray helper script in the zip is dropped; the app never runs it
        members = [n for n in names if n.startswith(prefix) and os.path.splitext(n)[1].lower() not in ('.py', '.sh', '.bat')]
        total = sum(z.getinfo(n).file_size for n in members)
        if total > MAX_UNZIPPED:
            return 'too big unzipped'
        if 'code' in m or 'codePath' in m or 'packId' in m or 'files' in m:
            return 'carries code'
        bad = [n for n in members if os.path.splitext(n)[1].lower() in CODE_EXT]
        if bad:
            return 'carries code (' + bad[0] + ')'
        return m, prefix, members


def rebuild_zip(src, prefix, members, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dest, 'w') as zout:
        for n in sorted(members):
            info = zin.getinfo(n)
            rel = n[len(prefix):]
            zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = info.compress_type if info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, zin.read(n))


def read_member(path, prefix, rel):
    if not rel or not isinstance(rel, str):
        return None
    rel = rel.lstrip('./')
    with zipfile.ZipFile(path) as z:
        try:
            return z.read(prefix + rel)
        except KeyError:
            return None


# ---------------------------------------------------------------- gather
posts = []
for d in sorted(os.listdir(SRC)):
    p = os.path.join(SRC, d)
    if not os.path.isdir(p):
        continue
    pid = folder_post_id(d)
    title = re.sub(r'\s*\[\d+\]\s*$', '', d).strip()
    files = []
    for f in os.listdir(p):
        m = re.match(r'^(\d+)_(.+)$', f)
        if m:
            files.append((int(m.group(1)), m.group(2), os.path.join(p, f)))
    files.sort()
    posts.append({'pid': pid, 'title': title, 'files': files})

entries = {}      # key -> entry
for post in posts:
    mods = [f for f in post['files'] if f[1].lower().endswith(MODEXT) and not f[1].lower().endswith('.mochypck')]
    images = [f for f in post['files'] if f[1].lower().endswith(IMGEXT)]
    if not mods:
        report['skipped'].append((post['title'], 'no module file in the post'))
        continue
    best = {}   # manifest id -> (msgid, name, path, manifest, prefix, members)
    for msgid, name, path in mods:
        res = inspect_zip(path)
        if isinstance(res, str):
            report['skipped'].append((post['title'] + ' / ' + name, res))
            continue
        m, prefix, members = res
        mid = str(m.get('id') or slugify(post['title']))
        if mid not in best or msgid >= best[mid][0]:
            best[mid] = (msgid, name, path, m, prefix, members)
    for mid, (msgid, name, path, m, prefix, members) in best.items():
        title_l = (m.get('name') or post['title']).lower()
        if 'deprecated' in post['title'].lower() or mid == 'addons':
            report['skipped'].append((post['title'], 'deprecated add-on loader'))
            continue
        if os.path.getsize(path) > 10 * MAX_ZIP:
            report['skipped'].append((post['title'] + ' / ' + name, 'huge'))
            continue
        key = (mid, clean_author(m.get('author')).lower())
        cur = entries.get(key)
        item = {'post': post, 'msgid': msgid, 'path': path, 'm': m, 'prefix': prefix, 'members': members, 'images': images, 'mid': mid, 'versions': 1}
        if cur is None:
            entries[key] = item
        else:
            # the same module in more than one post: the newest file wins, pictures from both stay
            keep, other = (item, cur) if msgid >= cur['msgid'] else (cur, item)
            keep['images'] = sorted(set(keep['images']) | set(other['images']))
            keep['versions'] = cur['versions'] + 1
            keep['other_posts'] = cur.get('other_posts', []) + [other['post']['pid']]
            entries[key] = keep

# ---------------------------------------------------------------- write
if os.path.exists(os.path.join(OUT, 'modules')):
    shutil.rmtree(os.path.join(OUT, 'modules'))
if os.path.exists(os.path.join(OUT, 'media')):
    shutil.rmtree(os.path.join(OUT, 'media'))

used_slugs = set()
used_ids = set()
modules_out = []
for key, e in sorted(entries.items(), key=lambda kv: kv[1]['msgid']):
    m = e['m']
    name = str(m.get('name') or e['post']['title']).strip()
    slug = slugify(e['mid'] if e['mid'] else name)
    base = slug
    n = 2
    while slug in used_slugs:
        slug = f'{base}-{n}'
        n += 1
    used_slugs.add(slug)
    version = str(m.get('version') or '1.0').strip()
    pid = e['post']['pid'] or str(e['msgid'])
    while pid in used_ids:
        pid = str(int(pid) + 1)
    used_ids.add(pid)
    zip_rel = f'modules/{slug}/{slug}-{slugify(version)}.zip'
    rebuild_zip(e['path'], e['prefix'], e['members'], os.path.join(OUT, zip_rel))
    size = os.path.getsize(os.path.join(OUT, zip_rel))
    if size > MAX_ZIP:
        os.remove(os.path.join(OUT, zip_rel))
        shutil.rmtree(os.path.join(OUT, 'modules', slug), ignore_errors=True)
        report['skipped'].append((name, f'zip is {size // 1048576} MB, over the 40 MB the app accepts'))
        used_slugs.discard(slug)
        continue

    media = f'media/{slug}'
    icon = banner = None
    raw = read_member(e['path'], e['prefix'], m.get('icon'))
    if raw and to_webp_bytes(raw, os.path.join(OUT, media, 'icon.webp'), 256, 80):
        icon = f'{media}/icon.webp'
    raw = read_member(e['path'], e['prefix'], m.get('banner'))
    if raw and to_webp_bytes(raw, os.path.join(OUT, media, 'banner.webp'), 1280, 74):
        banner = f'{media}/banner.webp'

    # post screenshots: one copy of each distinct picture, spread over the post's life so the newest looks show up too
    seen, shots = set(), []
    for msgid, fname, fpath in e['images']:
        try:
            h = hashlib.sha1(open(fpath, 'rb').read()).hexdigest()
        except OSError:
            continue
        if h in seen:
            continue
        seen.add(h)
        shots.append(fpath)
    if len(shots) > MAX_PREVIEWS:
        step = (len(shots) - 1) / (MAX_PREVIEWS - 1)
        shots = [shots[round(i * step)] for i in range(MAX_PREVIEWS)]
    previews = []
    for i, fpath in enumerate(shots, 1):
        dest = os.path.join(OUT, media, f'preview-{i}.webp')
        if to_webp_file(fpath, dest, 1280, 72):
            previews.append(f'{media}/preview-{i}.webp')
    if not icon and previews:
        # no icon in the zip: a square crop of the first picture
        with Image.open(os.path.join(OUT, previews[0])) as img:
            side = min(img.size)
            crop = img.crop(((img.width - side) // 2, 0, (img.width - side) // 2 + side, side)).copy()
            os.makedirs(os.path.join(OUT, media), exist_ok=True)
            open(os.path.join(OUT, media, 'icon.webp'), 'wb').write(webp_bytes(crop, 256, 80))
            icon = f'{media}/icon.webp'

    blob = ' '.join([name, str(m.get('description') or ''), e['mid']]).lower()
    has_player = 'player' in m or 'players' in m
    is_source = any(w in blob for w in ('tidal', 'qobuz', 'deezer', 'navidrome', 'lossless', 'streaming', 'nhaccuatui', 'torbox')) or 'resources' in m
    if is_source:
        kind, kind_tag = 'source', 'Sources'
    elif has_player:
        kind, kind_tag = 'player', 'Players'
    elif 'look' in m or 'theme' in m or 'appBackground' in m or 'bar' in m or 'pages' in m:
        kind, kind_tag = 'look', 'Themes'
    else:
        kind, kind_tag = 'other', 'Other'
    tags = [kind_tag]
    words = {
        'Glass': ('glass', 'vitro', 'crystal', 'frost'),
        'Vinyl & discs': ('vinyl', 'disc', 'cd ', 'record', 'turntable'),
        'Cassette & tape': ('cassette', 'tape'),
        'Anime & games': ('miku', 'bocchi', 'kessoku', 'persona', 'undertale', 'ado', 'kafka', 'chiikawa', 'sanrio', 'oguri', 'spiderman', 'bayonetta', 'ellen', 'itachi', 'gta', 'doom', 'balatro', 'hatsune', 'teto', 'waifu', 'anime', 'manga', 'genshin'),
        'Retro & terminal': ('retro', 'terminal', 'crt', 'pixel', 'pip-boy', 'phosphor', 'arcade'),
        'Minimal': ('minimal', 'clean', 'simple'),
        'Lossless': ('lossless', 'hi-res', 'flac', 'qobuz', 'tidal'),
    }
    for tag, keys in words.items():
        if any(k in blob for k in keys):
            tags.append(tag)

    desc = str(m.get('description') or '').strip() or name
    updated = snow_ms(e['msgid'])
    author = clean_author(m.get('author'))
    out = {
        'id': pid,
        'slug': slug,
        'name': name,
        'moduleId': e['mid'],
        'version': version,
        'author': author,
        'description': desc,
        'kind': kind,
        'tags': tags,
        'icon': icon,
        'banner': banner,
        'previews': previews,
        'zip': zip_rel,
        'size': size,
        'updated': updated,
        'versions': e['versions'],
        'origin': {'post': e['post']['pid'], 'title': e['post']['title'], 'file': os.path.basename(e['path']).split('_', 1)[1]},
    }
    if m.get('category'):
        out['category'] = str(m['category'])
    if m.get('subcategory'):
        out['subcategory'] = str(m['subcategory'])
    modules_out.append(out)
    report['kept'].append((slug, version, author, size, len(previews)))

# charts
def score(mod):
    return len(mod['previews']) * 2 + (4 if mod['banner'] else 0) + min(mod['versions'], 10)

by_id = {m['id']: m for m in modules_out}
top = sorted(modules_out, key=score, reverse=True)[:8]
popular = sorted(modules_out, key=lambda x: (x['versions'], len(x['previews'])), reverse=True)[:20]
hires = [m['id'] for m in modules_out if 'Lossless' in m['tags']]
games = [m['id'] for m in modules_out if m['moduleId'] in ('royal-flush-balatro', 'pixelquest', 'doodle-pop-party', 'tape-trader-chart')]
cats = ['Players', 'Themes', 'Sources', 'Anime & games', 'Glass', 'Vinyl & discs', 'Cassette & tape', 'Retro & terminal', 'Minimal', 'Lossless']
cats = [c for c in cats if any(c in m['tags'] for m in modules_out)]

index = {
    'format': 1,
    'name': 'Hikari Modules',
    'updated': max(m['updated'] for m in modules_out),
    'categories': cats,
    'chart': [m['id'] for m in top],
    'popular': [m['id'] for m in popular],
    'collections': {'hi_res': hires, 'minigame': games, 'must_have': [m['id'] for m in top[:5]]},
    'modules': modules_out,
}
with open(os.path.join(OUT, 'index.json'), 'w', encoding='utf-8') as f:
    json.dump(index, f, ensure_ascii=False, indent=1)

json.dump(report, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'report.json'), 'w'), ensure_ascii=False, indent=1)
print('kept', len(modules_out), 'skipped', len(report['skipped']))
