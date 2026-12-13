"""Prepare a checkout-local development certificate and manage explicit macOS trust."""

import argparse
import hashlib
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = """[req]
prompt = no
distinguished_name = subject
x509_extensions = server

[subject]
CN = 127.0.0.1

[server]
subjectAltName = IP:127.0.0.1
basicConstraints = critical,CA:FALSE
extendedKeyUsage = serverAuth
"""


def prepare(directory: Path) -> Path:
    """Create a private pair on first use and check it on subsequent starts.

    Args:
        directory: Dedicated development TLS directory under the local state root.
    Returns:
        Path to the public certificate. Existing files are never replaced.
    """
    if not directory.exists():
        directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=directory.parent) as temp:
            staging = Path(temp)
            config = staging / "openssl.cnf"
            config.write_text(CONFIG)
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-days",
                    "30",
                    "-config",
                    config.name,
                    "-keyout",
                    "console.key",
                    "-out",
                    "console.crt",
                ],
                cwd=staging,
                capture_output=True,
                check=True,
                timeout=30,
            )
            (staging / "console.key").chmod(0o600)
            config.unlink()
            staging.rename(directory)

    cert = directory / "console.crt"
    key = directory / "console.key"
    if key.stat().st_mode & 0o077:
        raise ValueError(f"Restrict {key} to its owner before continuing.")
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key, password="")
    subprocess.run(
        ["openssl", "x509", "-in", str(cert), "-checkend", "0", "-noout"],
        check=True,
        capture_output=True,
        timeout=10,
    )
    return cert


SECURITY = "/usr/bin/security"


def trusted(cert: Path) -> bool:
    """Check user SSL trust without a hostname-specific policy constraint.

    Args:
        cert: Local certificate file.
    Returns:
        True if macOS can validate the SSL certificate offline.
    """
    return (
        subprocess.run(
            [SECURITY, "verify-cert", "-c", str(cert), "-p", "ssl", "-L"],
            capture_output=True,
            timeout=10,
        ).returncode
        == 0
    )


def change_trust(cert: Path, *, remove: bool) -> None:
    """Confirm and change only the current user's local console trust entry.

    Args:
        cert: Public development certificate, possibly expired for removal.
        remove: Remove the user trust entry instead of adding SSL trust.
    Returns:
        None when the requested change succeeds or trust already exists.
    """
    if sys.platform != "darwin":
        raise ValueError("Keychain commands require macOS.")
    # Snapshot one certificate so the displayed fingerprint and imported bytes match.
    der = ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))
    with tempfile.TemporaryDirectory() as temp:
        snapshot = Path(temp) / "console.cer"
        snapshot.write_bytes(der)
        fingerprint = hashlib.sha256(der).digest().hex(":").upper()
        print(f"Console certificate: {cert}\nSHA-256: {fingerprint}", flush=True)
        if remove:
            command = [SECURITY, "remove-trusted-cert", str(snapshot)]
            question = "Remove user trust settings for this certificate?"
        else:
            info = subprocess.check_output(
                [
                    "/usr/bin/openssl",
                    "x509",
                    "-inform",
                    "DER",
                    "-in",
                    str(snapshot),
                    "-noout",
                    "-text",
                ],
                text=True,
                timeout=10,
            )
            lines = [line.strip() for line in info.splitlines()]
            for field, expected in (
                ("X509v3 Subject Alternative Name:", "IP Address:127.0.0.1"),
                ("X509v3 Basic Constraints: critical", "CA:FALSE"),
                ("X509v3 Extended Key Usage:", "TLS Web Server Authentication"),
            ):
                if lines.count(field) != 1 or lines[lines.index(field) + 1] != expected:
                    raise ValueError(
                        "Expected the development server certificate for 127.0.0.1 only."
                    )
            if trusted(snapshot):
                print("macOS already trusts this certificate for SSL.")
                return
            keychain = Path.home() / "Library/Keychains/login.keychain-db"
            if not keychain.is_file():
                raise ValueError(
                    "No login keychain found. Use Keychain Access manually."
                )
            # Chrome ignores macOS trust settings restricted by policy string (-s).
            command = [
                SECURITY,
                "add-trusted-cert",
                "-r",
                "trustRoot",
                "-p",
                "ssl",
                "-k",
                str(keychain),
                str(snapshot),
            ]
            question = (
                "Trust this development certificate for SSL in your login keychain?"
            )
        if not sys.stdin.isatty() or input(
            f"{question} [y/N] "
        ).strip().lower() not in ("y", "yes"):
            raise ValueError(
                "Cancelled. Run the target in an interactive terminal to confirm."
            )
        subprocess.run(command, check=True, timeout=120)
        if not remove and not trusted(snapshot):
            raise ValueError(
                "macOS did not verify the certificate. Check Keychain Access."
            )
        print("User trust entry removed." if remove else "macOS SSL trust verified.")


def main() -> int:
    """Report the certificate location and fingerprint for local verification.

    Returns:
        Zero on success, one for missing tools or unusable credentials.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", nargs="?", choices=("prepare", "trust", "untrust"), default="prepare"
    )
    action = parser.parse_args().action
    directory = ROOT / ".gateway" / "console-tls"
    try:
        if action != "prepare":
            if sys.platform != "darwin":
                raise ValueError("Keychain commands require macOS.")
            remove = action == "untrust"
            change_trust(
                directory / "console.crt" if remove else prepare(directory),
                remove=remove,
            )
            return 0
        cert = prepare(directory)
        print(f"Development certificate: {cert}", flush=True)
        subprocess.run(
            ["openssl", "x509", "-in", str(cert), "-noout", "-sha256", "-fingerprint"],
            check=True,
            timeout=10,
        )
        if sys.platform == "darwin" and not trusted(cert):
            print("For a private Mac, run make console-trust before signing in.")
    except (EOFError, OSError, ValueError, subprocess.SubprocessError) as exc:
        if action != "prepare":
            print(f"Console {action} failed: {exc}", file=sys.stderr)
            return 1
        print(f"Cannot prepare console TLS: {exc}", file=sys.stderr)
        print(
            "Check OpenSSL and the local certificate pair. To regenerate, "
            "move .gateway/console-tls aside and run make console-cert.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
