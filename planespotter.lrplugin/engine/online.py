"""Look up a registration at adsbdb.com.

Only the registration is sent. Answers are kept in a small database of their own, so that
setup.ps1 does not erase them. Nothing here raises: a search that fails is no answer.
"""
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from registry import TYPE_CODE, normalise

URL = "https://api.adsbdb.com/v0/aircraft/"
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "online.sqlite")
USER_AGENT = "generic-client"
TIMEOUT = 5          # seconds
INTERVAL = 1.0       # seconds between requests
MAX_FAILURES = 3     # then no more requests in this batch
MAX_REPLY = 65536    # bytes
UNKNOWN_FOR = 30 * 24 * 3600  # seconds that "unknown" is remembered
SENDABLE = re.compile(r"[A-Z0-9]{1,8}(-[A-Z0-9]{1,6})?")


@dataclass
class Answer:
    registration: str
    type: str
    name: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # never to another address


class Online:
    def __init__(self, cache=CACHE, url=URL, opener=None, clock=time.monotonic,
                 sleep=time.sleep):
        self.url = url
        self.opener = opener or urllib.request.build_opener(_NoRedirect)
        self.clock, self.sleep = clock, sleep
        self.last = None
        self.failures = 0
        self.stopped = False
        try:
            self.cache = sqlite3.connect(cache)
            self.cache.execute("CREATE TABLE IF NOT EXISTS answers (asked TEXT PRIMARY KEY, "
                               "registration TEXT, type TEXT, name TEXT, time REAL)")
        except Exception as error:
            print(f"online: no cache: {error!r}", file=sys.stderr)
            self.cache = None

    def close(self):
        if self.cache:
            self.cache.close()

    def lookup(self, registration):
        """The Answer for the registration, or None."""
        if not SENDABLE.fullmatch(registration):
            return None
        try:
            row = self._cached(registration)
            if row is None:
                if self.stopped:
                    return None
                row = self._request(registration)
                if row is None:
                    return None
                self._store(registration, row)
            return Answer(*row) if row[1] else None
        except Exception as error:  # a search must never break the batch
            print(f"online: {registration}: {error!r}", file=sys.stderr)
            return None

    def _cached(self, asked):
        if not self.cache:
            return None
        try:
            row = self.cache.execute("SELECT registration, type, name, time FROM answers "
                                     "WHERE asked = ?", (asked,)).fetchone()
        except sqlite3.Error:
            return None
        if row and (row[1] or time.time() - row[3] < UNKNOWN_FOR):
            return row[:3]
        return None

    def _store(self, asked, row):
        if not self.cache:
            return
        try:
            with self.cache:
                self.cache.execute("INSERT OR REPLACE INTO answers VALUES (?, ?, ?, ?, ?)",
                                   (asked, *row, time.time()))
        except sqlite3.Error as error:
            print(f"online: cache: {error!r}", file=sys.stderr)

    def _request(self, registration):
        """(registration, type, name), with an empty type for unknown; None on failure."""
        if self.last is not None:
            wait = self.last + INTERVAL - self.clock()
            if wait > 0:
                self.sleep(wait)
        request = urllib.request.Request(self.url + urllib.parse.quote(registration, safe=""),
                                         headers={"User-Agent": USER_AGENT})
        try:
            with self.opener.open(request, timeout=TIMEOUT) as response:
                reply = response.read(MAX_REPLY + 1)
            if len(reply) > MAX_REPLY:
                raise ValueError("the reply is too long")
            aircraft = json.loads(reply)["response"]["aircraft"]
            found = str(aircraft["registration"]).strip().upper()
            code = str(aircraft["icao_type"]).strip().upper()
            if normalise(found) != normalise(registration) or not TYPE_CODE.fullmatch(code):
                return "", "", ""  # not an answer to the question
            name = " ".join(f"{aircraft.get('manufacturer') or ''} "
                            f"{aircraft.get('type') or ''}".split())
            return found, code, name
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return "", "", ""
            if error.code == 429:
                self.stopped = True
            self._failed(registration, error)
        except Exception as error:
            self._failed(registration, error)
        finally:
            self.last = self.clock()
        return None

    def _failed(self, registration, error):
        self.failures += 1
        if self.failures >= MAX_FAILURES:
            self.stopped = True
        print(f"online: {registration}: {error!r}"
              + ("; no more searches in this batch" if self.stopped else ""), file=sys.stderr)
