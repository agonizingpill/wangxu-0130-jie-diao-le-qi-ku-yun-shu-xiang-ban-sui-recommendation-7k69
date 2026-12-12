"""Bundle approved touring instrument cases under a vehicle mass limit."""
from dataclasses import dataclass
from math import exp

from domain import cases, instruments, preferences, recommendations, tours
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

SHELL = {'foam': 2, 'wood': 8}


@dataclass(frozen=True)
class Load:
    case: str
    instrument: str
    mass: int
    weight: float
    versions: tuple


def choices(conn, tour, performer, recency):
    rows = conn.execute('SELECT ref FROM recommendations_current WHERE approved=1 ORDER BY ref')
    candidates = {}
    incidents = {row['case_ref'] for row in conn.execute('SELECT case_ref FROM transit_incidents WHERE cleared=0')}
    for row in rows:
        suggested = recommendations.read_live(conn, row['ref'])
        if suggested is None or suggested['cases_ref'] in incidents:
            continue
        shell = cases.read_live(conn, suggested['cases_ref'])
        item = instruments.read_live(conn, shell['instruments_ref'])
        preference = preferences.read_live(conn, suggested['preferences_ref'])
        if item['tours_ref'] != tour or preference['performer'] != performer or preference['cases_ref'] != shell['ref']:
            continue
        if shell['capacity'] < item['weight']:
            continue
        mass = item['weight'] + SHELL[shell['shell']]
        weight = 1 + preference['ease'] / 10.0 * exp(-recency / 90.0)
        available = Load(shell['ref'], item['ref'], mass, weight,
                         (item['revision'], shell['revision'], preference['revision']))
        candidates.setdefault(item['ref'], []).append(available)
    return candidates


def fit(candidates, capacity):
    bundle = {0: (0.0, ())}
    for identity in sorted(candidates):
        group = candidates[identity]
        preserved = dict(bundle)
        for existing_mass, (prior_value, chosen) in bundle.items():
            for item in group:
                new_mass = existing_mass + item.mass
                if new_mass > capacity:
                    continue
                improved = (prior_value + item.weight, chosen + (item,))
                previous = preserved.get(new_mass)
                if previous is None or (
                    -improved[0], tuple(p.case for p in improved[1])
                ) < (-previous[0], tuple(p.case for p in previous[1])):
                    preserved[new_mass] = improved
        bundle = preserved
    _, (_, packed) = min(bundle.items(), key=lambda pair: (-pair[1][0], pair[0], tuple(p.case for p in pair[1][1])))
    return packed


def packing_plan(conn, body, role):
    tour_key = require_text(body, 'tour', limit=80)
    performer = require_text(body, 'performer', limit=80)
    capacity = require_int(body, 'vehicle_limit_kg', 1, 2000)
    recent = require_int(body, 'preference_age_days', 0, 3650, default=0)
    horizon = require_int(body, 'days_on_road', 1, 100, default=1)
    tour = tours.read_live(conn, tour_key)
    if tour is None:
        return {'status': 'unavailable', 'reason': 'tour_inactive', 'cases': []}
    if horizon > tour['days']:
        return {'status': 'requires_review', 'reason': 'beyond_tour_window', 'cases': []}
    candidates = choices(conn, tour_key, performer, recent)
    packed = fit(candidates, capacity)
    return {'status': 'packed' if packed else 'requires_review', 'unpacked': sorted(set(candidates) - {p.instrument for p in packed}),
            'tour_revision': tour['revision'], 'total_mass_kg': sum(p.mass for p in packed),
            'cases': [{'case': p.case, 'instrument': p.instrument, 'mass_kg': p.mass,
                       'preference_strength': round(p.weight, 4), 'revisions': list(p.versions)} for p in packed]}


def mark_damage(conn, body, role):
    key = require_text(body, 'case', limit=80)
    notice = require_text(body, 'incident', limit=80)
    reason = require_text(body, 'reason', limit=200)
    condition = cases.read_live(conn, key)
    if condition is None:
        raise BusinessError('Case is not currently dispatchable', code='stale_reference')
    older = conn.execute('SELECT case_ref,reason FROM transit_incidents WHERE incident=?', (notice,)).fetchone()
    if older is not None and tuple(older) != (key, reason):
        raise BusinessError('Damage incident belongs to a different report', code='incident_conflict')
    conn.execute('INSERT OR IGNORE INTO transit_incidents (incident,case_ref,reason) VALUES(?,?,?)', (notice, key, reason))
    return {'case': key, 'incident': notice, 'status': 'blocked_for_transport'}
