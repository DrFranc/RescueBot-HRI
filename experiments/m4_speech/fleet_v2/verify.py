"""Read-only verification of the V2 overlay and optionally an updated offline copy."""
import argparse
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installed", nargs="?", type=Path, help="Updated RescueBot root")
    args = parser.parse_args()
    entries = {}
    for line in (HERE / "overlay.sha256").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if name in entries or ".." in Path(name).parts or Path(name).anchor:
            raise SystemExit(f"Invalid entry: {name}")
        entries[name] = digest
    sources = HERE / "overlay"
    files = {p.relative_to(sources).as_posix() for p in sources.rglob("*")
             if p.is_file() and "__pycache__" not in p.parts}
    if not entries or files != entries.keys():
        raise SystemExit(f"Unexpected or missing files: {sorted(files ^ entries.keys())}")
    for root in [sources, args.installed]:
        if root is None:
            continue
        mismatch = []
        for name, expected in entries.items():
            path = root / name
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected:
                mismatch.append(name)
        if mismatch:
            raise SystemExit("Missing or changed:\n" + "\n".join(mismatch))
        print(f"OK: {len(entries)} files under {root.name}")


if __name__ == "__main__":
    main()
