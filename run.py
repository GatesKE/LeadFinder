"""Launcher: uses real Flask/requests if installed, else bundled stdlib shims."""
import importlib.util
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if importlib.util.find_spec("flask") is None or importlib.util.find_spec("requests") is None:
    sys.path.insert(0, os.path.join(HERE, "_local_shims"))
runpy.run_path(os.path.join(HERE, "lead_finder_app.py"), run_name="__main__")
