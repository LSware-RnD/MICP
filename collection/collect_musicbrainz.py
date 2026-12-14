"""Build the recording-work reference graph from the MusicBrainz API.

Offline (default): rebuild the graph from the API responses shipped in data/raw/musicbrainz_api_cache
and compare it with data/processed/reference_graph.json. No network access.

  python -B -X utf8 collection/collect_musicbrainz.py

Online: collect a new snapshot. Responses are stored byte for byte in the cache directory, one request
per 1.1 seconds. MusicBrainz asks API clients to identify themselves, so --contact is required.

  python -B -X utf8 collection/collect_musicbrainz.py --online --contact "you@example.org" \
      --cache data/raw/new_cache --out data/new_snapshot

A new snapshot differs from the shipped one because MusicBrainz is edited continuously.

Collection rule
  1. For each artist in ARTISTS, search the artist (name, type, country) and take the single best match.
  2. Page through the artist's recordings (inc=work-rels+isrcs, 100 per page) up to the cap:
     1,500 recordings for Korean artists, 3,000 for the others.
  3. Keep recording-work relations of type "performance" only (TYPE below).
  4. The first 14 artists are always collected. The remaining artists are reserves, used in the listed
     order only while the number of recordings linked to a work is below 7,500.

Standard library only.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = 'https://musicbrainz.org/ws/2/'
TYPE = 'a3005666-a872-32c3-ad06-98af558e99b0'   # recording-work relation type "performance"
ARTISTS = [
    ('BTS', 'group', 'KR'), ('BLACKPINK', 'group', 'KR'), ('IU', 'person', 'KR'),
    ('TWICE', 'group', 'KR'), ('Red Velvet', 'group', 'KR'), ('EXO', 'group', 'KR'),
    ('SEVENTEEN', 'group', 'KR'), ('Stray Kids', 'group', 'KR'), ('NewJeans', 'group', 'KR'),
    ('aespa', 'group', 'KR'), ('SHINee', 'group', 'KR'),
    ('The Beatles', 'group', 'GB'), ('Taylor Swift', 'person', 'US'), ('ABBA', 'group', 'SE'),
    # reserve artists (rule 4)
    ('Queen', 'group', 'GB'), ('Michael Jackson', 'person', 'US'), ('Beyonce', 'person', 'US'),
]
ALWAYS = 14
LINKED_TARGET = 7500
CAP_KR, CAP_OTHER = 1500, 3000
SPACING = 1.1


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class HttpCache:
    """Stores each response byte for byte under sha256(url)[:24]; a cached response is never refetched."""

    def __init__(self, directory, online=False, contact=None):
        self.directory, self.online, self.contact = directory, online, contact
        directory.mkdir(parents=True, exist_ok=True)
        self.log = directory.parent / 'http_attempts.jsonl'
        self.last = 0.0
        self.used = []

    def get(self, url):
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        payload_path, meta_path = self.directory / (key + '.json'), self.directory / (key + '.meta.json')
        if payload_path.exists() and meta_path.exists():
            payload = payload_path.read_bytes()
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
            if hashlib.sha256(payload).hexdigest() != meta['sha256']:
                raise RuntimeError('cached response does not match its recorded sha256: ' + key)
            self.used.append({**meta, 'cache_hit': True})
            return json.loads(payload)
        if not self.online:
            raise RuntimeError('response not in cache (run with --online to fetch): ' + url)
        headers = {'User-Agent': f'uncertainty-preserving-resolver/1.0 ( {self.contact} )', 'Accept': 'application/json'}
        for attempt in range(4):
            time.sleep(max(0.0, self.last + SPACING - time.monotonic()))
            self.last = time.monotonic()
            entry = {'url': url, 'started_at_utc': now(), 'attempt': attempt + 1, 'method': 'GET'}
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25) as r:
                    payload = r.read()
                    entry['http_status'] = r.status
                data = json.loads(payload)
                meta = {'url': url, 'retrieved_at_utc': now(), 'http_status': entry['http_status'],
                        'sha256': hashlib.sha256(payload).hexdigest(), 'cache_key': key, 'post_body': None}
                payload_path.write_bytes(payload)
                save(meta_path, meta)
                self.used.append({**meta, 'cache_hit': False})
                self._log(entry)
                return data
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
                entry['http_status'] = getattr(e, 'code', None)
                entry['error'] = str(e)
                self._log(entry)
                if getattr(e, 'code', None) not in (None, 429, 500, 502, 503, 504) or attempt == 3:
                    raise
                wait = 2 ** (attempt + 1)
                if hasattr(e, 'headers'):
                    try:
                        wait = max(wait, int(e.headers.get('Retry-After', '0')))
                    except ValueError:
                        pass
                print('HTTP retry', entry['http_status'], 'wait', wait, flush=True)
                time.sleep(wait)

    def _log(self, entry):
        with self.log.open('a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def provenance(self):
        return {'responses_used': len(self.used),
                'cache_hits_this_run': sum(r['cache_hit'] for r in self.used),
                'retrieval_dates_utc': sorted({r['retrieved_at_utc'][:10] for r in self.used})}


def wilson(k, n, z=1.959963984540054):
    if not n:
        return None, None
    p = k / n
    a = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / a
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / a
    return max(0.0, mid - half), min(1.0, mid + half)


def collect(client, out):
    artists, recordings, works = [], {}, {}
    for i, (label, kind, country) in enumerate(ARTISTS):
        if i >= ALWAYS and sum(bool(r['observed_work_mbids']) for r in recordings.values()) >= LINKED_TARGET:
            break
        query = f'artist:"{label}" AND type:{kind} AND country:{country}'
        found = client.get(API + 'artist/?' + urllib.parse.urlencode({'query': query, 'limit': 10, 'fmt': 'json'}))
        candidates = sorted(found.get('artists', []), key=lambda a: -int(a.get('score', 0)))
        if not candidates or (len(candidates) > 1 and candidates[0].get('score') == candidates[1].get('score')):
            raise RuntimeError('Ambiguous artist: ' + label)
        a = candidates[0]
        detail = client.get(API + 'artist/' + a['id'] + '?' + urllib.parse.urlencode({'inc': 'url-rels', 'fmt': 'json'}))
        wd = sorted({rel['url']['resource'].split('/')[-1] for rel in detail.get('relations', [])
                     if rel.get('target-type') == 'url' and 'wikidata.org/wiki/Q' in rel.get('url', {}).get('resource', '')})
        cap = CAP_KR if country == 'KR' else CAP_OTHER
        info = {'label': label, 'artist_mbid': a['id'], 'api_name': a['name'], 'country': country,
                'query': query, 'cap': cap, 'wikidata_qids_from_artist_url': wd,
                'artist_url_mapping_is_not_proof_of_relation_independence': True}
        offset, total = 0, None
        while total is None or offset < min(total, cap):
            page = client.get(API + 'recording/?' + urllib.parse.urlencode(
                {'artist': a['id'], 'inc': 'work-rels+isrcs', 'limit': min(100, cap - offset), 'offset': offset, 'fmt': 'json'}))
            total = page['recording-count']
            batch = page.get('recordings', [])
            if not batch:
                break
            for r in batch:
                rid = r['id']
                if rid not in recordings:
                    rels = [x for x in r.get('relations', []) if x.get('target-type') == 'work' and x.get('type-id') == TYPE]
                    recordings[rid] = {'title': r['title'], 'uri': 'https://musicbrainz.org/recording/' + rid,
                                       'isrcs': r.get('isrcs', []), 'artist_labels': [],
                                       'observed_work_mbids': sorted({x['work']['id'] for x in rels}),
                                       'medley_attribute': any('medley' in x.get('attributes', []) for x in rels),
                                       'relations': [{'work_mbid': x['work']['id'], 'attributes': x.get('attributes', [])} for x in rels]}
                    for rel in rels:
                        works[rel['work']['id']] = rel['work']
                if label not in recordings[rid]['artist_labels']:
                    recordings[rid]['artist_labels'].append(label)
            offset += len(batch)
            print(label, offset, '/', total, flush=True)
        info.update({'retrieved': offset, 'api_recording_count': total, 'catalogue_complete': offset >= total})
        artists.append(info)
    save(out / 'artists.json', artists)
    save(out / 'reference_graph.json', {'source': 'MusicBrainz', 'recordings': recordings, 'works': works})
    linked = sum(bool(r['observed_work_mbids']) for r in recordings.values())
    save(out / 'collection_manifest.json', {
        'updated_at_utc': now(),
        'measured': {'artists': len(artists), 'unique_recordings': len(recordings), 'unique_linked_recordings': linked},
        'chosen': {'artist_selection': 'K-pop priority; selected overseas comparators; not probability sampled',
                   'korean_catalogue_cap': CAP_KR, 'overseas_catalogue_cap': CAP_OTHER, 'request_spacing_seconds': SPACING,
                   'reserve_rule': f'After {ALWAYS} artists, use listed reserves until >={LINKED_TARGET} linked recordings; based on count only',
                   'relation_type': TYPE},
        'provenance': client.provenance()})
    rows = []
    for a in artists:
        items = [r for r in recordings.values() if a['label'] in r['artist_labels']]
        absent = sum(not r['observed_work_mbids'] for r in items)
        lo, hi = wilson(absent, len(items))
        rows.append({'artist': a['label'], 'country': a['country'], 'unique_recordings': len(items),
                     'linked_recordings': len(items) - absent, 'unlinked_recordings': absent,
                     'catalogue_complete': a['catalogue_complete'],
                     'unlinked_percent': round(100 * absent / len(items), 2) if items else None,
                     'wilson95_low_percent': None if lo is None else round(100 * lo, 2),
                     'wilson95_high_percent': None if hi is None else round(100 * hi, 2)})
    with (out / 'artist_coverage.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print('collection complete: artists', len(artists), 'recordings', len(recordings), 'linked', linked, 'works', len(works), flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--online', action='store_true', help='fetch responses that are not in the cache')
    ap.add_argument('--contact', help='contact address sent in the User-Agent (required with --online)')
    ap.add_argument('--cache', default=str(ROOT / 'data' / 'raw' / 'musicbrainz_api_cache'))
    ap.add_argument('--out', default=str(ROOT / 'data' / 'rebuilt'))
    args = ap.parse_args()
    if args.online and not args.contact:
        ap.error('--online requires --contact (MusicBrainz API etiquette)')
    out = Path(args.out)
    collect(HttpCache(Path(args.cache), args.online, args.contact), out)
    shipped = ROOT / 'data' / 'processed' / 'reference_graph.json'
    built = out / 'reference_graph.json'
    print('rebuilt  sha256', sha(built))
    if shipped.exists():
        print('shipped  sha256', sha(shipped))
        print('identical to data/processed/reference_graph.json:', sha(built) == sha(shipped))
