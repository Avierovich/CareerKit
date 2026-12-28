"""Explicit, anonymous public posting reads. No cookies, redirects, or retries."""

import http.client
import json
import re
import time


BOARDS = {
    "greenhouse": ("boards-api.greenhouse.io", "/v1/boards/{}/jobs?content=true"),
    "lever": ("api.lever.co", "/v0/postings/{}?mode=json"),
}
MAX_BYTES = 4 * 1024 * 1024
SOCKET_TIMEOUT = 8
READ_WINDOW = 20


def _read_board(host, path):
    # HTTPSConnection uses verified TLS and does not consult a proxy, netrc,
    # browser session or redirect handler. Only the static board route is sent.
    conn = http.client.HTTPSConnection(host, timeout=SOCKET_TIMEOUT)
    deadline = time.monotonic() + READ_WINDOW
    try:
        conn.request("GET", path, headers={"Accept": "application/json", "User-Agent": "CareerKit"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Board returned HTTP {response.status}; check the organization or try manual review")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Unsupported board response encoding")
        content_type = response.getheader("Content-Type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise ValueError("Board did not return JSON")
        length = response.getheader("Content-Length")
        if length is not None:
            if not re.fullmatch(r"[0-9]{1,15}", length) or int(length) > MAX_BYTES:
                raise ValueError("Invalid or oversized board response length")
        body = bytearray()
        while time.monotonic() < deadline:
            part = response.read1(min(65536, MAX_BYTES + 1 - len(body)))
            if not part:
                break
            body.extend(part)
            if len(body) > MAX_BYTES:
                raise ValueError("Board response exceeded the size limit")
        else:
            raise ValueError("Board read exceeded the time limit")
        if length is not None and len(body) != int(length):
            raise ValueError("Incomplete board response")
        try:
            return json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            raise ValueError("Board returned invalid JSON") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("Public board unavailable; verify connectivity or use job.import") from exc
    finally:
        conn.close()


def fetch(payload):
    """Return a validated input for job.import; never send candidate/workspace data."""
    if not isinstance(payload, dict) or payload.get("approved") is not True:
        raise ValueError("Public board access requires explicit approved: true")
    if set(payload) - {"provider", "organization", "company", "approved", "run_id", "source", "startup"}:
        raise ValueError("Unsupported fields: use a board slug only, never URLs or credentials")
    provider = payload.get("provider")
    if not isinstance(provider, str) or provider not in BOARDS:
        raise ValueError("Expected provider greenhouse or lever")
    slug = payload.get("organization")
    if not isinstance(slug, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", slug):
        raise ValueError("Invalid organization slug")
    if ("run_id" in payload) != ("source" in payload):
        raise ValueError("Set both run_id and source, or neither")
    for field in ("company", "run_id", "source"):
        if field == "company" or field in payload:
            if not isinstance(payload.get(field), str) or not payload[field].strip():
                raise ValueError(f"Expected nonempty {field}")
    if not isinstance(payload.get("startup", False), bool):
        raise ValueError("Expected boolean startup")
    host, path = BOARDS[provider]
    data = _read_board(host, path.format(slug))
    if provider == "greenhouse":
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise ValueError("Unexpected Greenhouse board response")
        count = data.get("meta", {}).get("total") if isinstance(data.get("meta"), dict) else None
        if count is not None and count != len(data["jobs"]):
            raise ValueError("Incomplete Greenhouse board response; check remaining pages manually")
    elif not isinstance(data, list):
        raise ValueError("Unexpected Lever board response")
    return {**{k: v for k, v in payload.items() if k not in ("approved", "organization")}, "data": data}
