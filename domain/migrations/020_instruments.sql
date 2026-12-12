CREATE TABLE instruments_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    tour_key TEXT NOT NULL CHECK(length(tour_key) BETWEEN 1 AND 400),
family TEXT NOT NULL CHECK(length(family) BETWEEN 1 AND 400),
weight INTEGER NOT NULL CHECK (weight BETWEEN 1 AND 100),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
tours_ref TEXT NOT NULL,
tours_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES instruments_revisions (ref, revision),
FOREIGN KEY (tours_ref,tours_revision) REFERENCES tours_revisions (ref, revision)
);
CREATE INDEX instruments_unwithdrawn_reference ON instruments_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX instruments_by_timestamp ON instruments_revisions (recorded_at, ref, revision);
CREATE VIEW instruments_current AS
    SELECT r.* FROM instruments_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM instruments_revisions AS v WHERE v.ref=r.ref
    );
