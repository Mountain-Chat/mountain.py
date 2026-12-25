"mountain.py, the official Python bot SDK for Mountain."

from importlib.metadata import PackageNotFoundError, version

from ._version import __version__ as _source_version

from dotenv import load_dotenv

load_dotenv()

try:
    __version__ = version("mountain.py")
except PackageNotFoundError:
    # Wheels contain the mountain package, not the repository's pyproject.toml.
    # Keep a source-controlled fallback inside the installed package itself.
    __version__ = _source_version

from .client import Bot, Client, Context, Intents
from .errors import APIError, GatewayError, MountainError
from .gateway import Gateway
from .oauth import OAuth2Client

__all__ = ["APIError", "Bot", "Client", "Context", "Gateway", "Intents",
           "GatewayError", "MountainError", "OAuth2Client", "__version__"]
