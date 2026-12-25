"mountain.py, the official Python bot SDK for Mountain."

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

try:
    __version__ = version("mountain.py")
except PackageNotFoundError:
    # Support importing directly from a source checkout before installation.
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib

    project_file = Path(__file__).resolve().parents[2] / "pyproject.toml"
    __version__ = tomllib.loads(project_file.read_text(encoding="utf-8"))["project"]["version"]

from .client import Bot, Client, Context, Intents
from .errors import APIError, GatewayError, MountainError
from .gateway import Gateway
from .oauth import OAuth2Client

__all__ = ["APIError", "Bot", "Client", "Context", "Gateway", "Intents",
           "GatewayError", "MountainError", "OAuth2Client", "__version__"]
