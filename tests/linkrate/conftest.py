"""연결률 시험은 지어낸 자료만 쓴다. 실수로 접속하지 않도록 소켓 연결을 막는다."""
import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("시험이 네트워크에 접속하려 함")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
