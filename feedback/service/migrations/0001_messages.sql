-- The messages. Nothing in this table says who sent one, and the exact time is not stored.
CREATE TABLE messages (
  id TEXT PRIMARY KEY,
  day TEXT NOT NULL,
  type TEXT NOT NULL CHECK (type IN ('problem', 'idea', 'other')),
  message TEXT NOT NULL CHECK (length(message) BETWEEN 1 AND 2000),
  version TEXT NOT NULL CHECK (length(version) <= 20),
  handled INTEGER NOT NULL DEFAULT 0
) STRICT;

CREATE INDEX messages_by_day ON messages (handled, day);

-- How many requests came today: one row per sender (a hash that changes daily) and one for all.
CREATE TABLE counters (
  day TEXT NOT NULL,
  name TEXT NOT NULL,
  count INTEGER NOT NULL,
  PRIMARY KEY (day, name)
) STRICT, WITHOUT ROWID;
