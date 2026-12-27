"""Command-line interface: python -m personal_ai.cli <command> ...

Examples:
    python -m personal_ai.cli chat "remember that my name is Musk"
    python -m personal_ai.cli memories
    python -m personal_ai.cli backup
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .assistant import Assistant


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="personal-ai")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("chat"); p.add_argument("text")
    p = sub.add_parser("remember"); p.add_argument("text")
    p = sub.add_parser("correct"); p.add_argument("text")
    p = sub.add_parser("forget"); p.add_argument("query")
    sub.add_parser("memories")
    sub.add_parser("backup")
    p = sub.add_parser("export"); p.add_argument("path")
    p = sub.add_parser("import"); p.add_argument("path")
    p.add_argument("--replace", action="store_true")

    args = parser.parse_args(argv)
    assistant = Assistant.from_env()
    store = assistant.store

    if args.command == "chat":
        print(assistant.chat(args.text).reply)
    elif args.command == "remember":
        print(assistant.learn(args.text).message)
    elif args.command == "correct":
        print(assistant.correct(args.text).message)
    elif args.command == "forget":
        print(f"Forgotten {len(assistant.forget(args.query))} matching memories.")
    elif args.command == "memories":
        for memory in store.list_memories():
            print(f"#{memory.id} [{memory.status}] {memory.text}")
    elif args.command == "backup":
        print(f"Backup written: {store.backup_db(Path('data/backups'))}")
    elif args.command == "export":
        print(f"Exported: {store.export_json(args.path)}")
    elif args.command == "import":
        data = json.loads(Path(args.path).read_text(encoding="utf-8"))
        print(f"Imported {store.import_dict(data, replace=args.replace)} memories.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
