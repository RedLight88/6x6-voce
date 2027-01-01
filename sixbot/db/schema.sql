-- The brain's database (SQLite, one file on the MacBook).
-- All times are Unix seconds. JSON columns hold text.

-- What the robot can do. Rebuilt from the Python catalogue at every start;
-- `enabled` is the only column a person changes.
CREATE TABLE IF NOT EXISTS functions (
    name         TEXT PRIMARY KEY,
    category     TEXT NOT NULL,
    description  TEXT NOT NULL,
    spoken       TEXT NOT NULL,              -- JSON {"ro": ..., "en": ...}
    parameters   TEXT NOT NULL,              -- JSON schema, the same one the LLM gets
    needs        TEXT NOT NULL,              -- JSON list of Hardware methods
    runs_on      TEXT NOT NULL CHECK (runs_on IN ('robot', 'brain')),
    max_seconds  REAL NOT NULL,
    enabled      INTEGER NOT NULL DEFAULT 1, -- 0 = switched off by a person
    available    INTEGER NOT NULL DEFAULT 0, -- 1 = the robot says its hardware methods exist
    missing      TEXT NOT NULL DEFAULT '[]'  -- JSON list of methods still to be written
);

-- Whole sentences that run a function at once, without the LLM.
CREATE TABLE IF NOT EXISTS phrases (
    phrase    TEXT PRIMARY KEY,              -- lower case, no diacritics, no punctuation
    function  TEXT NOT NULL REFERENCES functions(name) ON DELETE CASCADE,
    args      TEXT NOT NULL DEFAULT '{}',
    source    TEXT NOT NULL CHECK (source IN ('code', 'user'))
);

-- Every sentence somebody said or typed.
CREATE TABLE IF NOT EXISTS commands (
    id       TEXT PRIMARY KEY,
    at       REAL NOT NULL,
    source   TEXT NOT NULL,                  -- voice, text
    heard    TEXT NOT NULL,
    say      TEXT NOT NULL,
    via      TEXT NOT NULL,                  -- stop, phrase, fixed, llm, empty, error
    stt_ms   INTEGER,
    ms       INTEGER NOT NULL,
    state    TEXT NOT NULL DEFAULT '{}'      -- sensor snapshot at that moment
);

-- Every function call that came out of a command, and how it ended.
CREATE TABLE IF NOT EXISTS actions (
    id           TEXT PRIMARY KEY,
    command_id   TEXT NOT NULL REFERENCES commands(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    function     TEXT NOT NULL,              -- no foreign key: the LLM can invent a name
    args         TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN
                 ('queued', 'running', 'done', 'blocked', 'cancelled', 'timeout', 'failed', 'rejected')),
    result       TEXT,
    error        TEXT,
    started_at   REAL,
    finished_at  REAL
);
CREATE INDEX IF NOT EXISTS actions_by_command ON actions(command_id, position);

-- What video recognition saw, whoever ran it.
CREATE TABLE IF NOT EXISTS detections (
    id          INTEGER PRIMARY KEY,
    at          REAL NOT NULL,
    label       TEXT NOT NULL,
    confidence  REAL NOT NULL,
    x           REAL NOT NULL,               -- -1 left edge of the frame, 0 centre, 1 right edge
    camera      TEXT NOT NULL,
    source      TEXT NOT NULL                -- the module that reported it
);
CREATE INDEX IF NOT EXISTS detections_by_label ON detections(label, at);

-- What the QR codes are stuck on. The name is what people say: "cutia cu scule".
CREATE TABLE IF NOT EXISTS objects (
    code      TEXT PRIMARY KEY,              -- the exact text inside the QR code
    name      TEXT NOT NULL,
    name_key  TEXT NOT NULL UNIQUE           -- lower case, no diacritics
);

CREATE TABLE IF NOT EXISTS photos (
    id        INTEGER PRIMARY KEY,
    at        REAL NOT NULL,
    camera    TEXT NOT NULL,
    path      TEXT NOT NULL                  -- relative to the data folder
);

-- Sensor history and things that went wrong, as reported by the robot.
CREATE TABLE IF NOT EXISTS telemetry (
    at     REAL NOT NULL,
    state  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS telemetry_by_time ON telemetry(at);

-- Small values the brain must remember, such as the last robot event it has read.
CREATE TABLE IF NOT EXISTS meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id    INTEGER PRIMARY KEY,
    at    REAL NOT NULL,
    kind  TEXT NOT NULL,                     -- obstacle, link_lost, watchdog, ...
    data  TEXT NOT NULL
);
