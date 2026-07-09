"""One-time Spotify OAuth login via a loopback redirect (``assistant spotify-login``).

Opens the browser to Spotify's consent page, catches the redirect on a local
one-shot HTTP server, exchanges the code, and stores the refresh token in the
Phase-6 secret store. Interactive by nature - not part of the test surface.
"""

from __future__ import annotations

import asyncio
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from assistant.core.config import SpotifySettings
from assistant.plugins.spotify.auth import SpotifyCredentials, authorize_url, exchange_code
from assistant.security.secrets import SecretStore, resolve_api_key


def run_login(settings: SpotifySettings, store: SecretStore) -> int:
    client_id = resolve_api_key(settings.client_id_env)
    client_secret = resolve_api_key(settings.client_secret_env)
    if not (client_id and client_secret):
        print(
            "Store your Spotify app credentials first:\n"
            "  assistant secrets set SPOTIFY_CLIENT_ID\n"
            "  assistant secrets set SPOTIFY_CLIENT_SECRET\n"
            f"Create an app at https://developer.spotify.com/dashboard and add the redirect "
            f"URI exactly: {settings.redirect_uri}"
        )
        return 2

    creds = SpotifyCredentials(client_id, client_secret)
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
            self.wfile.write(b"<h2>Atlas is connected to Spotify. You can close this tab.</h2>")

        def log_message(self, *_args: object) -> None:
            pass

    server = HTTPServer((parsed.hostname or "127.0.0.1", parsed.port or 8765), _Handler)
    url = authorize_url(creds, settings.redirect_uri)
    print(f"Opening your browser to authorize Spotify...\nIf it doesn't open, visit:\n{url}\n")
    webbrowser.open(url)
    try:
        server.handle_request()  # blocks until the single redirect arrives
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
        print("Spotify did not return a refresh token; try again.")
        return 2
    store.set_secret(settings.refresh_token_env, token.refresh_token)
    print(f"Connected. Refresh token stored in the {store.name} secret store.")
    return 0
