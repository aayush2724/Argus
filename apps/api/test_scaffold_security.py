"""Offline guards against restoring the scaffold's historical execution paths."""

import ast
import tomllib
import unittest
from pathlib import Path

API = Path(__file__).resolve().parent
ENGINE = API.parent.parent / "engine"


class ScaffoldSecurityTests(unittest.TestCase):
    def test_bootstrap_and_package_hooks_are_absent(self) -> None:
        for name in ("init", "src/index.ts"):
            with self.subTest(name=name):
                path = API / name
                self.assertFalse(path.exists() or path.is_symlink())

    def test_application_has_no_javascript_toolchain_manifests(self) -> None:
        names = {
            ".npmrc", ".yarnrc", ".yarnrc.yml", "node_modules", "npm-shrinkwrap.json",
            "package.json", "package-lock.json", "pnpm-lock.yaml", "pnpm-workspace.yaml",
            "tsconfig.json", "yarn.lock",
        }
        repo = API.parents[1]
        self.assertFalse(names & {path.name for path in repo.iterdir()})
        for root in (repo / "apps", ENGINE):
            for directory, subdirectories, files in root.walk():
                with self.subTest(directory=directory.relative_to(repo)):
                    self.assertFalse(names & set(subdirectories + files))
                subdirectories[:] = [name for name in subdirectories if name != ".venv"]

    def test_projects_have_no_custom_build_backend_or_unreviewed_entry_points(self) -> None:
        for project in (API, ENGINE):
            with self.subTest(project=project.name):
                config = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
                self.assertNotIn("build-system", config)
                self.assertNotIn("scripts", config["project"])
                self.assertNotIn("entry-points", config["project"])

    def test_scaffold_entry_points_have_no_payload_loader(self) -> None:
        entry_points = {
            API / "argus_app/web.py": {
                "pathlib", "typing", "fastapi", "fastapi.middleware.trustedhost",
                "fastapi.responses", "fastapi.staticfiles", "fastapi.templating", "pydantic",
            },
            API / "argus_app/worker.py": {"argparse"},
            ENGINE / "argus/__main__.py": {"typer"},
        }
        loader_calls = {"__import__", "eval", "exec", "exec_module", "urlopen"}
        for path, allowed_imports in entry_points.items():
            with self.subTest(path=path.name):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        self.assertLessEqual({alias.name for alias in node.names}, allowed_imports)
                    elif isinstance(node, ast.ImportFrom):
                        self.assertEqual(node.level, 0)
                        self.assertIn(node.module, allowed_imports)
                    elif isinstance(node, ast.Call):
                        if isinstance(node.func, ast.Name):
                            self.assertNotIn(node.func.id, loader_calls)
                        elif isinstance(node.func, ast.Attribute):
                            self.assertNotIn(node.func.attr, loader_calls)
