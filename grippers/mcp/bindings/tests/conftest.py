import datetime
import threading
import time

import pytest

from robotiq_mcp import _core as rg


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
