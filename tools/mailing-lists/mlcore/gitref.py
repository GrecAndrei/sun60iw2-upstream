"""Is a patch already in a git ref? Reads only; never fetches."""

import datetime
import re
import subprocess
from pathlib import Path

from .mail import added_lines, files_of, key
from .net import BadRequest, CouldNotLook


class GitRef:
    def __init__(self, folder, ref):
        self.folder, self.ref = folder, ref
        self.log = None
        if ref.startswith("-"):
            raise BadRequest(f"not a git ref: {ref}")
        self.commit = self.git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}",
                               why=f"no ref '{ref}' in this repository").strip()
        self.cuts = self.shallow_cuts()

    def shallow_cuts(self):
        """Commits in this repository whose parents are missing."""
        if self.git("rev-parse", "--is-shallow-repository").strip() != "true":
            return set()
        folder = Path(self.folder) / self.git("rev-parse", "--git-common-dir").strip()
        try:
            return set((folder / "shallow").read_text().split())
        except OSError as error:
            raise CouldNotLook(f"cannot read the list of missing history: {error}") from None

    def git(self, *args, why=None, data=None, fine=(0,)):
        try:
            done = subprocess.run(["git", "-C", self.folder, *args], input=data,
                                  capture_output=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise CouldNotLook(f"git failed: {error}") from None
        if done.returncode not in fine:
            text = done.stderr.decode("utf-8", "replace").strip().split("\n")[0]
            raise CouldNotLook(why or f"git {args[0]} failed: {text}")
        return done.stdout.decode("utf-8", "replace")

    def commits(self, since):
        """([(hash, subject, author, date, message-ids in the message)], complete).

        A shallow repository knows the files of the ref but not every commit. "complete" is
        False when one of the walked commits has its parents cut off: a commit that is only
        missing here must not be reported as "not merged"."""
        if self.log is None or self.log[0] > since:
            text = self.git("log", f"--since={since}",
                            "--format=%H%x1f%s%x1f%an%x1f%cs%x1f%P%x1f%b%x1e", self.commit)
            rows, complete = [], self.commit not in self.cuts
            for entry in text.split("\x1e"):
                parts = entry.strip("\n").split("\x1f")
                if len(parts) != 6:
                    continue
                complete = complete and parts[0] not in self.cuts
                if " " not in parts[4]:
                    rows.append((*parts[:4], set(re.findall(r"[\w.+=$%-]+@[\w.-]+", parts[5]))))
            self.log = (since, rows, complete)
        return self.log[1:]

    def patch_id(self, diff):
        text = self.git("patch-id", "--stable", data=diff.encode("utf-8", "replace"))
        return text.split()[0] if text.split() else None

    def patch_ids(self, hashes):
        found = {}
        for commit in hashes:
            text = self.git("diff-tree", "-p", commit)
            found[commit] = self.patch_id(text)
        return found

    def content(self, diff):
        """(added lines found in the ref, all added lines, {file: "missing"|"n/m"})."""
        hit = total = 0
        files = {}
        for path, lines in added_lines(diff).items():
            lines = [" ".join(line.split()) for line in lines]
            lines = [line for line in lines if len(line) > 5]
            try:
                there = self.git("show", f"{self.commit}:{path}")
            except CouldNotLook:
                files[path] = "file not in the ref"
                total += len(lines)
                continue
            known = {" ".join(line.split()) for line in there.split("\n")}
            good = sum(line in known for line in lines)
            files[path] = f"{good}/{len(lines)}"
            hit += good
            total += len(lines)
        return hit, total, files

    def check(self, title, diff, msgid, since):
        """A dict with the verdict for one patch."""
        rows, complete = self.commits(since)
        result = {"title": title, "ref": self.ref, "commit": None, "by": None,
                  "history_complete": complete}
        if diff:
            hit, total, files = self.content(diff)
            result.update(lines_there=hit, lines=total, files=files)
        share = result.get("lines_there", 0) / result["lines"] if result.get("lines") else None
        same = [row for row in rows if msgid and msgid in row[4]]
        result["by"] = "message-id in the commit" if same else None
        if not same:
            same = [row for row in rows if key(row[1]) == key(title)]
            result["by"] = "subject" if same else None
        if diff and (same or (share or 0) >= 0.5):
            mine = self.patch_id(diff)
            hashes = [row[0] for row in same][:20]
            if not same:            # perhaps merged under another subject
                paths = [path for path, _, _ in files_of(diff)][:50]
                hashes = self.git("log", "--no-merges", f"--since={since}", "--format=%H",
                                  "--max-count=100", self.commit, "--", *paths).split()
            for commit, other in self.patch_ids(hashes).items():
                if mine and other == mine:
                    same = [row for row in rows if row[0] == commit] or same
                    result["by"] = f"{result['by'] or 'patch-id'}, identical change"
                    break
        if same:
            row = same[0]
            result.update(commit=row[0], subject=row[1], author=row[2], date=row[3])
        if result["commit"]:
            result["verdict"] = "merged"
        elif share is not None and share >= 0.95:
            result["verdict"] = "content is there"
        elif share is not None and share >= 0.5:
            result["verdict"] = "partly there"
        elif share is None and not result["history_complete"]:
            result["verdict"] = "unknown"
        else:
            result["verdict"] = "not there"
        return result

    def grep(self, words, paths=()):
        """[path:line] of a fixed string in the ref; an empty list means "not there"."""
        text = self.git("grep", "-n", "-i", "-F", "-I", "-e", words, self.commit, "--", *paths,
                        fine=(0, 1))
        return [line.split(":", 1)[1] for line in text.split("\n") if ":" in line]
