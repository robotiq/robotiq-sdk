import pytest
from fakes.gripper import MockGripperBackend, instant, service_of


@pytest.fixture
def gripper():
    return MockGripperBackend(sleep_fn=instant)


@pytest.fixture
def service(gripper):
    return service_of(gripper)
