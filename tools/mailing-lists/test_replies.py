#!/usr/bin/env python3
"""Tests for replies.py, with a mailbox that is not real."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import replies

MINE = "<1-alex092lap@gmail.com>"


def mail(sender, to, answers="", text="hello"):
    return (f"From: {sender}\r\nTo: {to}\r\nSubject: Re: a patch\r\nIn-Reply-To: {answers}\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n{text}\r\n").encode()


class Box:
    """The part of IMAP4_SSL that is used; anything else fails."""
    mails = {}

    def __init__(self, server):
        self.server = server

    def login(self, user, word):
        self.word = word

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/Toate"']

    def select(self, name, readonly=False):
        assert readonly and name == '"[Gmail]/Toate"', name
        return "OK", [b"3"]

    def search(self, charset, *terms):
        return "OK", [b" ".join(self.mails)]

    def fetch(self, numbers, what):
        assert "BODY.PEEK[" in what  # BODY[ would mark the mail as read
        answer = []
        for n in numbers.encode().split(b","):
            answer += [(n + b" (BODY[] {9}", self.mails[n]), b")"]
        return "OK", answer

    def logout(self):
        pass


class Replies(unittest.TestCase):
    def run_main(self, *arguments, **mails):
        Box.mails = {name[1:].encode(): raw for name, raw in mails.items()}
        out = io.StringIO()
        with mock.patch.dict(os.environ, GMAIL_APP_PASSWORD="hush"), contextlib.redirect_stdout(out):
            replies.main(arguments, Box)
        self.assertNotIn("hush", out.getvalue())
        return out.getvalue()

    def test_only_answers_to_me(self):
        out = self.run_main(
            m1=mail("Bank <a@bank.example>", replies.ME, text="your balance"),
            m2=mail("Dev <d@example.org>", replies.ME, MINE, "private words"),
            m3=mail("Rev <r@example.org>", "linux-sound@vger.kernel.org", MINE, "public words"),
            m4=mail(f"Me <{replies.ME}>", "d@example.org", MINE, "my own"))
        self.assertIn("=== PRIVATE: Re: a patch", out)
        self.assertIn("private words", out)
        self.assertIn("=== list: Re: a patch", out)
        self.assertNotIn("balance", out)
        self.assertNotIn("my own", out)
        self.assertIn("2 answers", out)

    def test_filters(self):
        mails = dict(m1=mail("Dev <d@example.org>", replies.ME, MINE, "private words"),
                     m2=mail("Rev <r@example.org>", "x@lists.linux.dev", MINE, "public words"))
        self.assertNotIn("public words", self.run_main("--private", **mails))
        self.assertNotIn("private words", self.run_main("--from", "REV", **mails))

    def test_control_characters_and_length(self):
        out = self.run_main("--max-lines", "2", m1=mail("D <d@e.org>", replies.ME, MINE,
                                                         "\x1b[2Jone\r\ntwo\r\nthree"))
        self.assertNotIn("\x1b", out)
        self.assertNotIn("three", out)
        self.assertIn("1 more lines", out)

    def test_empty(self):
        self.assertIn("0 answers", self.run_main())

    def test_password_file(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "env"
            file.write_text("# note\nexport GMAIL_APP_PASSWORD='ab cd'\n")
            self.assertEqual(replies.password({}, file), "ab cd")
            with self.assertRaises(SystemExit):
                replies.password({}, Path(folder) / "none")

    def test_refused_login_hides_details(self):
        class Refuses(Box):
            def login(self, user, word):
                raise replies.imaplib.IMAP4.error(f"bad {word}")
        with mock.patch.dict(os.environ, GMAIL_APP_PASSWORD="hush"):
            with self.assertRaises(SystemExit) as caught:
                replies.main([], Refuses)
        self.assertNotIn("hush", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
