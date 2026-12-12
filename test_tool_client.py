"""Exercise HTTP serialization and parsing locally, with no external service."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
from threading import Event, Thread
import unittest
from unittest.mock import patch

from tool_client import check_reading
from trace_eval import REVIEW


def sample(source, current):
    return 200, json.dumps({"status": "ok", "source": source,
                            "current_ma": current, "limit_ma": 12}).encode()


class ToolClientTests(unittest.TestCase):
    def setUp(self):
        self.paths = []
        self.replies = []
        release = Event()
        paths, replies = self.paths, self.replies

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                paths.append(self.path)
                code, body = replies.pop(0) if replies else (500, b"")
                if code is None:  # Withhold headers until both client deadlines pass.
                    release.wait(5)
                    return
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        except PermissionError:
            # Restricted runners may deny bind(). Keep real HTTP over a socket pair.
            self.port = 0
            threads = []

            def join_workers():
                for worker in threads:
                    worker.join(1)

            self.addCleanup(join_workers)

            def connect(connection):
                address = connection.host, connection.port
                self.assertEqual(address, ("127.0.0.1", self.port))
                client, peer = socket.socketpair()
                client.settimeout(connection.timeout)
                connection.sock = client

                def serve():
                    with peer:
                        Handler(peer, address, None)

                thread = Thread(target=serve, daemon=True)
                thread.start()
                threads.append(thread)

            local = patch("tool_client.HTTPConnection.connect", connect)
            local.start()
            self.addCleanup(local.stop)
        else:
            self.port = server.server_port
            thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join)
            self.addCleanup(server.shutdown)
        self.addCleanup(release.set)

    def test_latest_at_limit_passes(self):
        self.replies.append(sample("b0", 12))
        self.assertEqual(check_reading(self.port, "B", "L"),
                         {"source": "b0", "current_ma": 12, "outcome": "pass"})
        self.assertEqual(self.paths, ["/latest_reading?run=B&side=L"])

    def test_previous_reading_over_limit(self):
        self.replies.append(sample("a0", 17))
        self.assertEqual(check_reading(self.port, "A", "L", "previous"),
                         {"source": "a0", "current_ma": 17, "outcome": "fail"})
        self.assertEqual(self.paths, ["/previous_reading?run=A&side=L"])

    def test_invalid_scope_never_contacts_tool(self):
        for args in [("", "L", "latest"), ("A", "X", "latest"), ("B", "R", "oldest")]:
            with self.assertRaises(ValueError):
                check_reading(self.port, *args)
        self.assertEqual(self.paths, [])

    def test_timeout_then_success_repeats_same_query(self):
        self.replies.extend([(504, b""), sample("b1", 13)])
        self.assertEqual(check_reading(self.port, "B", "R"),
                         {"source": "b1", "current_ma": 13, "outcome": "fail"})
        self.assertEqual(self.paths, ["/latest_reading?run=B&side=R"] * 2)

    def test_two_socket_timeouts_require_review(self):
        self.replies.extend([(None, b""), (None, b""), sample("d0", 0)])
        self.assertEqual(check_reading(self.port, "D", "R", timeout=0.35), REVIEW)
        self.assertEqual(len(self.paths), 2)

    def test_http_error_no_retry_even_with_valid_body(self):
        self.replies.append((400, sample("a2", 9)[1]))
        self.assertEqual(check_reading(self.port, "A", "R"), REVIEW)
        self.assertEqual(len(self.paths), 1)

    def test_malformed_and_ambiguous_json(self):
        for body in [b"{", b'{"status":"ok","status":"ok","source":"a2","current_ma":9,"limit_ma":12}']:
            self.replies.append((200, body))
            self.assertEqual(check_reading(self.port, "A", "R"), REVIEW)
        self.assertEqual(len(self.paths), 2)

    def test_same_value_wrong_ear(self):
        self.replies.append(sample("a1", 9))
        self.assertEqual(check_reading(self.port, "A", "R"), REVIEW)
        self.assertEqual(len(self.paths), 1)

    def test_empty_and_missing_measurements(self):
        self.replies.extend([(200, b'{"status":"empty"}'), sample("c1", None)])
        self.assertEqual(check_reading(self.port, "B", "L", "previous"), REVIEW)
        self.assertEqual(check_reading(self.port, "C", "L"), REVIEW)
        self.assertEqual(len(self.paths), 2)

    def test_false_is_not_zero(self):
        self.replies.extend([sample("d0", False), sample("d0", 0)])
        self.assertEqual(check_reading(self.port, "D", "R"), REVIEW)
        self.assertEqual(check_reading(self.port, "D", "R"),
                         {"source": "d0", "current_ma": 0, "outcome": "pass"})
