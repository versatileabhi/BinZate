from __future__ import annotations

import sys
from types import SimpleNamespace

from app.services.discovery_service import DiscoveryService


def test_discovery_advertisement_starts_and_stops(monkeypatch):
    calls = []
    class FakeInfo:
        def __init__(self, *args, **kwargs): self.args, self.kwargs = args, kwargs
    class FakeZeroconf:
        def register_service(self, info): calls.append(("register", info))
        def unregister_service(self, info): calls.append(("unregister", info))
        def close(self): calls.append(("close", None))
    monkeypatch.setitem(sys.modules, "zeroconf", SimpleNamespace(ServiceInfo=FakeInfo, Zeroconf=FakeZeroconf))
    service = DiscoveryService(8000)
    monkeypatch.setattr(service, "_addresses", lambda: [b"\x0a\x00\x00\x02"])
    assert service.start() is True
    assert calls[0][0] == "register"
    assert calls[0][1].args[0] == "_binzate._tcp.local."
    service.stop()
    assert [call[0] for call in calls] == ["register", "unregister", "close"]

