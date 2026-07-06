"""Kernel primitives shared by every other package.

Contains the event bus, typed configuration, logging setup, the exception
hierarchy, and the composition root (:mod:`assistant.core.container`).
This package must never import from any other ``assistant.*`` package.
"""
