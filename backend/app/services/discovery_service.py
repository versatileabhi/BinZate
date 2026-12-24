from __future__ import annotations

import logging
import ipaddress
import threading

logger = logging.getLogger("binzate.discovery")

class DiscoveryService:
    """mDNS advertisement only; browsers cannot enumerate mDNS directly."""
    def __init__(self, port: int):
        self.port = port
        self.zeroconf = None
        self.info = None
        self.addresses: list[bytes] = []
        self.stop_event = threading.Event()
        self.monitor: threading.Thread | None = None

    @staticmethod
    def _addresses() -> list[bytes]:
        import ifaddr
        result: list[bytes] = []
        for adapter in ifaddr.get_adapters():
            for entry in adapter.ips:
                text = entry.ip[0] if isinstance(entry.ip, tuple) else entry.ip
                try:
                    address = ipaddress.ip_address(text.split("%", 1)[0])
                    if address.is_private and not address.is_loopback:
                        raw = address.packed
                        if raw not in result:
                            result.append(raw)
                except ValueError:
                    continue
        return result

    def _register(self, addresses: list[bytes]) -> None:
        from zeroconf import ServiceInfo
        hostname = __import__("socket").gethostname()
        info = ServiceInfo("_binzate._tcp.local.", f"BinZate on {hostname}._binzate._tcp.local.", addresses=addresses, port=self.port, properties={"version": "0.3", "path": "/api/health", "pairing": "browser-qr"}, server=f"{hostname}.local.")
        if self.info:
            self.zeroconf.unregister_service(self.info)
        self.zeroconf.register_service(info)
        self.info, self.addresses = info, addresses

    def _watch_interfaces(self) -> None:
        while not self.stop_event.wait(5):
            try:
                current = self._addresses()
                if not current and self.info:
                    self.zeroconf.unregister_service(self.info)
                    self.info, self.addresses = None, []
                    logger.info("mDNS advertisement withdrawn while no private network interface is available")
                    continue
                if current and set(current) != set(self.addresses):
                    self._register(current)
                    logger.info("mDNS advertisement refreshed after a network interface change")
            except Exception as exc:
                logger.warning("mDNS interface refresh failed: %s", type(exc).__name__)

    def start(self) -> bool:
        try:
            from zeroconf import Zeroconf
            addresses = self._addresses()
            if not addresses:
                logger.warning("No private network interface found for mDNS")
                return False
            self.zeroconf = Zeroconf()
            self._register(addresses)
            self.stop_event.clear()
            self.monitor = threading.Thread(target=self._watch_interfaces, name="binzate-mdns-monitor", daemon=True)
            self.monitor.start()
            logger.info("mDNS service advertised as _binzate._tcp.local on port %s", self.port)
            return True
        except Exception as exc:
            logger.warning("mDNS advertisement unavailable: %s", type(exc).__name__)
            self.stop()
            return False

    def stop(self) -> None:
        self.stop_event.set()
        if self.monitor and self.monitor.is_alive():
            self.monitor.join(timeout=2)
        self.monitor = None
        if self.zeroconf:
            try:
                if self.info:
                    self.zeroconf.unregister_service(self.info)
            finally:
                self.zeroconf.close()
        self.info = self.zeroconf = None
