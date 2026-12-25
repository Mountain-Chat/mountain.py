"""OAuth2 helpers for authorizing Mountain users in third-party applications.

This client is for trusted server-side applications. Never expose client_secret
in browser code or a distributed application.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Any
from urllib.parse import urlencode, urlsplit

import requests

from ._urls import DEFAULT_BASE_URL, http_url, normalize_base_url
from .errors import APIError, MountainError


class OAuth2Client:
    """Synchronous OAuth2 authorization-code client for Mountain user accounts."""

    def __init__(self, client_id: str, client_secret: str, *,
                 base_url: str = DEFAULT_BASE_URL, timeout: float = 15.0) -> None:
        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("client_id must not be empty")
        if not isinstance(client_secret, str) or not client_secret.strip():
            raise ValueError("client_secret must not be empty")
        self.client_id = client_id
        self._client_secret = client_secret
        self.base_url = normalize_base_url(base_url)
        self.timeout = timeout

    @staticmethod
    def create_pkce_pair() -> tuple[str, str]:
        """Return an S256 PKCE verifier and challenge."""
        verifier = secrets.token_urlsafe(64)[:96]
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        return verifier, challenge

    def authorization_url(self, redirect_uri: str, *, state: str,
                          scopes: tuple[str, ...] | list[str] = ("identify",),
                          integration_type: int | None = None) -> tuple[str, str]:
        """Return the consent URL and generated PKCE verifier."""
        if not isinstance(state, str) or len(state) < 16:
            raise ValueError("state must be a random string of at least 16 characters")
        if not isinstance(redirect_uri, str):
            raise ValueError("redirect_uri must be an absolute HTTPS URL")
        callback = urlsplit(redirect_uri)
        local_http = callback.scheme == "http" and callback.hostname in {"localhost", "127.0.0.1"}
        if callback.scheme != "https" and not local_http:
            raise ValueError("redirect_uri must use HTTPS (HTTP is allowed for localhost)")
        if not callback.netloc or callback.username or callback.password or callback.fragment:
            raise ValueError("redirect_uri must be an absolute URL without credentials or fragments")
        requested = list(dict.fromkeys(scopes))
        if not requested or any(scope != "identify" for scope in requested):
            raise ValueError("supported user OAuth scopes are: identify")
        verifier, challenge = self.create_pkce_pair()
        parts = urlsplit(self.base_url)
        origin = f"{parts.scheme}://{parts.netloc}"
        params = {
            "response_type": "code", "client_id": self.client_id,
            "redirect_uri": redirect_uri, "scope": " ".join(requested),
            "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        if integration_type is not None:
            params["integration_type"] = str(integration_type)
        return f"{origin}/oauth2/authorize?{urlencode(params)}", verifier

    def _post_form(self, path: str, data: dict[str, str]) -> dict[str, Any]:
        try:
            response = requests.post(
                http_url(self.base_url, path), data=data,
                auth=(self.client_id, self._client_secret),
                headers={"Accept": "application/json"}, timeout=self.timeout,
                allow_redirects=False,
            )
        except requests.RequestException as error:
            raise MountainError(f"Could not reach Mountain OAuth2 endpoint: {error}") from None
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.status_code >= 400:
            raise APIError(response.status_code, str(payload.get("error", "oauth_error")),
                           str(payload.get("error_description", payload.get("message", "OAuth2 request failed"))))
        if not isinstance(payload, dict):
            raise MountainError("Mountain returned an invalid OAuth2 response")
        return payload

    def exchange_code(self, code: str, redirect_uri: str, *,
                      code_verifier: str | None = None) -> dict[str, Any]:
        """Exchange a one-time authorization code for user tokens."""
        if not code or not redirect_uri:
            raise ValueError("code and redirect_uri are required")
        data = {"grant_type": "authorization_code", "client_id": self.client_id,
                "client_secret": self._client_secret, "code": code,
                "redirect_uri": redirect_uri}
        if code_verifier:
            data["code_verifier"] = code_verifier
        return self._post_form("oauth2/token", data)

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        """Rotate a refresh token and return the replacement token pair."""
        if not refresh_token:
            raise ValueError("refresh_token is required")
        return self._post_form("oauth2/token", {
            "grant_type": "refresh_token", "client_id": self.client_id,
            "client_secret": self._client_secret, "refresh_token": refresh_token,
        })

    def revoke(self, token: str) -> dict[str, Any]:
        """Revoke an access or refresh token and its paired credential."""
        if not token:
            raise ValueError("token is required")
        return self._post_form("oauth2/revoke", {
            "client_id": self.client_id, "client_secret": self._client_secret,
            "token": token,
        })

    def fetch_current_user(self, access_token: str) -> dict[str, Any]:
        """Fetch the account profile authorized by an identify token."""
        if not access_token:
            raise ValueError("access_token is required")
        try:
            response = requests.get(
                http_url(self.base_url, "users/@me"),
                headers={"Accept": "application/json", "Authorization": f"Bearer {access_token}"},
                timeout=self.timeout, allow_redirects=False,
            )
        except requests.RequestException as error:
            raise MountainError(f"Could not reach Mountain API: {error}") from None
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.status_code >= 400:
            detail = payload.get("detail", payload.get("error", {}))
            if not isinstance(detail, dict):
                detail = {}
            raise APIError(response.status_code, str(detail.get("code", "http_error")),
                           str(detail.get("message", "Request failed")))
        return payload.get("user", payload)
