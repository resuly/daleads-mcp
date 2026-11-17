"""Restore the original skill adapter symlinks after extracting a source ZIP.

ZIP readers differ in symlink support, so the handoff stores only canonical
skill files. This helper creates the original thin adapters without overwriting
any existing file or unexpected link. Run it only in a fresh extracted checkout.
"""
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
SKILLS = (
    "daleads-bushfire-screening", "daleads-flood-screening",
    "daleads-full-property-intelligence", "daleads-neighbourhood-context",
    "daleads-noise-screening", "daleads-project-monitoring",
    "daleads-property-core", "daleads-solar-resource",
    "daleads-suburb-signals", "daleads-walkability-screening",
)


def main():
    for adapter in (".agents", ".claude"):
        directory = ROOT / adapter / "skills"
        directory.mkdir(parents=True, exist_ok=True)
        for name in SKILLS:
            if not (ROOT / "skills" / name / "SKILL.md").is_file():
                raise ValueError(f"canonical skill is missing: {name}")
            link = directory / name
            target = f"../../skills/{name}"
            if link.is_symlink() and os.readlink(link) == target:
                continue
            if link.is_symlink() or link.exists():
                raise ValueError(f"refusing to overwrite existing adapter: {link}")
            link.symlink_to(target, target_is_directory=True)
    print("Original skill adapter links restored (or already present).")


if __name__ == "__main__":
    main()
