"""Builtin plugins, auto-discovered by the loader.

Each module here exposes ``create_plugin(services) -> Plugin``. Add a new
capability by dropping in a module (start from ``PLUGIN_TEMPLATE.py`` at
the repo root) - no registration code anywhere else.
"""
