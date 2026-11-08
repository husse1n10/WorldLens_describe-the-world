"""Create a dedicated local CA and HTTPS certificate for a consented LAN demo.

python scripts/create_dev_certificate.py --host 192.168.1.20
Install ONLY certs/world-demo-ca.crt on your own test devices. Never share *.key.
This script does not change the machine or phone trust store.
"""

import argparse
import ipaddress
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="Laptop LAN IP address or local hostname")
    args = parser.parse_args()
    directory = Path(__file__).resolve().parents[1] / "certs"
    directory.mkdir(exist_ok=True)
    files = ["world-demo-ca.crt", "world-demo-ca.key", "server.crt", "server.key"]
    if any((directory / name).exists() for name in files):
        raise SystemExit(
            "Certificates already exist. Keep them; use the same laptop IP, or back them up before regenerating."
        )
    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Describe the World demo CA")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=90))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True
        )
        .sign(ca_key, hashes.SHA256())
    )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    names = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    try:
        names.append(x509.IPAddress(ipaddress.ip_address(args.host)))
    except ValueError:
        names.append(x509.DNSName(args.host))
    certificate = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, args.host)]))
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=60))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    for name, value in [("world-demo-ca.crt", ca), ("server.crt", certificate)]:
        (directory / name).write_bytes(value.public_bytes(serialization.Encoding.PEM))
    for name, value in [("world-demo-ca.key", ca_key), ("server.key", key)]:
        path = directory / name
        path.write_bytes(
            value.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        path.chmod(0o600)
    print(
        f"Created {directory}. Trust only world-demo-ca.crt on your test devices; keep both .key files private."
    )
    print(f"After trusting the CA, open https://{args.host}:8000/app on the phone.")


if __name__ == "__main__":
    main()
