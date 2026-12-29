"""Enforces the dependency rules of docs/README.md.

Each *unit* may import only the units listed for it. A package that has no
rule here fails the test, so adding a package means declaring its rule.
Packages that do not exist yet are simply not checked.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "src"
RETRO = "baseball.retro"
WAREHOUSE = "baseball.warehouse"
FEATURES = "baseball.features"
MODEL = "baseball.model"
KBO = "baseball.sources.kbo"  # shared KBO constants and mappings

ALLOWED: dict[str, set[str]] = {
    RETRO: set(),
    WAREHOUSE: {RETRO},
    FEATURES: {RETRO, WAREHOUSE},
    MODEL: {FEATURES},
    "baseball.learn": {RETRO, WAREHOUSE, FEATURES, MODEL},
    "baseball.predict": {RETRO, WAREHOUSE, FEATURES, MODEL},
    "baseball.sources.retrosheet": {RETRO},
    KBO: {RETRO},
    # collect and parse talk to each other only through files, never by import
    f"{KBO}.collect": {RETRO, KBO},
    f"{KBO}.parse": {RETRO, KBO},
}


def unit_of(module: str) -> str:
    parts = module.split(".")
    if len(parts) >= 3 and parts[1] == "sources":
        if parts[2] == "kbo" and len(parts) >= 4 and parts[3] in ("collect", "parse"):
            return ".".join(parts[:4])
        return ".".join(parts[:3])
    return ".".join(parts[:2])


def module_name(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imported_modules(path: Path, this: str) -> set[str]:
    package = this if path.name == "__init__.py" else this.rsplit(".", 1)[0]
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[: len(base) - (node.level - 1)]
                name = ".".join(base + ([node.module] if node.module else []))
            else:
                name = node.module or ""
            found.add(name)
            found.update(f"{name}.{a.name}" for a in node.names)
    return {m for m in found if m == "baseball" or m.startswith("baseball.")}


def source_files() -> list[Path]:
    return sorted((ROOT / "baseball").rglob("*.py"))


def test_imports_follow_layer_rules():
    violations: list[str] = []
    for path in source_files():
        this = module_name(path)
        if this == "baseball":
            continue
        unit = unit_of(this)
        if unit not in ALLOWED:
            violations.append(f"{this}: no rule declared for unit {unit}")
            continue
        for imported in imported_modules(path, this):
            if imported == "baseball":
                continue
            target = unit_of(imported)
            if target != unit and target not in ALLOWED[unit]:
                violations.append(f"{this} imports {imported} ({unit} may not use {target})")
    assert not violations, "\n".join(violations)


def test_kbo_is_mentioned_only_inside_sources_kbo():
    offenders = []
    for path in source_files():
        if unit_of(module_name(path)).startswith(KBO):
            continue
        if re.search(r"\bkbo\b", path.read_text(encoding="utf-8"), re.IGNORECASE):
            offenders.append(module_name(path))
    assert not offenders, f"KBO knowledge outside baseball.sources.kbo: {offenders}"


def test_no_catch_all_packages():
    banned = {"core", "common", "utils", "util", "helpers", "misc"}
    names = {p.name for p in (ROOT / "baseball").rglob("*") if p.is_dir()}
    assert not (names & banned), f"catch-all package names: {sorted(names & banned)}"
