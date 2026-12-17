"""Loopback-only broker for native NextAI CAD/BIM connectors.

Run with: python broker.py --token-file <path> [--port 8020]
This prototype deliberately accepts only loopback clients and a per-user bearer token.
It never exposes a network listener to the LAN or executes model-generated source code.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
import uuid
from urllib.parse import parse_qs, urlparse

from nextai_host_core import HostContractError, HostSessionRegistry, validate_action_plan
from live_workspace import LiveWorkspaceError, LiveWorkspaceJournal

MAX_BODY = 1_000_000
MAX_QUEUE_PER_HOST = 100


class BrokerState:
    def __init__(self) -> None:
        self.registry = HostSessionRegistry()
        self.lock = threading.RLock()
        self.queues: dict[str, deque] = defaultdict(deque)
        self.results: dict[str, dict] = {}
        self.workspace = LiveWorkspaceJournal()

    def submit(self, plan: dict) -> dict:
        host_id = str((plan.get("host") or {}).get("host_id", ""))
        session = self.registry.get(host_id)
        if session is None:
            raise HostContractError(f"No connected {host_id} application was detected.")
        validate_action_plan(plan, session)
        action_id = uuid.uuid4().hex
        envelope = {"action_id": action_id, "created_at": time.time(), "plan": plan}
        with self.lock:
            if len(self.queues[host_id]) >= MAX_QUEUE_PER_HOST:
                raise HostContractError("The host action queue is full.")
            self.queues[host_id].append(envelope)
            self.results[action_id] = {"status": "queued", "host_id": host_id}
        return {"action_id": action_id, "status": "queued", "host_id": host_id}

    def next_action(self, host_id: str) -> dict | None:
        self.registry.heartbeat(host_id)
        with self.lock:
            queue = self.queues[host_id]
            if not queue:
                return None
            envelope = queue.popleft()
            self.results[envelope["action_id"]] = {"status": "executing", "host_id": host_id}
            return envelope

    def complete(self, action_id: str, result: dict) -> dict:
        if not isinstance(result, dict):
            raise HostContractError("Execution result must be a JSON object.")
        if result.get("status") not in {"succeeded", "failed", "rejected"}:
            raise HostContractError("Execution result status must be succeeded, failed or rejected.")
        with self.lock:
            if action_id not in self.results:
                raise HostContractError("Unknown action_id.")
            self.results[action_id] = {"action_id": action_id, **result, "completed_at": time.time()}
            return dict(self.results[action_id])

    def publish_workspace(self, host_id: str, snapshot: dict) -> dict:
        session = self.registry.get(host_id)
        if session is None:
            raise HostContractError(f"No registered native {host_id} application is connected.")
        identity = session.get("host") or {}
        supplied_version = str(snapshot.get("application_version") or "")
        if supplied_version != str(identity.get("application_version") or ""):
            raise HostContractError("Workspace observation version does not match the registered native host.")
        return self.workspace.publish(host_id, snapshot)

    def current_workspace(self, host_id: str) -> dict | None:
        if self.registry.get(host_id) is None:
            raise HostContractError(f"No registered native {host_id} application is connected.")
        return self.workspace.operator_context(host_id)

    def workspace_events(self, host_id: str, after_sequence: int, limit: int) -> dict:
        if self.registry.get(host_id) is None:
            raise HostContractError(f"No registered native {host_id} application is connected.")
        return self.workspace.events_since(host_id, after_sequence, limit)


class Handler(BaseHTTPRequestHandler):
    server_version = "NextAI-Local-Broker/0.2"

    @property
    def state(self) -> BrokerState:
        return self.server.state  # type: ignore[attr-defined]

    @property
    def token(self) -> str:
        return self.server.token  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: object) -> None:
        # Avoid logging request bodies, bearer tokens or project metadata.
        print("NextAI broker:", fmt % args)

    def _json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self) -> bool:
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + self.token
        return secrets.compare_digest(supplied, expected)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            raise HostContractError("Request body is empty or exceeds the 1 MB limit.")
        value = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(value, dict):
            raise HostContractError("Request body must be a JSON object.")
        return value

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/health":
            self._json(200, {"status": "ok", "service": "nextai-local-broker", "version": "0.2"})
            return
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        if path == "/v1/hosts":
            self._json(200, {"hosts": self.state.registry.list()})
            return
        match = re.fullmatch(r"/v1/hosts/([a-z][a-z0-9-]{1,63})/workspace", path)
        if match:
            try:
                workspace = self.state.current_workspace(match.group(1))
                self._json(200 if workspace is not None else 404,
                           {"workspace": workspace} if workspace is not None else {"error": "not_observed"})
            except HostContractError as exc:
                self._json(404, {"error": str(exc)})
            return
        match = re.fullmatch(r"/v1/hosts/([a-z][a-z0-9-]{1,63})/workspace/events", path)
        if match:
            try:
                query = parse_qs(parsed.query)
                after = int(query.get("after", ["0"])[0])
                limit = int(query.get("limit", ["100"])[0])
                self._json(200, self.state.workspace_events(match.group(1), after, limit))
            except (HostContractError, ValueError) as exc:
                self._json(400, {"error": str(exc)})
            return
        match = re.fullmatch(r"/v1/hosts/([a-z][a-z0-9-]{1,63})/actions/next", path)
        if match:
            try:
                action = self.state.next_action(match.group(1))
                self._json(200, {"action": action})
            except HostContractError as exc:
                self._json(404, {"error": str(exc)})
            return
        match = re.fullmatch(r"/v1/actions/([a-f0-9]{32})", path)
        if match:
            result = self.state.results.get(match.group(1))
            self._json(200 if result else 404, result or {"error": "not_found"})
            return
        self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._json(401, {"error": "unauthorized"})
            return
        path = urlparse(self.path).path
        try:
            body = self._read_body()
            if path == "/v1/hosts/register":
                session = self.state.registry.register(body)
                self._json(200, {"session": session})
                return
            match = re.fullmatch(r"/v1/hosts/([a-z][a-z0-9-]{1,63})/workspace", path)
            if match:
                host_id = match.group(1)
                result = self.state.publish_workspace(host_id, body.get("snapshot") or {})
                self._json(200, {"observation": result})
                return
            if path == "/v1/actions/submit":
                self._json(202, self.state.submit(body.get("plan") or {}))
                return
            match = re.fullmatch(r"/v1/actions/([a-f0-9]{32})/result", path)
            if match:
                self._json(200, self.state.complete(match.group(1), body))
                return
            self._json(404, {"error": "not_found"})
        except (HostContractError, LiveWorkspaceError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})


class LocalBrokerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], token: str):
        if address[0] not in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError("NextAI broker may bind only to loopback.")
        if len(token) < 32:
            raise ValueError("Broker token must contain at least 32 characters.")
        super().__init__(address, Handler)
        self.token = token
        self.state = BrokerState()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--token-file", type=Path, default=None)
    parser.add_argument("--port", type=int, default=8020)
    args = parser.parse_args()
    token = os.environ.get("NEXTAI_BROKER_TOKEN", "").strip()
    if not token and args.token_file and args.token_file.is_file():
        token = args.token_file.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit("Set NEXTAI_BROKER_TOKEN or provide --token-file.")
    server = LocalBrokerServer(("127.0.0.1", args.port), token)
    print(f"NextAI broker listening on 127.0.0.1:{args.port} (local-only).")
    server.serve_forever()


if __name__ == "__main__":
    main()
