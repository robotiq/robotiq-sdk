from fastmcp.exceptions import ToolError


class DiscoveryError(ToolError):
    pass


class UnknownGripperError(ToolError):
    pass


class ConfigurationError(ToolError):
    pass
