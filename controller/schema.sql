CREATE TABLE IF NOT EXISTS settings (
  id INTEGER PRIMARY KEY CHECK (id=1),
  enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0,1)),
  notifications INTEGER NOT NULL DEFAULT 1 CHECK (notifications IN (0,1)),
  collect_time TEXT NOT NULL DEFAULT '08:30',
  last_day TEXT,
  dispatch_status TEXT NOT NULL DEFAULT 'not_started'
);
INSERT OR IGNORE INTO settings(id) VALUES (1);
