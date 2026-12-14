"""Scale experiments for the uncertainty-preserving response model.

Offline only: the MusicBrainz graph collected on 2026-10-30 (data/processed/reference_graph.json)
is the reference. All institutions, wrong relations, negations, completeness declarations
and failures are simulated.

  python -B -X utf8 experiments/run_experiments.py                 # all groups (about 1 minute, 7 processes)
  python -B -X utf8 experiments/run_experiments.py --only E-repro  # one group
  python -B -X utf8 experiments/run_experiments.py --out results/rerun

Every run evaluates, on the SAME collected responses of each query, the comparison methods
(union, simple list comparisons, negation-only, negation + declaration) and the full proposal
with ablations, so differences come only from the judgment rules.
"""
import argparse
import collections
import csv
import gzip
import hashlib
import json
import math
import platform
import random
import socket
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from resolver import core, rules   # noqa: E402

GRAPH = ROOT / 'data' / 'processed' / 'reference_graph.json'
ARTISTS = ROOT / 'data' / 'processed' / 'artists.json'
OUT = ROOT / 'results' / 'scale'
SCHEME = 'MusicBrainz-recording-MBID'
SEEDS = [7, 8, 9, 10, 11]
METHODS = ['union', 'simple_closed_world', 'simple_nonempty', 'negation_only', 'negation_declaration',
           'full', 'full_minus_negation', 'full_minus_declaration', 'full_minus_divergence',
           'full_minus_partial', 'full_minus_claimant']


def prohibit_network(*args, **kwargs):
    raise RuntimeError('Network prohibited: offline experiment')


socket.socket.connect = prohibit_network
socket.create_connection = prohibit_network


def base_cfg(**kw):
    """Simulation variables (not measurements of real institutions).

    n_sources   number of sources (2 = owner institution + one secondary institution)
    owner_hold  probability that the owner institution holds a reference relation
    other_hold  same for the secondary institution(s)
    deny        share of queries the secondary institution refuses (access restriction)
    inj         share of jointly held queries where one institution swaps in a wrong relation
    neg_mode    who provides explicit negations: both / changed_only / opposing_only / none /
                prob (each side with probability neg_prob) / shared_error (both hold the wrong relation)
    declare     completeness declarations: none / accurate / naive
    forwarder   add a lookup point that forwards the owner's claims with claimant attribution
    retry       retry a transiently failed call once
    """
    cfg = {'n_sources': 2, 'owner_hold': .85, 'other_hold': .70, 'deny': .05, 'inj': .05,
           'neg_mode': 'both', 'neg_prob': 1.0, 'declare': 'none', 'forwarder': False, 'retry': False}
    cfg.update(kw)
    return cfg


def owner(rid):
    """Each recording is assigned to one of two owner institutions by hash."""
    return 'VIRTUAL-A' if int(hashlib.sha256(rid.encode()).hexdigest(), 16) % 2 else 'VIRTUAL-B'


class PairedNet:
    """The same request gets the same simulated event under every method and condition."""

    def __init__(self, seed, fail_rate):
        self.seed, self.fail_rate, self.calls = seed, fail_rate, 0

    def call(self, provider, op, key):
        self.calls += 1
        token = f'{self.seed}|{provider.name}|{op}|{key}'
        rng = random.Random(int(hashlib.sha256(token.encode()).hexdigest(), 16))
        if rng.random() < self.fail_rate:
            return {'type': 'error', 'code': 'upstream_unavailable', 'provider': provider.name}, 500.
        return provider.handle(op, key), rng.lognormvariate(math.log(40) - .5 ** 2 / 2, .5)


class RetryNet:
    """One retry of a transiently failed call with an independent outcome."""

    def __init__(self, seed, p):
        self.first, self.second = PairedNet(seed + 10000, p), PairedNet(seed + 30000, p)
        self.retries = 0

    @property
    def calls(self):
        return self.first.calls + self.second.calls

    def call(self, provider, op, key):
        r, d = self.first.call(provider, op, key)
        if r.get('type') == 'error' and r.get('code') == 'upstream_unavailable':
            self.retries += 1
            r2, d2 = self.second.call(provider, op, key)
            return r2, d + d2
        return r, d


def hrng(*parts):
    return random.Random(int(hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest(), 16))


def make_world(graph, seed, cfg):
    """Distribute the reference graph over simulated institutions and inject wrong relations."""
    rng = random.Random(seed)
    extras = [f'VIRTUAL-D{i}' for i in range(1, cfg['n_sources'] - 1)]
    names = ['VIRTUAL-A', 'VIRTUAL-B', 'VIRTUAL-C'] + extras
    w = core.World()
    w.providers = {n: core.Provider(n) for n in names}
    w.registry = core.Registry()
    w.reference = {rid: set(r['observed_work_mbids']) for rid, r in graph['recordings'].items()
                   if r['observed_work_mbids']}
    for name in ('VIRTUAL-A', 'VIRTUAL-B'):
        for op in ('recording', 'embodies'):
            w.registry.register(SCHEME, op, w.providers[name], lambda rid, n=name: owner(rid) == n)
    w.registry.register(SCHEME, 'embodies', w.providers['VIRTUAL-C'])
    for n in extras:
        w.registry.register(SCHEME, 'embodies', w.providers[n])
    xr = {n: hrng(seed, n, 'holding') for n in extras}
    c = w.providers['VIRTUAL-C']
    for rid, r in sorted(graph['recordings'].items()):
        a = w.providers[owner(rid)]
        a.recordings[rid] = r['uri']
        for wid in sorted(r['observed_work_mbids']):
            if rng.random() < cfg['owner_hold']:
                a.embodies.setdefault(rid, set()).add(wid)
            if rng.random() < cfg['other_hold']:
                c.embodies.setdefault(rid, set()).add(wid)
            for n in extras:
                if xr[n].random() < cfg['other_hold']:
                    w.providers[n].embodies.setdefault(rid, set()).add(wid)
    c.restricted = set(rng.sample(sorted(w.reference), int(len(w.reference) * cfg['deny'])))

    # ---- injection: in a share of the jointly held queries one institution replaces a
    #      relation with an unrelated work
    rng2 = random.Random(seed + 20261030)
    eligible = [r for r in sorted(w.reference)
                if w.providers[owner(r)].embodies.get(r, set()) & c.embodies.get(r, set())]
    shuffled = eligible.copy()
    rng2.shuffle(shuffled)
    selected = shuffled[:int(len(eligible) * cfg['inj'])]
    work_ids = sorted(graph['works'])
    w.expected_conflicts, w.injected = {}, {}
    for rid in selected:
        rr = hrng(seed, rid, 'injection')
        a = w.providers[owner(rid)]
        src, other = (a, c) if rr.random() < .5 else (c, a)
        removed = rr.choice(sorted(src.embodies[rid] & other.embodies[rid]))
        bad = rr.choice([x for x in work_ids if x not in w.reference[rid]])
        src.embodies[rid].remove(removed)
        src.embodies[rid].add(bad)
        mode = cfg['neg_mode']
        neg_src = mode in ('both', 'changed_only')
        neg_other = mode in ('both', 'opposing_only')
        if mode == 'shared_error':
            other.embodies[rid].discard(removed)
            other.embodies[rid].add(bad)
        if mode == 'prob':
            q = hrng(seed, rid, 'negprob')
            neg_src, neg_other = q.random() < cfg['neg_prob'], q.random() < cfg['neg_prob']
        if neg_src:
            src.not_embodies[rid] = {removed}
        if neg_other:
            other.not_embodies[rid] = {bad}
        w.expected_conflicts[rid] = {removed, bad}
        w.injected[rid] = {'removed': removed, 'bad': bad, 'src': src.name, 'other': other.name,
                           'neg_src': neg_src, 'neg_other': neg_other}

    # ---- a lookup point that forwards the owner's claims with claimant attribution
    if cfg['forwarder']:
        agg = core.Provider('VIRTUAL-AGG')
        w.providers['VIRTUAL-AGG'] = agg
        w.registry.register(SCHEME, 'embodies', agg)
        for rid in sorted(w.reference):
            own = w.providers[owner(rid)]
            ws = set(own.embodies.get(rid, ()))
            if ws:
                agg.embodies[rid] = ws
                agg.claimants[rid] = {x: own.name for x in ws}

    # ---- completeness declarations
    if cfg['declare'] != 'none':
        secondaries = [w.providers['VIRTUAL-C']] + [w.providers[n] for n in extras]
        for rid in sorted(w.reference):
            for p in [w.providers[owner(rid)]] + secondaries:
                lst = p.embodies.get(rid, set())
                if cfg['declare'] == 'accurate' and lst == w.reference[rid]:
                    p.closed_lists[rid] = rules.declaration(rid)
                elif cfg['declare'] == 'naive' and lst:
                    p.closed_lists[rid] = rules.declaration(rid)
    w.n_eligible = len(eligible)
    return w


def simple_flags(claims, nonempty_only):
    """Simple list comparison: flag every relation that is not in all compared lists."""
    lists = [s for s in claims.values() if s or not nonempty_only]
    if len(lists) < 2:
        return set()
    return set().union(*lists) - set.intersection(*lists)


def evaluate_query(world, rid, net):
    """Collect once, then apply every method to the same collected evidence.

    Returns per method (flagged relations, whether the query carries any alert).
    """
    resp, _ = rules.resolve(world, net, rid, subject_scheme=SCHEME, include_work_details=False)
    claims = {p: set(ws) for p, ws in resp['claims'].items()}
    negs = {p: set(ws) for p, ws in resp['negative_claims'].items()}
    closed, cmaps = resp['closed_list_declarations'], resp['claimant_attribution']
    partial = resp['lookup_status'] != 'complete'
    returned = set(resp['works'])
    full_flags = set(resp['relation_conflicts'])
    full_div = bool(resp['divergences'])

    def j(**kw):
        works, conflicts, divs, _, _ = rules.judge(claims, negs, cmaps, rid, closed, **kw)
        return works, set(conflicts), bool(divs)

    out = {}
    out['union'] = (set(), False)
    f = simple_flags(claims, False); out['simple_closed_world'] = (f, bool(f))
    f = simple_flags(claims, True); out['simple_nonempty'] = (f, bool(f))
    _, f, _ = j(use_closed=False, use_divergence=False); out['negation_only'] = (f, bool(f))
    _, f, _ = j(use_divergence=False); out['negation_declaration'] = (f, bool(f))
    out['full'] = (full_flags, bool(full_flags) or partial or full_div)
    _, f, d = j(use_negation=False); out['full_minus_negation'] = (f, bool(f) or partial or d)
    _, f, d = j(use_closed=False); out['full_minus_declaration'] = (f, bool(f) or partial or d)
    out['full_minus_divergence'] = (full_flags, bool(full_flags) or partial)
    out['full_minus_partial'] = (full_flags, bool(full_flags) or full_div)
    works_nc, f, d = j(use_claimants=False); out['full_minus_claimant'] = (f, bool(f) or partial or d)
    reasons = sorted({u.get('code') for u in resp['unresolved']})
    return resp, returned, out, partial, full_div, reasons, works_nc


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return (float('nan'), float('nan'), float('nan'))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (100 * p, 100 * (c - h), 100 * (c + h))


def run_job(job):
    """One (group, label, seed, cfg, failure list)."""
    graph = json.loads(GRAPH.read_text(encoding='utf-8'))
    queries = sorted(r for r, x in graph['recordings'].items() if x['observed_work_mbids'])
    seed, cfg = job['seed'], job['cfg']
    world = make_world(graph, seed, cfg)
    rows, status_rows, perq = [], [], []
    for p in job['failures']:
        c = {m: collections.Counter() for m in METHODS}
        st = collections.Counter()
        t0 = time.perf_counter()
        retries = 0
        for rid in queries:
            net = RetryNet(seed, p) if cfg['retry'] else PairedNet(seed + 10000, p)
            resp, returned, out, partial, div, reasons, works_nc = evaluate_query(world, rid, net)
            if cfg['retry']:
                retries += net.retries
            inj = world.injected.get(rid)
            ref = world.reference[rid]
            wrong = returned - ref
            for m, (flags, signal) in out.items():
                cc = c[m]
                cc['queries'] += 1
                cc['wrong_returned'] += bool(wrong)
                unflagged = bool(wrong - flags)
                cc['unflagged_wrong'] += unflagged
                cc['silent_wrong'] += unflagged and not signal
                cc['review'] += signal
                if inj:
                    cc['injected'] += 1
                    cc['detected_both'] += world.expected_conflicts[rid] <= flags
                    cc['bad_flagged'] += inj['bad'] in flags
                    cc['bad_returned'] += inj['bad'] in returned
                    cc['alerted_injected'] += signal
                else:
                    cc['normal'] += 1
                    cc['fp_conflict'] += bool(flags)
                    cc['fp_review'] += signal
            # status details of the full proposal
            v = {x: ('relation_conflict' if x in resp['relation_conflicts'] else s) for x, s in resp['works'].items()}
            st['T_' + resp['relation_status']] += 1
            for s in v.values():
                st['V_' + s] += 1
            if resp['relation_conflicts']:
                st['review_conflict'] += 1
            elif partial:
                st['review_partial_only'] += 1
                if reasons == ['upstream_unavailable']:
                    st['review_partial_transient_only'] += 1
                elif 'access_denied' in reasons:
                    st['review_partial_access_denied'] += 1
                else:
                    st['review_partial_other'] += 1
            elif div:
                st['review_divergent_only'] += 1
            if inj and inj['bad'] in returned:
                st['bad_status_' + v.get(inj['bad'], 'absent')] += 1
                st['bad_confirmed_without_claimant_rule'] += works_nc.get(inj['bad']) == 'confirmed'
            # confirmed inflation when lookup points are counted instead of original claimants
            st['V_confirmed_without_claimant_rule'] += sum(1 for s in works_nc.values() if s == 'confirmed')
            if inj:
                st['injected_restricted_C'] += rid in world.providers['VIRTUAL-C'].restricted
            if job.get('perquery'):
                perq.append({'group': job['group'], 'label': job['label'], 'seed': seed, 'failure': p, 'rid': rid,
                             'artists': '|'.join(graph['recordings'][rid]['artist_labels']),
                             'injected': int(bool(inj)), 'S': resp['lookup_status'], 'S_reasons': '|'.join(reasons),
                             'T': resp['relation_status'], 'divergent': int(div),
                             'V_conflict': sum(s == 'relation_conflict' for s in v.values()),
                             'V_confirmed': sum(s == 'confirmed' for s in v.values()),
                             'V_single': sum(s == 'single_source' for s in v.values()),
                             'wrong_returned': int(bool(wrong)), 'wrong_unflagged': int(bool(wrong - set(resp['relation_conflicts']))),
                             'signal': int(out['full'][1])})
        elapsed = time.perf_counter() - t0
        for m in METHODS:
            cc = c[m]
            row = {'group': job['group'], 'label': job['label'], 'seed': seed, 'failure': p, 'method': m,
                   **{k: cfg[k] for k in cfg}, 'eligible_overlap': world.n_eligible}
            row.update({k: cc[k] for k in ['queries', 'normal', 'injected', 'wrong_returned', 'unflagged_wrong',
                                          'silent_wrong', 'review', 'detected_both', 'bad_flagged', 'bad_returned',
                                          'alerted_injected', 'fp_conflict', 'fp_review']})
            for name, k, n in [('unflagged_wrong_pct', 'unflagged_wrong', 'queries'), ('silent_wrong_pct', 'silent_wrong', 'queries'),
                               ('review_pct', 'review', 'queries'), ('detection_pct', 'detected_both', 'injected'),
                               ('bad_flagged_pct', 'bad_flagged', 'injected'), ('alerted_injected_pct', 'alerted_injected', 'injected'),
                               ('fp_conflict_pct', 'fp_conflict', 'normal'), ('fp_review_pct', 'fp_review', 'normal')]:
                pct, lo, hi = wilson(cc[k], cc[n])
                row[name], row[name + '_lo'], row[name + '_hi'] = round(pct, 4), round(lo, 4), round(hi, 4)
            rows.append(row)
        status_rows.append({'group': job['group'], 'label': job['label'], 'seed': seed, 'failure': p,
                            **{k: cfg[k] for k in cfg}, 'queries': len(queries), 'retries': retries,
                            'seconds': round(elapsed, 2), **dict(st)})
    return {'rows': rows, 'status': status_rows, 'perq': perq, 'job': job['label'], 'seed': seed}


def jobs():
    J = []

    def add(group, label, cfg, seeds=SEEDS, failures=(0,), **extra):
        for s in seeds:
            J.append({'group': group, 'label': label, 'seed': s, 'cfg': cfg, 'failures': list(failures), **extra})
    # E-repro: baseline condition (main seed 7 with failures, repeat seeds 8-11)
    for inj in (.05, .20):
        add('E-repro', f'repro_inj{inj}', base_cfg(inj=inj), seeds=[7], failures=(0, .1, .3),
            perquery=(inj == .05))
        add('E-repro', f'repro_inj{inj}', base_cfg(inj=inj), seeds=[8, 9, 10, 11], failures=(0,))
    # E-negation: who provides explicit negations
    for mode in ('changed_only', 'opposing_only', 'none', 'shared_error'):
        add('E-negation', f'neg_{mode}', base_cfg(neg_mode=mode))
    for r in (.25, .5, .75):
        add('E-negation', f'negprob_{r}', base_cfg(neg_mode='prob', neg_prob=r))
    # E-declaration: completeness declarations, accurate vs naive
    for dec in ('accurate', 'naive'):
        for mode in ('none', 'both'):
            add('E-declaration', f'decl_{dec}_neg_{mode}', base_cfg(declare=dec, neg_mode=mode))
    # E-sources: number of sources, failures, forwarding
    for k in (3, 5, 10):
        add('E-sources', f'sources_{k}', base_cfg(n_sources=k))
    for k in (2, 3, 5, 10):
        add('E-sources', f'sources_{k}_fail', base_cfg(n_sources=k), seeds=[7], failures=(.1, .3))
    for mode in ('both', 'none'):
        add('E-sources', f'forwarder_neg_{mode}', base_cfg(n_sources=2, forwarder=True, neg_mode=mode))
    # E-sensitivity: one variable at a time around the default
    for v in (.95, .70):
        add('E-sensitivity', f'owner_hold_{v}', base_cfg(owner_hold=v))
    for v in (.90, .50):
        add('E-sensitivity', f'other_hold_{v}', base_cfg(other_hold=v))
    for v in (.01, .10):
        add('E-sensitivity', f'inj_{v}', base_cfg(inj=v))
    for v in (0.0, .10, .20):
        add('E-sensitivity', f'deny_{v}', base_cfg(deny=v))
    # E-failure: finer failure grid and one retry
    add('E-failure', 'fail_grid', base_cfg(), seeds=[7], failures=(.05, .2))
    add('E-failure', 'retry_once', base_cfg(retry=True), seeds=[7], failures=(.1, .3))
    return J


def environment():
    return {'python': sys.version, 'platform': platform.platform(), 'processor': platform.processor(),
            'cpu_count': __import__('os').cpu_count(), 'stdlib_only': True}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default=None, help='run one group, e.g. E-repro')
    ap.add_argument('--workers', type=int, default=7)
    ap.add_argument('--out', default=str(OUT), help='output directory (default: results/scale)')
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    J = [j for j in jobs() if args.only is None or j['group'] == args.only]
    print(f'jobs={len(J)}', flush=True)
    rows, status = [], []
    perq_path = out / ('per_query_full.csv.gz' if args.only is None else f'per_query_full_{args.only}.csv.gz')
    perq_writer, perq_stream = None, gzip.open(perq_path, 'wt', encoding='utf-8', newline='')
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(run_job, j): j for j in J}
        for i, fu in enumerate(as_completed(futs), 1):
            r = fu.result()
            rows += r['rows']; status += r['status']
            for q in r['perq']:
                if perq_writer is None:
                    perq_writer = csv.DictWriter(perq_stream, fieldnames=list(q)); perq_writer.writeheader()
                perq_writer.writerow(q)
            print(f'[{i}/{len(J)}] {r["job"]} seed={r["seed"]} ({time.time()-t0:.0f}s)', flush=True)
    perq_stream.close()
    suffix = '' if args.only is None else '_' + args.only
    rows.sort(key=lambda x: (x['group'], x['label'], x['seed'], x['failure'], METHODS.index(x['method'])))
    status.sort(key=lambda x: (x['group'], x['label'], x['seed'], x['failure']))
    keys = sorted({k for s in status for k in s}, key=lambda k: (k not in status[0], k))
    with (out / f'summary{suffix}.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    with (out / f'status{suffix}.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys, restval=0); w.writeheader(); w.writerows(status)
    manifest = {'created_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'rules_version': rules.RULES_VERSION,
                'graph': GRAPH.relative_to(ROOT).as_posix(), 'graph_sha256': sha(GRAPH),
                'runner_sha256': sha(__file__), 'rules_sha256': sha(rules.__file__),
                'collection_sha256': sha(core.__file__),
                'environment': environment(), 'jobs': len(J), 'seeds': SEEDS, 'methods': METHODS,
                'network_requests': 0,
                'notes': ['All institution behaviour is simulated over one public MusicBrainz snapshot.',
                          'Repeat seeds are sensitivity runs, not pooled samples.',
                          'Wilson 95% intervals are descriptive, no cluster correction.']}
    (out / f'manifest{suffix}.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'done_seconds': round(time.time() - t0), 'rows': len(rows)}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
