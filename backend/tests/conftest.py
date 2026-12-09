import os
import socket

import pytest


def pytest_collection_modifyitems(config, items):
    """Integration tests run only when ETHICLENS_RUN_INTEGRATION=1 (they then must pass, never auto-skip)."""
    if os.environ.get("ETHICLENS_RUN_INTEGRATION") == "1":
        return
    skip = pytest.mark.skip(reason="integration test: set ETHICLENS_RUN_INTEGRATION=1 (scripts/test.sh)")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def unused_port() -> int:
    """A localhost TCP port with no listener (bound then released)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
