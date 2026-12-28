#!/usr/bin/env -S python3 -I
"""Offline tests with made-up mails and servers; --live adds a few checks with known answers."""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
from email.message import Message
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import mlist                                    # noqa: E402
from mlcore import mail                         # noqa: E402
from mlcore.gitref import GitRef                # noqa: E402
from mlcore.net import Cache, CouldNotLook, Http  # noqa: E402
from mlcore.nntp import Nntp, thread            # noqa: E402
from mlcore.patchwork import Patchwork          # noqa: E402

BOT_PAGE = b"<!doctype html><html><title>Making sure you're not a bot!</title></html>"
DIFF = """diff --git a/drivers/x/foo.c b/drivers/x/foo.c
index 1111111..2222222 100644
--- a/drivers/x/foo.c
+++ b/drivers/x/foo.c
@@ -1,3 +1,4 @@
 int first_line;
--- not a header, but a removed line
+static const char *name = "allwinner,sun60i-test";
+++ not a header either, but an added line
 int last_line;
"""


class Reply(io.BytesIO):
    """What urlopen returns."""

    def __init__(self, body, kind="application/json", link="", length=None):
        super().__init__(body)
        self.status = 200
        self.headers = Message()
        self.headers["Content-Type"] = kind
        self.headers["Content-Length"] = str(len(body) if length is None else length)
        if link:
            self.headers["Link"] = link


def http_error(url, code, body=b'{"detail": "no"}', kind="application/json", **more):
    headers = Message()
    headers["Content-Type"] = kind
    for name, value in more.items():
        headers[name.replace("_", "-")] = value
    return urllib.error.HTTPError(url, code, "error", headers, io.BytesIO(body))


class Web:
    """A Patchwork server made of a function from (path, query) to a reply."""

    def __init__(self, answer):
        self.answer, self.urls = answer, []

    def open(self, request, timeout=None):
        self.urls.append(request.full_url)
        assert request.get_header("User-agent") == "mailing-list-reader/1.0"
        url = urllib.parse.urlsplit(request.full_url)
        if url.path.endswith("/projects/"):
            return Reply(json.dumps([{"link_name": "linux-clk", "list_email": "linux-clk@x"},
                                     {"link_name": "linux-arm-kernel"}]).encode())
        found = self.answer(url.path, dict(urllib.parse.parse_qsl(url.query)), request.full_url)
        if isinstance(found, Exception):
            raise found
        return found if isinstance(found, Reply) else Reply(json.dumps(found).encode())


def patch(number, title="[v2,1/2] clk: add foo", who="A Person", state="new", series=77):
    return {"id": number, "name": title, "msgid": f"<m{number}@x>", "state": state,
            "date": "2026-12-01T10:00:00", "submitter": {"name": who, "email": "a@x"},
            "project": {"link_name": "linux-clk"},
            "series": [{"id": series, "name": "Add foo", "version": 2}] if series else []}


def raw_mail(subject, sender="A Person <a@x>", msgid="m1@x", refs="", text="hello\n",
             extra="", date="Tue, 01 Dec 2026 10:00:00 +0000"):
    head = f"From: {sender}\r\nSubject: {subject}\r\nDate: {date}\r\nMessage-ID: <{msgid}>\r\n"
    head += f"References: {refs}\r\n" if refs else ""
    head += "Xref: nntp.lore.kernel.org dev.linux.lists.linux-sunxi:5\r\n" + extra
    return (head + "\r\n").encode() + text.replace("\n", "\r\n").encode()


class News:
    """An NNTP server with one list, behind the socket interface."""

    def __init__(self, mails, cut=None):
        self.mails = mails              # [(msgid, raw mail)], numbered from 1
        self.cut, self.out, self.commands = cut, b"201 ready\r\n", []

    def __call__(self):
        self.out = b"201 ready\r\n"
        return self

    def settimeout(self, _):
        pass

    def close(self):
        pass

    def recv(self, size):
        data, self.out = self.out[:size], self.out[size:]
        return data

    def sendall(self, data):
        for line in data.decode().split("\r\n")[:-1]:
            self.commands.append(line)
            answer = self.answer(line)
            if self.cut and line.startswith(self.cut):
                answer = answer[:len(answer) // 2]
            self.out += answer

    def answer(self, line):
        name, _, rest = line.partition(" ")
        if name == "COMPRESS":
            return b"500 unknown\r\n"
        if name == "LIST":
            return b"215 list\r\ndev.linux.lists.linux-sunxi %d 1 n\r\n.\r\n" % len(self.mails)
        if name == "GROUP":
            return b"211 %d 1 %d g\r\n" % (len(self.mails), len(self.mails))
        if name == "OVER":
            low, high = map(int, rest.split("-"))
            out = b"224 overview\r\n"
            for number in range(max(low, 1), min(high, len(self.mails)) + 1):
                item = mail.email.message_from_bytes(self.mails[number - 1][1])
                out += "\t".join([str(number), item["Subject"] or "", item["From"] or "",
                                  item["Date"] or "", item["Message-ID"] or "",
                                  item["References"] or "", "1", "1", ""]).encode() + b"\r\n"
            return out + b".\r\n"
        if name == "ARTICLE":
            for msgid, raw in self.mails:
                if f"<{msgid}>" == rest:
                    body = raw.replace(b"\r\n.", b"\r\n..").rstrip(b"\r\n")
                    return b"220 0 article\r\n" + body + b"\r\n.\r\n"
            return b"430 no such article\r\n"
        return b"500 unknown\r\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.cache = Cache(Path(self.folder.name) / "cache.db")
        self.addCleanup(self.cache.db.close)
        self.slept = []

    def http(self, answer):
        self.web = Web(answer)
        return Http(self.cache, opener=self.web, spacing=0, sleep=self.slept.append)

    def run_tool(self, *arguments, web=None, news=None):
        """(exit code, output) of a command against the fake servers."""
        options = mlist.parser().parse_args([*arguments, "--quiet"])
        nntp = Nntp(self.cache, opener=news or News([]), sleep=self.slept.append)
        reader = mlist.Reader(options, self.cache, self.http(web or (lambda *_: [])), nntp)
        out = io.StringIO()
        with contextlib.redirect_stderr(io.StringIO()):
            code = mlist.main([*arguments, "--quiet"], reader, out)
        return code, out.getvalue()


class NothingIsNotFailure(Base):
    """The point of the tool: a failure must never look like an empty result."""

    def search(self, answer):
        return self.run_tool("search", "foo", "-p", "linux-clk", web=answer)

    def test_empty(self):
        code, text = self.search(lambda *_: [])
        self.assertEqual(code, 1)
        self.assertIn("NOTHING FOUND", text)
        self.assertIn("linux-clk", text)

    def check_failure(self, answer, reason):
        code, text = self.search(answer)
        self.assertEqual(code, 3, text)
        self.assertIn("COULD NOT LOOK", text)
        self.assertNotIn("NOTHING FOUND", text)
        self.assertIn(reason, text)

    def test_server_error(self):
        self.check_failure(lambda path, query, url: http_error(url, 502, b"<html>", "text/html"),
                           "HTTP 502")

    def test_too_slow(self):
        self.check_failure(lambda path, query, url: http_error(
            url, 503, b'{"detail": "This request took too long."}', Retry_After="60"), "too long")

    def test_rate_limit_waits(self):
        answers = [429, 200]

        def answer(path, query, url):
            return http_error(url, 429, Retry_After="7") if answers.pop(0) == 429 else []
        code, _ = self.run_tool("search", "foo", "-p", "linux-clk", web=lambda path, query, url:
                                answer(path, query, url) if "covers" not in path else [])
        self.assertEqual(code, 1)
        self.assertIn(7, self.slept)

    def test_bot_page(self):
        self.check_failure(lambda *_: Reply(BOT_PAGE, "text/html"), "bot check page")

    def test_html_instead_of_json(self):
        self.check_failure(lambda *_: Reply(b"<html>hi</html>", "text/html"), "instead of JSON")

    def test_cut_off_body(self):
        self.check_failure(lambda *_: Reply(b"[]", length=500), "cut-off")

    def test_cut_off_json(self):
        self.check_failure(lambda *_: Reply(b'[{"id": 1, "na'), "cut-off JSON")

    def test_wrong_shape(self):
        self.check_failure(lambda *_: {"detail": "hm"}, "expected a list")

    def test_connection_error(self):
        self.check_failure(lambda *_: OSError("no route"), "no route")

    def test_unknown_project(self):
        code, text = self.run_tool("search", "foo", "-p", "linux-nosuch")
        self.assertEqual((code, text), (2, ""))

    def test_one_place_fails(self):
        def answer(path, query, url):
            if query.get("project") == "linux-clk":
                return http_error(url, 500)
            return [patch(1)] if "patches" in path else []
        code, text = self.run_tool("search", "foo", "-p", "linux-clk,linux-arm-kernel", web=answer)
        self.assertEqual(code, 4)
        self.assertIn("INCOMPLETE", text)

    def test_limit_is_reported(self):
        code, text = self.run_tool(
            "search", "foo", "-p", "linux-clk", "--max", "2",
            web=lambda path, *_: [patch(n) for n in range(5)] if "patches" in path else [])
        self.assertEqual(code, 4)
        self.assertIn("stopped after 2", text)

    def test_failures_are_not_cached(self):
        self.search(lambda *_: Reply(b"[{"))
        code, _ = self.search(lambda *_: [])
        self.assertEqual(code, 1)

    def test_offline_without_cache(self):
        code, text = self.run_tool("search", "foo", "-p", "linux-clk", "--offline",
                                   web=lambda *_: [])
        self.assertEqual(code, 1)       # the fake reader ignores --offline, so it is an answer
        http = Http(self.cache, offline=True)
        with self.assertRaises(CouldNotLook):
            http.get("https://example.org/x")


class PatchworkTest(Base):
    def test_three_pages(self):
        def answer(path, query, url):
            page = int(query.get("page", 1))
            entries = [{"id": page * 10 + n} for n in range(2)]
            link = f'<http://patchwork.kernel.org/api/1.3/patches/?page={page + 1}>; rel="next"'
            return Reply(json.dumps(entries).encode(), link=link if page < 3 else "<x>; rel=\"last\"")
        found, complete = Patchwork(self.http(answer), page=2).pages("kernel", "patches")
        self.assertEqual([item["id"] for item in found], [10, 11, 20, 21, 30, 31])
        self.assertTrue(complete)
        self.assertTrue(all(url.startswith("https://") for url in self.web.urls))

    def bad_paging(self, answer):
        with self.assertRaises(CouldNotLook):
            Patchwork(self.http(answer), page=2).pages("kernel", "patches")

    def test_page_fails_in_the_middle(self):
        self.bad_paging(lambda path, query, url: http_error(url, 404) if "page" in query
                        else Reply(b'[{"id": 1}, {"id": 2}]', link=
                                   '<http://patchwork.kernel.org/api/1.3/patches/?page=2>; rel="next"'))

    def test_full_page_without_link(self):
        self.bad_paging(lambda *_: [{"id": 1}, {"id": 2}])

    def test_next_page_elsewhere(self):
        self.bad_paging(lambda *_: Reply(b"[]", link='<http://evil.example/>; rel="next"'))

    def test_circle(self):
        self.bad_paging(lambda path, query, url: Reply(b"[]", link=f'<{url}>; rel="next"'))

    def test_missing_names_and_state(self):
        entries = [patch(1), patch(2, who=None, title="[v2,2/2] clk: foo two", state="accepted"),
                   {"id": 3, "name": None, "submitter": None, "series": None, "date": None}]
        code, text = self.run_tool("search", "foo", "-p", "linux-clk", "--patches",
                                   web=lambda path, *_: entries if "patches" in path else [])
        self.assertEqual(code, 0, text)
        self.assertIn("Add foo", text)
        self.assertIn("1 new 1 accepted", text)
        code, text = self.run_tool("search", "foo", "-p", "linux-clk", "--state", "mispelt",
                                   web=lambda path, *_: entries if "patches" in path else [])
        self.assertIn("no hit has the state mispelt", text)

    def test_not_found(self):
        code, text = self.run_tool("series", "5", web=lambda path, query, url: http_error(url, 404))
        self.assertEqual(code, 1)
        self.assertIn("series:123", text)


class NntpTest(Base):
    MAILS = [("m1@x", raw_mail("[PATCH v2 0/1] Add foo", msgid="m1@x")),
             ("m2@x", raw_mail("[PATCH v2 1/1] clk: foo", msgid="m2@x", refs="<m1@x>",
                               text="Add it.\n\n---\n drivers/x/foo.c | 3 +-\n\n" + DIFF
                               + "-- \n2.51\n")),
             ("m3@x", raw_mail("Re: [PATCH v2 1/1] clk: foo", "=?iso-8859-1?q?J=E9r=F4me?= <j@x>",
                               "m3@x", "<m1@x> <m2@x>",
                               "> Tested-by: Not Me <n@x>\nReviewed-by: J <j@x>\n.dot line\n")),
             ("m4@x", raw_mail("unrelated", msgid="m4@x"))]

    def test_search_and_series(self):
        code, text = self.run_tool("search", "foo", "-l", "linux-sunxi", "--since", "2026-11-01",
                                   news=News(self.MAILS))
        self.assertEqual(code, 0, text)
        self.assertIn("Add foo", text)
        code, text = self.run_tool("series", "m1@x", news=News(self.MAILS))
        self.assertEqual(code, 0, text)
        self.assertIn("Reviewed-by: J <j@x>", text)
        self.assertNotIn("Not Me", text)
        self.assertIn("Jérôme", text)

    def test_thread(self):
        code, text = self.run_tool("thread", "m2@x", news=News(self.MAILS))
        self.assertEqual(code, 0, text)
        self.assertIn(".dot line", text)
        self.assertIn("[diff] drivers/x/foo.c +2 -1", text)
        self.assertNotIn("unrelated", text)

    def test_touching_and_mbox(self):
        code, text = self.run_tool("touching", "sun60i-test", "--since", "2026-11-01",
                                   news=News(self.MAILS))
        self.assertEqual(code, 0, text)
        target = Path(self.folder.name) / "out.mbox"
        code, _ = self.run_tool("mbox", "m1@x", "-o", str(target), news=News(self.MAILS))
        self.assertEqual(code, 0)
        self.assertEqual(target.read_bytes().count(b"\nMessage-ID:"), 1)
        code, _ = self.run_tool("mbox", "m1@x", "-o", str(target), news=News(self.MAILS))
        self.assertEqual(code, 2)

    def test_cut_answers_fail(self):
        for cut in ("LIST", "GROUP", "OVER"):
            code, text = self.run_tool("search", "zzz", "-l", "linux-sunxi",
                                       news=News(self.MAILS, cut))
            self.assertEqual(code, 3, (cut, text))
        code, text = self.run_tool("grep", "zzz", "--since", "2026-11-01",
                                   news=News(self.MAILS, "ARTICLE"))
        self.assertEqual(code, 3, text)

    def test_nothing_and_unknown(self):
        code, _ = self.run_tool("grep", "zzz", "--since", "2026-11-01", news=News(self.MAILS))
        self.assertEqual(code, 1)
        code, _ = self.run_tool("search", "a", "-l", "nosuch", news=News(self.MAILS))
        self.assertEqual(code, 2)
        code, _ = self.run_tool("thread", "missing@x", news=News(self.MAILS))
        self.assertEqual(code, 1)

    def test_sync_only_fetches_what_is_new(self):
        mails = [(f"n{n}@x", raw_mail(f"mail {n}", msgid=f"n{n}@x",
                                      date=f"{1 + n // 200:02d} Dec 2026 10:00:00 +0000"))
                 for n in range(2500)]
        news = News(mails[:2400])
        nntp = Nntp(self.cache, opener=news, sleep=self.slept.append)
        since = mlist.stamp("2026-12-05")
        group = nntp.sync("linux-sunxi", since)
        first = len(nntp.rows(group, since))
        self.assertEqual(first, 2400 - 800)
        news.mails = mails
        news.commands.clear()
        nntp.sync("linux-sunxi", since, max_age=0)
        self.assertEqual(len(nntp.rows(group, since)), first + 100)
        self.assertEqual([line for line in news.commands if line.startswith("OVER")],
                         ["OVER 2401-2500"])
        nntp.sync("linux-sunxi", mlist.stamp("2026-11-01"))
        self.assertEqual(len(nntp.rows(group)), 2500)

    def test_refresh_looks_for_new_mails_once(self):
        mails = [(f"n{n}@x", raw_mail(f"mail {n}", msgid=f"n{n}@x")) for n in range(12)]
        news, since = News(mails[:10]), mlist.stamp("2026-11-01")
        group = Nntp(self.cache, opener=news).sync("linux-sunxi", since)
        news.mails = mails
        Nntp(self.cache, opener=news).sync("linux-sunxi", since)
        self.assertEqual(len(Nntp(self.cache, opener=news).rows(group)), 10)
        nntp = Nntp(self.cache, opener=news, refresh=True)
        nntp.sync("linux-sunxi", since)
        self.assertEqual(len(nntp.rows(group)), 12)
        news.commands.clear()
        nntp.sync("linux-sunxi", since)
        self.assertEqual(news.commands, [])

    def test_too_many(self):
        nntp = Nntp(self.cache, opener=News(self.MAILS), max_new=2)
        with self.assertRaises(CouldNotLook):
            nntp.sync("linux-sunxi", 0)

    def test_thread_order_does_not_matter(self):
        rows = [{"msgid": "c", "refs": ["a", "b"]}, {"msgid": "a", "refs": []},
                {"msgid": "b", "refs": ["a"]}, {"msgid": "z", "refs": []}]
        self.assertEqual([row["msgid"] for row in thread(rows, "c")], ["c", "a", "b"])


class MailTest(unittest.TestCase):
    def test_encodings(self):
        raw = (b"From: =?utf-8?q?Paulo_Jos=C3=A9?= <p@x>\nSubject: =?bogus-charset?q?a=FFb?=\n"
               b"Content-Type: text/plain; charset=nonsense\n\nna\xefve \x1b[31mred\x1b[0m"
               b" \xe2\x80\xaeright to left\n")
        item = mail.parse(raw)
        self.assertEqual(item["from"], "Paulo José")
        self.assertNotIn("\x1b", item["text"])
        self.assertNotIn("\u202e", item["text"])
        self.assertIn("ve [31mred", item["text"])

    def test_base64_html_and_empty(self):
        raw = (b"Content-Type: text/html\nContent-Transfer-Encoding: base64\n\n"
               b"PHA+aGkgJmFtcDsgYnllPC9wPjxzY3JpcHQ+eDwvc2NyaXB0Pg==\n")
        item = mail.parse(raw)
        self.assertEqual(item["text"].split(), ["hi", "&", "bye"])
        self.assertEqual((item["from"], item["date"]), ("(unknown)", 0))
        self.assertEqual(mail.parse(b"")["subject"], "(no subject)")

    def test_subjects(self):
        info = mail.split_subject("Re: [PATCH net-next v3 02/11] net: a: b [fix]")
        self.assertEqual((info["version"], info["number"], info["total"], info["reply"]),
                         (3, 2, 11, True))
        self.assertEqual(info["title"], "net: a: b [fix]")
        self.assertEqual(mail.split_subject("[v4,1/8] x")["version"], 4)
        self.assertEqual(mail.key("[PATCH v2 1/2] Foo: Bar"), mail.key("foo:  bar"))

    def test_diff(self):
        self.assertEqual(mail.files_of(DIFF), [("drivers/x/foo.c", 2, 1)])
        self.assertEqual(mail.compatibles(DIFF), ["allwinner,sun60i-test"])
        gone = "--- a/old.c\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"
        self.assertEqual(mail.files_of(gone), [("old.c", 0, 1)])

    def test_quotes(self):
        text = "On x, y wrote:\n" + "".join(f"> line {n}\n" for n in range(30)) + "I agree.\n"
        short = mail.trim_quotes(text)
        self.assertIn("[... 27 quoted lines]", short)
        self.assertIn("> line 29", short)
        self.assertIn("I agree.", short)
        self.assertIn("3 more lines; use X", mail.shorten("a\nb\nc\nd", 1, "use X"))

    def test_ids(self):
        self.assertEqual(mlist.parse_id("123", "series"), ("series", "kernel", 123))
        self.assertEqual(mlist.parse_id("ozlabs:patch:9", "series"), ("patches", "ozlabs", 9))
        self.assertEqual(mlist.parse_id("https://lore.kernel.org/all/a-1@x.y/", "series")[2],
                         "a-1@x.y")
        self.assertEqual(mlist.parse_id(
            "https://patchwork.kernel.org/project/linux-clk/list/?series=55", "patches"),
            ("series", "kernel", 55))
        with self.assertRaises(mlist.BadRequest):
            mlist.parse_id("some words", "series")

    def test_no_patterns(self):
        for command in ("grep", "touching", "working-on", "search"):
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(mlist.main([command, "foo|bar", "--quiet"], object()), 2)
            self.assertIn("several names", errors.getvalue())


class GitTest(Base):
    def git(self, *arguments, folder=None):
        subprocess.run(["git", "-C", folder or self.repo, "-c", "user.name=T", "-c",
                        "user.email=t@x", *arguments], check=True, capture_output=True)

    def test_merged(self):
        self.repo = str(Path(self.folder.name) / "repo")
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        source = Path(self.repo) / "a.c"
        source.write_text("int one_line;\n")
        self.git("add", "a.c")
        self.git("commit", "-qm", "first")
        source.write_text("int one_line;\nint another_line;\n")
        self.git("commit", "-qam", "foo: add another line\n\nLink: https://x/r/id-1@x")
        diff = subprocess.run(["git", "-C", self.repo, "show", "--format="], check=True,
                              capture_output=True, text=True).stdout
        other = diff.replace("another_line", "missing_line")
        day = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400 * 2))
        repo = GitRef(self.repo, "HEAD")
        self.assertIn("message-id", repo.check("renamed", diff, "id-1@x", day)["by"])
        self.assertIn("patch-id", repo.check("renamed", diff, "", day)["by"])
        self.assertEqual(repo.check("Foo: add  another line", other, "", day)["by"], "subject")
        self.assertEqual(repo.check("nope", other, "", day)["verdict"], "not there")
        self.assertEqual(repo.check("nope", "", "", day)["verdict"], "not there")
        shallow = str(Path(self.folder.name) / "shallow")
        subprocess.run(["git", "clone", "-q", "--depth=1", f"file://{self.repo}", shallow],
                       check=True, capture_output=True)
        repo = GitRef(shallow, "HEAD")
        self.assertEqual(repo.check("nope", "", "", day)["verdict"], "unknown")
        self.assertEqual(repo.check("renamed", diff, "", day)["verdict"], "content is there")
        code, _ = self.run_tool("merged", "--subject", "nope", "--git", shallow, "--ref", "HEAD")
        self.assertEqual(code, 3)
        code, _ = self.run_tool("merged", "--subject", "nope", "--git", shallow, "--ref", "bad")
        self.assertEqual(code, 3)


class CacheTest(Base):
    def test_limit(self):
        cache = Cache(Path(self.folder.name) / "small.db", limit=2_000_000)
        self.addCleanup(cache.db.close)
        for number in range(80):
            cache.write("INSERT INTO article VALUES(?,?,?,?)",
                        [(str(number), 0, number, bytes(50_000))])
        self.assertLess(cache.size(), 3_900_000)
        left = [row[0] for row in cache.query("SELECT msgid FROM article")]
        self.assertIn("79", left)
        self.assertNotIn("0", left)

    def test_repeated_question_is_free(self):
        http = self.http(lambda *_: [])
        http.get_json("https://patchwork.kernel.org/api/1.3/x/")
        http.get_json("https://patchwork.kernel.org/api/1.3/x/")
        self.assertEqual(len(self.web.urls), 1)
        http.get_json("https://patchwork.kernel.org/api/1.3/x/", max_age=-1)
        self.assertEqual(len(self.web.urls), 2)


class Live(unittest.TestCase):
    """Real servers, answers known on 2026-12-28."""

    def ask(self, *arguments):
        out = io.StringIO()
        code = mlist.main([*arguments, "--json", "--quiet"], out=out)
        return code, json.loads(out.getvalue())

    def test_versions(self):
        code, data = self.ask("versions", "1249693")
        self.assertEqual(code, 0)
        self.assertLessEqual({"kernel:1224270", "kernel:1226116", "kernel:1241535",
                              "kernel:1249693"}, {item["id"] for item in data["versions"]})

    def test_replies(self):
        code, data = self.ask("thread", "15114048", "--replies")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(len(data["mails"]), 4)

    def test_series(self):
        code, data = self.ask("series", "1231874", "--brief")
        self.assertEqual((code, data["version"], len(data["entries"])), (0, 7, 5))

    def test_other_name(self):
        self.assertEqual(self.ask("search", "AXP8191", "-p", "devicetree")[0], 1)
        self.assertEqual(self.ask("search", "AXP318W", "-p", "devicetree")[0], 0)

    def test_sound(self):
        code, data = self.ask("search", "es8389 unload", "-p", "alsa-devel")
        self.assertEqual(code, 0)
        self.assertTrue(any(item["version"] >= 2 for item in data["series"]))


if __name__ == "__main__":
    if "--live" in sys.argv:
        sys.argv.remove("--live")
    else:
        del Live
    unittest.main()
