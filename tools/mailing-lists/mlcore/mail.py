"""Turn mails into short, safe text. Everything here treats its input as untrusted data."""

import email
import email.header
import email.utils
import html
import re
import unicodedata

TAG = re.compile(r"^\s{0,3}((?:Reviewed|Acked|Tested|Reported|Suggested|Nacked|Signed-off)-(?:by)"
                 r"(?:-stable)?|Nacked-by)\s*:\s*(.+)$", re.I)
VERDICT_TAGS = ("reviewed-by", "acked-by", "tested-by", "nacked-by")
PREFIX = re.compile(r"^\s*(?:(?:re|aw|fwd?)\s*:\s*)*\[([^\]]*)\]\s*", re.I)
REPLY = re.compile(r"^\s*(?:re|aw|antw|sv|fwd?)\s*:\s*", re.I)
COMPATIBLE = re.compile(r"""["'\s]([a-z0-9][a-z0-9.-]{1,30},[a-z0-9][a-z0-9.+_-]{1,60})["'\s;,]""")


def clean(text):
    """Drop control and direction characters that could fool a terminal or a reader."""
    out = []
    for char in str(text or ""):
        if char in "\n\t" or not unicodedata.category(char) in ("Cc", "Cf", "Cs", "Co"):
            out.append(char)
    return "".join(out)


def one_line(text):
    return " ".join(clean(text).split())


def decode_header(value):
    """RFC 2047 text to plain text; broken input comes back as readable as possible."""
    parts = []
    try:
        for chunk, charset in email.header.decode_header(str(value or "")):
            if isinstance(chunk, bytes):
                chunk = decode_bytes(chunk, charset)
            parts.append(chunk)
        return one_line("".join(parts))
    except Exception:
        return one_line(value)


def decode_bytes(data, charset=None):
    for name in (charset, "utf-8"):
        try:
            return data.decode(name) if name else data.decode("utf-8")
        except (LookupError, UnicodeDecodeError, TypeError):
            continue
    return data.decode("latin-1")


def person(value):
    """(name, address) of a From header; the name is never empty."""
    name, address = email.utils.parseaddr(decode_header(value))
    name = one_line(name) or (address.split("@")[0] if address else "") or "(unknown)"
    return name, address


def when(value):
    """Unix time of a Date header, or 0."""
    try:
        return int(email.utils.parsedate_to_datetime(str(value)).timestamp())
    except (TypeError, ValueError, OverflowError, IndexError):
        return 0


def body_text(message):
    """The readable text of a parsed mail."""
    plain, rich = [], []
    for part in message.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment" \
                and part.get_content_maintype() != "text":
            continue
        kind = part.get_content_type()
        if not kind.startswith("text/"):
            continue
        data = part.get_payload(decode=True)
        if data is None:
            data = str(part.get_payload()).encode("utf-8", "replace")
        text = decode_bytes(data, part.get_content_charset())
        (rich if kind == "text/html" else plain).append(text)
    if plain:
        return clean("\n".join(plain).replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"(?is)<(script|style).*?</\1>|<[^>]+>", " ", "\n".join(rich))
    return clean(html.unescape(text))


def parse(raw):
    """A raw mail as a small dict."""
    message = email.message_from_bytes(raw)
    name, address = person(message.get("From"))
    return {
        "subject": decode_header(message.get("Subject")) or "(no subject)",
        "from": name, "address": address,
        "date": when(message.get("Date")),
        "msgid": strip_id(message.get("Message-ID")),
        "refs": ids(f"{message.get('References') or ''} {message.get('In-Reply-To') or ''}"),
        "to": decode_header(", ".join(message.get_all("To", []) + message.get_all("Cc", []))),
        "xref": one_line(message.get("Xref")),
        "text": body_text(message),
    }


def strip_id(value):
    found = ids(str(value or ""))
    return found[0] if found else one_line(value).strip("<>")


def ids(value):
    return re.findall(r"<([^<>\s]+)>", str(value))


def split_patch(text):
    """(description, diff) of a patch mail; the diff is "" for other mails."""
    match = re.search(r"^(?:diff --git |Index: |--- (?:a/|/dev/null))", text, re.M)
    if not match:
        return text, ""
    return text[:match.start()], re.split(r"^-- ?$", text[match.start():], maxsplit=1,
                                          flags=re.M)[0]


def files_of(diff):
    """[(path, added, removed)] of a unified diff."""
    files, old, inside = [], "", 0
    left = right = 0
    for line in diff.split("\n"):
        if left > 0 or right > 0:           # inside a hunk: the lines are contents
            mark = line[:1]
            if mark == "+":
                right -= 1
                files[-1][1] += 1
            elif mark == "-":
                left -= 1
                files[-1][2] += 1
            elif mark != "\\":
                left -= 1
                right -= 1
            continue
        if line.startswith("diff --git "):
            match = re.match(r"diff --git a/(.*?) b/(.*)$", line)
            if match:
                files.append([match.group(2).strip(), 0, 0])
                inside = 1
        elif line.startswith("--- "):
            old = line[4:].split("\t")[0].strip()
        elif line.startswith("+++ "):
            path = line[4:].split("\t")[0].strip()
            path = old if path == "/dev/null" else path
            path = re.sub(r"^[ab]/", "", path)
            if not inside or not files:
                files.append([path, 0, 0])
            inside = 0
        elif files:
            hunk = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", line)
            if hunk:
                left = int(hunk.group(1)) if hunk.group(1) is not None else 1
                right = int(hunk.group(2)) if hunk.group(2) is not None else 1
    return [tuple(item) for item in files]


def added_lines(diff):
    """{path: [added lines]} of a unified diff."""
    result, path = {}, None
    for line in diff.split("\n"):
        if line.startswith("+++ "):
            path = re.sub(r"^b/", "", line[4:].split("\t")[0].strip())
        elif line.startswith("diff --git "):
            path = None
        elif path and path != "/dev/null" and line.startswith("+"):
            result.setdefault(path, []).append(line[1:])
    return result


def tags_of(text):
    """Review tags that the author wrote himself, so not those in quoted lines."""
    result = []
    for line in split_patch(text)[0].split("\n"):
        match = TAG.match(line)
        if match and not line.lstrip().startswith(">"):
            result.append((match.group(1).capitalize(), one_line(match.group(2))))
    return result


def trim_quotes(text, keep=3):
    """Shorten every quoted block to its last lines: replies answer what stands right above."""
    out, block = [], []

    def flush():
        real = [line for line in block if line.strip("> \t")]
        if len(real) > keep + 1:
            out.append(f"> [... {len(real) - keep} quoted lines]")
            out.extend(real[-keep:])
        else:
            out.extend(real)
        block.clear()

    for line in text.split("\n"):
        if line.startswith(">"):
            block.append(line.rstrip())
            continue
        if block:
            flush()
        out.append(line.rstrip())
    trailing = bool(block)
    if trailing:
        real = [line for line in block if line.strip("> \t")]
        out.append(f"> [... {len(real)} quoted lines, no text after them]")
    text = "\n".join(out)
    text = re.split(r"^-- $|^_{20,}$", text, maxsplit=1, flags=re.M)[0]
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def drop_diffstat(text):
    """A patch description without the file list that git adds to it."""
    return re.sub(r"(?m)^ (?:\S.* \| +(?:\d+ [+-]*|\d+|Bin .*)|\d+ files? changed.*"
                  r"|(?:create|delete|rename|mode) .*)\n?", "", text + "\n").rstrip()


def shorten(text, limit, hint):
    """At most `limit` lines, with a note on how to see the rest."""
    lines = text.split("\n")
    lines = [line if len(line) <= 400 else line[:400] + " [... long line cut]" for line in lines]
    if limit and len(lines) > limit:
        lines = lines[:limit] + [f"[... {len(lines) - limit} more lines; {hint}]"]
    return "\n".join(lines)


def split_subject(subject):
    """{title, version, number, total, is_patch, is_reply} of a subject."""
    subject = one_line(subject)
    reply = bool(REPLY.match(subject))
    rest, tags = subject, []
    while True:
        match = PREFIX.match(rest)
        if not match:
            break
        tags.append(match.group(1))
        rest = rest[match.end():]
    rest = REPLY.sub("", rest)
    flat = " ".join(tags).replace(",", " ")
    version = re.search(r"\bv(\d+)(?:\.\d+)?\b", flat, re.I)
    number = re.search(r"\b(\d+)/(\d+)\b", flat)
    return {
        "title": rest.strip() or subject, "tags": flat, "reply": reply,
        "version": int(version.group(1)) if version else 1,
        "number": int(number.group(1)) if number else None,
        "total": int(number.group(2)) if number else None,
        "patch": bool(re.search(r"\b(patch|rfc|rft|resend)", flat, re.I) or number or version),
    }


def key(title):
    """A title in a form that compares equal across versions and list rewrites."""
    return re.sub(r"[^a-z0-9]+", " ", split_subject(title)["title"].lower()).strip()


def compatibles(diff):
    """Compatible strings on added lines."""
    found = set()
    for lines in added_lines(diff).values():
        for line in lines:
            found.update(COMPATIBLE.findall(f" {line} "))
    return sorted(found)
