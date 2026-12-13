"""Check static imports across gateway package boundaries."""

import ast
import unittest
from collections.abc import Iterator
from importlib.util import resolve_name
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src/inference_gateway"


def dependencies(source: Path) -> Iterator[str]:
    """Resolve absolute and relative imports, including function-local imports.

    Args:
        source: Python module inside the gateway package.
    Yields:
        Fully qualified module or imported member names.
    """
    package = ".".join(source.parent.relative_to(PACKAGE.parent).parts)
    for node in ast.walk(ast.parse(source.read_text(), filename=str(source))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            for alias in node.names:
                yield f"{module}.{alias.name}"


class PackageBoundaries(unittest.TestCase):
    """Keep HTTP adapters separate from shared application logic."""

    def test_domain_imports(self) -> None:
        """Keep shared code independent of HTTP frameworks and API implementations.

        Returns:
            None after checking each shared module.
        """
        for folder in ("access", "identity", "operations", "observability"):
            for source in (PACKAGE / folder).rglob("*.py"):
                for target in dependencies(source):
                    with self.subTest(source=source.name, target=target):
                        self.assertFalse(
                            target.startswith(
                                ("fastapi.", "starlette.", "inference_gateway.api.")
                            )
                        )
                        if folder == "observability" and target.startswith(
                            "inference_gateway."
                        ):
                            self.assertTrue(
                                target.startswith("inference_gateway.observability.")
                            )

    def test_http_boundaries(self) -> None:
        """Allow the console to mount collection and the CLI to start the console.

        Returns:
            None after checking imports between interfaces.
        """
        allowed = {
            "api/inference": ("api.inference.",),
            "api/collection": ("api.collection.",),
            "api/management": ("api.management.", "api.collection.app."),
            "cli": ("api.management.app.serve",),
        }
        for folder, prefixes in allowed.items():
            for source in (PACKAGE / folder).rglob("*.py"):
                for target in dependencies(source):
                    if target.startswith("inference_gateway.api."):
                        with self.subTest(source=source.name, target=target):
                            self.assertTrue(
                                target.removeprefix("inference_gateway.").startswith(
                                    prefixes
                                )
                            )
