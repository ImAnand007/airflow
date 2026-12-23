from __future__ import annotations

import inspect
from typing import get_type_hints

import pytest

from runtime.host import base, schema

EXPECTED_PROTOCOLS = {
    "screen": "ScreenReader",
    "input": "Input",
    "apps": "Apps",
    "browser": "Browser",
    "guards": "Guards",
    "pixels": "Pixels",
    "clipboard": "Clipboard",
    "files": "Files",
    "permissions": "Permissions",
    "secrets": "Secrets",
    "audio": "Audio",
    "voice": "Voice",
}


def _public_method_names(protocol: type) -> list[str]:
    return [name for name in dir(protocol) if not name.startswith("_")]


def _signature_parameters(method: object) -> list[tuple[str, object, object]]:
    parameters = list(inspect.signature(method).parameters.values())
    if parameters and parameters[0].name == "self":
        parameters = parameters[1:]

    return [(parameter.name, parameter.kind, parameter.default) for parameter in parameters]


def test_host_protocol_declares_each_adapter_as_a_typed_property() -> None:
    properties = {name: member for name, member in vars(schema.Host).items()
                  if not name.startswith("_")}

    assert set(properties) == set(EXPECTED_PROTOCOLS)

    for attribute, protocol_name in EXPECTED_PROTOCOLS.items():
        member = properties[attribute]
        assert isinstance(member, property)
        assert member.fget is not None
        assert get_type_hints(member.fget)["return"] is getattr(base, protocol_name)


def test_mac_host_implements_every_protocol_method_and_signature() -> None:
    from runtime.host.mac import MacHost

    host_instance = MacHost()

    for attribute, protocol_name in EXPECTED_PROTOCOLS.items():
        protocol = getattr(base, protocol_name)
        adapter = getattr(host_instance, attribute)
        for method_name in _public_method_names(protocol):
            assert hasattr(adapter, method_name), f"{attribute} is missing {method_name}"
            adapter_method = getattr(adapter, method_name)
            protocol_method = getattr(protocol, method_name)
            assert callable(adapter_method), f"{attribute}.{method_name} is not callable"
            assert _signature_parameters(adapter_method) == _signature_parameters(protocol_method), (
                f"{attribute}.{method_name} does not match {protocol_name}"
            )


def test_host_package_keeps_protocol_aliases_and_exports_host() -> None:
    from runtime import host

    for protocol_name in EXPECTED_PROTOCOLS.values():
        assert getattr(host, protocol_name) is getattr(base, protocol_name)
        assert protocol_name in host.__all__

    assert host.Host is schema.Host
    assert "Host" in host.__all__


def test_host_dependency_injection_and_factory_use_the_typed_host() -> None:
    from runtime import host

    assert get_type_hints(host.current)["return"] is schema.Host
    assert get_type_hints(host.set_host)["host"] == schema.Host | None
    assert get_type_hints(host._make)["return"] is schema.Host
    assert get_type_hints(host)["_HOST"] == schema.Host | None


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_factory_refuses_a_platform_without_a_host(platform: str) -> None:
    from runtime import host

    with pytest.raises(NotImplementedError) as raised:
        host._make(platform)

    message = str(raised.value)
    assert "Airflow" in message
    assert platform in message
    assert "PORTING.md" in message
