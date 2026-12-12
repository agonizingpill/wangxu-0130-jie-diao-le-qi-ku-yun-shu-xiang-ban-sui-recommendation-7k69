CREATE TABLE cases_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    instrument_key TEXT NOT NULL CHECK(length(instrument_key) BETWEEN 1 AND 400),
shell TEXT NOT NULL CHECK(length(shell) BETWEEN 1 AND 400),
capacity INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 100),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
instruments_ref TEXT NOT NULL,
instruments_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES cases_revisions (ref, revision),
FOREIGN KEY (instruments_ref,instruments_revision) REFERENCES instruments_revisions (ref, revision)
);
CREATE INDEX cases_unwithdrawn_reference ON cases_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX cases_by_timestamp ON cases_revisions (recorded_at, ref, revision);
CREATE VIEW cases_current AS
    SELECT r.* FROM cases_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM cases_revisions AS v WHERE v.ref=r.ref
    );
