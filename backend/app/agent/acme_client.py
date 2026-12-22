"""The agent's only way into Acme's data: Acme's own HTTP API, with its key."""

from typing import Any

import httpx2

from app.config import get_settings


class AcmeRefused(Exception):
    """Acme answered, and the answer was no (not found, or against policy)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class AcmeUnavailable(Exception):
    """Acme couldn't be reached, or answered with something unexpected."""


class AcmeClient:
    def __init__(self, http: httpx2.Client | None = None):
        settings = get_settings()
        self._http = http or httpx2.Client(
            base_url=settings.acme_url,
            headers={"X-API-Key": settings.acme_api_key},
            timeout=settings.acme_timeout_s,
        )

    def _send(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._http.request(method, f"/acme{path}", **kwargs)
        except httpx2.HTTPError as exc:
            raise AcmeUnavailable(f"Could not reach the Acme API: {exc}") from exc
        if response.is_success:
            return response.json()
        try:
            detail = response.json()["detail"]
            refusal = AcmeRefused(detail["code"], detail["message"])
        except (ValueError, KeyError, TypeError):
            raise AcmeUnavailable(f"The Acme API answered {response.status_code}") from None
        raise refusal

    def get_order(self, order_id: str, email: str) -> dict[str, Any]:
        # The order number comes from the model, so it must not be able to change the path.
        safe = "".join(c for c in order_id if c.isalnum() or c == "-") or "none"
        return self._send("GET", f"/orders/{safe}", params={"email": email})

    def list_orders(self, email: str) -> list[dict[str, Any]]:
        return self._send("GET", "/orders", params={"email": email})

    def create_return(self, order_id: str, item_id: int, reason: str, email: str) -> dict[str, Any]:
        body = {"order_id": order_id, "item_id": item_id, "reason": reason[:500], "email": email}
        return self._send("POST", "/returns", json=body)
