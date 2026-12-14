"""Export the simulated setting of the baseline condition as plain files.

  python -B -X utf8 experiments/export_world.py

The experiments rebuild this setting from the seed every time, so these files are not an input.
They exist so that the allocation of relations to institutions and the injected wrong relations
can be inspected without running the code.

Outputs (baseline condition, seeds 7-11):
  data/processed/simulated/allocation_baseline.csv.gz   one row per (seed, recording, work)
  data/processed/simulated/injections_baseline.csv      one row per injected query
"""
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_experiments as R   # noqa: E402

OUT = R.ROOT / 'data' / 'processed' / 'simulated'


def main():
    graph = json.loads(R.GRAPH.read_text(encoding='utf-8'))
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = R.base_cfg()
    alloc_fields = ['seed', 'recording_mbid', 'work_mbid', 'in_reference', 'owner_institution',
                    'affirmed_by_owner', 'affirmed_by_secondary', 'denied_by_owner', 'denied_by_secondary',
                    'secondary_access_restricted']
    inj_fields = ['seed', 'recording_mbid', 'removed_work_mbid', 'wrong_work_mbid', 'changed_institution',
                  'other_institution', 'negation_by_changed_institution', 'negation_by_other_institution',
                  'secondary_access_restricted']
    n_alloc = n_inj = 0
    with gzip.open(OUT / 'allocation_baseline.csv.gz', 'wt', encoding='utf-8', newline='') as fa, \
            (OUT / 'injections_baseline.csv').open('w', encoding='utf-8-sig', newline='') as fi:
        wa = csv.DictWriter(fa, fieldnames=alloc_fields)
        wi = csv.DictWriter(fi, fieldnames=inj_fields)
        wa.writeheader()
        wi.writeheader()
        for seed in R.SEEDS:
            world = R.make_world(graph, seed, cfg)
            sec = world.providers['VIRTUAL-C']
            for rid in sorted(world.reference):
                own = world.providers[R.owner(rid)]
                held_o, held_s = own.embodies.get(rid, set()), sec.embodies.get(rid, set())
                neg_o, neg_s = own.not_embodies.get(rid, set()), sec.not_embodies.get(rid, set())
                for wid in sorted(world.reference[rid] | held_o | held_s | neg_o | neg_s):
                    wa.writerow({'seed': seed, 'recording_mbid': rid, 'work_mbid': wid,
                                 'in_reference': int(wid in world.reference[rid]), 'owner_institution': own.name,
                                 'affirmed_by_owner': int(wid in held_o), 'affirmed_by_secondary': int(wid in held_s),
                                 'denied_by_owner': int(wid in neg_o), 'denied_by_secondary': int(wid in neg_s),
                                 'secondary_access_restricted': int(rid in sec.restricted)})
                    n_alloc += 1
            for rid, x in sorted(world.injected.items()):
                wi.writerow({'seed': seed, 'recording_mbid': rid, 'removed_work_mbid': x['removed'],
                             'wrong_work_mbid': x['bad'], 'changed_institution': x['src'],
                             'other_institution': x['other'], 'negation_by_changed_institution': int(x['neg_src']),
                             'negation_by_other_institution': int(x['neg_other']),
                             'secondary_access_restricted': int(rid in sec.restricted)})
                n_inj += 1
    print('allocation rows', n_alloc, 'injection rows', n_inj)


if __name__ == '__main__':
    main()
