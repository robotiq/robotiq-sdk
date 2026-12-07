import pytest
from fakes.gripper import MockGripperBackend, instant, service_of
from fakes.locks import LockWatch

from robotiq_mcp import sdk_backend
from robotiq_mcp import service as service_module


@pytest.fixture
def gripper():
    return MockGripperBackend(sleep_fn=instant)


@pytest.fixture
def service(gripper):
    return service_of(gripper)


@pytest.fixture
def lock_watch(monkeypatch):
    watch = LockWatch()
    monkeypatch.setattr(service_module, "threading", watch.namespace())
    monkeypatch.setattr(sdk_backend, "threading", watch.namespace())
    return watch
