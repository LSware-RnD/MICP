"""Run all unit scenarios and write the results, Appendix A and Appendix C.

  python -B -X utf8 tests/report_unit.py

Outputs: results/unit/unit_scenarios.json, results/unit/message_examples.json,
         appendix/A_unit_scenarios.md, appendix/C_message_examples.md
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from resolver import core, rules   # noqa: E402
import scenarios as sc             # noqa: E402

OUT = ROOT / 'results' / 'unit'
APPENDIX = ROOT / 'appendix'
KO = {'confirmed': '확인', 'single_source': '단일 출처', 'relation_conflict': '충돌',
      'divergent': '불일치', 'deferred': '유보', 'unmentioned': '미언급'}
# rule that yields the expected result of each scenario
BASIS = {'S1': '규칙 2(c)', 'S2': '규칙 3', 'S3-a': '미언급은 부정이 아님, 규칙 2(c)', 'S3-b': '규칙 4(V = ∅)',
         'S4': '규칙 2(c), 규칙 3 불성립', 'S5': '규칙 2(b) 불성립', 'S6-a': '규칙 2(b)', 'S6-b': '규칙 2(b), 3',
         'S6-c': '규칙 2(b), 3', 'S6-d': '규칙 2(b)', 'S7': '조회 완료(S)는 완전성 선언이 아님',
         'S8-a': '규칙 2(b) 선언 범위 불일치', 'S8-b': '규칙 2(b) 선언 범위 일치', 'S9': '규칙 1', 'S10': '규칙 2(a)',
         'X1': '규칙 1', 'X2': '규칙 2(b) 만료', 'X3': '규칙 2(b) 유효', 'X4': '규칙 2(b) 유효성 확인 불가',
         'X5': '규칙 2(c)', 'X6': '규칙 2(c), 3', 'X7': '규칙 2(a)', 'X8': '규칙 2(c) 원 주장 주체 1곳',
         'X9': '규칙 2(c) 원 주장 주체 2곳', 'X10': '규칙 2(c), 한계', 'X11': '규칙 2(부정만 있는 관계는 V에 없음)',
         'X12': 'S(장애)', 'X13': 'S(접근 제한)', 'X14': 'S(no_route), 규칙 4', 'X15': '규칙 2(a), 3, 4와 S'}


def fmt_sources(s):
    parts = []
    for name, x in s['sources'].items():
        bits = ['+{' + ','.join(x['pos']) + '}']
        if x['neg']:
            bits.append('−{' + ','.join(x['neg']) + '}')
        if x['decl'] == 'VARIANT':
            bits.append('선언(범위 다름 5종)')
        elif x['decl'] is not None:
            d = x['decl']
            extra = []
            if d.get('scope', {}).get('context'):
                extra.append('조건 일치')
            if 'valid_until' in d or 'valid_from' in d:
                extra.append(f"유효 {d.get('valid_from', '…')}~{d.get('valid_until', '…')}")
            bits.append('선언' + (f"({', '.join(extra)})" if extra else ''))
        if x['claimants']:
            bits.append('전달(원 주장 ' + ','.join(sorted(set(x['claimants'].values()))) + ')')
        if x['down']:
            bits.append('장애')
        if x['denied']:
            bits.append('접근 제한')
        parts.append(f"{name}: " + ' '.join(bits))
    if not parts:
        parts.append('관련 조회처 없음')
    if s.get('issues'):
        parts.append('판정 대상 식별 불가')
    if s.get('query_time'):
        parts.append(f"질의 시점 {s['query_time']}")
    return '; '.join(parts)


def fmt_v(v):
    return ', '.join(f'{w}={KO[x]}' for w, x in v.items()) or '∅'


def referral_checks():
    """Referral following, loop detection, depth limit, refusal in the work-detail step."""
    rows = []
    w = core.World(); w.registry = core.Registry()
    a, c = core.Provider('REC-A', 'a.example'), core.Provider('CMO', 'c.example')
    a.recordings['KR-1'] = 'https://a.example/recordings/KR-1'; a.embodies['KR-1'] = {'T1'}; a.work_referral = 'CMO'
    c.embodies['KR-1'] = {'T1'}; c.works = {'T1': {'P1'}}
    w.providers = {'REC-A': a, 'CMO': c}
    for op, p in [('recording', a), ('embodies', a), ('embodies', c)]:
        w.registry.register('ISRC', op, p)
    w.registry.register('ISWC', 'work', c)
    r, _ = core.collect(w, core.Net(random.Random(0), 0.0), 'KR-1')
    rows.append({'id': 'R1', 'purpose': 'Referral을 따라 저작물 상세 조회', 'input': 'REC-A가 CMO로 Referral',
                 'expect': '참여자 P1 반환, S=complete', 'actual': f"parties={sorted(r['parties'].get('T1', []))}, S={r['lookup_status']}",
                 'pass': r['parties'].get('T1') == {'P1'} and r['complete']})
    # loop: LOOP-A -> LOOP-B -> LOOP-A
    w2 = core.World()
    la, lb = core.Provider('LOOP-A', 'la.example'), core.Provider('LOOP-B', 'lb.example')
    la.work_referral, lb.work_referral = 'LOOP-B', 'LOOP-A'
    w2.providers = {'LOOP-A': la, 'LOOP-B': lb}
    net = core.Net(random.Random(0), 0.0)
    _, err, _ = core.fetch_work(w2, net, 'LOOP-A', 'T9', max_depth=10)
    rows.append({'id': 'R2', 'purpose': '순환 Referral', 'input': 'LOOP-A ↔ LOOP-B, 깊이 한도 10',
                 'expect': '방문 기록으로 순환 감지 후 종료', 'actual': f"code={err['code']}, 호출 {net.calls}회",
                 'pass': err['code'] == 'loop_detected' and net.calls <= 10})
    # depth limit: chain H1 -> H2 -> H3 -> H4 with max_depth 2
    w3 = core.World(); w3.providers = {}
    for i in range(1, 5):
        p = core.Provider(f'H{i}', f'h{i}.example'); p.work_referral = f'H{i+1}'; w3.providers[p.name] = p
    net = core.Net(random.Random(0), 0.0)
    _, err, _ = core.fetch_work(w3, net, 'H1', 'T9', max_depth=2)
    rows.append({'id': 'R3', 'purpose': '호출 깊이 한도 도달', 'input': 'H1→H2→H3→H4 연쇄, 깊이 한도 2',
                 'expect': 'limit_reached로 종료(F에 기록)', 'actual': f"code={err['code']}, 호출 {net.calls}회",
                 'pass': err['code'] == 'limit_reached' and net.calls == 2})
    # refusal in the work-detail step
    c.denied = {'T1'}
    r, _ = core.collect(w, core.Net(random.Random(0), 0.0), 'KR-1')
    codes = sorted(u['code'] for u in r['unresolved'])
    rows.append({'id': 'R4', 'purpose': '상세 조회 단계 접근 제한', 'input': 'CMO가 T1 상세 거부',
                 'expect': 'S=partial, 사유 access_denied', 'actual': f"S={r['lookup_status']}, 사유={codes}",
                 'pass': (not r['complete']) and codes == ['access_denied']})
    return rows


def compact(response):
    """Message example in the paper's structure (implementation field names kept)."""
    view = rules.paper_view(response)
    return {'S': view['S'], 'V': view['V'], 'A': view['A'], 'T': view['T'],
            'C': {'positive': view['C']['positive'], 'negative': view['C']['negative'],
                  **({'completeness_declarations': view['C']['completeness_declarations']}
                     if view['C']['completeness_declarations'] else {}),
                  **({'claimants': view['C']['claimants']} if view['C']['claimants'] else {})},
            'K': []}


def request_of(s):
    """Per-source input of a scenario in the implementation's reply format."""
    out = {}
    for name, x in s['sources'].items():
        if x['down']:
            out[name] = {'type': 'error', 'code': 'upstream_unavailable'}
            continue
        if x['denied']:
            out[name] = {'type': 'error', 'code': 'access_denied'}
            continue
        r = {'type': 'answer', 'works': sorted(x['pos']), 'not_works': sorted(x['neg'])}
        if x['decl'] is not None and x['decl'] != 'VARIANT':
            r['closed_list'] = x['decl']
        if x['claimants']:
            r['claimants'] = x['claimants']
        out[name] = r
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    APPENDIX.mkdir(parents=True, exist_ok=True)
    rows, n_cases, n_pass = [], 0, 0
    for s in sc.SCENARIOS:
        results = sc.run_scenario(s)
        n_cases += len(results); n_pass += sum(r['pass'] for r in results)
        r0 = results[0]
        rows.append({'id': s['id'], 'group': s['group'], 'purpose': s['purpose'], 'input': fmt_sources(s),
                     'expect': s['expect'], 'actual': r0['actual'], 'S_reasons': r0['S_reasons'],
                     'variants': len(results), 'pass_all_variants': all(r['pass'] for r in results),
                     'basis': BASIS[s['id']], 'note': s.get('note', '')})
    ref = referral_checks()
    n_cases += len(ref); n_pass += sum(r['pass'] for r in ref)
    (OUT / 'unit_scenarios.json').write_text(json.dumps({'rules_version': rules.RULES_VERSION,
        'cases_including_variants': n_cases, 'passed': n_pass, 'scenarios': rows, 'referral': ref},
        ensure_ascii=False, indent=2), encoding='utf-8')

    # ---- Appendix A
    L = ['# 부록 A. 단위 시나리오 전체 (38개 사례)', '',
         f'- 시험 사례(변형 포함) {n_cases}개 중 {n_pass}개가 기대 결과와 일치하였다.',
         '- 구성: 경계 사례 S1~S10(변형 포함 19개), 예외 사례 X1~X15(15개), 탐색 종료 사례 R1~R4(4개).',
         '- 입력 표기: `+{…}` 긍정, `−{…}` 명시적 부정, `선언` 목록 완전성 선언(선언 범위 = 질의), '
         '`전달` 다른 원 주장 주체의 주장을 전달. P1~P4는 조회처이다.',
         '- 결과 표기: S(조회 처리 상태) / V(관계별 상태) / A(질의 단위 검토 알림) / T(대표 상태). ∅는 값 없음.',
         '- 기대 결과는 "근거" 열의 판정 규칙을 입력에 적용하여 정하였다. 이 시험은 구현이 규칙대로 동작하는지 확인하는 기능 검증이다.',
         '- 재현: `python -B -X utf8 tests/report_unit.py` (이 파일을 다시 생성), `python -B -X utf8 tests/test_rules.py`',
         '', '## A.1 경계 사례와 예외 사례', '',
         '| ID | 구분 | 목적 | 조회처별 입력 | 기대 S / V / A / T | 실제 S / V / A / T | 근거 | 판정 |',
         '|---|---|---|---|---|---|---|---|']
    for r in rows:
        e, a = r['expect'], r['actual']
        es = f"{e['S']} / {fmt_v(e['V'])} / {','.join(KO[x] for x in e['A']) or '∅'} / {KO[e['T']]}"
        sreason = f"({','.join(r['S_reasons'])})" if r['S_reasons'] else ''
        as_ = f"{a['S']}{sreason} / {fmt_v(a['V'])} / {','.join(KO[x] for x in a['A']) or '∅'} / {KO[a['T']]}"
        verdict = ('일치' if r['pass_all_variants'] else '불일치') + (f" ({r['variants']}/{r['variants']})" if r['variants'] > 1 else '')
        L.append(f"| {r['id']} | {r['group']} | {r['purpose']} | {r['input']} | {es} | {as_} | {r['basis']} | {verdict} |")
    notes = [r for r in rows if r['note']]
    if notes:
        L += ['', '비고']
        L += [f"- {r['id']}: {r['note']}" for r in notes]
    L += ['', '## A.2 탐색 종료와 Referral 사례 (저작물 상세 조회 단계)', '',
          '| ID | 목적 | 입력 | 기대 | 실제 | 판정 |', '|---|---|---|---|---|---|']
    for r in ref:
        L.append(f"| {r['id']} | {r['purpose']} | {r['input']} | {r['expect']} | {r['actual']} | {'일치' if r['pass'] else '불일치'} |")
    (APPENDIX / 'A_unit_scenarios.md').write_text('\n'.join(L) + '\n', encoding='utf-8')

    # ---- Appendix C
    examples = {}
    picks = [('정상(확인)', 'S1'), ('관계 충돌', 'S10'), ('조회 미완료', 'X12'), ('판정 대상 식별 불가(유보)', 'X1'),
             ('복합 상태', 'X15'), ('중복 전달', 'X9')]
    for key, sid in picks:
        s = next(x for x in sc.SCENARIOS if x['id'] == sid)
        examples[key] = {'scenario': sid, 'query': 'MICP:WORK:ISRC:R', 'lookup_point_replies': request_of(s),
                         'response': compact(sc.run_scenario(s)[0]['response'])}
    (OUT / 'message_examples.json').write_text(json.dumps(examples, ensure_ascii=False, indent=2), encoding='utf-8')
    M = ['# 부록 C. 입력·출력 메시지 예시', '',
         '- 현재 구현의 메시지 구조이며 확정된 규격이 아니다. 응답 서명, 선언 주체 인증, 잠정 연결 K의 근거 형식은 포함하지 않는다.',
         '- 입력: 조회처별 관계 응답. `works` 긍정 목록, `not_works` 명시적 부정 목록, '
         '`closed_list` 목록 완전성 선언(`scope` 선언 범위, 선택적 `valid_from`·`valid_until`), `claimants` 전달 주장의 원 주장 주체.',
         '- 출력: `S` {status, reasons, F(조회처별 미처리 기록)}, `V` {저작물: 상태}, `A` 알림 목록, `T` 대표 상태, '
         '`C` 수집한 원 주장(조회처별 positive, negative, completeness_declarations, claimants), `K` 잠정 연결(현재 빈 목록).',
         '- 질의는 모두 `MICP:WORK:ISRC:R`(녹음물 R의 저작물 조회)이며, 각 예시는 부록 A의 같은 ID 시나리오를 실행한 실제 출력이다.',
         '- 재현: `python -B -X utf8 tests/report_unit.py`', '']
    for i, (key, sid) in enumerate(picks, 1):
        ex = examples[key]
        M += [f'## C.{i} {key} (시나리오 {sid})', '', '입력(조회처별 응답)', '', '```json',
              json.dumps(ex['lookup_point_replies'], ensure_ascii=False, indent=2), '```', '',
              '출력(Resolver 응답)', '', '```json', json.dumps(ex['response'], ensure_ascii=False, indent=2), '```', '']
    (APPENDIX / 'C_message_examples.md').write_text('\n'.join(M), encoding='utf-8')
    print(f'cases={n_cases} passed={n_pass}')


if __name__ == '__main__':
    main()
