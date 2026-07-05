"""Encryption at rest (future).

Key management via Windows DPAPI, encrypted SQLite (decision pending:
SQLCipher vs page-level DPAPI wrapping) and encrypted memory stores.
Must land before conversation history ships.

TODO(later phase): implement; no logic yet by design.
"""
