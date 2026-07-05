"""Configuration system: layered YAML + environment variables, validated."""

from atlas.config.loader import load_settings
from atlas.config.settings import AtlasSettings

__all__ = ["AtlasSettings", "load_settings"]
