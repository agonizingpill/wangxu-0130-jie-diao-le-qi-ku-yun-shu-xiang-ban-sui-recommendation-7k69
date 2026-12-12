CREATE TABLE recommendations_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    preference_key TEXT NOT NULL CHECK(length(preference_key) BETWEEN 1 AND 400),
case_key TEXT NOT NULL CHECK(length(case_key) BETWEEN 1 AND 400),
approved INTEGER NOT NULL CHECK (approved IN (0,1)),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
preferences_ref TEXT NOT NULL,
preferences_revision INTEGER NOT NULL,
cases_ref TEXT NOT NULL,
cases_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES recommendations_revisions (ref, revision),
FOREIGN KEY (preferences_ref,preferences_revision) REFERENCES preferences_revisions (ref, revision),
FOREIGN KEY (cases_ref,cases_revision) REFERENCES cases_revisions (ref, revision)
);
CREATE INDEX recommendations_unwithdrawn_reference ON recommendations_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX recommendations_by_timestamp ON recommendations_revisions (recorded_at, ref, revision);
CREATE VIEW recommendations_current AS
    SELECT r.* FROM recommendations_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM recommendations_revisions AS v WHERE v.ref=r.ref
    );


CREATE TABLE transit_incidents (
    incident TEXT PRIMARY KEY,
    case_ref TEXT NOT NULL CHECK(length(case_ref)>0),
    reason TEXT NOT NULL CHECK(length(reason)>0),
    cleared INTEGER NOT NULL DEFAULT 0 CHECK(cleared IN (0,1))
);
CREATE INDEX transit_blocked_case ON transit_incidents(case_ref) WHERE cleared=0;
