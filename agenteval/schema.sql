CREATE TABLE IF NOT EXISTS experiment(
 id TEXT PRIMARY KEY, token TEXT UNIQUE, name TEXT, mode TEXT, created REAL, config TEXT);
CREATE TABLE IF NOT EXISTS run(
 id TEXT PRIMARY KEY, exp TEXT REFERENCES experiment ON DELETE CASCADE,task TEXT,agent TEXT,
 mode TEXT,model TEXT,snapshot TEXT,state TEXT,timeout INT,engine TEXT,
 attempt INT DEFAULT 1,parent TEXT,started REAL,ended REAL,heartbeat REAL,owner INT,cancel INT DEFAULT 0,
 checksum TEXT DEFAULT '',warnings TEXT DEFAULT '[]',usage TEXT DEFAULT '{}',
 error TEXT DEFAULT '',trace_status TEXT DEFAULT 'pending',session_id TEXT DEFAULT '',
 UNIQUE(exp,task,agent,attempt));
CREATE TABLE IF NOT EXISTS event(
 id INTEGER PRIMARY KEY AUTOINCREMENT,run TEXT REFERENCES run ON DELETE CASCADE,
 source TEXT,seq INT,kind TEXT,summary TEXT,call_id TEXT,truncated INT,created REAL,UNIQUE(run,source,seq));
CREATE TABLE IF NOT EXISTS assessment(
 id TEXT PRIMARY KEY,run TEXT REFERENCES run ON DELETE CASCADE,engine TEXT,state TEXT,created REAL,
 fingerprint TEXT,config TEXT,base TEXT,started REAL,ended REAL,owner INT,error TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS score_run ON assessment(run);
CREATE TABLE IF NOT EXISTS supplement(
 run TEXT PRIMARY KEY REFERENCES run ON DELETE CASCADE,
 first_score TEXT NOT NULL REFERENCES assessment(id) ON DELETE CASCADE,
 payload TEXT NOT NULL, checksum TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decision(
 score TEXT REFERENCES assessment ON DELETE CASCADE,key TEXT,body TEXT,PRIMARY KEY(score,key));
CREATE TABLE IF NOT EXISTS review(
 score TEXT,key TEXT,revision INT,decision TEXT,reason TEXT,evidence TEXT,author TEXT,created REAL,
 PRIMARY KEY(score,key,revision),FOREIGN KEY(score,key) REFERENCES decision ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS note(
 score TEXT,key TEXT,event_ids TEXT,body TEXT,status TEXT,author TEXT,created REAL,
 FOREIGN KEY(score,key) REFERENCES decision ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS health(id TEXT PRIMARY KEY,body TEXT,created REAL);
