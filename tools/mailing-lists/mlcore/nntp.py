"""lore's public NNTP server: message overviews and whole mails, for lists with or without
a Patchwork project. The server has no search, so overviews are fetched once and searched here.
"""

import re
import socket
import ssl
import time
import zlib

from . import mail
from .net import BadRequest, CouldNotLook, NotFound

HOST, PORT = "nntp.lore.kernel.org", 563
ALIASES = {"devicetree": "org.kernel.vger.linux-devicetree", "u-boot": "org.u-boot-project.lists.u-boot",
           "uboot": "org.u-boot-project.lists.u-boot", "lkml": "org.kernel.vger.linux-kernel"}
STEP = 1000


def connect():
    raw = socket.create_connection((HOST, PORT), 30)
    return ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)


class Nntp:
    def __init__(self, cache, offline=False, opener=connect, max_new=40000, say=None,
                 sleep=time.sleep, refresh=False):
        self.refresh, self.fresh = refresh, set()
        self.cache, self.offline, self.opener = cache, offline, opener
        self.max_new, self.say, self.sleep = max_new, say or (lambda text: None), sleep
        self.sock, self.buffer, self.inflate, self.group = None, b"", None, None
        self.deflate = None

    # -- protocol -----------------------------------------------------------------------

    def open(self):
        if self.offline:
            raise CouldNotLook("not in the cache, and --offline is set")
        if self.sock:
            return
        try:
            self.sock = self.opener()
            self.sock.settimeout(90)
            self.buffer, self.inflate, self.deflate, self.group = b"", None, None, None
            greeting = self.line()
            if greeting[:3] not in (b"200", b"201"):
                raise CouldNotLook(f"NNTP refused: {greeting[:100]!r}")
            self.send("COMPRESS DEFLATE")
            if self.line()[:3] == b"206":
                self.inflate = zlib.decompressobj(-15)
                self.deflate = zlib.compressobj(wbits=-15)
        except OSError as error:
            self.close()
            raise CouldNotLook(f"NNTP connection failed: {error}") from None
        except CouldNotLook:
            self.close()
            raise

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def send(self, text):
        if "\r" in text or "\n" in text:
            raise BadRequest("line break in a request")
        data = text.encode() + b"\r\n"
        if self.deflate:
            data = self.deflate.compress(data) + self.deflate.flush(zlib.Z_SYNC_FLUSH)
        self.sock.sendall(data)

    def line(self):
        while b"\n" not in self.buffer:
            data = self.sock.recv(65536)
            if not data:
                raise CouldNotLook("NNTP connection closed in the middle of an answer")
            self.buffer += self.inflate.decompress(data) if self.inflate else data
            if len(self.buffer) > 64 * 1024 * 1024:
                raise CouldNotLook("NNTP answer is too large")
        line, _, self.buffer = self.buffer.partition(b"\n")
        return line.rstrip(b"\r")

    def block(self):
        """A multi-line answer; only its final "." proves that it is complete."""
        lines = []
        while True:
            line = self.line()
            if line == b".":
                return lines
            lines.append(line[1:] if line.startswith(b"..") else line)

    def ask(self, command, good, multi=False):
        for attempt in range(3):
            try:
                self.open()
                self.send(command)
                status = self.line()
                if status[:3].decode("ascii", "replace") not in good.split():
                    if status[:3] in (b"430", b"423", b"420"):
                        raise NotFound(f"no such article: {command}")
                    if status[:3] == b"411":
                        raise BadRequest(f"no such list: {command}")
                    raise CouldNotLook(f"NNTP said {status[:120]!r} to {command.split()[0]}")
                return self.block() if multi else status
            except (OSError, zlib.error, CouldNotLook) as error:
                self.close()
                if self.offline or attempt == 2 or "NNTP said" in str(error):
                    raise CouldNotLook(str(error)) from None
                group = self.group
                self.sleep(2 * (attempt + 1))
                if group and command.startswith("OVER"):
                    self.open()
                    self.select(group)

    # -- lists --------------------------------------------------------------------------

    def lists(self):
        """{group: message count}; kept for a week."""
        rows = self.cache.query("SELECT fetched, body FROM http WHERE url='nntp:list'")
        if not rows or time.time() - rows[0][0] > 7 * 86400 and not self.offline:
            data = b"\n".join(self.ask("LIST ACTIVE *", "215", multi=True))
            now = time.time()
            self.cache.write("INSERT OR REPLACE INTO http VALUES(?,?,?,?,?,?)",
                             [("nntp:list", now, now, 200, "", zlib.compress(data))])
        else:
            data = zlib.decompress(rows[0][1])
        found = {}
        for line in data.decode("ascii", "replace").split("\n"):
            parts = line.split()
            if len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
                found[parts[0]] = int(parts[1]) - int(parts[2]) + 1
        if not found:
            raise CouldNotLook("the NNTP server listed no groups")
        return found

    def resolve(self, name):
        known = self.lists()
        name = name.split("@")[0].lower()
        name = ALIASES.get(name, name)
        if name in known:
            return name
        match = [group for group in known if group.endswith("." + name)]
        if len(match) == 1:
            return match[0]
        near = match or sorted(group for group in known if name.replace("linux-", "") in group)
        raise BadRequest(f"no list '{name}' on {HOST}"
                         + (f"; similar: {', '.join(near[:8])}" if near else ""))

    def select(self, group):
        parts = self.ask(f"GROUP {group}", "211").split()
        self.group = group
        return int(parts[2]), int(parts[3])

    def over(self, low, high):
        rows = []
        for line in self.ask(f"OVER {low}-{high}", "224", multi=True):
            parts = line.decode("utf-8", "replace").split("\t")
            if len(parts) < 6 or not parts[0].isdigit():
                continue
            rows.append((self.group, int(parts[0]), mail.when(parts[3]),
                         mail.decode_header(parts[1]), mail.decode_header(parts[2]),
                         mail.strip_id(parts[4]), " ".join(mail.ids(parts[5]))))
        return rows

    def date_at(self, number, high):
        """Median date of a few neighbours, because some mails carry a wrong clock."""
        rows = sorted(row[2] for row in self.over(number, min(number + 8, high)) if row[2])
        return rows[len(rows) // 2] if rows else 0

    def sync(self, name, since, max_age=3600):
        """Make sure that all overviews of a list from `since` (Unix time) on are here.

        Returns (group, newest date): what is stored is without gaps from `since` on."""
        group = self.resolve(name)
        row = self.cache.query("SELECT low, high, since, checked FROM span WHERE grp=?", (group,))
        now = time.time()
        if self.refresh and group not in self.fresh:
            max_age = 0
        if row and row[0][2] <= since and (self.offline or now - row[0][3] < max_age):
            return group
        if self.offline:
            raise CouldNotLook(f"{group} is not in the cache from that date on")
        first, last = self.select(group)
        have_low, have_high, have_since = (row[0][:3] if row else (last + 1, last, now))
        start = have_low
        if since < have_since:
            low, high = first, max(have_low, first)
            while low < high:
                middle = (low + high) // 2
                if self.date_at(middle, last) < since:
                    low = middle + 1
                else:
                    high = middle
            start = max(first, min(low - 100, have_low))
        wanted = (have_low - start) + (last - have_high)
        if wanted > self.max_new:
            raise CouldNotLook(f"{group} has {wanted} new mails since that date, more than the "
                               f"limit of {self.max_new}; use a later --since or --max-sync")
        if wanted > 3000:
            self.say(f"fetching {wanted} overviews of {group} ...")
        # Upwards from the known range, then downwards, so that the range never has a gap.
        at = have_high + 1
        while at <= last:
            top = min(at + STEP - 1, last)
            self.store(self.over(at, top))
            at = top + 1
            self.span(group, have_low, top, have_since, now)
        at = have_low - 1
        while at >= start:
            bottom = max(at - STEP + 1, start)
            self.store(self.over(bottom, at))
            at = bottom - 1
            self.span(group, bottom, last, have_since, now)
        self.span(group, min(start, have_low), last, min(since, have_since), now)
        self.fresh.add(group)
        return group

    def store(self, rows):
        self.cache.write("INSERT OR REPLACE INTO overview VALUES(?,?,?,?,?,?,?)", rows)

    def span(self, group, low, high, since, now):
        self.cache.write("INSERT OR REPLACE INTO span VALUES(?,?,?,?,?,?)",
                         [(group, low, high, int(since), now, now)])

    def rows(self, group, since=0, before=None):
        """Overview rows as dicts, oldest first."""
        found = self.cache.query(
            "SELECT num, date, subject, sender, msgid, refs FROM overview "
            "WHERE grp=? AND date>=? AND date<? ORDER BY num",
            (group, since, before or 1 << 60))
        return [{"num": num, "date": date, "subject": subject, "sender": sender, "msgid": msgid,
                 "refs": refs.split()} for num, date, subject, sender, msgid, refs in found]

    # -- mails --------------------------------------------------------------------------

    def article(self, msgid):
        """The raw mail with this message-id, from any list on the server."""
        for found in self.articles([msgid]).values():
            return found
        raise NotFound(f"no mail with this message-id on {HOST}")

    def articles(self, msgids, batch=20):
        """{msgid: raw mail}; ids that the server does not have are left out."""
        result, missing = {}, []
        now = time.time()
        for msgid in dict.fromkeys(msgids):
            if not re.fullmatch(r"[^\s<>\x00-\x1f]{3,500}", msgid):
                continue
            row = self.cache.query("SELECT body FROM article WHERE msgid=?", (msgid,))
            if row:
                result[msgid] = zlib.decompress(row[0][0])
            else:
                missing.append(msgid)
        if len(missing) > 400:
            self.say(f"fetching {len(missing)} mails ...")
        for start in range(0, len(missing), batch):
            part = missing[start:start + batch]
            for attempt in range(3):
                try:
                    fresh = self.fetch(part)
                    break
                except (OSError, zlib.error, CouldNotLook) as error:
                    self.close()
                    if self.offline or attempt == 2:
                        raise CouldNotLook(f"fetching mails failed: {error}") from None
                    self.sleep(2 * (attempt + 1))
            self.cache.write("INSERT OR REPLACE INTO article VALUES(?,?,?,?)",
                             [(msgid, now, now, zlib.compress(raw))
                              for msgid, raw in fresh.items()])
            result.update(fresh)
            self.sleep(0.05)
        return result

    def fetch(self, msgids):
        self.open()
        for msgid in msgids:
            self.send(f"ARTICLE <{msgid}>")
        found = {}
        for msgid in msgids:
            status = self.line()
            if status[:3] == b"220":
                found[msgid] = b"\n".join(self.block())
            elif status[:3] != b"430":
                raise CouldNotLook(f"NNTP said {status[:120]!r}")
        return found


def thread(rows, msgid):
    """The rows of the whole thread that contains msgid, oldest first."""
    known = {row["msgid"]: row for row in rows}
    start = known.get(msgid)
    roots = {msgid}
    if start:
        roots.update(start["refs"])
    # Everything that mentions a member belongs to the thread; repeat until nothing is added.
    members = set(roots)
    while True:
        before = len(members)
        for row in rows:
            if row["msgid"] in members:
                members.update(row["refs"][:1])
            elif members.intersection(row["refs"]):
                members.add(row["msgid"])
        if len(members) == before:
            break
    return [row for row in rows if row["msgid"] in members]
