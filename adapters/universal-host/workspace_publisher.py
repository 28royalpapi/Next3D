"""Small loopback-only publisher for native application workspace snapshots."""
from __future__ import annotations
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from nextai_host_core import broker_token


class WorkspacePublisher:
    def __init__(self, host_id: str, broker: str = "http://127.0.0.1:8020", timeout: float = 1.5):
        self.host_id = str(host_id).strip().lower()
        self.broker = broker.rstrip("/")
        self.timeout = max(0.2, min(float(timeout), 5.0))
        self._token = broker_token()

    def publish(self, snapshot: dict) -> dict:
        if not isinstance(snapshot, dict):
            raise TypeError("Workspace snapshot must be a dictionary.")
        payload = json.dumps(
            {"snapshot": snapshot}, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        request = Request(
            self.broker + "/v1/hosts/" + self.host_id + "/workspace",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self._token,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read(256_000).decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RuntimeError("NextAI workspace broker rejected the snapshot: " + detail) from exc
        except (OSError, URLError) as exc:
            raise RuntimeError("NextAI local workspace broker is unavailable: " + str(exc)) from exc
        observation = result.get("observation")
        if not isinstance(observation, dict):
            raise RuntimeError("NextAI workspace broker returned no observation receipt.")
        return observation

    def current(self) -> dict:
        """Return the latest normalized native workspace from the local broker."""
        request = Request(
            self.broker + "/v1/hosts/" + self.host_id + "/workspace",
            headers={"Authorization": "Bearer " + self._token},
            method="GET",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read(1_000_000).decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise RuntimeError("NextAI workspace broker rejected the read: " + detail) from exc
        except (OSError, URLError) as exc:
            raise RuntimeError("NextAI local workspace broker is unavailable: " + str(exc)) from exc
        workspace = result.get("workspace")
        if not isinstance(workspace, dict):
            raise RuntimeError("NextAI has not observed an active " + self.host_id + " workspace.")
        return workspace
