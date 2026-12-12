"""借调单 · 按申请号给出每件乐器的装箱建议与停运原因。

A loan request names instruments already registered for a tour and groups them
by dispatch window (for example, an afternoon return to the home library versus
next-day rehearsal travel).  Cases, performer preferences and approved
recommendations are read from the existing registers; nothing here creates new
transport records.

The suggestion is computed once, when the request number is first submitted,
and persisted.  Retrying the same request number returns the original case
numbers without dividing the instruments again.  Later inspection replays that
suggestion and annotates each assigned case with its *current* availability, so
a case reported damaged — or a recommendation withdrawn — after the fact is
listed as rejected rather than silently replacing the original answer.
"""
from collections import OrderedDict
from hashlib import sha256
import json
from math import exp

from domain.contract import require_int, require_text
from domain import cases, recommendations, tours
from domain.packing import Load, fit_all
from runtime.errors import BusinessError

SHELL = {'foam': 2, 'wood': 8}
DEFAULT_GROUP = 'default'

# Reasons are stable identifiers; the accompanying text is for operators.
STOP_REASONS = {
    'no_approved_recommendation': '申请中的乐器没有核准荐单',
    'recommendation_withdrawn': '核准荐单已撤回',
    'recommendation_unavailable': '核准荐单当前不可用',
    'preference_withdrawn': '乐手偏好已撤回',
    'preference_unavailable': '乐手偏好与核准荐单版本不一致',
    'case_withdrawn': '运输箱已撤回',
    'case_unavailable': '运输箱当前不可用',
    'case_damaged': '运输箱已报损',
    'case_capacity_insufficient': '运输箱容量小于乐器重量',
    'instrument_withdrawn': '乐器已撤回',
    'instrument_unavailable': '乐器与运输箱版本不一致',
    'stale_reference': '上游登记版本已变化',
    'vehicle_capacity_exceeded': '车辆剩余载重不足以再装此乐器',
    'no_dispatchable_instruments': '本组没有可出车的乐器',
    'tour_inactive': '巡演行程已停用',
    'beyond_tour_window': '出车天数超出巡演行程',
}

_REASON_PRIORITY = (
    'recommendation_withdrawn',
    'preference_withdrawn',
    'case_withdrawn',
    'instrument_withdrawn',
    'case_damaged',
    'stale_reference',
    'preference_unavailable',
    'case_unavailable',
    'instrument_unavailable',
    'case_capacity_insufficient',
)


# --------------------------------------------------------------------------- #
# Reading and writing revisions
# --------------------------------------------------------------------------- #

def current(conn, reference):
    return conn.execute(
        "SELECT * FROM loan_requests_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    """A loan request stays readable after upstream records change."""
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    return dict(row)


def _digest(request):
    return sha256(
        json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


# --------------------------------------------------------------------------- #
# Request parsing
# --------------------------------------------------------------------------- #

def _text(value, name, limit=80):
    if isinstance(value, str):
        value = value.strip()
        if value and len(value) <= limit:
            return value
    raise BusinessError(f"{name} expects text of at most {limit} characters", 400, code="invalid_field")


def _instrument_entry(entry, index):
    if isinstance(entry, str):
        return {'instrument': _text(entry, 'instrument'), 'group': DEFAULT_GROUP, 'deadline': None}
    if not isinstance(entry, dict):
        raise BusinessError(
            f"instruments[{index}] expects a reference or an object", 400, code="invalid_field"
        )
    reference = None
    for key in ('instrument', 'instrument_ref', 'instrument_key', 'ref'):
        if key in entry:
            reference = _text(entry[key], 'instrument')
            break
    if reference is None:
        raise BusinessError(f"instruments[{index}] needs an instrument reference", 400, code="invalid_field")
    group = DEFAULT_GROUP
    for key in ('group', 'group_key', 'batch', 'window'):
        if key in entry:
            group = _text(entry[key], 'group')
            break
    deadline = None
    for key in ('deadline', 'cutoff', 'due', 'return_at'):
        if key in entry and isinstance(entry[key], str):
            deadline = _text(entry[key], 'deadline', limit=120)
            break
    return {'instrument': reference, 'group': group, 'deadline': deadline}


def _request(body):
    reference = require_text(body, 'ref', limit=80)
    tour_key = require_text(body, 'tour', limit=80)
    performer = require_text(body, 'performer', limit=80)
    capacity = require_int(body, 'vehicle_limit_kg', 1, 2000)
    recent = require_int(body, 'preference_age_days', 0, 3650, default=0)
    horizon = require_int(body, 'days_on_road', 1, 100, default=1)

    raw = body.get('instruments')
    groups = OrderedDict()
    seen = set()

    def add(entry, index, forced_group=None):
        item = _instrument_entry(entry, index)
        if forced_group is not None:
            item['group'] = _text(forced_group, 'group')
        if item['instrument'] in seen:
            # One instrument appears once; a repeated row must not fan out boxes.
            return
        seen.add(item['instrument'])
        groups.setdefault(item['group'], []).append(item)

    if raw is not None:
        if isinstance(raw, dict):
            index = 0
            for key, value in raw.items():
                if isinstance(value, dict):
                    add({**value, 'instrument': value.get('instrument', key)}, index, forced_group=value.get('group'))
                elif isinstance(value, str):
                    add({'instrument': key, 'group': value}, index)
                else:
                    add(key, index)
                index += 1
        elif isinstance(raw, list):
            for index, entry in enumerate(raw):
                add(entry, index)
        else:
            raise BusinessError("instruments expects a list or object", 400, code="invalid_field")
    else:
        configured = body.get('groups')
        if isinstance(configured, dict):
            configured = [
                {'group': key, 'instruments': value} for key, value in configured.items()
            ]
        if not isinstance(configured, list):
            raise BusinessError("instruments or groups expects a non-empty list", 400, code="invalid_field")
        index = 0
        for position, group in enumerate(configured):
            if not isinstance(group, dict):
                raise BusinessError("groups expects objects", 400, code="invalid_field")
            key = None
            for name in ('group', 'group_key', 'key', 'name'):
                if name in group:
                    key = _text(group[name], 'group')
                    break
            if key is None:
                raise BusinessError("groups[i] needs a group key", 400, code="invalid_field")
            members = group.get('instruments')
            if isinstance(members, dict):
                members = list(members)
            if not isinstance(members, list) or not members:
                raise BusinessError("groups[i].instruments expects a non-empty list", 400, code="invalid_field")
            for entry in members:
                add(entry, index, forced_group=key)
                index += 1

    if not groups:
        raise BusinessError("A loan request needs at least one instrument", 400, code="invalid_field")

    return {
        'ref': reference,
        'tour': tour_key,
        'performer': performer,
        'vehicle_limit_kg': capacity,
        'preference_age_days': recent,
        'days_on_road': horizon,
        'groups': [
            {'group': key, 'instruments': items} for key, items in groups.items()
        ],
    }


# --------------------------------------------------------------------------- #
# Candidate catalogue
# --------------------------------------------------------------------------- #

def _catalog(conn, tour, performer, recency):
    """Map each instrument to its live approved case options and stop reason."""
    if tour is None:
        return {}
    rows = conn.execute(
        """
        SELECT r.ref AS rec_ref, r.withdrawn AS rec_withdrawn,
               r.preferences_ref, r.preferences_revision,
               r.cases_ref, r.cases_revision,
               c.ref AS case_ref, c.withdrawn AS case_withdrawn,
               c.revision AS case_revision, c.instruments_ref, c.instruments_revision,
               c.shell AS case_shell, c.capacity AS case_capacity,
               p.ref AS pref_ref, p.withdrawn AS pref_withdrawn,
               p.revision AS pref_revision, p.performer, p.ease, p.cases_ref AS pref_cases_ref,
               i.ref AS inst_ref, i.withdrawn AS inst_withdrawn,
               i.revision AS inst_revision, i.tours_ref, i.tours_revision,
               i.weight AS inst_weight, i.family AS inst_family
        FROM recommendations_current AS r
        JOIN cases_current AS c ON c.ref = r.cases_ref
        JOIN preferences_current AS p ON p.ref = r.preferences_ref
        LEFT JOIN instruments_current AS i ON i.ref = c.instruments_ref
        WHERE r.approved=1
        ORDER BY r.ref
        """
    ).fetchall()
    incidents = {
        row['case_ref']
        for row in conn.execute("SELECT case_ref FROM transit_incidents WHERE cleared=0")
    }
    catalog = {}

    for row in rows:
        instrument_ref = row['instruments_ref']
        if row['inst_ref'] is None:
            continue
        entry = catalog.setdefault(
            instrument_ref, {'loads': [], 'reason': None, 'family': row['inst_family']}
        )
        reason = None
        if row['rec_withdrawn']:
            reason = 'recommendation_withdrawn'
        elif row['pref_withdrawn']:
            reason = 'preference_withdrawn'
        elif row['case_withdrawn']:
            reason = 'case_withdrawn'
        elif row['inst_withdrawn']:
            reason = 'instrument_withdrawn'
        elif row['preferences_revision'] != row['pref_revision']:
            reason = 'preference_unavailable'
        elif row['cases_revision'] != row['case_revision']:
            reason = 'case_unavailable'
        elif row['instruments_revision'] != row['inst_revision']:
            reason = 'instrument_unavailable'
        elif row['tours_revision'] != tour['revision'] or row['tours_ref'] != tour['ref']:
            reason = 'stale_reference'
        elif row['performer'] != performer:
            continue
        elif row['pref_cases_ref'] != row['case_ref']:
            reason = 'stale_reference'
        elif row['case_ref'] in incidents:
            reason = 'case_damaged'
        elif row['case_capacity'] < row['inst_weight']:
            reason = 'case_capacity_insufficient'
        else:
            weight = 1 + row['ease'] / 10.0 * exp(-recency / 90.0)
            entry['loads'].append(Load(
                row['case_ref'], instrument_ref,
                row['inst_weight'] + SHELL[row['case_shell']], weight,
                (row['inst_revision'], row['case_revision'], row['pref_revision']),
                recommendation=row['rec_ref'],
                preference=row['pref_ref'],
                shell=row['case_shell'],
                capacity=row['case_capacity'],
            ))
            continue
        if reason is not None and not entry['loads']:
            entry['reason'] = _worse_reason(entry['reason'], reason)
    return catalog


def _worse_reason(old, new):
    if old is None:
        return new
    try:
        return old if _REASON_PRIORITY.index(old) <= _REASON_PRIORITY.index(new) else new
    except ValueError:
        return old


# --------------------------------------------------------------------------- #
# Building and saving a suggestion
# --------------------------------------------------------------------------- #

def _build(request, tour, catalog):
    capacity = request['vehicle_limit_kg']
    groups = []
    slots = []
    position = 0
    for group_position, definition in enumerate(request['groups']):
        key = definition['group']
        candidates = {}
        reasons = {}
        families = {}
        deadlines = {}
        for item in definition['instruments']:
            identity = item['instrument']
            entry = catalog.get(identity)
            if entry is None:
                candidates[identity] = []
                reasons[identity] = 'no_approved_recommendation'
            else:
                candidates[identity] = entry['loads']
                if not entry['loads']:
                    reasons[identity] = entry['reason'] or 'no_approved_recommendation'
                families[identity] = entry['family']
            deadlines[identity] = item['deadline']

        packed, unpacked = fit_all(candidates, capacity)
        chosen = {load.instrument: load for load in packed}
        total_mass = 0
        strength = 0.0
        assigned_count = 0
        stopped_count = 0

        for item in definition['instruments']:
            identity = item['instrument']
            load = chosen.get(identity)
            if load is not None:
                assigned_count += 1
                total_mass += load.mass
                strength += load.weight
                slot = {
                    'group_key': key,
                    'instrument_ref': identity,
                    'family': families.get(identity),
                    'status': 'assigned',
                    'reason': None,
                    'recommendation_ref': load.recommendation,
                    'preference_ref': load.preference,
                    'case_ref': load.case,
                    'shell': load.shell,
                    'capacity': load.capacity,
                    'mass_kg': load.mass,
                    'preference_strength': round(load.weight, 4),
                    'revisions_json': json.dumps(list(load.versions), separators=(',', ':')),
                    'deadline': deadlines.get(identity),
                }
            else:
                stopped_count += 1
                reason = reasons.get(identity, 'vehicle_capacity_exceeded')
                slot = {
                    'group_key': key,
                    'instrument_ref': identity,
                    'family': families.get(identity),
                    'status': 'stopped',
                    'reason': reason,
                    'recommendation_ref': None,
                    'preference_ref': None,
                    'case_ref': None,
                    'shell': None,
                    'capacity': None,
                    'mass_kg': None,
                    'preference_strength': None,
                    'revisions_json': '[]',
                    'deadline': deadlines.get(identity),
                }
            slot['position'] = position
            position += 1
            slots.append(slot)

        if assigned_count and stopped_count:
            status, reason = 'partial', 'vehicle_capacity_exceeded'
        elif assigned_count:
            status, reason = 'ready', None
        else:
            status, reason = 'stopped', 'no_dispatchable_instruments'
        groups.append({
            'position': group_position,
            'group_key': key,
            'status': status,
            'reason': reason,
            'total_mass_kg': total_mass,
            'preference_strength': round(strength, 4),
            'rank': None,
        })

    ready = [group for group in groups if group['total_mass_kg'] > 0]
    for rank, group in enumerate(ready, start=1):
        group['rank'] = rank

    if len(ready) > 1:
        status, reason = 'requires_choice', 'one_dispatch_group_per_vehicle'
    elif len(ready) == 1:
        status, reason = 'suggested', None
    else:
        status, reason = 'requires_review', 'no_dispatchable_instruments'
    return groups, slots, status, reason


def _enrich_slots(conn, slots):
    """Fill any missing case facts from the current register."""
    for slot in slots:
        if slot['status'] != 'assigned':
            continue
        if slot['shell'] is not None and slot['capacity'] is not None:
            continue
        case_row = cases.current(conn, slot['case_ref'])
        if case_row is not None:
            slot['shell'] = case_row['shell']
            slot['capacity'] = case_row['capacity']


def save(conn, reference, revision, withdrawn, source, prior, request, status, reason, tour):
    conn.execute(
        "INSERT INTO loan_request_revisions (ref, revision, withdrawn, source, prior, "
        "request_digest, request_json, status, reason, tour_ref, tour_revision, performer, "
        "vehicle_limit_kg, preference_age_days, days_on_road) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            reference, revision, withdrawn, source, prior,
            _digest(request),
            json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(',', ':')),
            status, reason,
            request['tour'], tour['revision'] if tour else None,
            request['performer'], request['vehicle_limit_kg'],
            request['preference_age_days'], request['days_on_road'],
        ),
    )


def _save_children(conn, reference, revision, groups, slots):
    for group in groups:
        conn.execute(
            "INSERT INTO loan_request_groups (ref, revision, position, group_key, status, "
            "reason, total_mass_kg, preference_strength, rank) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference, revision, group['position'], group['group_key'], group['status'],
                group['reason'], group['total_mass_kg'], group['preference_strength'], group['rank'],
            ),
        )
    for slot in slots:
        conn.execute(
            "INSERT INTO loan_request_slots (ref, revision, position, group_key, instrument_ref, "
            "family, deadline, status, reason, recommendation_ref, preference_ref, case_ref, shell, "
            "capacity, mass_kg, preference_strength, revisions_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reference, revision, slot['position'], slot['group_key'], slot['instrument_ref'],
                slot['family'], slot['deadline'], slot['status'], slot['reason'],
                slot['recommendation_ref'], slot['preference_ref'], slot['case_ref'], slot['shell'],
                slot['capacity'], slot['mass_kg'], slot['preference_strength'],
                slot['revisions_json'],
            ),
        )


def _copy_children(conn, reference, previous, revision):
    conn.execute(
        "INSERT INTO loan_request_groups (ref, revision, position, group_key, status, reason, "
        "total_mass_kg, preference_strength, rank) "
        "SELECT ref, ?, position, group_key, status, reason, total_mass_kg, preference_strength, rank "
        "FROM loan_request_groups WHERE ref=? AND revision=?",
        (revision, reference, previous),
    )
    conn.execute(
        "INSERT INTO loan_request_slots (ref, revision, position, group_key, instrument_ref, family, "
        "deadline, status, reason, recommendation_ref, preference_ref, case_ref, shell, capacity, "
        "mass_kg, preference_strength, revisions_json) "
        "SELECT ref, ?, position, group_key, instrument_ref, family, deadline, status, reason, "
        "recommendation_ref, preference_ref, case_ref, shell, capacity, mass_kg, "
        "preference_strength, revisions_json "
        "FROM loan_request_slots WHERE ref=? AND revision=?",
        (revision, reference, previous),
    )


def submit(conn, body, role):
    request = _request(body)
    reference = request['ref']
    old = current(conn, reference)
    if old is not None and old['withdrawn']:
        raise BusinessError("Withdrawn references are closed", code="withdrawn")
    if old is not None and old['request_digest'] == _digest(request):
        # Same request number and same content: return the original suggestion.
        return _view(conn, reference, role)
    expect = require_int(body, 'expected_revision', 0, 1000000000, default=0)
    observed = old['revision'] if old else 0
    if old is not None:
        raise BusinessError(
            "Request number already holds a different loan request", code="request_conflict"
        )
    if expect != observed:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    source = require_text(body, 'source', limit=80, default=role)

    tour = tours.read_live(conn, request['tour'])
    if tour is None:
        return {
            'ref': reference, 'revision': 0, 'status': 'unavailable',
            'reason': 'tour_inactive', 'suggestions': [], 'groups': [],
        }
    if request['days_on_road'] > tour['days']:
        return {
            'ref': reference, 'revision': 0, 'status': 'requires_review',
            'reason': 'beyond_tour_window', 'suggestions': [], 'groups': [],
        }

    catalog = _catalog(conn, tour, request['performer'], request['preference_age_days'])
    groups, slots, status, reason = _build(request, tour, catalog)
    _enrich_slots(conn, slots)
    save(conn, reference, observed + 1, 0, source, observed or None, request, status, reason, tour)
    _save_children(conn, reference, observed + 1, groups, slots)
    return _view(conn, reference, role)


# --------------------------------------------------------------------------- #
# Presenting a request
# --------------------------------------------------------------------------- #

def _availability(conn, slot):
    """Whether the case chosen for this slot is still usable right now."""
    if not slot['case_ref']:
        return False, slot['reason'] or 'no_approved_recommendation'
    recommendation = recommendations.read_live(conn, slot['recommendation_ref']) \
        if slot['recommendation_ref'] else None
    if recommendation is None:
        current_recommendation = recommendations.current(conn, slot['recommendation_ref']) \
            if slot['recommendation_ref'] else None
        if current_recommendation is not None and current_recommendation['withdrawn']:
            return False, 'recommendation_withdrawn'
        if current_recommendation is None:
            return False, 'recommendation_withdrawn'
        return False, 'recommendation_unavailable'
    if recommendation['cases_ref'] != slot['case_ref']:
        return False, 'recommendation_unavailable'
    case = cases.read_live(conn, slot['case_ref'])
    if case is None:
        current_case = cases.current(conn, slot['case_ref'])
        if current_case is not None and current_case['withdrawn']:
            return False, 'case_withdrawn'
        return False, 'case_unavailable'
    blocked = conn.execute(
        "SELECT 1 FROM transit_incidents WHERE case_ref=? AND cleared=0 LIMIT 1",
        (slot['case_ref'],),
    ).fetchone()
    if blocked is not None:
        return False, 'case_damaged'
    return True, None


def _slot_view(conn, row):
    revisions = json.loads(row['revisions_json'] or '[]')
    slot = {
        'group': row['group_key'],
        'instrument': row['instrument_ref'],
        'family': row['family'],
        'deadline': row['deadline'],
        'status': row['status'],
        'reason': row['reason'],
        'reason_text': STOP_REASONS.get(row['reason'], row['reason']) if row['reason'] else None,
        'case': row['case_ref'],
        'case_type': row['shell'],
        'capacity': row['capacity'],
        'mass_kg': row['mass_kg'],
        'preference_strength': row['preference_strength'],
        'recommendation': row['recommendation_ref'],
        'preference': row['preference_ref'],
        'revisions': revisions,
    }
    if slot['status'] == 'assigned':
        available, reason = _availability(conn, row)
        slot['available_now'] = available
        slot['current_status'] = 'available' if available else 'rejected'
        slot['current_reason'] = reason
        slot['current_reason_text'] = STOP_REASONS.get(reason, reason) if reason else None
    else:
        slot['available_now'] = False
        slot['current_status'] = 'stopped'
        slot['current_reason'] = row['reason']
        slot['current_reason_text'] = slot['reason_text']
    return slot


def _group_view(row):
    group = {
        'group': row['group_key'],
        'status': row['status'],
        'reason': row['reason'],
        'reason_text': STOP_REASONS.get(row['reason'], row['reason']) if row['reason'] else None,
        'total_mass_kg': row['total_mass_kg'],
        'preference_strength': row['preference_strength'],
        'rank': row['rank'],
        'dispatchable': row['total_mass_kg'] > 0,
    }
    return group


def _view(conn, reference, role):
    row = current(conn, reference)
    if row is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    if row['withdrawn'] and role == 'viewer':
        return {'ref': reference, 'revision': row['revision'], 'status': 'unavailable'}

    groups = [
        _group_view(item)
        for item in conn.execute(
            "SELECT * FROM loan_request_groups WHERE ref=? AND revision=? ORDER BY position",
            (reference, row['revision']),
        )
    ]
    slots = [
        _slot_view(conn, item)
        for item in conn.execute(
            "SELECT * FROM loan_request_slots WHERE ref=? AND revision=? ORDER BY position",
            (reference, row['revision']),
        )
    ]
    decision = conn.execute(
        "SELECT group_key, decided_by, decided_at FROM loan_request_decisions WHERE ref=? AND revision=?",
        (reference, row['revision']),
    ).fetchone()
    if decision is not None:
        chosen_group = decision['group_key']
        decision = dict(decision)
        decision['group'] = chosen_group
        for group in groups:
            group['selected'] = group['group'] == chosen_group
            group['dispatch_status'] = 'selected' if group['selected'] else 'deferred'

    ready = [group for group in groups if group['total_mass_kg'] > 0]
    choice_required = len(ready) > 1 and decision is None
    combined = sum(group['total_mass_kg'] for group in groups)
    stops = [slot for slot in slots if slot['status'] == 'stopped']
    status = row['status']
    if row['withdrawn']:
        status = 'withdrawn'
    elif decision is not None:
        status = 'dispatched'

    result = {
        'ref': reference,
        'revision': row['revision'],
        'status': status,
        'reason': row['reason'],
        'tour': row['tour_ref'],
        'tour_revision': row['tour_revision'],
        'performer': row['performer'],
        'vehicle_limit_kg': row['vehicle_limit_kg'],
        'preference_age_days': row['preference_age_days'],
        'days_on_road': row['days_on_road'],
        'groups': groups,
        'suggestions': slots,
        'stops': stops,
        'unpacked': [slot['instrument'] for slot in stops],
        'choice_required': choice_required,
        'combined_mass_kg': combined,
        'total_mass_kg': combined,
        'decision': decision,
    }
    if row['reason']:
        result['reason_text'] = STOP_REASONS.get(row['reason'], row['reason'])
    if decision is not None:
        selected = next((group for group in groups if group['group'] == chosen_group), None)
        result['selected_mass_kg'] = selected['total_mass_kg'] if selected else 0
    return result


# --------------------------------------------------------------------------- #
# Inspection, history, decision, withdrawal, listing
# --------------------------------------------------------------------------- #

def inspect(conn, body, role):
    reference = require_text(body, 'ref', limit=80)
    return _view(conn, reference, role)


def _history_slots(conn, reference, revision):
    return [
        _slot_view(conn, item)
        for item in conn.execute(
            "SELECT * FROM loan_request_slots WHERE ref=? AND revision=? ORDER BY position",
            (reference, revision),
        )
    ]


def history(conn, body, role):
    reference = require_text(body, 'ref', limit=80)
    prior_to = require_int(body, "before_revision", 1, 1000000001, default=1000000001)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM loan_request_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
        (reference, prior_to, maximum),
    ).fetchall()
    if not rows and current(conn, reference) is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    revisions = []
    for row in rows:
        item = dict(row)
        item['request'] = json.loads(item.pop('request_json'))
        item['suggestions'] = _history_slots(conn, reference, row['revision'])
        item['stops'] = [slot for slot in item['suggestions'] if slot['status'] == 'stopped']
        revisions.append(item)
    return {'ref': reference, 'revisions': revisions}


def decide(conn, body, role):
    reference = require_text(body, 'ref', limit=80)
    expect = require_int(body, 'expected_revision', 1, 1000000000)
    group_key = None
    for key in ('group', 'group_key', 'keep', 'select'):
        if key in body:
            group_key = _text(body[key], 'group')
            break
    if group_key is None:
        raise BusinessError("group expects a dispatch group", 400, code="invalid_field")
    old = current(conn, reference)
    if old is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    if old['revision'] != expect:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old['withdrawn']:
        raise BusinessError("Withdrawn references are closed", code="withdrawn")
    group = conn.execute(
        "SELECT * FROM loan_request_groups WHERE ref=? AND revision=? AND group_key=?",
        (reference, expect, group_key),
    ).fetchone()
    if group is None:
        raise BusinessError("Unknown dispatch group", 404, code="not_found")
    if group['total_mass_kg'] <= 0:
        raise BusinessError("Dispatch group has no dispatchable instruments", code="domain_rejection")
    rejected = [
        slot['instrument']
        for slot in (
            _slot_view(conn, row)
            for row in conn.execute(
                "SELECT * FROM loan_request_slots WHERE ref=? AND revision=? AND group_key=? ORDER BY position",
                (reference, expect, group_key),
            )
        )
        if slot['status'] == 'assigned' and not slot['available_now']
    ]
    if rejected:
        raise BusinessError(
            "Dispatch group contains a case that is no longer available",
            code="case_unavailable",
            status=409,
        )
    existing = conn.execute(
        "SELECT group_key FROM loan_request_decisions WHERE ref=? AND revision=?",
        (reference, expect),
    ).fetchone()
    if existing is not None:
        if existing['group_key'] == group_key:
            return _view(conn, reference, role)
        raise BusinessError("Loan request already has a decision", code="decision_conflict")
    conn.execute(
        "INSERT INTO loan_request_decisions (ref, revision, group_key, decided_by) VALUES (?, ?, ?, ?)",
        (reference, expect, group_key, role),
    )
    return _view(conn, reference, role)


def withdraw(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 1, 1000000000)
    reason = require_text(body, "reason", limit=80)
    old = current(conn, reference)
    if old is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    if old["revision"] != expect:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old["withdrawn"]:
        return {"ref": reference, "revision": expect, "status": "withdrawn"}
    request = json.loads(old['request_json'])
    save(conn, reference, expect + 1, 1, reason, expect, request, 'unavailable', reason, {
        'ref': old['tour_ref'], 'revision': old['tour_revision'],
    })
    _copy_children(conn, reference, expect, expect + 1)
    return {"ref": reference, "revision": expect + 1, "status": "withdrawn"}


def available(conn, body, role):
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    candidates = conn.execute(
        "SELECT ref FROM loan_requests_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
        (cursor,),
    )
    entries = []
    for candidate in candidates:
        row = read_live(conn, candidate["ref"])
        if row is not None:
            summary = {
                'ref': row['ref'],
                'revision': row['revision'],
                'status': row['status'],
                'tour': row['tour_ref'],
                'performer': row['performer'],
                'vehicle_limit_kg': row['vehicle_limit_kg'],
            }
            entries.append(summary)
            if len(entries) >= maximum:
                break
    return {"entries": entries, "after": entries[-1]["ref"] if len(entries) == maximum else None}
