"""FastAPI REST service. Needs the ``api`` extra: ``pip install 'dispatchlab[api]'``."""

from dispatchlab.api.app import create_app
from dispatchlab.api.settings import Settings

__all__ = ["Settings", "create_app"]
