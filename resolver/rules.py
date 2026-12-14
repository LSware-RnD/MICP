"""Judgment rules of the uncertainty-preserving response model.

Input : the evidence gathered by core.collect() for one query Q = (N, pi)
Output: S  lookup status of the query            (complete / partial, with reasons and F)
        V  status of each affirmed relation      (relation_conflict / confirmed / single_source)
        A  query-level review notices            (deferred, divergent)
        T  one summary status                    (deferred > relation_conflict > divergent >
                                                  unmentioned > confirmed > single_source)
        C  the original claims, returned unchanged

Rule 1  Identity gate. If the recording, the target work or the application context cannot
        be identified, no cross-source judgment is made: A = {deferred}, V = {}, T = deferred.
Rule 2  Per relation.
        (a) a source explicitly denies it                               -> relation_conflict
        (b) it lies outside a list another source declared complete,
            and that declaration has the scope of the query and is
            valid at query time                                         -> relation_conflict
        (c) otherwise: affirmed by >= 2 distinct original claimants     -> confirmed
                       affirmed by exactly 1 original claimant          -> single_source
Rule 3  Query level. If two sources each affirm something and share no relation,
        add the notice 'divergent'. A difference between lists alone is never a conflict.
Rule 4  Summary. T is the first status that holds in the priority order above.

Silence is not negation: a relation a source does not mention is never treated as denied.
"""
import copy
import itertools

from . import core

RULES_VERSION = '1.0'


def declaration(subject, context=None, valid_from=None, valid_until=None):
    """A completeness declaration: "my list of works for `subject` is complete".

    scope     the judgment scope it applies to (subject, predicate, context)
    validity  optional period; outside it (or when it cannot be checked) it is not applied
    """
    decl = {'complete': True,
            'scope': {'subject': subject, 'predicate': 'embodies',
                      'context': {} if context is None else copy.deepcopy(context)}}
    if valid_from is not None:
        decl['valid_from'] = valid_from
    if valid_until is not None:
        decl['valid_until'] = valid_until
    return decl


def _validity_reason(decl, query_time):
    vf, vu = decl.get('valid_from'), decl.get('valid_until')
    if vf is None and vu is None:
        return None
    if query_time is None:
        return 'validity_unverifiable'
    if vf is not None and query_time < vf:
        return 'not_yet_valid'
    if vu is not None and query_time > vu:
        return 'expired'
    return None


def judge(claims, negatives, claimant_maps, subject, closed_lists=None, *, query_context=None,
          review_issues=(), query_time=None, use_negation=True, use_closed=True,
          use_divergence=True, use_claimants=True):
    """Pure judgment over collected evidence (rules 1-3).

    Returns (works, conflicts, divergences, applicable, ignored):
      works        {work: 'confirmed' | 'single_source'} by number of original claimants
      conflicts    {work: evidence} for relations judged relation_conflict
      divergences  list of source pairs that share no affirmed relation
      applicable / ignored   completeness declarations that were / were not applied (with reason)
    The use_* switches exist only for the ablation experiments.
    """
    context = {} if query_context is None else query_context
    claims = {p: set(ws) for p, ws in claims.items()}
    negatives = {p: set(ws) for p, ws in negatives.items()}
    closed_lists = closed_lists or {}

    # Rule 1: identity gate
    if review_issues:
        ignored = [{'provider': p, 'reason': 'identity_or_target_or_context_unresolved'}
                   for p in sorted(closed_lists)]
        return {}, {}, [], [], ignored

    def claimant(p, w):
        """Original claimant of lookup point p's claim on w (p itself unless forwarded)."""
        if not use_claimants:
            return p
        return (claimant_maps.get(p) or {}).get(w, p)

    # Rule 2(c): count distinct original claimants
    positive_works = set().union(*claims.values()) if claims else set()
    works = {}
    for w in sorted(positive_works):
        supporters = {claimant(p, w) for p, ws in claims.items() if w in ws}
        works[w] = 'confirmed' if len(supporters) >= 2 else 'single_source'

    # Rule 2(a): explicit negation
    conflicts = {}
    if use_negation:
        negative_works = set().union(*negatives.values()) if negatives else set()
        for w in sorted(positive_works & negative_works):
            conflicts[w] = {'code': 'relation_conflict',
                            'positive': sorted(p for p, ws in claims.items() if w in ws),
                            'negative': sorted(p for p, ws in negatives.items() if w in ws)}

    # Rule 3: sources that share no affirmed relation
    divergences = []
    if use_divergence:
        lists = {}
        for p, ws in claims.items():
            for w in ws:
                lists.setdefault(claimant(p, w), set()).add(w)
        for a, b in itertools.combinations(sorted(lists), 2):
            if lists[a] and lists[b] and lists[a].isdisjoint(lists[b]):
                divergences.append({'code': 'divergent', 'providers': [a, b],
                                    'positive_lists': {a: sorted(lists[a]), b: sorted(lists[b])},
                                    'meaning': 'source_disagreement_review_required_not_incompatibility'})

    # Rule 2(b): affirmed outside a valid, in-scope completeness declaration
    applicable, ignored = [], []
    for provider, decl in sorted(closed_lists.items()):
        if not use_closed:
            reason = 'rule_disabled_for_ablation'
        elif provider not in claims:
            reason = 'no_successful_relation_response'
        elif not isinstance(decl, dict) or decl.get('complete') is not True:
            reason = 'no_explicit_true_complete_declaration'
        else:
            scope = decl.get('scope')
            if not isinstance(scope, dict) or set(['subject', 'predicate', 'context']) - scope.keys():
                reason = 'missing_scope'
            elif scope['subject'] != subject or scope['predicate'] != 'embodies' or scope['context'] != context:
                reason = 'scope_mismatch'
            else:
                reason = _validity_reason(decl, query_time)
        if reason:
            ignored.append({'provider': provider, 'reason': reason})
            continue
        applicable.append(provider)
        complete_set = claims[provider]
        for other, ws in sorted(claims.items()):
            if other == provider:
                continue
            for work in sorted(ws - complete_set):
                if claimant(other, work) == provider:
                    continue  # the declarer's own claim forwarded by someone else
                conflict = conflicts.setdefault(work, {
                    'code': 'relation_conflict',
                    'positive': sorted(p for p, vv in claims.items() if work in vv),
                    'negative': sorted(p for p, vv in negatives.items() if work in vv)})
                exclusions = conflict.setdefault('closed_list_exclusions', [])
                if provider not in exclusions:
                    exclusions.append(provider)
                conflict.setdefault('evidence', []).append({
                    'kind': 'positive_outside_declared_complete_list',
                    'positive_provider': other, 'complete_list_provider': provider,
                    'scope': copy.deepcopy(decl['scope'])})
    return works, conflicts, divergences, applicable, ignored


def summary_status(response, review_issues=()):
    """Rule 4: one summary status T. Per-relation statuses and notices are still returned.

    'confirmed' requires every returned relation to be confirmed; it means agreement of
    sources, not correctness.
    """
    if review_issues:
        return 'deferred'
    if response.get('relation_conflicts'):
        return 'relation_conflict'
    if response.get('divergences'):
        return 'divergent'
    if not response['works']:
        return 'unmentioned'
    return ('confirmed' if all(s == 'confirmed' for s in response['works'].values())
            else 'single_source')


def apply_rules(collected, subject, *, query_context=None, review_issues=(), query_time=None):
    """Add the judgment to a collected response. The original claims are not modified."""
    response = copy.deepcopy(collected)
    response['rules_version'] = RULES_VERSION
    response['review_issues'] = list(review_issues)
    works, conflicts, divergences, applicable, ignored = judge(
        response.get('claims', {}), response.get('negative_claims', {}),
        response.get('claimant_attribution', {}), subject,
        response.get('closed_list_declarations', {}), query_context=query_context,
        review_issues=review_issues, query_time=query_time)
    response['works'] = works
    response['relation_conflicts'] = conflicts
    response['divergences'] = divergences
    response['applicable_closed_lists'] = applicable
    response['ignored_closed_lists'] = ignored
    if review_issues:
        response['judgment'] = 'withheld_identity_unresolved'
    response['relation_status'] = summary_status(response, review_issues)
    return response


def resolve(world, net, subject, max_depth=3, *, subject_scheme='ISRC', work_scheme='ISWC',
            include_work_details=True, query_context=None, review_issues=(), query_time=None):
    """Collect (core.collect) and judge (apply_rules) one query. Returns (response, delay)."""
    collected, latency = core.collect(
        world, net, subject, max_depth, subject_scheme=subject_scheme,
        work_scheme=work_scheme, include_work_details=include_work_details)
    return apply_rules(collected, subject, query_context=query_context,
                       review_issues=review_issues, query_time=query_time), latency


def paper_view(response):
    """Map an implementation response to the paper's S, V, A, T and C."""
    v = {w: ('relation_conflict' if w in response.get('relation_conflicts', {}) else s)
         for w, s in response.get('works', {}).items()}
    a = (['deferred'] if response.get('review_issues') else []) + \
        (['divergent'] if response.get('divergences') else [])
    reasons = sorted({u.get('code') for u in response.get('unresolved', [])})
    unprocessed = [{'provider': u.get('provider'), 'item': u.get('item'), 'code': u.get('code')}
                   for u in response.get('unresolved', [])]
    return {'S': {'status': response.get('lookup_status'), 'reasons': reasons, 'F': unprocessed},
            'V': v, 'A': a, 'T': response.get('relation_status'),
            'C': {'positive': response.get('claims', {}), 'negative': response.get('negative_claims', {}),
                  'completeness_declarations': response.get('closed_list_declarations', {}),
                  'claimants': response.get('claimant_attribution', {})}}
