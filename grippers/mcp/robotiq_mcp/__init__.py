import os
from importlib.metadata import version

os.environ["FASTMCP_ENV_FILE"] = os.devnull

__version__ = version("robotiq-mcp")
