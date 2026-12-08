import datetime
import pathlib
import threading
import time

import pytest

from robotiq_mcp import _core as rg


@pytest.fixture(scope="session")
def sdk_cpp_root():
    here = pathlib.Path(__file__).resolve()
    for root in (here.parents[3] / "sdk_cpp", here.parents[2] / "grippers" / "sdk_cpp"):
        if (root / "data" / "device_profiles.json").is_file():
            return root
    pytest.fail("the SDK sources are not in the repository nor in the sdist next to these tests")


@pytest.fixture
def idle_gripper():
    return rg.make_fake_gripper()


@pytest.fixture
def gripper(idle_gripper):
    rg.activate(idle_gripper, datetime.timedelta(seconds=5))
    return idle_gripper


@pytest.fixture
def profile():
    return rg.profile_named("2f_85")


@pytest.fixture
def ticks_during():
    def run(call):
        ticks = []
        stop = threading.Event()

        def count():
            while not stop.is_set():
                ticks.append(time.monotonic())
                time.sleep(0.005)

        thread = threading.Thread(target=count, daemon=True)
        thread.start()
        start = time.monotonic()
        try:
            call()
        finally:
            end = time.monotonic()
            stop.set()
            thread.join()
        return sum(start <= tick <= end for tick in ticks), end - start

    return run
