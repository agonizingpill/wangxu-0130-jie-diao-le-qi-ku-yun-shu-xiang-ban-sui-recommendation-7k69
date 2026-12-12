"""Install stable fixtures and replay the actual command handlers."""
import json
from pathlib import Path

from domain import tours, instruments, cases, preferences, recommendations, loan_requests
from runtime.errors import BusinessError

DATA = Path(__file__).resolve().parents[1] / "fixtures" / "desk.json"
LOAN = Path(__file__).resolve().parents[1] / "fixtures" / "loan.json"
MODULES = {
    'tours': tours,
    'instruments': instruments,
    'cases': cases,
    'preferences': preferences,
    'recommendations': recommendations,
}


def samples():
    return json.loads(DATA.read_text(encoding="utf-8"))


def loan_samples():
    return json.loads(LOAN.read_text(encoding="utf-8"))


def seed(conn):
    source = samples()
    for key, module in MODULES.items():
        record = source[key]
        if module.current(conn, record["ref"]) is None:
            module.apply(conn, record, "operator")
    return {"examples": len(source), "desk": 'rec-7'}


def seed_loan(conn):
    story = loan_samples()
    if tours.current(conn, story['tour']['ref']) is not None:
        return story
    tours.apply(conn, story['tour'], "operator")
    for record in story['instruments']:
        instruments.apply(conn, {**record, 'tours': story['tour']['ref']}, "operator")
    for record in story['cases']:
        cases.apply(conn, {**record, 'instruments': record['instrument_key']}, "operator")
    for record in story['preferences']:
        preferences.apply(conn, {**record, 'cases': record['case_key']}, "operator")
    for record in story['recommendations']:
        recommendations.apply(
            conn,
            {**record, 'preferences': record['preference_key'], 'cases': record['case_key']},
            "operator",
        )
    return story


def demo(conn):
    source = samples()
    target = source['recommendations']["ref"]
    clean = recommendations.inspect(conn, {"ref": target}, "viewer")
    changed = {**source['recommendations'], **{'approved': False}, "ref": "correction-example"}
    dirty = recommendations.apply(conn, changed, "operator")
    reference = source['tours']["ref"]
    stop = tours.withdraw(conn, {"ref": reference, "expected_revision": 1, "reason": "source change"}, "admin")
    now = recommendations.inspect(conn, {"ref": target}, "viewer")
    story = seed_loan(conn)
    request = story['request']
    if loan_requests.current(conn, request['ref']) is None:
        suggestion = loan_requests.submit(conn, request, "operator")
    else:
        suggestion = loan_requests.inspect(conn, {"ref": request['ref']}, "viewer")
    return {
        "result": clean, "dirty": dirty, "source_revision": stop, "current_view": now,
        "loan_request": suggestion,
    }
