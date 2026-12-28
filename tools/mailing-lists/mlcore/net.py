"""Cache on disk and careful HTTP. Everything that goes wrong becomes CouldNotLook."""

import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

USER_AGENT = "mailing-list-reader/1.0"
CACHE_LIMIT = 200 * 1024 * 1024
MAX_BODY = 40 * 1024 * 1024
BOT_MARKS = (b"not a bot", b"anubis", b"captcha", b"cf-chl", b"challenge-platform",
             b"checking your browser", b"enable javascript")


class CouldNotLook(Exception):
    """The question was not answered: never the same thing as "no results"."""


class NotFound(Exception):
    """The server answered properly that this one object does not exist."""


class BadRequest(Exception):
    """The command line asks for something that cannot be right."""


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "mailing-list-reader"


class Cache:
    """One SQLite file. Old pages and mails go first when it grows too big."""

    def __init__(self, path=None, limit=CACHE_LIMIT):
        self.path = Path(path) if path else cache_dir() / "cache.db"
        self.limit = limit
        self.lock = threading.RLock()
        self.writes = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=60, check_same_thread=False)
        self.db.execute("PRAGMA auto_vacuum=INCREMENTAL")
        self.db.execute("PRAGMA journal_mode=TRUNCATE")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS http(url TEXT PRIMARY KEY, fetched REAL, used REAL,
                status INT, link TEXT, body BLOB);
            CREATE TABLE IF NOT EXISTS article(msgid TEXT PRIMARY KEY, fetched REAL, used REAL,
                body BLOB);
            CREATE TABLE IF NOT EXISTS overview(grp TEXT, num INT, date INT, subject TEXT,
                sender TEXT, msgid TEXT, refs TEXT, PRIMARY KEY(grp, num)) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS overview_msgid ON overview(msgid);
            CREATE TABLE IF NOT EXISTS span(grp TEXT PRIMARY KEY, low INT, high INT,
                since INT, checked REAL, used REAL);
        """)
        self.db.commit()

    def query(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def write(self, sql, rows):
        with self.lock:
            self.db.executemany(sql, rows)
            self.db.commit()
            self.writes += 1
            if self.writes % 40 == 0:
                self.trim()

    def size(self):
        pages = self.db.execute("PRAGMA page_count").fetchone()[0]
        return pages * self.db.execute("PRAGMA page_size").fetchone()[0]

    def trim(self):
        with self.lock:
            if self.size() <= self.limit:
                return
            goal = self.limit * 0.8
            for table in ("http", "article"):
                while (excess := self.size() - goal) > 0:
                    rows = []
                    for number, length in self.db.execute(
                            f"SELECT rowid, length(body) FROM {table} ORDER BY used LIMIT 5000"):
                        rows.append((number,))
                        excess -= length
                        if excess <= 0:
                            break
                    if not rows:
                        break
                    self.db.executemany(f"DELETE FROM {table} WHERE rowid=?", rows)
                    self.db.commit()
                    self.db.execute("PRAGMA incremental_vacuum").fetchall()
            while self.size() > goal:
                row = self.db.execute("SELECT grp FROM span ORDER BY used LIMIT 1").fetchone()
                if not row:
                    break
                self.db.execute("DELETE FROM overview WHERE grp=?", row)
                self.db.execute("DELETE FROM span WHERE grp=?", row)
                self.db.commit()
                self.db.execute("PRAGMA incremental_vacuum").fetchall()


class Http:
    """GET for machine interfaces: spaced per host, retried, cached, and strict."""

    # Seconds between two requests to one host. patchwork.linuxtv.org asks robots for 60.
    SPACING = {"patchwork.linuxtv.org": 60.0, "api.github.com": 7.0}

    def __init__(self, cache, offline=False, refresh=False, spacing=0.4, opener=None,
                 sleep=time.sleep):
        self.cache, self.offline, self.refresh = cache, offline, refresh
        self.spacing, self.sleep = spacing, sleep
        self.opener = opener or urllib.request.build_opener()
        self.next_slot = {}
        self.lock = threading.Lock()
        self.requests = 0

    def wait_turn(self, host):
        gap = self.SPACING.get(host, self.spacing)
        with self.lock:
            now = time.monotonic()
            start = max(now, self.next_slot.get(host, 0))
            self.next_slot[host] = start + gap
        if start > now:
            self.sleep(start - now)

    def get(self, url, max_age=3600, accept="application/json"):
        """Return (body, Link header). Raises NotFound or CouldNotLook."""
        if not self.refresh:
            row = self.cache.query("SELECT fetched, status, link, body FROM http WHERE url=?",
                                   (url,))
            if row and (self.offline or time.time() - row[0][0] < max_age):
                self.cache.write("UPDATE http SET used=? WHERE url=?", [(time.time(), url)])
                if row[0][1] == 404:
                    raise NotFound(f"no such object: {url}")
                return zlib.decompress(row[0][3]), row[0][2]
        if self.offline:
            raise CouldNotLook(f"not in the cache, and --offline is set: {url}")
        status, link, body = self.fetch(url, accept)
        self.cache.write("INSERT OR REPLACE INTO http VALUES(?,?,?,?,?,?)",
                         [(url, time.time(), time.time(), status, link, zlib.compress(body))])
        if status == 404:
            raise NotFound(f"no such object: {url}")
        return body, link

    def fetch(self, url, accept):
        host = urllib.parse.urlsplit(url).hostname
        problem = ""
        for attempt in range(4):
            if attempt:
                self.sleep(2.0 * 2 ** attempt)
            self.wait_turn(host)
            self.requests += 1
            request = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": accept})
            try:
                with self.opener.open(request, timeout=60) as reply:
                    body = reply.read(MAX_BODY + 1)
                    if len(body) > MAX_BODY:
                        raise CouldNotLook(f"answer larger than {MAX_BODY} bytes: {url}")
                    length = reply.headers.get("Content-Length")
                    if length and length.isdigit() and int(length) != len(body):
                        problem = f"cut-off answer ({len(body)} of {length} bytes)"
                        continue
                    self.check_type(url, body, reply.headers.get("Content-Type") or "", accept)
                    return reply.status, reply.headers.get("Link") or "", body
            except urllib.error.HTTPError as error:
                body = error.read(4000)
                error.close()
                text = describe(body)
                if error.code == 404 and "json" in (error.headers.get("Content-Type") or ""):
                    return 404, "", b""
                problem = f"HTTP {error.code}{': ' + text if text else ''}"
                if error.code == 429 or "too long" in text:
                    pause = error.headers.get("Retry-After") or ""
                    if attempt < 2 and pause.isdigit() and int(pause) <= 120:
                        self.sleep(int(pause) if error.code == 429 else 3)
                        continue
                    break
                if error.code not in (500, 502, 503, 504):
                    break
            except CouldNotLook:
                raise
            except Exception as error:  # timeouts, resets, DNS, TLS, broken chunks
                problem = f"{type(error).__name__}: {error}"
        raise CouldNotLook(f"{problem} from {url}")

    @staticmethod
    def check_type(url, body, kind, accept):
        head = body[:6000].lower()
        if accept == "application/json" and "json" not in kind:
            why = "a bot check page" if any(mark in head for mark in BOT_MARKS) else kind or "?"
            raise CouldNotLook(f"got {why} instead of JSON from {url}")

    def get_json(self, url, max_age=3600):
        body, link = self.get(url, max_age)
        if body.startswith(b")]}'"):     # Gerrit puts this in front of its JSON
            body = body[4:]
        try:
            return json.loads(body), link
        except ValueError as error:
            self.cache.write("DELETE FROM http WHERE url=?", [(url,)])
            raise CouldNotLook(f"broken or cut-off JSON ({error}) from {url}") from None


def describe(body):
    """A short reason out of an error answer."""
    try:
        data = json.loads(body)
        return str(data.get("detail") or data.get("message") or data)[:200]
    except (ValueError, AttributeError):
        if any(mark in body.lower() for mark in BOT_MARKS):
            return "a bot check page"
        return ""
