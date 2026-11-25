"""Explicit runtime initialization shared by both executable adapters."""

from .application import Application
from .config import Settings
from .storage import initialize


def create_application(settings: Settings | None = None) -> Application:
    settings = settings if settings is not None else Settings.from_env()
    initialize(settings)
    return Application(settings)
