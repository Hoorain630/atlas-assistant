"""Atlas - a modular, local-first Windows AI assistant."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version

try:
    __version__ = _version("assistant")
except PackageNotFoundError:  # running from a source checkout without installation
    __version__ = "0.0.0.dev0"
