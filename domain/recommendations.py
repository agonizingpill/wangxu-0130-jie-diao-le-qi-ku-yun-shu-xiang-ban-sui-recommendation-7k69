"""装箱推荐 · 借调 · 乐器库运输箱伴随推荐。"""
from math import exp, isfinite, log1p
from hashlib import blake2b
import re
import unicodedata

from domain.contract import require_bool, require_text, require_int
from domain import preferences as preferences_module
from domain import cases as cases_module
from runtime.errors import BusinessError


def derive(conn, preference_key, case_key, approved, preferences, cases):
    if approved and not case_key:
        raise BusinessError("Approved recommendation needs a case", code="domain_rejection")
    return {"rank": 1, "score": 100 if approved else 35}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM recommendations_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    preferences = preferences_module.read_live(conn, row["preferences_ref"])
    if preferences is None or preferences["revision"] != row["preferences_revision"]:
        return None
    cases = cases_module.read_live(conn, row["cases_ref"])
    if cases is None or cases["revision"] != row["cases_revision"]:
        return None
    return dict(row)


def apply(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 0, 1000000000, default=0)
    source = require_text(body, "source", limit=80, default=role)
    old = current(conn, reference)
    observed = old["revision"] if old else 0
    if expect != observed:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old and old["withdrawn"]:
        raise BusinessError("Withdrawn references are closed", code="withdrawn")
    preference_key = require_text(body, 'preference_key')
    case_key = require_text(body, 'case_key')
    approved = require_bool(body, 'approved')
    preferences = preferences_module.read_live(conn, require_text(body, 'preferences', limit=80))
    if preferences is None:
        raise BusinessError("Unavailable preferences reference", code="stale_reference")
    cases = cases_module.read_live(conn, require_text(body, 'cases', limit=80))
    if cases is None:
        raise BusinessError("Unavailable cases reference", code="stale_reference")
    outcome = derive(conn, preference_key, case_key, approved, preferences, cases)
    record = {
        'preference_key': preference_key,
        'case_key': case_key,
        'approved': approved,
        'preferences_ref': preferences["ref"],
        'preferences_revision': preferences["revision"],
        'cases_ref': cases["ref"],
        'cases_revision': cases["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO recommendations_revisions (ref, revision, withdrawn, source, prior, preference_key, case_key, approved, rank, score, preferences_ref, preferences_revision, cases_ref, cases_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'preference_key',
            'case_key',
            'approved',
            'rank',
            'score',
            'preferences_ref',
            'preferences_revision',
            'cases_ref',
            'cases_revision',
        ))),
    )


def inspect(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    row = current(conn, reference)
    if row is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    active = read_live(conn, reference)
    if active is None and role == "viewer":
        return {"ref": reference, "revision": row["revision"], "status": "unavailable"}
    return {**dict(row), "status": "current" if active is not None else "unavailable"}


def history(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    prior_to = require_int(body, "before_revision", 1, 1000000001, default=1000000001)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM recommendations_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
        (reference, prior_to, maximum),
    ).fetchall()
    if not rows and current(conn, reference) is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    return {"ref": reference, "revisions": [dict(row) for row in rows]}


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
    save(conn, reference, expect + 1, 1, reason, expect, old)
    return {"ref": reference, "revision": expect + 1, "status": "withdrawn"}


def available(conn, body, role):
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    candidates = conn.execute(
        "SELECT ref FROM recommendations_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
        (cursor,),
    )
    entries = []
    for candidate in candidates:
        row = read_live(conn, candidate["ref"])
        if row is not None:
            entries.append(row)
            if len(entries) >= maximum:
                break
    return {"entries": entries, "after": entries[-1]["ref"] if len(entries) == maximum else None}
