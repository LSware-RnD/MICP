"""Unit scenarios for the judgment rules.

Each scenario lists per-source inputs (affirmed works, explicit negations, completeness
declaration, forwarded-claim attribution, failure) and the expected response in the paper's
notation: S (lookup status), V (per-relation status), A (query-level notices), T (summary).
run_scenario() runs the resolver and returns the expected and the actual values.

Groups: S1-S10  boundary cases, each rule condition holding / not holding (19 cases with variants)
        X1-X15  exception cases (15 cases)
        R1-R4   referral and termination cases, defined in report_unit.py (4 cases)
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from resolver import core, rules   # noqa: E402

CTX = {'territory': 'KR', 'time': 't0'}


def src(pos=(), neg=(), decl=None, claimants=None, down=False, denied=False):
    return {'pos': list(pos), 'neg': list(neg), 'decl': decl, 'claimants': claimants or {},
            'down': down, 'denied': denied}


D = rules.declaration('R')
SCENARIOS = [
    # ---- boundary cases
    dict(id='S1', group='경계', purpose='같은 목록을 두 출처가 긍정(완전성 선언 포함)',
         sources={'P1': src(['W1', 'W2'], decl=D), 'P2': src(['W1', 'W2'], decl=D)},
         expect={'S': 'complete', 'V': {'W1': 'confirmed', 'W2': 'confirmed'}, 'A': [], 'T': 'confirmed'}),
    dict(id='S2', group='경계', purpose='두 출처의 긍정 목록에 공통 관계 없음',
         sources={'P1': src(['W1']), 'P2': src(['W2'])},
         expect={'S': 'complete', 'V': {'W1': 'single_source', 'W2': 'single_source'}, 'A': ['divergent'], 'T': 'divergent'}),
    dict(id='S3-a', group='경계', purpose='한 출처 긍정, 다른 출처 정상 빈 응답',
         sources={'P1': src(['W1']), 'P2': src([])},
         expect={'S': 'complete', 'V': {'W1': 'single_source'}, 'A': [], 'T': 'single_source'}),
    dict(id='S3-b', group='경계', purpose='두 출처 모두 정상 빈 응답',
         sources={'P1': src([]), 'P2': src([])},
         expect={'S': 'complete', 'V': {}, 'A': [], 'T': 'unmentioned'}),
    dict(id='S4', group='경계', purpose='목록이 일부만 겹침',
         sources={'P1': src(['W1', 'W2']), 'P2': src(['W2', 'W3'])},
         expect={'S': 'complete', 'V': {'W1': 'single_source', 'W2': 'confirmed', 'W3': 'single_source'}, 'A': [], 'T': 'single_source'}),
    dict(id='S5', group='경계', purpose='긍정이 선언 범위가 같은 선언 목록 안',
         sources={'P1': src(['W1', 'W2'], decl=D), 'P2': src(['W1'])},
         expect={'S': 'complete', 'V': {'W1': 'confirmed', 'W2': 'single_source'}, 'A': [], 'T': 'single_source'}),
    dict(id='S6-a', group='경계', purpose='선언 목록 밖 긍정(목록 일부 겹침)',
         sources={'P1': src(['W1'], decl=D), 'P2': src(['W1', 'W2'])},
         expect={'S': 'complete', 'V': {'W1': 'confirmed', 'W2': 'relation_conflict'}, 'A': [], 'T': 'relation_conflict'}),
    dict(id='S6-b', group='경계', purpose='한쪽 선언, 공통 관계 없음',
         sources={'P1': src(['W1'], decl=D), 'P2': src(['W2'])},
         expect={'S': 'complete', 'V': {'W1': 'single_source', 'W2': 'relation_conflict'}, 'A': ['divergent'], 'T': 'relation_conflict'}),
    dict(id='S6-c', group='경계', purpose='양쪽 선언, 공통 관계 없음',
         sources={'P1': src(['W1'], decl=D), 'P2': src(['W2'], decl=D)},
         expect={'S': 'complete', 'V': {'W1': 'relation_conflict', 'W2': 'relation_conflict'}, 'A': ['divergent'], 'T': 'relation_conflict'}),
    dict(id='S6-d', group='경계', purpose='빈 목록을 완전하다고 선언',
         sources={'P1': src([], decl=D), 'P2': src(['W1'])},
         expect={'S': 'complete', 'V': {'W1': 'relation_conflict'}, 'A': [], 'T': 'relation_conflict'}),
    dict(id='S7', group='경계', purpose='모두 응답(complete)했지만 선언 없음',
         sources={'P1': src(['W1']), 'P2': src(['W2'])},
         expect={'S': 'complete', 'V': {'W1': 'single_source', 'W2': 'single_source'}, 'A': ['divergent'], 'T': 'divergent'},
         note='complete는 완전성 선언이 아니므로 충돌을 만들지 않는다'),
    dict(id='S8-a', group='경계', purpose='선언의 범위가 질의와 다름(5개 변형)',
         variants=[rules.declaration('OTHER'), rules.declaration('R', {'territory': 'KR'}),
                   {'complete': True}, {'complete': 'true'}, {'complete': False}],
         sources={'P1': src(['W1'], decl='VARIANT'), 'P2': src(['W2'])},
         expect={'S': 'complete', 'V': {'W1': 'single_source', 'W2': 'single_source'}, 'A': ['divergent'], 'T': 'divergent'}),
    dict(id='S8-b', group='경계', purpose='선언의 범위가 질의와 같음',
         sources={'P1': src(['W1'], decl=rules.declaration('R', CTX)), 'P2': src(['W2'])}, context=CTX,
         expect={'S': 'complete', 'V': {'W1': 'single_source', 'W2': 'relation_conflict'}, 'A': ['divergent'], 'T': 'relation_conflict'}),
    dict(id='S9', group='경계', purpose='판정 대상 식별 불가',
         sources={'P1': src(['W1'], decl=D), 'P2': src(['W2'])}, issues=['identity_unresolved'],
         expect={'S': 'complete', 'V': {}, 'A': ['deferred'], 'T': 'deferred'}),
    dict(id='S10', group='경계', purpose='긍정과 명시적 부정',
         sources={'P1': src([], neg=['W1']), 'P2': src(['W1'])},
         expect={'S': 'complete', 'V': {'W1': 'relation_conflict'}, 'A': [], 'T': 'relation_conflict'}),
    # ---- exception cases
    dict(id='X1', group='예외: 판정 대상 식별', purpose='판정 대상 미식별 상태의 명시적 부정',
         sources={'P1': src([], neg=['W1']), 'P2': src(['W1'])}, issues=['identity_unresolved'],
         expect={'S': 'complete', 'V': {}, 'A': ['deferred'], 'T': 'deferred'},
         note='출처 간 판정 없이 부정 주장은 C에 보존'),
    dict(id='X2', group='예외: 유효기간', purpose='만료된 완전성 선언',
         sources={'P1': src(['W1'], decl=rules.declaration('R', valid_until='2026-06-30')), 'P2': src(['W1', 'W2'])},
         query_time='2026-12-10',
         expect={'S': 'complete', 'V': {'W1': 'confirmed', 'W2': 'single_source'}, 'A': [], 'T': 'single_source'}),
    dict(id='X3', group='예외: 유효기간', purpose='유효기간 안의 완전성 선언',
         sources={'P1': src(['W1'], decl=rules.declaration('R', valid_from='2026-01-01', valid_until='2027-12-31')), 'P2': src(['W1', 'W2'])},
         query_time='2026-12-10',
         expect={'S': 'complete', 'V': {'W1': 'confirmed', 'W2': 'relation_conflict'}, 'A': [], 'T': 'relation_conflict'}),
    dict(id='X4', group='예외: 유효기간', purpose='질의 시점을 알 수 없어 유효성 확인 불가',
         sources={'P1': src(['W1'], decl=rules.declaration('R', valid_until='2027-12-31')), 'P2': src(['W1', 'W2'])},
         expect={'S': 'complete', 'V': {'W1': 'confirmed', 'W2': 'single_source'}, 'A': [], 'T': 'single_source'}),
    dict(id='X5', group='예외: 3개 이상 출처', purpose='세 출처가 같은 관계 긍정',
         sources={'P1': src(['W1']), 'P2': src(['W1']), 'P3': src(['W1'])},
         expect={'S': 'complete', 'V': {'W1': 'confirmed'}, 'A': [], 'T': 'confirmed'}),
    dict(id='X6', group='예외: 3개 이상 출처', purpose='두 출처 일치, 한 출처는 다른 관계만',
         sources={'P1': src(['W1']), 'P2': src(['W1']), 'P3': src(['W2'])},
         expect={'S': 'complete', 'V': {'W1': 'confirmed', 'W2': 'single_source'}, 'A': ['divergent'], 'T': 'divergent'}),
    dict(id='X7', group='예외: 3개 이상 출처', purpose='두 출처 긍정, 한 출처 명시적 부정',
         sources={'P1': src(['W1']), 'P2': src(['W1']), 'P3': src([], neg=['W1'])},
         expect={'S': 'complete', 'V': {'W1': 'relation_conflict'}, 'A': [], 'T': 'relation_conflict'}),
    dict(id='X8', group='예외: 중복 전달', purpose='같은 원 주장을 다른 조회처가 전달',
         sources={'P1': src(['W1']), 'P2': src(['W1'], claimants={'W1': 'P1'})},
         expect={'S': 'complete', 'V': {'W1': 'single_source'}, 'A': [], 'T': 'single_source'},
         note='조회처 2곳이지만 원 주장 주체는 1곳'),
    dict(id='X9', group='예외: 중복 전달', purpose='전달 + 독립 출처',
         sources={'P1': src(['W1']), 'P2': src(['W1'], claimants={'W1': 'P1'}), 'P3': src(['W1'])},
         expect={'S': 'complete', 'V': {'W1': 'confirmed'}, 'A': [], 'T': 'confirmed'}),
    dict(id='X10', group='예외: 공동 오류', purpose='두 기관이 같은 잘못된 관계를 독립적으로 긍정',
         sources={'P1': src(['WX']), 'P2': src(['WX'])},
         expect={'S': 'complete', 'V': {'WX': 'confirmed'}, 'A': [], 'T': 'confirmed'},
         note='한계: 확인은 출처 간 일치이며 사실 보장이 아님(탐지 불가)'),
    dict(id='X11', group='예외: 부정만 관측', purpose='긍정 없이 부정만 있는 저작물',
         sources={'P1': src(['W1'], neg=['W3']), 'P2': src(['W1'])},
         expect={'S': 'complete', 'V': {'W1': 'confirmed'}, 'A': [], 'T': 'confirmed'},
         note='W3은 V에 나오지 않고 C(부정 주장)에만 보존'),
    dict(id='X12', group='예외: 조회 미완료', purpose='한 조회처 장애',
         sources={'P1': src(['W1']), 'P2': src(['W1'], down=True)},
         expect={'S': 'partial', 'V': {'W1': 'single_source'}, 'A': [], 'T': 'single_source'}),
    dict(id='X13', group='예외: 조회 미완료', purpose='한 조회처 접근 제한',
         sources={'P1': src(['W1']), 'P2': src(['W1'], denied=True)},
         expect={'S': 'partial', 'V': {'W1': 'single_source'}, 'A': [], 'T': 'single_source'}),
    dict(id='X14', group='예외: 조회 미완료', purpose='관련 조회처 없음(no_route)',
         sources={}, expect={'S': 'partial', 'V': {}, 'A': [], 'T': 'unmentioned'},
         note='T는 S를 반영하지 않으므로 S와 함께 읽어야 함'),
    dict(id='X15', group='예외: 복합', purpose='충돌·불일치·조회 미완료 동시 발생',
         sources={'P1': src(['W1']), 'P2': src(['W2']), 'P3': src([], neg=['W1']), 'P4': src(['W1'], down=True)},
         expect={'S': 'partial', 'V': {'W1': 'relation_conflict', 'W2': 'single_source'}, 'A': ['divergent'], 'T': 'relation_conflict'}),
]


def build(scenario, decl_override=None):
    world = core.World()
    world.registry = core.Registry()
    world.providers = {}
    for name, s in scenario['sources'].items():
        p = core.Provider(name)
        p.recordings['R'] = f'https://{name.lower()}.example/recordings/R'
        p.embodies['R'] = set(s['pos'])
        p.not_embodies['R'] = set(s['neg'])
        decl = decl_override if s['decl'] == 'VARIANT' else s['decl']
        if decl is not None:
            p.closed_lists['R'] = decl
        if s['claimants']:
            p.claimants['R'] = dict(s['claimants'])
        p.always_down = s['down']
        if s['denied']:
            p.restricted.add('R')
        world.providers[name] = p
        for op in ['recording', 'embodies']:
            world.registry.register('ISRC', op, p)
    return world


def run_once(scenario, decl_override=None):
    world = build(scenario, decl_override)
    net = core.Net(random.Random(0), 0.0)
    response, _ = rules.resolve(world, net, 'R', include_work_details=False,
                                query_context=scenario.get('context'),
                                review_issues=scenario.get('issues', ()),
                                query_time=scenario.get('query_time'))
    return response


def run_scenario(scenario):
    """Returns a list of results (one per variant)."""
    variants = scenario.get('variants') or [None]
    out = []
    for variant in variants:
        response = run_once(scenario, variant)
        view = rules.paper_view(response)
        actual = {'S': view['S']['status'], 'V': view['V'], 'A': view['A'], 'T': view['T']}
        exp = scenario['expect']
        ok = (actual['S'] == exp['S'] and actual['V'] == exp['V'] and sorted(actual['A']) == sorted(exp['A'])
              and actual['T'] == exp['T'])
        out.append({'variant': variant, 'actual': actual, 'S_reasons': view['S']['reasons'],
                    'C': view['C'], 'pass': ok, 'response': response})
    return out
