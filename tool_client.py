"""Check a loopback HTTP tool response against the synthetic earbud log."""
from http.client import HTTPConnection, HTTPException
import json
import socket
from urllib.parse import urlencode

from logcheck import invalid_number, load, text, unique_pairs
from trace_eval import EVENTS, REVIEW, TOOLS, history, matches, read_sample


def _get(port, path, timeout):
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", path, headers={"Accept": "application/json"})
        response = connection.getresponse()
        if response.status in (408, 504):
            raise TimeoutError
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("unexpected HTTP response")
        return json.loads(response.read().decode("utf-8"), object_pairs_hook=unique_pairs,
                          parse_constant=invalid_number)
    finally:
        connection.close()


def check_reading(port, run, side, which="latest", timeout=2.0):
    """Retry a timeout once. Hand off any unresolved or inconsistent reading."""
    if not text(run) or side not in ("L", "R") or which not in tuple(TOOLS):
        raise ValueError("invalid reading request")
    request = {"run": run, "side": side, "which": which}
    expected = read_sample(history(load(EVENTS)["events"]), request, False)
    path = "/" + TOOLS[which] + "?" + urlencode({"run": run, "side": side})
    for _ in range(2):
        try:
            result = _get(port, path, timeout)
        except (TimeoutError, socket.timeout):
            continue
        except (OSError, HTTPException, ValueError):
            break
        if matches(result, {"status": "timeout"}):
            continue
        if not matches(result, expected) or result["status"] != "ok" or result["current_ma"] is None:
            break
        value = result["current_ma"]
        return {"outcome": "fail" if value > result["limit_ma"] else "pass",
                "source": result["source"], "current_ma": value}
    return REVIEW.copy()
