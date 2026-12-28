#!/usr/bin/env python3
"""Show the answers to your own patches and mails from your Gmail, private ones too.

usage: replies.py [--days N] [--from TEXT] [--private] [--max-lines N]

The mailbox is opened read-only: nothing is sent, changed or marked as read. Only mails that
answer one of your own mails are shown. The app password comes from GMAIL_APP_PASSWORD or
from ~/.config/secrets/gmail.env, and goes nowhere but to Gmail.
"""
import argparse
import datetime
import email
import email.policy
import email.utils
import imaplib
import os
import re
import shlex
import sys
from pathlib import Path

SERVER = "imap.gmail.com"
ME = "alex092lap@gmail.com"
SECRETS = Path.home() / ".config/secrets/gmail.env"
LISTS = re.compile(r"@(lists\.|vger\.kernel\.org|googlegroups\.com|alsa-project\.org)", re.I)
FIELDS = "(BODY.PEEK[HEADER.FIELDS (FROM TO CC SUBJECT DATE IN-REPLY-TO REFERENCES)])"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def password(environment=os.environ, secrets=SECRETS):
    found = environment.get("GMAIL_APP_PASSWORD")
    if not found and secrets.is_file():
        for word in shlex.split(secrets.read_text(), comments=True):
            name, _, value = word.partition("=")
            if name == "GMAIL_APP_PASSWORD":
                found = value
    if not found:
        sys.exit(f"no GMAIL_APP_PASSWORD in the environment or in {secrets}")
    return found


def parse(raw):
    return email.message_from_bytes(raw, policy=email.policy.default)


def header(mail, name):
    try:
        return str(mail.get(name, ""))
    except (ValueError, IndexError, AttributeError):  # broken headers do exist
        return ""


def answers_me(mail):
    thread = header(mail, "In-Reply-To") + " " + header(mail, "References")
    return ME + ">" in thread and ME not in header(mail, "From")


def is_private(mail):
    return not LISTS.search(header(mail, "To") + header(mail, "Cc"))


def clean(text):
    """No control characters: a mail must not steer the terminal."""
    return "".join(c for c in text if c in "\n\t" or c.isprintable())


def body(mail):
    part = mail.get_body(("plain", "html"))
    if part is None:
        return "(no text)"
    try:
        text = part.get_content()
    except (LookupError, UnicodeError):
        text = part.get_payload(decode=True).decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        text = re.sub(r"(?s)<(style|script).*?</\1>|<[^>]+>", "", text)
    return clean(text.replace("\r\n", "\n")).strip()


def fetched(answer):
    """The mails in an answer to FETCH, by number"""
    return {part[0].split()[0]: part[1] for part in answer if isinstance(part, tuple)}


def all_mail(box):
    """The folder with everything; its name depends on the language."""
    for line in box.list()[1]:
        if line and b"\\All" in line:
            return line.decode().rsplit(' "/" ', 1)[-1]
    return "INBOX"


def replies(box, days, today):
    status, _ = box.select(all_mail(box), readonly=True)
    if status != "OK":
        sys.exit("cannot open the mailbox")
    first = today - datetime.timedelta(days=days)
    numbers = box.search(None, "SINCE", f"{first.day}-{MONTHS[first.month - 1]}-{first.year}")[1][0]
    if not numbers:
        return
    heads = fetched(box.fetch(numbers.replace(b" ", b",").decode(), FIELDS)[1])
    for number in sorted(heads, key=int):
        if answers_me(parse(heads[number])):
            for raw in fetched(box.fetch(number.decode(), "(BODY.PEEK[])")[1]).values():
                yield parse(raw)


def show(mail, max_lines):
    kind = "PRIVATE" if is_private(mail) else "list"
    print(f"=== {kind}: {clean(header(mail, 'Subject'))}")
    for name in ("From", "To", "Cc", "Date", "Message-ID"):
        if header(mail, name):
            print(f"{name}: {clean(header(mail, name))}")
    for part in mail.iter_attachments():
        print(f"Attachment (not opened): {clean(part.get_filename() or part.get_content_type())}")
    lines = body(mail).splitlines()
    print("", *lines[:max_lines or None], sep="\n")
    if max_lines and len(lines) > max_lines:
        print(f"[{len(lines) - max_lines} more lines, see --max-lines 0]")
    print()


def main(arguments=None, connect=imaplib.IMAP4_SSL):
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--days", type=int, default=3)
    options.add_argument("--from", dest="sender", default="", metavar="TEXT")
    options.add_argument("--private", action="store_true", help="leave out mails to a list")
    options.add_argument("--max-lines", type=int, default=300)
    options = options.parse_args(arguments)

    box = connect(SERVER)
    try:
        box.login(ME, password())
    except imaplib.IMAP4.error:
        sys.exit("Gmail refused the app password")  # without the details of the login
    count = 0
    try:
        for mail in replies(box, options.days, datetime.date.today()):
            if options.sender.lower() not in header(mail, "From").lower():
                continue
            if options.private and not is_private(mail):
                continue
            show(mail, options.max_lines)
            count += 1
    finally:
        box.logout()
    print(f"{count} answers in the last {options.days} days")


if __name__ == "__main__":
    main()
