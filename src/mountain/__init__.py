"""mountain.py, the official Python bot SDK for Mountain."""

from dotenv import load_dotenv

load_dotenv()

from ._version import __version__
from .client import Bot, Client, Context, Intents
from .errors import APIError, GatewayError, MountainError
from .gateway import Gateway

__all__ = ["APIError", "Bot", "Client", "Context", "Gateway", "Intents", "GatewayError", "MountainError", "__version__"]
