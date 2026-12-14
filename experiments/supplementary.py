"""Supplementary checks reported in Section 5.2 of the paper. Offline, standard library only.

  python -B -X utf8 experiments/supplementary.py

1. Normal one-to-many relations (medleys)
   The 79 recordings that carry the MusicBrainz 'medley' attribute and are linked to two or more
   works are treated as correct. Their works are distributed over two sources in six ways and
   judged with the rules. Expected: lists that share nothing get the notice 'divergent' but no
   relation_conflict; a conflict appears only when a source wrongly declares a partial list complete.

2. Registry-based selection after institution changes
   450 recordings are served by institutions that join (t=13), change address (t=43), leave (t=73)
   and split (t=103). A client that selects lookup points from the registry (refreshed every
   0 / 5 / 20 steps) is compared with a fixed list (reconfigured 0 / 5 / 20 steps after each event,
   or never) and a periodically published list. Time is an abstract step, not seconds. The claims
   held by the institutions never change; only the route to them does.

Outputs: results/supplementary/medley_split.csv
         results/supplementary/registry_change_summary.csv, registry_change_recovery.csv
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_experiments as R   # noqa: E402
from resolver import rules    # noqa: E402

OUT = R.ROOT / 'results' / 'supplementary'
COHORT = R.ROOT / 'data' / 'processed' / 'registry_change_cohort.json'


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


# ------------------------------------------------------------------ 1. medleys
MEDLEY_CONDITIONS = ['same_full_lists', 'overlapping_subset', 'disjoint_partial_lists', 'one_side_unmentioned',
                     'valid_complete_full_plus_subset', 'false_complete_partial_plus_other']


def medley_split(graph):
    corpus = {r: v for r, v in graph['recordings'].items()
              if v['medley_attribute'] and len(v['observed_work_mbids']) >= 2}
    rows = []
    for condition in MEDLEY_CONDITIONS:
        divergent = conflict = 0
        for rid, item in sorted(corpus.items()):
            works = sorted(item['observed_work_mbids'])
            full = set(works)
            a, b, declared = full, full, False
            if condition == 'overlapping_subset':
                b = {works[0]}
            elif condition == 'disjoint_partial_lists':
                a = {works[0]}
                b = full - a
            elif condition == 'one_side_unmentioned':
                b = set()
            elif condition == 'valid_complete_full_plus_subset':
                b = {works[0]}
                declared = True
            elif condition == 'false_complete_partial_plus_other':
                a = {works[0]}
                b = full - a
                declared = True
            closed = {'P1': rules.declaration(rid)} if declared else {}
            _, conflicts, divs, _, _ = rules.judge({'P1': a, 'P2': b}, {'P1': set(), 'P2': set()}, {}, rid, closed)
            divergent += bool(divs)
            conflict += bool(conflicts)
        rows.append({'condition': condition, 'recordings': len(corpus),
                     'divergent_notice': divergent, 'relation_conflict': conflict})
    write(OUT / 'medley_split.csv', rows)
    return rows


# ------------------------------------------------------------------ 2. institution changes
TIMES = range(136)
EVENTS = [(13, 'join'), (43, 'address'), (73, 'departure'), (103, 'split')]
POLICIES = [('registry', x) for x in [0, 5, 20]] + [('fixed', x) for x in [0, 5, 20, None]] + \
           [('public_file', x) for x in [0, 5, 20]]


def state(t, groups):
    """Which institution serves each recording, and each institution's current endpoint, at step t."""
    owners = {r: ('A' if g == 'A' else 'B') for r, g in groups.items() if g != 'C'}
    endpoints = {'A': 'A-v1', 'B': 'B-v1'}
    if t >= 13:                                   # institution C joins
        owners.update({r: 'C' for r, g in groups.items() if g == 'C'})
        endpoints['C'] = 'C-v1'
    if t >= 43:                                   # A changes its address
        endpoints['A'] = 'A-v2'
    if t >= 73:                                   # B leaves
        owners = {r: p for r, p in owners.items() if p != 'B'}
        del endpoints['B']
    if t >= 103:                                  # C splits into D and E
        cids = sorted(r for r, g in groups.items() if g == 'C')
        for i, r in enumerate(cids):
            owners[r] = 'D' if i % 2 == 0 else 'E'
        del endpoints['C']
        endpoints.update({'D': 'D-v1', 'E': 'E-v1'})
    return owners, endpoints


def registry_change(graph):
    groups = json.loads(COHORT.read_text(encoding='utf-8'))['recording_group']
    reference = {r: set(graph['recordings'][r]['observed_work_mbids']) for r in groups}
    ids = sorted(groups)
    edges = sum(map(len, reference.values()))
    summary, recoveries = [], []
    for kind, lag in POLICIES:
        name = kind + '_' + ('never' if lag is None else str(lag))
        view, series = None, []
        for t in TIMES:
            owners, endpoints = state(t, groups)
            if kind == 'fixed':
                due = t == 0 or (lag is not None and any(t == e + lag for e, _ in EVENTS))
            else:
                due = view is None or lag == 0 or t % lag == 0
            if due:
                view = dict(endpoints)            # the client refreshes its list of lookup points
            active, cached = set(endpoints.values()), set(view.values())
            stale = bool(cached - active)
            reached = returned = exists_empty = 0
            for r in ids:
                actual = owners.get(r)
                ok = actual is not None and endpoints[actual] in cached
                reached += ok
                returned += len(reference[r]) if ok else 0
                exists_empty += actual is not None and not ok and not stale
            row = {'policy': name, 'kind': kind, 'lag_or_ttl': 'never' if lag is None else lag, 'time': t,
                   'queries': len(ids), 'available_queries': len(owners), 'reached_queries': reached,
                   'reference_edges': edges, 'available_edges': sum(len(reference[r]) for r in owners),
                   'returned_edges': returned, 'exists_but_empty_queries': exists_empty,
                   'scope_complete_queries': 0 if stale else len(ids),
                   'cached_endpoints': '|'.join(sorted(cached)), 'current_endpoints': '|'.join(sorted(active))}
            summary.append(row)
            series.append(row)
        for i, (event, typ) in enumerate(EVENTS):
            stop = EVENTS[i + 1][0] if i + 1 < len(EVENTS) else len(TIMES)
            restored = next((r['time'] for r in series if event <= r['time'] < stop
                             and r['reached_queries'] == r['available_queries']), None)
            recoveries.append({'policy': name, 'event': typ, 'event_time': event,
                               'first_full_reach_time': '' if restored is None else restored,
                               'recovery_steps': '' if restored is None else restored - event,
                               'queries_lost_with_departed_institution': len(ids) - series[event]['available_queries']})
    # a registry and a published list refreshed at the same period behave identically
    for lag in [0, 5, 20]:
        a = [r for r in summary if r['policy'] == f'registry_{lag}']
        b = [r for r in summary if r['policy'] == f'public_file_{lag}']
        assert all({k: v for k, v in x.items() if k not in ('policy', 'kind')} ==
                   {k: v for k, v in y.items() if k not in ('policy', 'kind')} for x, y in zip(a, b))
    write(OUT / 'registry_change_summary.csv', summary)
    write(OUT / 'registry_change_recovery.csv', recoveries)
    return recoveries


if __name__ == '__main__':
    graph = json.loads(R.GRAPH.read_text(encoding='utf-8'))
    for r in medley_split(graph):
        print('medley', r)
    rec = registry_change(graph)
    for r in rec:
        if r['policy'] in ('registry_0', 'registry_5', 'fixed_never'):
            print('registry', r)
