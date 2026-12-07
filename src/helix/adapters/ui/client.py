"""Thin HTTP client for the Helix API: the UI holds no business rule (ADR-0010)."""

from typing import Any
from uuid import uuid4

import httpx

API_PREFIX = "/api/v1"


class ApiError(Exception):
    """The API refused the call; `detail` is its RFC 9457 problem text."""


class HelixApi:
    def __init__(self, http: httpx.Client, user_id: str) -> None:
        self._http = http
        self._user_id = user_id

    def _call(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
        data: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes]] | None = None,
    ) -> Any:
        response = self._http.request(
            method,
            f"{API_PREFIX}{path}",
            json=json,
            data=data,
            files=files,
            headers={"X-Helix-User": self._user_id, "Idempotency-Key": str(uuid4())},
        )
        if response.is_error:
            try:
                problem = response.json()
                detail = problem.get("detail") or problem.get("title")
            except ValueError:
                detail = response.text
            raise ApiError(f"{response.status_code}: {detail}")
        return response.json()

    def exceptions(self) -> list[dict[str, Any]]:
        return list(self._call("GET", "/exceptions"))

    def upload(self, name: str, content: bytes, kind: str) -> dict[str, Any]:
        files = {"file": (name, content)}
        return dict(self._call("POST", "/documents", data={"kind": kind}, files=files))

    def payables(self, state: str | None = None) -> list[dict[str, Any]]:
        return list(self._call("GET", "/payables" + (f"?state={state}" if state else "")))

    def correct(self, document_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        return dict(self._call("POST", f"/documents/{document_id}/correct", {"fields": fields}))

    def reject(self, document_id: str, reason: str) -> dict[str, Any]:
        return dict(self._call("POST", f"/documents/{document_id}/reject", {"reason": reason}))

    def approve(self, payable_id: str) -> dict[str, Any]:
        return dict(self._call("POST", f"/payables/{payable_id}/approve"))

    def refuse(self, payable_id: str, reason: str) -> dict[str, Any]:
        return dict(self._call("POST", f"/payables/{payable_id}/refuse", {"reason": reason}))
