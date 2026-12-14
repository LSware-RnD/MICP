"""Distributed collection over simulated lookup points.

Everything runs in one process and uses the standard library only. A "provider" is a
lookup point (the query service of an institution). The registry maps
(identifier scheme, operation, coverage) to providers. collect() queries the relevant
providers of one recording and returns what was gathered, without judging it:

  P  relevant lookup points            -> response['lookup_scope']
  F  lookup points not processed       -> response['unresolved'] (with a reason code)
  C  original claims, kept per source  -> response['claims'], ['negative_claims'],
                                          ['closed_list_declarations'], ['claimant_attribution']

A normal empty answer is a completed lookup. It is neither a negation nor a
completeness declaration.
"""
import copy
import math

TIMEOUT_MS = 500.0   # simulated wait for a failed call


# ---------------------------------------------------------------- network

class Net:
    """Simulated remote calls: counts calls, draws delays and transient failures."""

    def __init__(self, rng, fail_rate, rtt_ms=40.0):
        self.rng = rng
        self.fail_rate = fail_rate
        sigma = 0.5
        self.mu, self.sigma = math.log(rtt_ms) - sigma ** 2 / 2, sigma
        self.calls = 0

    def call(self, provider, op, key):
        self.calls += 1
        if provider.always_down or self.rng.random() < self.fail_rate:
            return {"type": "error", "code": "upstream_unavailable",
                    "provider": provider.name}, TIMEOUT_MS
        return provider.handle(op, key), self.rng.lognormvariate(self.mu, self.sigma)


def parallel(net, reqs):
    """Parallel calls. The delay is that of the slowest reply."""
    out, lat = [], 0.0
    for p, op, key in reqs:
        r, t = net.call(p, op, key)
        out.append(r)
        lat = max(lat, t)
    return out, lat


# ---------------------------------------------------------------- lookup points and registry

class Provider:
    """One lookup point and the claims it serves.

    embodies       recording -> works it affirms                      (positive claims)
    not_embodies   recording -> works it explicitly denies            (not the same as silence)
    closed_lists   recording -> completeness declaration for its list (see rules.declaration)
    claimants      recording -> {work: original claimant}             (for forwarded claims)
    restricted     recordings whose relation lookup is refused        (access_denied)
    """

    def __init__(self, name, host=None):
        self.name = name
        self.host = host or name.lower() + ".example"
        self.recordings = {}
        self.embodies = {}
        self.not_embodies = {}
        self.closed_lists = {}
        self.claimants = {}
        self.restricted = set()
        self.works = {}          # work -> parties (work-detail step only)
        self.denied = set()      # works whose detail is refused
        self.work_referral = None
        self.always_down = False

    def handle(self, op, key):
        if op == "recording":
            if key in self.recordings:
                return {"type": "answer", "provider": self.name, "uri": self.recordings[key]}
            return {"type": "answer", "provider": self.name, "empty": True}
        if op == "embodies":
            if key in self.restricted:
                return {"type": "error", "provider": self.name, "code": "access_denied"}
            r = {"type": "answer", "provider": self.name,
                 "works": sorted(self.embodies.get(key, ())),
                 "not_works": sorted(self.not_embodies.get(key, ()))}
            if self.work_referral:
                r["referral"] = self.work_referral
            if key in self.closed_lists:
                r["closed_list"] = copy.deepcopy(self.closed_lists[key])
            if key in self.claimants:
                r["claimants"] = dict(self.claimants[key])
            return r
        if op == "work":
            if key in self.denied:
                return {"type": "error", "code": "access_denied", "provider": self.name}
            if key in self.works:
                return {"type": "answer", "provider": self.name,
                        "uri": f"https://{self.host}/works/{key}",
                        "parties": sorted(self.works[key])}
            if self.work_referral:
                return {"type": "referral", "provider": self.name, "endpoint": self.work_referral}
            return {"type": "answer", "provider": self.name, "empty": True}
        raise ValueError(op)


class Registry:
    """Lookup-point records: (identifier scheme, operation, coverage) -> provider."""

    def __init__(self):
        self.entries = []

    def register(self, scheme, op, provider, coverage=None):
        self.entries.append((scheme, op, provider, coverage))

    def lookup(self, scheme, op, key):
        return [p for s, o, p, cov in self.entries
                if s == scheme and o == op and (cov is None or cov(key))]


class World:
    """Container for providers and the registry of one simulated setting."""


# ---------------------------------------------------------------- collection

def fetch_work(world, net, endpoint, work, max_depth):
    """Work-detail lookup that follows referrals. Terminates by visit record and depth."""
    visited, lat = set(), 0.0
    for _ in range(max_depth):
        if (endpoint, work) in visited:
            return None, {"code": "loop_detected", "provider": endpoint}, lat
        visited.add((endpoint, work))
        if endpoint not in world.providers:
            return None, {"code": "no_route", "provider": endpoint}, lat
        r, t = net.call(world.providers[endpoint], "work", work)
        lat += t
        if r["type"] == "referral":
            endpoint = r["endpoint"]
            continue
        if r["type"] == "error":
            return None, {"code": r["code"], "provider": r["provider"]}, lat
        if r.get("empty"):
            return None, {"code": "not_found_in_scope", "provider": r["provider"]}, lat
        return r, None, lat
    return None, {"code": "limit_reached", "provider": endpoint}, lat


def collect(world, net, subject, max_depth=3, *, subject_scheme="ISRC", work_scheme="ISWC",
            include_work_details=True):
    """Query the relevant lookup points of one recording and return the collected evidence.

    lookup_status is 'complete' only when every selected lookup point (and every followed
    referral) was processed. It says nothing about the truth or completeness of the claims.
    """
    unresolved, notices, lat = [], [], 0.0
    rec_ps = world.registry.lookup(subject_scheme, "recording", subject)
    rel_ps = world.registry.lookup(subject_scheme, "embodies", subject)
    scope = {"basis": "registered_providers_and_followed_referrals",
             "targets": [{"provider": p.name, "operation": op, "key": subject}
                         for op, ps in (("recording", rec_ps), ("embodies", rel_ps)) for p in ps]}
    if not rel_ps:
        return {"parties": {}, "uris": [], "complete": False,
                "lookup_status": "partial", "lookup_scope": scope,
                "claims": {}, "negative_claims": {}, "work_sources": {},
                "closed_list_declarations": {}, "claimant_attribution": {}, "notices": [],
                "unresolved": [{"item": "work", "code": "no_route"}]}, 0.0
    if not rec_ps:
        unresolved.append({"item": "recording", "code": "no_route"})

    # step 1: resource discovery and relation claims, in parallel
    reqs = [(p, "recording", subject) for p in rec_ps] + [(p, "embodies", subject) for p in rel_ps]
    res, t = parallel(net, reqs)
    lat += t
    uris, claims, negative_claims, closed, claimant_maps, referral = [], {}, {}, {}, {}, None
    for (p, op, _), r in zip(reqs, res):
        if r["type"] == "error":
            unresolved.append({"item": op, "code": r["code"], "provider": r["provider"]})
        elif op == "recording" and not r.get("empty"):
            uris.append((r["uri"], r["provider"]))
        elif op == "recording":
            notices.append({"item": op, "code": "not_found_in_scope", "provider": p.name})
        elif op == "embodies":
            claims[r["provider"]] = set(r["works"])
            negative_claims[r["provider"]] = set(r.get("not_works", ()))
            if "closed_list" in r:
                closed[p.name] = copy.deepcopy(r["closed_list"])
            if "claimants" in r:
                claimant_maps[p.name] = copy.deepcopy(r["claimants"])
            referral = r.get("referral", referral)

    # which lookup point said what, per work (kept as collected)
    work_sources, affirmed = {}, []
    mentioned = set().union(*claims.values(), *negative_claims.values())
    for x in sorted(mentioned):
        positive = sorted(p for p, ws in claims.items() if x in ws)
        negative = sorted(p for p, ws in negative_claims.items() if x in ws)
        work_sources[x] = {"positive": positive, "negative": negative}
        if positive:
            affirmed.append(x)
    if not affirmed and not any(u["item"] == "embodies" for u in unresolved):
        notices.append({"item": "work", "code": "not_found_in_scope"})

    # step 2: work details (parties) from the referred or registered lookup point
    parties, step = {}, 0.0
    for x in (affirmed if include_work_details else []):
        work_ps = world.registry.lookup(work_scheme, "work", x)
        endpoint = referral or (work_ps[0].name if work_ps else None)
        if endpoint is None:
            unresolved.append({"item": f"party:{x}", "code": "no_route"})
            continue
        scope["targets"].append({"provider": endpoint, "operation": "work", "key": x,
                                 "follow_referrals": True, "max_depth": max_depth})
        r, err, t = fetch_work(world, net, endpoint, x, max_depth)
        step = max(step, t)
        if err:
            item = {"item": f"party:{x}", **err}
            if err["code"] == "not_found_in_scope":
                notices.append(item)
            else:
                unresolved.append(item)
        else:
            parties[x] = set(r["parties"])
    lat += step
    return {"parties": parties, "uris": uris,
            "complete": not unresolved, "lookup_status": "partial" if unresolved else "complete",
            "lookup_scope": scope, "claims": {p: sorted(ws) for p, ws in claims.items()},
            "negative_claims": {p: sorted(ws) for p, ws in negative_claims.items()},
            "work_sources": work_sources, "closed_list_declarations": closed,
            "claimant_attribution": claimant_maps,
            "unresolved": unresolved, "notices": notices}, lat
