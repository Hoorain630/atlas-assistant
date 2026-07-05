"""Public contracts (Protocols) that Atlas components implement.

Ports for external providers (AI, STT, TTS, vector store, OS integration)
will be added here in later phases; every external dependency must be
reachable only through an interface defined in this package.
"""

from atlas.interfaces.service import Service

__all__ = ["Service"]
