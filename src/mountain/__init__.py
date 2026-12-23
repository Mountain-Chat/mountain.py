"""mountain.py, the official synchronous Python SDK for Mountain."""

from dotenv import load_dotenv

load_dotenv()

from .client import Bot, Client
from .errors import APIError, GatewayError, MountainError
from .gateway import Gateway

__version__ = "0.4.0"
__all__ = ["APIError", "Bot", "Client", "Gateway", "GatewayError", "MountainError", "__version__"]
