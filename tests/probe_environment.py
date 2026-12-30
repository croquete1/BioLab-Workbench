"""Use a private copy for Python probes without mutating the process environment."""
from contextlib import AbstractContextManager
import os
from unittest.mock import patch


def probe_environment(**values: str) -> AbstractContextManager[dict[str, str]]:
    # Restoring os.environ in place drops empty Git configuration values on Windows.
    return patch.object(os, "environ", {**os.environ, **values})
