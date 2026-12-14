"""Smallest end-to-end example: three lookup points, one query.

  python -B -X utf8 examples/quickstart.py

P1 affirms W1 and declares its list complete, P2 affirms W1 and W2, P3 explicitly denies W3
and is silent about everything else.
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resolver import Net, Provider, Registry, World, declaration, paper_view, resolve  # noqa: E402

world = World()
p1, p2, p3 = Provider('P1'), Provider('P2'), Provider('P3')
world.providers = {p.name: p for p in (p1, p2, p3)}
world.registry = Registry()
for p in (p1, p2, p3):
    world.registry.register('ISRC', 'embodies', p)   # all three answer "which works does R embody?"
world.registry.register('ISRC', 'recording', p1)

p1.recordings['R'] = 'https://p1.example/recordings/R'
p1.embodies['R'] = {'W1'}
p1.closed_lists['R'] = declaration('R')              # "my list for R is complete"
p2.embodies['R'] = {'W1', 'W2'}
p3.not_embodies['R'] = {'W3'}                         # explicit negation; silence is not negation

net = Net(random.Random(0), fail_rate=0.0)
response, _ = resolve(world, net, 'R', include_work_details=False)
print(json.dumps(paper_view(response), ensure_ascii=False, indent=2))

# Expected:
#   S.status = complete
#   V = {W1: confirmed, W2: relation_conflict}   W2 lies outside P1's complete list (rule 2(b))
#   A = []                                        P1 and P2 share W1, so no 'divergent' notice
#   T = relation_conflict
#   W3 is denied by P3 but affirmed by nobody, so it appears only in C.negative
