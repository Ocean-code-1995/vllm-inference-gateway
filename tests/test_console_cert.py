"""Exercise checkout-local TLS preparation without altering real operator state."""

import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.console_cert import change_trust, prepare


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL is needed for local console TLS")
class ConsoleCertificateTests(unittest.TestCase):
    """Cover certificate reuse and fail-closed recovery."""

    def test_reuse(self) -> None:
        """Verify the IP identity and preserve both files across launches.

        Returns:
            None after checking the public certificate and owner-only key mode.
        """
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "tls"
            cert = prepare(directory)
            key = directory / "console.key"
            self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)
            info = subprocess.check_output(
                ["openssl", "x509", "-in", str(cert), "-noout", "-text"], text=True
            )
            self.assertIn("127.0.0.1", info)
            identity = cert.read_bytes()
            prepare(directory)
            self.assertEqual(identity, cert.read_bytes())
            key.rename(directory / "saved.key")
            with self.assertRaises(FileNotFoundError):
                prepare(directory)
            self.assertEqual(identity, cert.read_bytes())

    def test_failed_generation(self) -> None:
        """Keep failed OpenSSL runs from publishing partial credential pairs.

        Returns:
            None after checking cleanup on timeout and nonzero exit.
        """
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            for error in (
                subprocess.TimeoutExpired("openssl", 30),
                subprocess.CalledProcessError(1, "openssl"),
            ):
                with patch("scripts.console_cert.subprocess.run", side_effect=error):
                    with self.assertRaises(type(error)):
                        prepare(parent / "tls")
                self.assertEqual(list(parent.iterdir()), [])

    def test_login_trust(self) -> None:
        """Check interactive SSL trust and subsequent prompt-free reuse.

        Returns:
            None after verifying the simulated login keychain command.
        """
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cert = prepare(home / "tls")
            keychain = home / "Library/Keychains/login.keychain-db"
            keychain.parent.mkdir(parents=True)
            keychain.touch()
            info = subprocess.check_output(
                ["openssl", "x509", "-in", str(cert), "-noout", "-text"], text=True
            )
            with (
                patch("scripts.console_cert.sys.platform", "darwin"),
                patch.object(Path, "home", return_value=home),
                patch(
                    "scripts.console_cert.subprocess.check_output", return_value=info
                ),
                patch("scripts.console_cert.trusted", side_effect=[False, True, True]),
                patch("scripts.console_cert.sys.stdin.isatty", return_value=True),
                patch("builtins.input", return_value="yes") as confirm,
                patch("scripts.console_cert.subprocess.run") as run,
            ):
                change_trust(cert, remove=False)
                change_trust(cert, remove=False)
                confirm.assert_called_once()
                run.assert_called_once()
                self.assertEqual(
                    run.call_args.args[0][:-1],
                    [
                        "/usr/bin/security",
                        "add-trusted-cert",
                        "-r",
                        "trustRoot",
                        "-p",
                        "ssl",
                        "-k",
                        str(keychain),
                    ],
                )

    def test_untrust_requires_confirmation(self) -> None:
        """Reject unattended and declined trust removal.

        Returns:
            None after checking that neither case invokes Keychain tools.
        """
        with tempfile.TemporaryDirectory() as tmp:
            cert = prepare(Path(tmp) / "tls")
            with (
                patch("scripts.console_cert.sys.platform", "darwin"),
                patch(
                    "scripts.console_cert.sys.stdin.isatty", side_effect=[False, True]
                ),
                patch("builtins.input", return_value="") as confirm,
                patch("scripts.console_cert.subprocess.run") as run,
            ):
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError, "Cancelled"):
                        change_trust(cert, remove=True)
                confirm.assert_called_once()
                run.assert_not_called()
