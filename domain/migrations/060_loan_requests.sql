CREATE TABLE loan_request_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    request_digest TEXT NOT NULL,
    request_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('suggested','requires_choice','requires_review','dispatched','unavailable')),
    reason TEXT,
    tour_ref TEXT NOT NULL,
    tour_revision INTEGER,
    performer TEXT NOT NULL CHECK(length(performer) BETWEEN 1 AND 400),
    vehicle_limit_kg INTEGER NOT NULL CHECK(vehicle_limit_kg BETWEEN 1 AND 2000),
    preference_age_days INTEGER NOT NULL CHECK(preference_age_days BETWEEN 0 AND 3650),
    days_on_road INTEGER NOT NULL CHECK(days_on_road BETWEEN 1 AND 100),
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES loan_request_revisions (ref, revision)
);
CREATE INDEX loan_requests_unwithdrawn_reference ON loan_request_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX loan_requests_by_timestamp ON loan_request_revisions (recorded_at, ref, revision);
CREATE VIEW loan_requests_current AS
    SELECT r.* FROM loan_request_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM loan_request_revisions AS v WHERE v.ref=r.ref
    );

CREATE TABLE loan_request_groups (
    ref TEXT NOT NULL,
    revision INTEGER NOT NULL,
    position INTEGER NOT NULL CHECK(position >= 0),
    group_key TEXT NOT NULL CHECK(length(group_key) BETWEEN 1 AND 80),
    status TEXT NOT NULL CHECK(status IN ('ready','partial','stopped')),
    reason TEXT,
    total_mass_kg INTEGER NOT NULL DEFAULT 0,
    preference_strength REAL NOT NULL DEFAULT 0,
    rank INTEGER,
    PRIMARY KEY (ref, revision, group_key),
    FOREIGN KEY (ref, revision) REFERENCES loan_request_revisions (ref, revision)
);
CREATE INDEX loan_request_groups_order ON loan_request_groups (ref, revision, position);

CREATE TABLE loan_request_slots (
    ref TEXT NOT NULL,
    revision INTEGER NOT NULL,
    position INTEGER NOT NULL CHECK(position >= 0),
    group_key TEXT NOT NULL CHECK(length(group_key) BETWEEN 1 AND 80),
    instrument_ref TEXT NOT NULL CHECK(length(instrument_ref) BETWEEN 1 AND 80),
    family TEXT,
    deadline TEXT,
    status TEXT NOT NULL CHECK(status IN ('assigned','stopped')),
    reason TEXT,
    recommendation_ref TEXT,
    preference_ref TEXT,
    case_ref TEXT,
    shell TEXT,
    capacity INTEGER,
    mass_kg INTEGER,
    preference_strength REAL,
    revisions_json TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (ref, revision, position),
    FOREIGN KEY (ref, revision) REFERENCES loan_request_revisions (ref, revision)
);
CREATE INDEX loan_request_slots_case ON loan_request_slots (ref, revision, case_ref);
CREATE INDEX loan_request_slots_instrument ON loan_request_slots (ref, revision, instrument_ref);

CREATE TABLE loan_request_decisions (
    ref TEXT NOT NULL,
    revision INTEGER NOT NULL,
    group_key TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    decided_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (ref, revision),
    FOREIGN KEY (ref, revision) REFERENCES loan_request_revisions (ref, revision)
);

CREATE INDEX IF NOT EXISTS recommendations_approved_reference
    ON recommendations_revisions (approved, ref, revision);
CREATE INDEX IF NOT EXISTS cases_instrument_reference
    ON cases_revisions (instruments_ref, ref, revision);
