"""Patchwork REST API, with its silent traps closed.

Patchwork answers "200, empty list" for an unknown project, state, submitter or date, and
ignores unknown parameters. So projects are checked against the server's own list first, and
state and submitter are filtered here instead of being sent.
"""

import re
import urllib.parse

from .mail import clean, key, one_line, split_subject
from .net import BadRequest, CouldNotLook, NotFound

SERVERS = {
    "kernel": "https://patchwork.kernel.org/api/1.3",
    "ozlabs": "https://patchwork.ozlabs.org/api/1.2",
    "linuxtv": "https://patchwork.linuxtv.org/api/1.2",
}
# Projects that exist on two servers: the one that is still fed (checked 2026-12-28).
HOME = {"linux-gpio": "ozlabs", "linux-pwm": "ozlabs", "linux-i2c": "ozlabs",
        "uboot": "ozlabs", "linux-ide": "ozlabs", "opensbi": "ozlabs"}
STALE = {("ozlabs", "netdev"), ("ozlabs", "devicetree-bindings"), ("ozlabs", "linux-imx"),
         ("ozlabs", "rtc-linux")}
ALIASES = {"netdev": "netdevbpf", "bpf": "netdevbpf", "linux-sound": "alsa-devel",
           "linux-spi": "spi-devel-general", "linux-bluetooth": "bluetooth",
           "dmaengine": "linux-dmaengine", "linux-devicetree": "devicetree",
           "u-boot": "uboot", "soc": "linux-soc"}
PAGE = 250


class Patchwork:
    def __init__(self, http, page=PAGE):
        self.http, self.page = http, page

    def url(self, server, path, params=()):
        query = urllib.parse.urlencode(params)
        return f"{SERVERS[server]}/{path}/" + (f"?{query}" if query else "")

    def pages(self, server, path, params=(), limit=None, max_age=3600):
        """All entries over all pages: (entries, complete)."""
        url = self.url(server, path, list(params) + [("per_page", self.page)])
        home = urllib.parse.urlsplit(SERVERS[server])
        found, seen = [], set()
        while True:
            if url in seen:
                raise CouldNotLook(f"the paging of {home.hostname} runs in a circle: {url}")
            seen.add(url)
            try:
                data, link = self.http.get_json(url, max_age)
            except NotFound:
                raise CouldNotLook(f"the page list changed or is wrong: {url}") from None
            if not isinstance(data, list):
                raise CouldNotLook(f"expected a list from {url}")
            found += [item for item in data if isinstance(item, dict)]
            following = re.search(r'<([^<>]+)>;\s*rel="next"', link)
            if limit and len(found) >= limit:
                return found[:limit], not following and len(found) <= limit
            if not following:
                # Without a Link header a full page may hide more.
                if not link and len(data) >= self.page:
                    raise CouldNotLook(f"a full page without a link to the next one: {url}")
                return found, True
            target = urllib.parse.urlsplit(following.group(1))
            if target.hostname != home.hostname:
                raise CouldNotLook(f"the next page is on another server: {target.hostname}")
            url = target._replace(scheme="https").geturl()

    def projects(self, server):
        entries, _ = self.pages(server, "projects", max_age=7 * 86400)
        return {item.get("link_name") or "": item for item in entries}

    def resolve(self, name):
        """'linux-gpio', 'ozlabs:linux-gpio' or a list address -> (server, link_name)."""
        server, _, wanted = name.rpartition(":")
        wanted = wanted.split("@")[0] if "@" in wanted else wanted
        if server and server not in SERVERS:
            raise BadRequest(f"unknown Patchwork server '{server}'; known: {', '.join(SERVERS)}")
        if not server:
            wanted = ALIASES.get(wanted, wanted)
            server = HOME.get(wanted, "kernel")
        known = self.projects(server)
        if wanted in known:
            return server, wanted
        near = sorted(link for link in known if wanted.replace("linux-", "") in link)
        raise BadRequest(f"no project '{wanted}' on {server}"
                         + (f"; similar: {', '.join(near[:8])}" if near else "")
                         + "; see the 'places' command")

    def search(self, project, words, kind="patches", since=None, before=None, limit=None):
        server, name = self.resolve(project)
        params = [("project", name), ("order", "-date")]
        if words:
            params.append(("q", words))
        if since:
            params.append(("since", since + "T00:00:00"))
        if before:
            params.append(("before", before + "T00:00:00"))
        found, complete = self.pages(server, kind, params, limit)
        for item in found:
            item["_server"] = server
        return found, complete

    def one(self, server, kind, number, max_age=3600):
        data, _ = self.http.get_json(self.url(server, f"{kind}/{int(number)}"), max_age)
        if not isinstance(data, dict) or not data.get("id"):
            raise CouldNotLook(f"unexpected answer for {kind} {number} on {server}")
        data["_server"] = server
        return data

    def comments(self, server, kind, number):
        found, _ = self.pages(server, f"{kind}/{int(number)}/comments")
        return found

    def by_msgid(self, server, msgid):
        for kind in ("patches", "covers"):
            found, _ = self.pages(server, kind, [("msgid", msgid.strip("<>"))])
            if found:
                return kind, found[0]
        return None, None

    def versions(self, series):
        """Other versions of a series, by its name and by the titles of its patches."""
        server = series["_server"]
        project = f"{server}:{(series.get('project') or {}).get('link_name')}"
        name = series_name(series)
        who = submitter(series)
        titles = [item.get("name") for item in series.get("patches") or []]
        known = {}
        queries = [("series", search_words(name))] if name else []
        for title in titles[:4]:
            queries.append(("patches", search_words(split_subject(title or "")["title"])))
        for kind, words in queries:
            if not words:
                continue
            found, _ = self.search(project, words, kind)
            for item in found:
                if kind == "series":
                    if key(series_name(item)) == key(name) or submitter(item) == who \
                            and key(name) in key(series_name(item)):
                        known[item["id"]] = item
                elif key(item.get("name") or "") in {key(title or "") for title in titles}:
                    for entry in item.get("series") or []:
                        entry.setdefault("submitter", item.get("submitter"))
                        known.setdefault(entry["id"], entry)
        known[series["id"]] = series
        return sorted(known.values(), key=lambda item: (item.get("date") or "", item["id"]))


def search_words(title):
    """A title as Patchwork search words; commas and quotes have a meaning there."""
    return " ".join(re.sub(r"[,\"'\x00]", " ", title).split())


def submitter(item):
    who = item.get("submitter") or {}
    return one_line(who.get("name") or who.get("email") or "(unknown)")


def series_name(series):
    name = series.get("name")
    if not name and series.get("patches"):
        name = split_subject(series["patches"][0].get("name") or "")["title"]
    return one_line(name or "(no name)")


def text_of(item):
    return clean(item.get("content") or "")
