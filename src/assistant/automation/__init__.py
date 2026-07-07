"""Windows system automation.

The only package allowed to import OS-automation backends (``pywin32``,
``pyautogui``, ``pycaw``, ``mss`` …). Everything blocking runs on one
dedicated STA thread (:mod:`assistant.automation.executor`) because COM
requires apartment initialization and serialized input prevents automation
actions from interleaving. OS calls live behind the :mod:`system_ops`
facade with lazy imports, so a machine (or CI) without the backends can
still import and unit-test this package - missing backends surface as
clean ``AutomationError(kind="backend_missing")`` at call time.
"""
