from __future__ import annotations

import getpass
import ipaddress
import os
import socket
import subprocess
import ctypes
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


@dataclass(frozen=True)
class CertificateBundle:
    ca_certificate: Path
    ca_private_key: Path
    server_certificate: Path
    server_private_key: Path
    hostname: str
    expires_at: datetime
    renewed: bool


def local_addresses() -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    found: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = {ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1")}
    try:
        import ifaddr
        for adapter in ifaddr.get_adapters():
            for item in adapter.ips:
                value = item.ip[0] if isinstance(item.ip, tuple) else item.ip
                try:
                    address = ipaddress.ip_address(value.split("%", 1)[0])
                    if not address.is_loopback and not address.is_unspecified:
                        found.add(address)
                except ValueError:
                    pass
    except Exception:
        pass
    return sorted(found, key=lambda address: (address.version, str(address)))


def protect_private_file(path: Path) -> None:
    if os.name == "nt":
        user = getpass.getuser()
        result = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(R,W)"], capture_output=True, text=True, check=False)
        if result.returncode:
            raise PermissionError(f"Could not restrict certificate private-key permissions: {result.stderr.strip()}")
    else:
        path.chmod(0o600)


def _write_private_key(path: Path, key) -> None:
    encoded = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    path.write_bytes(encoded)
    protect_private_file(path)


def _usable(path: Path, now: datetime, minimum_days: int, required_names: set[str]) -> bool:
    try:
        cert = x509.load_pem_x509_certificate(path.read_bytes())
        expiry = cert.not_valid_after_utc
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names = {str(name).lower() for name in san.get_values_for_type(x509.DNSName)}
        names.update(str(address) for address in san.get_values_for_type(x509.IPAddress))
        return expiry > now + timedelta(days=minimum_days) and required_names.issubset(names)
    except (OSError, ValueError, x509.ExtensionNotFound):
        return False


class CertificateManager:
    def __init__(self, directory: Path, hostname: str):
        self.directory = directory
        self.hostname = hostname.rstrip(".").lower()
        self.ca_certificate = directory / "binzate-local-ca.crt"
        self.ca_private_key = directory / "binzate-local-ca-key.pem"
        self.server_certificate = directory / "binzate-server.crt"
        self.server_private_key = directory / "binzate-server-key.pem"

    def ensure(self, now: datetime | None = None) -> CertificateBundle:
        now = now or datetime.now(timezone.utc)
        self.directory.mkdir(parents=True, exist_ok=True)
        required = {self.hostname, "localhost", socket.gethostname().lower(), *(str(address) for address in local_addresses())}
        renewed = False
        try:
            ca = x509.load_pem_x509_certificate(self.ca_certificate.read_bytes())
            ca_key = serialization.load_pem_private_key(self.ca_private_key.read_bytes(), password=None)
            ca_needs = ca.not_valid_after_utc <= now + timedelta(days=180)
        except (OSError, ValueError):
            ca = ca_key = None
            ca_needs = True
        if ca_needs:
            ca_key = ec.generate_private_key(ec.SECP256R1())
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BinZate Local CA"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "BinZate")])
            ca = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(ca_key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=3650)).add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True).add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=False, content_commitment=False, data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False), critical=True).sign(ca_key, hashes.SHA256()))
            self.ca_certificate.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
            _write_private_key(self.ca_private_key, ca_key)
            renewed = True
        if renewed or not _usable(self.server_certificate, now, 30, required):
            server_key = ec.generate_private_key(ec.SECP256R1())
            san = [x509.DNSName(self.hostname), x509.DNSName("localhost"), x509.DNSName(socket.gethostname().lower()), *(x509.IPAddress(address) for address in local_addresses())]
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, self.hostname), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "BinZate")])
            server = (x509.CertificateBuilder().subject_name(subject).issuer_name(ca.subject).public_key(server_key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=397)).add_extension(x509.SubjectAlternativeName(san), critical=False).add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True).add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False).add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, content_commitment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=True).sign(ca_key, hashes.SHA256()))
            self.server_certificate.write_bytes(server.public_bytes(serialization.Encoding.PEM))
            _write_private_key(self.server_private_key, server_key)
            renewed = True
        certificate = x509.load_pem_x509_certificate(self.server_certificate.read_bytes())
        return CertificateBundle(self.ca_certificate, self.ca_private_key, self.server_certificate, self.server_private_key, self.hostname, certificate.not_valid_after_utc, renewed)


def trust_ca_for_current_user(certificate: Path, show_prompt: bool = True) -> bool:
    if os.name != "nt":
        return False
    if show_prompt:
        message = ("Trust the BinZate local CA for this Windows user?\n\n"
                   "This lets Windows browsers verify the encrypted BinZate connection. Trust it only for your own BinZate installation.\n\n" + str(certificate))
        answer = ctypes.windll.user32.MessageBoxW(None, message, "Trust BinZate local certificate?", 0x00000004 | 0x00000030)
        if answer != 6:
            return False
    result = subprocess.run(["certutil", "-user", "-addstore", "Root", str(certificate)], capture_output=True, text=True, check=False)
    return result.returncode == 0


def remove_ca_from_current_user(certificate: Path) -> bool:
    if os.name != "nt" or not certificate.is_file():
        return False
    cert = x509.load_pem_x509_certificate(certificate.read_bytes())
    thumbprint = cert.fingerprint(hashes.SHA1()).hex().upper()
    result = subprocess.run(["certutil", "-user", "-delstore", "Root", thumbprint], capture_output=True, text=True, check=False)
    return result.returncode == 0
