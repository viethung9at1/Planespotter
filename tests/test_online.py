"""online.py against a local stand-in for adsbdb.com."""
import io
import json
import socket
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import online


def reply(registration="B-16740", code="B77W"):
    return json.dumps({"response": {"aircraft": {
        "type": "777 300ER", "icao_type": code, "manufacturer": "Boeing",
        "registration": registration}}}).encode()


class Opener:
    """Answers each request with the next of `answers`: bytes, a status or an error."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request.full_url, request.get_header("User-agent"), timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "", {}, None)
        if isinstance(answer, BaseException):
            raise answer
        return io.BytesIO(answer)


class Clock:
    def __init__(self):
        self.now, self.slept = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def make(tmp_path, *answers):
    clock = Clock()
    opener = Opener(*answers)
    return online.Online(str(tmp_path / "online.sqlite"), opener=opener, clock=clock,
                         sleep=clock.sleep), opener, clock


def test_found_then_cached(tmp_path):
    search, opener, _ = make(tmp_path, reply())
    expected = online.Answer("B-16740", "B77W", "Boeing 777 300ER")
    assert search.lookup("B-16740") == expected == search.lookup("B-16740")
    assert opener.requests == [
        ("https://api.adsbdb.com/v0/aircraft/B-16740", "generic-client", 5)]
    search.close()
    again, opener, _ = make(tmp_path)
    assert again.lookup("B-16740") == expected and opener.requests == []


def test_unknown_is_remembered_for_30_days(tmp_path, monkeypatch):
    search, opener, _ = make(tmp_path, 404, 404)
    monkeypatch.setattr(online.time, "time", lambda: 1_000_000.0)
    assert search.lookup("XX-ABC") is None and search.lookup("XX-ABC") is None
    assert len(opener.requests) == 1 and search.failures == 0
    monkeypatch.setattr(online.time, "time", lambda: 1_000_000.0 + 31 * 86400)
    search.lookup("XX-ABC")
    assert len(opener.requests) == 2


@pytest.mark.parametrize("answer", [reply("B-16741"), reply(code=""), reply(code="B77W/x")])
def test_an_answer_that_does_not_fit_is_unknown(tmp_path, answer):
    assert make(tmp_path, answer)[0].lookup("B-16740") is None


@pytest.mark.parametrize("answer", [socket.timeout(), urllib.error.URLError("no network"),
                                    500, b"not json", b"x" * 70000],
                         ids=["timeout", "offline", "server error", "not json", "too long"])
def test_a_failure_is_no_answer_and_is_not_cached(tmp_path, answer):
    search, opener, _ = make(tmp_path, answer, reply())
    assert search.lookup("B-16740") is None and search.failures == 1
    assert search.lookup("B-16740").type == "B77W"


def test_stops_after_three_failures(tmp_path):
    search, opener, _ = make(tmp_path, 500, 500, 500)
    for number in range(5):
        assert search.lookup(f"XX-AB{number}") is None
    assert len(opener.requests) == 3


def test_stops_at_once_on_too_many_requests(tmp_path):
    search, opener, _ = make(tmp_path, 429)
    assert search.lookup("XX-ABC") is None and search.lookup("XX-ABD") is None
    assert len(opener.requests) == 1


def test_one_request_a_second(tmp_path):
    search, _, clock = make(tmp_path, 404, 404)
    search.lookup("XX-ABC")
    clock.now += 0.25
    search.lookup("XX-ABD")
    assert clock.slept == [0.75]


@pytest.mark.parametrize("text", ["", "b-16740", "B-16740/..", "A B", "B-1?x=1", "B-1-2"])
def test_only_a_registration_is_ever_sent(tmp_path, text):
    search, opener, _ = make(tmp_path)
    assert search.lookup(text) is None and opener.requests == []


def test_a_broken_cache_does_not_stop_the_search(tmp_path):
    (tmp_path / "online.sqlite").write_bytes(b"not a database" * 100)
    assert make(tmp_path, reply())[0].lookup("B-16740").type == "B77W"


def test_over_http_and_no_redirects(tmp_path):
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            if self.path.endswith("B-16740"):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(reply())
            else:
                self.send_response(302)
                self.send_header("Location", "/v0/aircraft/B-16740")
                self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        search = online.Online(str(tmp_path / "online.sqlite"),
                               url=f"http://127.0.0.1:{server.server_port}/v0/aircraft/",
                               sleep=lambda seconds: None)
        assert search.lookup("B-16740").registration == "B-16740"
        assert search.lookup("XX-ABC") is None and search.failures == 1
        assert asked == ["/v0/aircraft/B-16740", "/v0/aircraft/XX-ABC"]
    finally:
        server.shutdown()
        server.server_close()
