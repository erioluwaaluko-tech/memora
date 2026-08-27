#!/usr/bin/env python
"""
CLI convenience wrapper around the seed loader — bypasses the API for quick
local resets while developing.

Usage:
    python scripts/seed_demo.py                       # loads networking.json
    python scripts/seed_demo.py --seed biology_portability
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.database import SessionLocal, init_db  # noqa: E402
from app.db.repositories.seed_repo import load_seed_graph  # noqa: E402
from app.schemas.seed import SeedGraph  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Load a Memora seed graph.")
    parser.add_argument("--seed", default="networking", help="Seed file name (without .json)")
    args = parser.parse_args()

    setup_logging()
    init_db()

    seed_path = settings.seed_dir / f"{args.seed}.json"
    if not seed_path.exists():
        available = sorted(p.stem for p in settings.seed_dir.glob("*.json"))
        print(f"No seed file named '{args.seed}'. Available: {available}", file=sys.stderr)
        sys.exit(1)

    seed = SeedGraph.model_validate(json.loads(seed_path.read_text()))

    db = SessionLocal()
    try:
        summary = load_seed_graph(db, seed)
    finally:
        db.close()

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
