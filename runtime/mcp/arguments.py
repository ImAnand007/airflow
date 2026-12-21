from __future__ import annotations

from . import wire


def read_call(parameters: object) -> tuple[str, dict]:
    """The tool name and arguments in tools/call parameters."""
    if not isinstance(parameters, dict):
        raise wire.RpcError(wire.INVALID_PARAMS, "tools/call needs an object of parameters")
    name = parameters.get("name")
    if not isinstance(name, str) or not name:
        raise wire.RpcError(wire.INVALID_PARAMS, 'tools/call needs a tool "name"')
    arguments = parameters.get("arguments")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise wire.RpcError(wire.INVALID_PARAMS, '"arguments" must be an object')
    return name, arguments


def only(arguments: dict, allowed: frozenset[str]) -> None:
    """Reject the first argument that this tool does not accept."""
    unknown = next((name for name in arguments if name not in allowed), None)
    if unknown is not None:
        raise wire.RpcError(wire.INVALID_PARAMS, f"unknown argument: {unknown}")


def required_text(arguments: dict, name: str) -> str:
    """The named argument as a non-empty string."""
    value = arguments.get(name)
    if not isinstance(value, str) or not value:
        raise wire.RpcError(wire.INVALID_PARAMS, f'"{name}" must be a non-empty string')
    return value


def optional_language(arguments: dict) -> str:
    """The optional language pack code, or an empty string when absent."""
    value = arguments.get("language", "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise wire.RpcError(wire.INVALID_PARAMS, '"language" must be a string')
    return value


def optional_boolean(arguments: dict, name: str, default: bool = False) -> bool:
    """The named optional boolean argument, or its default when absent."""
    value = arguments.get(name, default)
    if not isinstance(value, bool):
        raise wire.RpcError(wire.INVALID_PARAMS, f'"{name}" must be a boolean')
    return value
