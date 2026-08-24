"""Backward-compatible entry point — delegates to app.py."""

import runpy

runpy.run_path("app.py", run_name="__main__")
