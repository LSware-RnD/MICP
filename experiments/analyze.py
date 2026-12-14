"""Analysis of the scale experiments: tables (Appendix B), figure, data distribution, subgroups, cost.

  python -B -X utf8 experiments/analyze.py            (after run_experiments.py)
  python -B -X utf8 experiments/analyze.py --cost     (also re-measure the judgment cost)

Outputs: appendix/B_condition_results.md
         results/scale/{fig_results.png, fig_results.svg, distribution.json, subgroups.csv}
         results/scale/cost.json (only with --cost; timings depend on the machine)

The tables and JSON/CSV files need the standard library only. The figure needs matplotlib and numpy.
"""
import collections
import csv
import gzip
import json
import statistics as st
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_experiments as R   # noqa: E402
from resolver import rules    # noqa: E402

OUT = R.OUT
APPENDIX = R.ROOT / 'appendix'
N_QUERIES = 9523


def load():
    rows = list(csv.DictReader(open(OUT / 'summary.csv', encoding='utf-8-sig')))
    status = list(csv.DictReader(open(OUT / 'status.csv', encoding='utf-8-sig')))
    return rows, status


def ms(rows, label, method, field, failure='0', seed=None):
    vals = [float(r[field] or 0) for r in rows if r['label'] == label and (method is None or r.get('method') == method)
            and r['failure'] == failure and (seed is None or r['seed'] == str(seed))]
    if not vals:
        return None
    return st.mean(vals), (st.stdev(vals) if len(vals) > 1 else 0.0), len(vals)


def f1(x, nd=1):
    return f'{x:.{nd}f}'


def pm(t, nd=1):
    return f'{t[0]:.{nd}f}±{t[1]:.{nd}f}' if t[2] > 1 else f'{t[0]:.{nd}f}'


# ------------------------------------------------------------------ tables (Appendix B)
def tables(rows, status):
    L = ['# 부록 B. 조건별 실험 결과', '',
         '- 값: 특별한 표시가 없으면 시드 7~11의 평균±표준편차(장애 0%). 질의 9,523개, 주입 5%.',
         '- 지표: 충돌 미표시 오답 = 반환된 오답 관계 중 충돌 표시가 없는 것이 있는 질의, 무알림 오답 = 그중 질의에 충돌·partial·불일치·유보 어떤 알림도 없는 질의, '
         '오답 표시율 = 주입된 오답 관계에 충돌이 표시된 비율, 충돌 오탐 = 주입하지 않은 질의에 붙은 충돌 표시, 검토 대상 = 알림이 하나 이상 붙은 질의',
         '- 모든 방식은 같은 수집 응답에 적용하므로 반환하는 관계는 같고 표시만 다르다.',
         '- 재현: `python -B -X utf8 experiments/run_experiments.py` 실행 후 `python -B -X utf8 experiments/analyze.py`. 원자료는 `results/scale/summary.csv`, `status.csv`.', '']
    names = {'union': '합집합', 'simple_closed_world': '단순 비교(닫힌 세계)', 'simple_nonempty': '단순 비교(비어 있지 않은 목록)',
             'negation_only': '명시적 부정만', 'negation_declaration': '부정 + 완전성 선언', 'full': '제안(전체)',
             'full_minus_negation': '제안 − 명시적 부정', 'full_minus_declaration': '제안 − 완전성 선언',
             'full_minus_divergence': '제안 − 불일치 알림', 'full_minus_partial': '제안 − 조회 처리 상태(partial)',
             'full_minus_claimant': '제안 − 원 주장 주체 계수'}

    def method_table(label, title, methods):
        L.append(f'## {title}')
        L.append('')
        L.append('| 방식 | 오답 표시율(%) | 충돌 미표시 오답(건) | 무알림 오답(건) | 검토 대상(%) | 충돌 오탐(건) |')
        L.append('|---|---|---|---|---|---|')
        for m in methods:
            L.append(f"| {names[m]} | {pm(ms(rows,label,m,'bad_flagged_pct'),2)} | {pm(ms(rows,label,m,'unflagged_wrong'))} | "
                     f"{pm(ms(rows,label,m,'silent_wrong'))} | {pm(ms(rows,label,m,'review_pct'),2)} | {pm(ms(rows,label,m,'fp_conflict'))} |")
        L.append('')
    allm = ['union', 'simple_closed_world', 'simple_nonempty', 'negation_only', 'negation_declaration', 'full',
            'full_minus_negation', 'full_minus_divergence', 'full_minus_partial']
    method_table('repro_inj0.05', '표 B-1. 비교 방식과 절제 (기본 조건: 두 기관 모두 명시적 부정 제공)', allm)
    method_table('neg_none', '표 B-2. 비교 방식과 절제 (명시적 부정이 없는 조건)', allm)
    method_table('decl_accurate_neg_none', '표 B-3. 부정 없이 정확한 완전성 선언만 있는 조건',
                 ['negation_only', 'negation_declaration', 'full', 'full_minus_declaration'])
    method_table('decl_naive_neg_none', '표 B-4. 부정 없이 무분별한 완전성 선언(보유 목록을 모두 완전하다고 선언)',
                 ['simple_nonempty', 'negation_only', 'negation_declaration', 'full', 'full_minus_declaration'])

    L.append('## 표 B-5. 명시적 부정 제공 조건별 (제안 전체, 괄호는 명시적 부정만 쓰는 방식)')
    L.append('')
    L.append('| 조건 | 오답 표시율(%) | 충돌 미표시 오답(건) | 무알림 오답(건) | 검토 대상(%) |')
    L.append('|---|---|---|---|---|')
    for lab, nm in [('repro_inj0.05', '두 기관 모두 부정'), ('neg_changed_only', '바꾼 기관만 부정(원래 관계)'),
                    ('neg_opposing_only', '반대 기관만 부정(잘못된 관계)'), ('neg_none', '부정 없음'),
                    ('negprob_0.25', '부정 제공 확률 r=0.25'), ('negprob_0.5', 'r=0.50'), ('negprob_0.75', 'r=0.75'),
                    ('neg_shared_error', '두 기관이 같은 잘못된 관계(공동 오류)')]:
        L.append(f"| {nm} | {pm(ms(rows,lab,'full','bad_flagged_pct'),2)} | {pm(ms(rows,lab,'full','unflagged_wrong'))} | "
                 f"{pm(ms(rows,lab,'full','silent_wrong'))} ({pm(ms(rows,lab,'negation_only','silent_wrong'))}) | {pm(ms(rows,lab,'full','review_pct'),2)} |")
    L.append('')

    L.append('## 표 B-6. 출처(모의 기관) 수')
    L.append('')
    L.append('| 출처 수 | 제안: 오답 표시율(%) | 제안: 충돌 오탐(건) | 단순 비교(닫힌 세계) 오탐(%) | 단순 비교(비어 있지 않은) 오탐(%) | 제안: 검토 대상(%) 장애 0/10/30% | 제안: 불일치 알림만(건) | 관계 중 확인 비율(%) |')
    L.append('|---|---|---|---|---|---|---|---|')
    for k, lab in [(2, 'repro_inj0.05'), (3, 'sources_3'), (5, 'sources_5'), (10, 'sources_10')]:
        r0 = ms(rows, lab, 'full', 'review_pct')
        flab = f'sources_{k}_fail'
        r1 = ms(rows, flab, 'full', 'review_pct', failure='0.1')
        r3 = ms(rows, flab, 'full', 'review_pct', failure='0.3')
        vconf = ms(status, lab, None, 'V_confirmed'); vs = ms(status, lab, None, 'V_single_source'); vc = ms(status, lab, None, 'V_relation_conflict')
        share = 100 * vconf[0] / (vconf[0] + vs[0] + vc[0])
        L.append(f"| {k} | {pm(ms(rows,lab,'full','bad_flagged_pct'),2)} | {pm(ms(rows,lab,'full','fp_conflict'))} | "
                 f"{pm(ms(rows,lab,'simple_closed_world','fp_conflict_pct'),2)} | {pm(ms(rows,lab,'simple_nonempty','fp_conflict_pct'),2)} | "
                 f"{f1(r0[0],2)} / {f1(r1[0],2)} / {f1(r3[0],2)} | {pm(ms(status,lab,None,'review_divergent_only'))} | {f1(share,1)} |")
    L.append('')
    L.append('- 추가 기관의 보유율은 보조 기관과 같은 값(70%)으로 두었다.')
    fw = 'forwarder_neg_none'
    L.append(f"- 중복 전달(전달 기관 1곳 추가, 부정 없음): 확인 관계 수 {pm(ms(status,fw,None,'V_confirmed'))} (조회처 기준 계수 시 {pm(ms(status,fw,None,'V_confirmed_without_claimant_rule'))}), "
             f"잘못된 관계가 '확인'으로 표시된 수 {pm(ms(status,fw,None,'bad_status_confirmed'))} (조회처 기준 계수 시 {pm(ms(status,fw,None,'bad_confirmed_without_claimant_rule'))})")
    L.append('')

    L.append('## 표 B-7. 장애율·재조회 (시드 7, 주입 5%)')
    L.append('')
    L.append('| 장애율 p | 탐지율(%) 실측 | 이론값 (1−p)²(1−q) | 검토 대상(%) | 충돌 | 일시 장애 partial | 접근 제한 partial | 불일치만 | 충돌 미표시 오답 | 무알림 오답 |')
    L.append('|---|---|---|---|---|---|---|---|---|---|')
    for lab, ps in [('repro_inj0.05', ['0', '0.05', '0.1', '0.2', '0.3']), ('retry_once', ['0.1', '0.3'])]:
        for p in ps:
            src_lab = 'fail_grid' if (lab == 'repro_inj0.05' and p in ('0.05', '0.2')) else lab
            r = [x for x in rows if x['label'] == src_lab and x['method'] == 'full' and x['failure'] == p and x['seed'] == '7'][0]
            s = [x for x in status if x['label'] == src_lab and x['failure'] == p and x['seed'] == '7'][0]
            inj, q = int(r['injected']), int(s['injected_restricted_C'] or 0)
            pf = float(p)
            eff = pf * pf if lab == 'retry_once' else pf
            theory = 100 * (1 - eff) ** 2 * (1 - q / inj)
            tag = ' (재조회 1회)' if lab == 'retry_once' else ''
            L.append(f"| {p}{tag} | {float(r['detection_pct']):.2f} [{float(r['detection_pct_lo']):.2f}, {float(r['detection_pct_hi']):.2f}] | {theory:.2f} | "
                     f"{float(r['review_pct']):.2f} | {s['review_conflict']} | {s['review_partial_transient_only'] or 0} | {s['review_partial_access_denied'] or 0} | "
                     f"{s['review_divergent_only'] or 0} | {r['unflagged_wrong']} | {r['silent_wrong']} |")
    L.append('')
    L.append('- q = 주입 질의 중 보조 기관 접근 제한 비율(10/285). 재조회 행의 이론값은 실패 확률을 p²로 둔 값. 대괄호는 Wilson 95% 구간.')
    L.append('')

    L.append('## 표 B-8. 민감도 (제안 전체, 한 변수씩 변경)')
    L.append('')
    L.append('| 변경 변수 | 값 | 공동 보유 질의(건) | 주입 건수 | 탐지율(%) | 충돌 미표시 오답(%) (합집합) | 무알림 오답 | 검토 대상(%) | 정상 질의 검토(%) |')
    L.append('|---|---|---|---|---|---|---|---|---|')
    for lab, var, val in [('repro_inj0.05', '기본', '보유 85/70%, 주입 5%, 접근 제한 5%'),
                          ('owner_hold_0.95', '소유 기관 보유율', '95%'), ('owner_hold_0.7', '소유 기관 보유율', '70%'),
                          ('other_hold_0.9', '보조 기관 보유율', '90%'), ('other_hold_0.5', '보조 기관 보유율', '50%'),
                          ('inj_0.01', '주입률', '1%'), ('inj_0.1', '주입률', '10%'),
                          ('deny_0.0', '접근 제한', '0%'), ('deny_0.1', '접근 제한', '10%'), ('deny_0.2', '접근 제한', '20%')]:
        L.append(f"| {var} | {val} | {pm(ms(rows,lab,'full','eligible_overlap'),0)} | {pm(ms(rows,lab,'full','injected'),0)} | {pm(ms(rows,lab,'full','detection_pct'),2)} | "
                 f"{pm(ms(rows,lab,'full','unflagged_wrong_pct'),3)} ({pm(ms(rows,lab,'union','unflagged_wrong_pct'),2)}) | {pm(ms(rows,lab,'full','silent_wrong'))} | "
                 f"{pm(ms(rows,lab,'full','review_pct'),2)} | {pm(ms(rows,lab,'full','fp_review_pct'),2)} |")
    L.append('')
    L.append('- 공동 보유 질의 = 소유 기관과 보조 기관이 같은 관계를 함께 보유한 질의(출처 간 중복). 보유율에 따라 전체 9,523개의 43.6~77.1%로 달라진다.')
    L.append('')

    L.append('## 표 B-9. 반복 시드 (기본 조건, 제안 전체, 장애 0%)')
    L.append('')
    L.append('| 시드 | 주입 | 탐지(건) | 탐지율(%) | 충돌 미표시 오답(건) (합집합) | 무알림 오답 | 검토 대상(건) | 충돌 오탐 |')
    L.append('|---|---|---|---|---|---|---|---|')
    for s_ in [7, 8, 9, 10, 11]:
        r = [x for x in rows if x['label'] == 'repro_inj0.05' and x['method'] == 'full' and x['failure'] == '0' and x['seed'] == str(s_)][0]
        u = [x for x in rows if x['label'] == 'repro_inj0.05' and x['method'] == 'union' and x['failure'] == '0' and x['seed'] == str(s_)][0]
        L.append(f"| {s_} | {r['injected']} | {r['detected_both']} | {float(r['detection_pct']):.2f} | {r['unflagged_wrong']} ({u['unflagged_wrong']}) | {r['silent_wrong']} | {r['review']} | {r['fp_conflict']} |")
    L.append(f"| 평균±표준편차 | {pm(ms(rows,'repro_inj0.05','full','injected'))} | {pm(ms(rows,'repro_inj0.05','full','detected_both'))} | "
             f"{pm(ms(rows,'repro_inj0.05','full','detection_pct'),2)} | {pm(ms(rows,'repro_inj0.05','full','unflagged_wrong'))} ({pm(ms(rows,'repro_inj0.05','union','unflagged_wrong'))}) | "
             f"{pm(ms(rows,'repro_inj0.05','full','silent_wrong'))} | {pm(ms(rows,'repro_inj0.05','full','review'))} | {pm(ms(rows,'repro_inj0.05','full','fp_conflict'))} |")
    L.append('')

    cost_path = OUT / 'cost.json'
    if cost_path.exists():
        cj = json.loads(cost_path.read_text(encoding='utf-8'))
        L.append('## 표 B-10. 판정 처리 비용 (Resolver 내부, 질의당)')
        L.append('')
        L.append('| 출처 수 | 질의당 긍정 주장 수 | 판정 시간(µs) 합집합 / 제안 | 응답 크기(바이트) 합집합 / 제안 | 최대 메모리(바이트) 합집합 / 제안 |')
        L.append('|---|---|---|---|---|')
        for c in cj['results']:
            t, b, m = c['judgment_us_per_query'], c['response_bytes_per_query'], c['peak_memory_bytes_per_query']
            L.append(f"| {c['sources']} | {c['positive_claims_per_query']} | {t['union']} / {t['full']} | {b['union']} / {b['full']} | {m['union']} / {m['full']} |")
        L.append('')
        L.append('- 로컬 환경에서 측정한 Resolver 내부 판정 비용이다. 네트워크 지연과 기관 처리 비용은 포함하지 않으며, 시간은 실행 환경에 따라 달라진다.')
        L.append('')
    sup = R.ROOT / 'results' / 'supplementary'
    if (sup / 'medley_split.csv').exists():
        cond = {'same_full_lists': '두 출처가 같은 전체 목록', 'overlapping_subset': '전체 목록 + 그 일부',
                'disjoint_partial_lists': '서로 겹치지 않는 부분 목록', 'one_side_unmentioned': '한 출처는 빈 응답',
                'valid_complete_full_plus_subset': '전체 목록을 완전하다고 선언 + 그 일부',
                'false_complete_partial_plus_other': '부분 목록을 완전하다고 잘못 선언 + 나머지'}
        L.append('## 표 B-11. 보조 검증: 정상 일대다 관계(메들리)의 분할')
        L.append('')
        L.append('| 두 출처에 나눈 방식 | 녹음물(건) | 불일치 알림(건) | 충돌(건) |')
        L.append('|---|---|---|---|')
        for r in csv.DictReader(open(sup / 'medley_split.csv', encoding='utf-8-sig')):
            L.append(f"| {cond[r['condition']]} | {r['recordings']} | {r['divergent_notice']} | {r['relation_conflict']} |")
        L.append('')
        L.append('- 대상: medley 속성이 있고 저작물이 2개 이상 연결된 녹음물 79개. 수집한 관계를 정상이라고 두고 두 출처에 나누어 배치한 모의 조건이다.')
        L.append('- 재현: `python -B -X utf8 experiments/supplementary.py`')
        L.append('')
    if (sup / 'registry_change_recovery.csv').exists():
        rec = list(csv.DictReader(open(sup / 'registry_change_recovery.csv', encoding='utf-8-sig')))
        pol = {'registry_0': '레지스트리(매 단계 갱신)', 'registry_5': '레지스트리(5단계마다 갱신)', 'registry_20': '레지스트리(20단계마다 갱신)',
               'fixed_0': '고정 목록(즉시 수정)', 'fixed_5': '고정 목록(5단계 뒤 수정)', 'fixed_20': '고정 목록(20단계 뒤 수정)',
               'fixed_never': '고정 목록(수정 안 함)'}
        L.append('## 표 B-12. 보조 검증: 기관 변경 뒤 경로가 회복되기까지의 단계 수')
        L.append('')
        L.append('| 조회처 선정 방식 | 기관 합류 | 주소 변경 | 기관 탈퇴 | 범위 분할 |')
        L.append('|---|---|---|---|---|')
        for p, nm in pol.items():
            v = {r['event']: (r['recovery_steps'] if r['recovery_steps'] != '' else '회복 안 됨') for r in rec if r['policy'] == p}
            L.append(f"| {nm} | {v['join']} | {v['address']} | {v['departure']} | {v['split']} |")
        L.append('')
        L.append('- 녹음물 450개(관계 454개)를 맡은 모의 기관이 합류·주소 변경·탈퇴·분할할 때, 현재 조회 가능한 모든 질의에 다시 도달하기까지의 단계 수다. 시간은 초가 아닌 추상 단계이며 기관과 사건은 모두 가정이다.')
        L.append('- 같은 주기로 갱신하는 공개 목록은 레지스트리와 결과가 같다. 탈퇴한 기관만 가진 180개 질의의 정보는 어떤 방식으로도 복구되지 않는다.')
        L.append('')
    APPENDIX.mkdir(parents=True, exist_ok=True)
    (APPENDIX / 'B_condition_results.md').write_text('\n'.join(L) + '\n', encoding='utf-8')


# ------------------------------------------------------------------ figure (2 x 2)
def figure(rows, status):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.transforms as mtrans
    import numpy as np
    plt.rcParams['font.family'] = ['Malgun Gothic', 'AppleGothic', 'NanumGothic', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
    plt.rcParams['font.size'] = 8.5
    plt.rcParams['legend.fontsize'] = 7.5
    plt.rcParams['xtick.labelsize'] = 8
    plt.rcParams['ytick.labelsize'] = 8
    W = 150 / 25.4  # print width: two-column span (150 mm)

    def full7(label, p, field):
        r = [x for x in rows if x['label'] == label and x['method'] == 'full' and x['failure'] == p and x['seed'] == '7'][0]
        return float(r[field])

    def mean(label, m, f):
        return ms(rows, label, m, f)[0]

    # failure rate: detection and causes of review
    ps = ['0', '0.05', '0.1', '0.2', '0.3']
    lab = {p: ('fail_grid' if p in ('0.05', '0.2') else 'repro_inj0.05') for p in ps}
    xs = [float(p) * 100 for p in ps]
    det = [full7(lab[p], p, 'detection_pct') for p in ps]
    q = 10 / 285
    xx = np.linspace(0, .3, 61)
    rp = [full7('retry_once', p, 'detection_pct') for p in ['0.1', '0.3']]
    comp = {k: [] for k in ['충돌', '일시 장애(partial)', '접근 제한(partial)', '불일치만']}
    labels = []
    for src_label, plist in ((None, ps), ('retry_once', ['0.1', '0.3'])):
        for p in plist:
            s = [x for x in status if x['label'] == (src_label or lab[p]) and x['failure'] == p and x['seed'] == '7'][0]
            comp['충돌'].append(int(s['review_conflict'])); comp['일시 장애(partial)'].append(int(s['review_partial_transient_only'] or 0))
            comp['접근 제한(partial)'].append(int(s['review_partial_access_denied'] or 0)); comp['불일치만'].append(int(s['review_divergent_only'] or 0))
            labels.append(f'{int(float(p)*100)}%')
    xpos = np.array([0, 1, 2, 3, 4, 5.6, 6.6])
    hatches = {'충돌': '', '일시 장애(partial)': '///', '접근 제한(partial)': '...', '불일치만': 'xx'}
    colors = {'충돌': '0.15', '일시 장애(partial)': '0.75', '접근 제한(partial)': '0.9', '불일치만': '0.5'}
    # negation provision and number of sources
    rs = [0, .25, .5, .75, 1.0]
    labs = ['neg_none', 'negprob_0.25', 'negprob_0.5', 'negprob_0.75', 'repro_inj0.05']
    ks = [2, 3, 5, 10]; kl = ['repro_inj0.05', 'sources_3', 'sources_5', 'sources_10']
    lbl = dict(ha='right', fontsize=7.5)

    fig, ax = plt.subplots(2, 2, figsize=(W, 4.55))
    a, b, c, d = ax[0][0], ax[0][1], ax[1][0], ax[1][1]
    a.plot([r * 100 for r in rs], [mean(l, 'full', 'unflagged_wrong_pct') for l in labs], 'o-', color='black', ms=4, label='충돌 미표시 오답(제안·부정만 동일)')
    a.plot([r * 100 for r in rs], [100 * mean(l, 'negation_only', 'silent_wrong') / N_QUERIES for l in labs], 's--', color='0.4', ms=4, mfc='white', label='무알림 오답: 부정만')
    a.plot([r * 100 for r in rs], [100 * mean(l, 'full', 'silent_wrong') / N_QUERIES for l in labs], '^-', color='0.2', ms=4, label='무알림 오답: 제안')
    a.set_xlabel('명시적 부정 제공 확률 r (%)'); a.set_ylabel('질의 대비 비율 (%)')
    a.set_title('(a) 부정 제공 정도', fontsize=9); a.set_ylim(-0.15, 4.5); a.set_yticks([0, 1, 2, 3, 4])
    a.legend(frameon=False, loc='upper right', handlelength=2.2)
    b.plot(ks, [mean(l, 'simple_closed_world', 'fp_conflict_pct') for l in kl], 'o-', color='black', ms=4)
    b.plot(ks, [mean(l, 'simple_nonempty', 'fp_conflict_pct') for l in kl], 's--', color='0.4', ms=4, mfc='white')
    b.plot(ks, [mean(l, 'full', 'fp_conflict_pct') for l in kl], '^-', color='0.2', ms=4)
    b.plot(ks, [mean(l, 'full', 'review_pct') for l in kl], 'd:', color='0.2', ms=4)
    b.set_yscale('symlog', linthresh=1); b.set_xticks(ks)
    b.set_xlabel('출처(모의 기관) 수'); b.set_ylabel('비율 (%, 로그 축)')
    b.set_title('(b) 출처 수', fontsize=9)
    b.set_ylim(-0.2, 400); b.set_xlim(1.5, 10.6)
    b.text(10.2, 25, '충돌 오탐: 단순 비교(닫힌 세계)', va='center', **lbl)
    b.text(10.2, 3.6, '검토 대상: 제안', va='center', **lbl)
    b.text(10.2, 0.62, '충돌 오탐: 단순 비교(비어 있지 않은 목록)', va='center', **lbl)
    b.text(10.2, 0.16, '충돌 오탐: 제안', va='center', **lbl)
    c.plot(xx * 100, 100 * (1 - xx) ** 2 * (1 - q), '-', color='0.35', lw=1, label='이론값 (1-p)²(1-q)')
    c.plot(xs, det, 'o', color='black', ms=4, label='실측(재조회 없음)')
    c.plot([10, 30], rp, 's', mfc='white', mec='black', ms=5, label='실측(재조회 1회)')
    c.set_xlabel('기관 호출 장애율 p (%)'); c.set_ylabel('충돌 탐지율 (%)'); c.set_ylim(40, 102)
    c.legend(frameon=False, loc='lower left'); c.set_title('(c) 장애율과 탐지율', fontsize=9)
    bottom = np.zeros(len(labels))
    for k, v in comp.items():
        vv = 100 * np.array(v) / N_QUERIES
        d.bar(xpos, vv, bottom=bottom, color=colors[k], hatch=hatches[k], edgecolor='black', lw=.5, label=k)
        bottom += vv
    d.set_xticks(xpos); d.set_xticklabels(labels, fontsize=7.5); d.set_ylim(0, 100)
    trd = mtrans.blended_transform_factory(d.transData, d.transAxes)
    d.text(2.0, -0.13, '장애율 p (재조회 없음)', transform=trd, ha='center', va='top', fontsize=7.5)
    d.text(6.1, -0.13, '재조회 1회', transform=trd, ha='center', va='top', fontsize=7.5)
    d.set_ylabel('검토 대상 질의 (%)'); d.set_title('(d) 검토 대상의 원인', fontsize=9)
    d.legend(frameon=False, loc='upper left')
    fig.tight_layout(h_pad=1.2)
    fig.savefig(OUT / 'fig_results.png', dpi=300, bbox_inches='tight'); fig.savefig(OUT / 'fig_results.svg', bbox_inches='tight'); plt.close(fig)


# ------------------------------------------------------------------ cost
def cost():
    graph = json.loads(R.GRAPH.read_text(encoding='utf-8'))
    queries = sorted(r for r, x in graph['recordings'].items() if x['observed_work_mbids'])
    result = []
    for k in (2, 3, 5, 10):
        world = R.make_world(graph, 7, R.base_cfg(n_sources=k))
        ev = []
        for rid in queries:
            resp, _ = rules.resolve(world, R.PairedNet(10007, 0), rid, subject_scheme=R.SCHEME, include_work_details=False)
            ev.append((rid, resp['claims'], resp['negative_claims'], resp['closed_list_declarations'],
                       resp['claimant_attribution'], resp['lookup_status'], resp['unresolved']))

        def union_resp(e):
            rid, claims = e[0], e[1]
            return {'query': rid, 'works': sorted(set().union(*map(set, claims.values())) if claims else set())}

        def full_resp(e):
            rid, claims, negs, closed, cm, lstatus, unres = e
            works, conflicts, divs, app, ign = rules.judge(claims, negs, cm, rid, closed)
            resp = {'works': works, 'relation_conflicts': conflicts, 'divergences': divs}
            T = rules.summary_status(resp)
            V = {w: ('relation_conflict' if w in conflicts else s) for w, s in works.items()}
            return {'query': rid, 'S': {'status': lstatus, 'unprocessed': unres}, 'V': V,
                    'A': ['divergent'] if divs else [], 'T': T, 'C': {'positive': claims, 'negative': negs}}

        timing = {}
        for name, fn in (('union', union_resp), ('full', full_resp)):
            runs = []
            for _ in range(7):
                t = time.perf_counter_ns()
                for e in ev:
                    fn(e)
                runs.append((time.perf_counter_ns() - t) / len(ev) / 1000)
            timing[name] = st.median(runs)
        sizes = {name: st.mean(len(json.dumps(fn(e), ensure_ascii=False, separators=(',', ':')).encode()) for e in ev)
                 for name, fn in (('union', union_resp), ('full', full_resp))}
        mem = {}
        for name, fn in (('union', union_resp), ('full', full_resp)):
            tracemalloc.start()
            kept = [fn(e) for e in ev]
            cur, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            mem[name] = peak / len(ev)
            del kept
        claims_per_query = st.mean(sum(len(v) for v in e[1].values()) for e in ev)
        result.append({'sources': k, 'queries': len(ev), 'positive_claims_per_query': round(claims_per_query, 2),
                       'judgment_us_per_query': {n: round(v, 2) for n, v in timing.items()},
                       'response_bytes_per_query': {n: round(v, 1) for n, v in sizes.items()},
                       'peak_memory_bytes_per_query': {n: round(v, 1) for n, v in mem.items()}})
        print('cost', result[-1], flush=True)
    (OUT / 'cost.json').write_text(json.dumps({'environment': R.environment(), 'note': 'Resolver-internal judgment only; network latency and real institution I/O are not measured.',
                                              'results': result}, ensure_ascii=False, indent=2), encoding='utf-8')


# ------------------------------------------------------------------ data distribution and subgroups
def distribution():
    graph = json.loads(R.GRAPH.read_text(encoding='utf-8'))
    artists = json.loads(R.ARTISTS.read_text(encoding='utf-8'))
    recs = graph['recordings']
    linked = {r: x for r, x in recs.items() if x['observed_work_mbids']}
    wpr = collections.Counter(min(len(x['observed_work_mbids']), 4) for x in linked.values())
    attrs = collections.Counter()
    for x in linked.values():
        for rel in x.get('relations', []):
            for a in rel.get('attributes', []) or ['(none)']:
                attrs[a] += 1
    per_artist = []
    for a in artists:
        lab = a['label']
        mine = [x for x in recs.values() if lab in x['artist_labels']]
        mine_l = [x for x in mine if x['observed_work_mbids']]
        per_artist.append({'artist': lab, 'country': a.get('country'), 'retrieved': a.get('retrieved'),
                           'api_recording_count': a.get('api_recording_count'), 'cap': a.get('cap'),
                           'catalogue_complete': a.get('catalogue_complete'), 'recordings_in_graph': len(mine),
                           'linked_queries': len(mine_l)})
    out = {'recordings': len(recs), 'linked_queries': len(linked), 'unlinked': len(recs) - len(linked),
           'unique_works_in_graph': len(graph['works']),
           'unique_linked_works': len({w for x in linked.values() for w in x['observed_work_mbids']}),
           'edges': sum(len(x['observed_work_mbids']) for x in linked.values()),
           'works_per_linked_recording': {('4+' if k == 4 else str(k)): v for k, v in sorted(wpr.items())},
           'medley_attribute_recordings': sum(1 for x in linked.values() if x.get('medley_attribute')),
           'multi_artist_recordings': sum(1 for x in recs.values() if len(x['artist_labels']) > 1),
           'relation_attributes': dict(attrs.most_common()), 'artists': per_artist}
    (OUT / 'distribution.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print('distribution', {k: v for k, v in out.items() if k not in ('artists', 'relation_attributes')}, flush=True)
    return out, artists


def subgroups(artists):
    country = {a['label']: a.get('country') for a in artists}
    acc = collections.defaultdict(collections.Counter)
    with gzip.open(OUT / 'per_query_full.csv.gz', 'rt', encoding='utf-8') as f:
        for q in csv.DictReader(f):
            if q['label'] != 'repro_inj0.05' or q['seed'] != '7' or q['failure'] != '0':
                continue
            arts = q['artists'].split('|')
            groups = {('KR' if country.get(a) == 'KR' else 'non-KR') for a in arts} | {'artist:' + a for a in arts} | {'all'}
            for g in groups:
                c = acc[g]
                c['queries'] += 1; c['injected'] += int(q['injected']); c['wrong'] += int(q['wrong_returned'])
                c['unflagged'] += int(q['wrong_unflagged']); c['silent'] += int(q['wrong_unflagged']) and not int(q['signal'])
                c['review'] += int(q['signal']); c['T_confirmed'] += q['T'] == 'confirmed'; c['divergent'] += int(q['divergent'])
                c['injected_flagged'] += int(q['injected']) and int(q['wrong_returned']) and not int(q['wrong_unflagged'])
    rows = []
    for g, c in sorted(acc.items()):
        rows.append({'group': g, **dict(c), 'review_pct': round(100 * c['review'] / c['queries'], 2),
                     'confirmed_pct': round(100 * c['T_confirmed'] / c['queries'], 2)})
    with (OUT / 'subgroups.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}, key=lambda k: (k != 'group', k)), restval=0)
        w.writeheader(); w.writerows(rows)
    for r in rows:
        if not r['group'].startswith('artist:'):
            print('subgroup', r, flush=True)


if __name__ == '__main__':
    rows, status = load()
    if '--cost' in sys.argv:
        cost()
    tables(rows, status)
    dist, artists = distribution()
    subgroups(artists)
    try:
        figure(rows, status)
    except ImportError as e:
        print('figure skipped (matplotlib/numpy not installed):', e)
    print('analysis done')
