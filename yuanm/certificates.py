"""Create a localhost development certificate without overwriting existing keys."""
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def create_certificate(directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    cert, key = directory / "localhost.crt", directory / "localhost.key"
    if cert.exists() or key.exists():
        if cert.exists() and key.exists():
            return cert, key
        raise ValueError("证书文件不完整，请检查证书目录")
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                   .public_key(private.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(minutes=5))
                   .not_valid_after(now + timedelta(days=30))
                   .add_extension(x509.SubjectAlternativeName([
                       x509.DNSName("localhost"), x509.IPAddress(ip_address("127.0.0.1")),
                       x509.IPAddress(ip_address("::1"))]), critical=False)
                   .sign(private, hashes.SHA256()))
    with key.open("xb") as stream:
        stream.write(private.private_bytes(serialization.Encoding.PEM,
                     serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    key.chmod(0o600)
    with cert.open("xb") as stream:
        stream.write(certificate.public_bytes(serialization.Encoding.PEM))
    return cert, key
