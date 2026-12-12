CREATE TABLE tours_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    city TEXT NOT NULL CHECK(length(city) BETWEEN 1 AND 400),
days INTEGER NOT NULL CHECK (days BETWEEN 1 AND 100),
rank INTEGER NOT NULL,
score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES tours_revisions (ref, revision)
);
CREATE INDEX tours_unwithdrawn_reference ON tours_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX tours_by_timestamp ON tours_revisions (recorded_at, ref, revision);
CREATE VIEW tours_current AS
    SELECT r.* FROM tours_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM tours_revisions AS v WHERE v.ref=r.ref
    );
