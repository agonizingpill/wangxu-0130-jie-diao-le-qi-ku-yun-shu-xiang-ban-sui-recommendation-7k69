CREATE TABLE preferences_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    case_key TEXT NOT NULL CHECK(length(case_key) BETWEEN 1 AND 400),
performer TEXT NOT NULL CHECK(length(performer) BETWEEN 1 AND 400),
ease INTEGER NOT NULL CHECK (ease BETWEEN 0 AND 10),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
cases_ref TEXT NOT NULL,
cases_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES preferences_revisions (ref, revision),
FOREIGN KEY (cases_ref,cases_revision) REFERENCES cases_revisions (ref, revision)
);
CREATE INDEX preferences_unwithdrawn_reference ON preferences_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX preferences_by_timestamp ON preferences_revisions (recorded_at, ref, revision);
CREATE VIEW preferences_current AS
    SELECT r.* FROM preferences_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM preferences_revisions AS v WHERE v.ref=r.ref
    );
