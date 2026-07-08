"""Web-facing capabilities: search, reference data, downloads, browser, research.

Each capability is a thin client with its network call isolated (so it can be
mocked in tests) and every failure surfaced as a :class:`WebError` rather than
a raw exception. Backends are lazy-imported; a missing one becomes a clean
``backend_missing`` error.
"""
