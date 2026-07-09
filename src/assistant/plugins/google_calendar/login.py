"""One-time Google Calendar OAuth login (``assistant gcal-login``).

Loopback redirect flow: opens the consent page, catches the redirect on a
local one-shot HTTP server, exchanges the code, and stores the refresh token
in Phase-6 secret storage. Interactive - not part of the test surface.
"""

from __future__ import annotations

import asyncio
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from assistant.core.config import GoogleCalendarSettings
from assistant.plugins.google_calendar.auth import (
    GoogleCredentials,
    authorize_url,
    exchange_code,
)
from assistant.security.secrets import SecretStore, resolve_api_key


def run_login(settings: GoogleCalendarSettings, store: SecretStore) -> int:
    client_id = resolve_api_key(settings.client_id_env)
    client_secret = resolve_api_key(settings.client_secret_env)
    if not (client_id and client_secret):
        print(
            "Store your Google OAuth credentials first:\n"
            "  assistant secrets set GOOGLE_CLIENT_ID\n"
            "  assistant secrets set GOOGLE_CLIENT_SECRET\n"
            "Create an OAuth client (type: Desktop app / Web) at "
            "https://console.cloud.google.com/apis/credentials, enable the Google Calendar "
            f"API, and add the redirect URI exactly: {settings.redirect_uri}"
        )
        return 2

    creds = GoogleCredentials(client_id, client_secret)
    parsed = urlparse(settings.redirect_uri)
    captured: dict[str, str | None] = {}

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server override
            query = parse_qs(urlparse(self.path).query)
            codes = query.get("code")
            errors = query.get("error")
            captured["code"] = codes[0] if codes else None
            captured["error"] = errors[0] if errors else None
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(
                b"<h2>Atlas is connected to Google Calendar. You can close this tab.</h2>"
            )

        def log_message(self, *_args: object) -> None:
            pass

    server = HTTPServer((parsed.hostname or "127.0.0.1", parsed.port or 8766), _Handler)
    url = authorize_url(creds, settings.redirect_uri)
    print(
        "Opening your browser to authorize Google Calendar...\n"
        f"If it doesn't open, visit:\n{url}\n"
    )
    webbrowser.open(url)
    try:
        server.handle_request()
    finally:
        server.server_close()

    if captured.get("error"):
        print(f"Authorization failed: {captured['error']}")
        return 2
    code = captured.get("code")
    if not code:
        print("No authorization code was received.")
        return 2

    token = asyncio.run(exchange_code(creds, code, settings.redirect_uri))
    if not token.refresh_token:
        print("Google did not return a refresh token; re-run and approve consent.")
        return 2
    store.set_secret(settings.refresh_token_env, token.refresh_token)
    print(f"Connected. Refresh token stored in the {store.name} secret store.")
    print("Note: in OAuth 'Testing' mode this token expires after 7 days.")
    return 0
