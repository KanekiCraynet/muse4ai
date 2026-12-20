"""CLI: employee / assign / list / status / claim / finish."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .core import Store


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="muse4ai-light")
    p.add_argument("--home", default=os.environ.get(
        "MUSE4AI_HOME", str(Path.home() / ".local/share/muse4ai-light")))
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("employee"); e.add_argument("handle")
    a = sub.add_parser("assign"); a.add_argument("employee"); a.add_argument("prompt")
    a.add_argument("--request-id")
    li = sub.add_parser("list"); li.add_argument("--status")
    sub.add_parser("status")
    sub.add_parser("claim")
    f = sub.add_parser("finish"); f.add_argument("code")
    f.add_argument("--result"); f.add_argument("--error")

    args = p.parse_args(argv)
    store = Store(Path(args.home))
    try:
        if args.cmd == "employee":
            out = {"employee": args.handle, "path": str(store.create_employee(args.handle))}
        elif args.cmd == "assign":
            out = store.assign(args.employee, args.prompt, args.request_id)
        elif args.cmd == "list":
            out = store.list_tasks(args.status)
        elif args.cmd == "status":
            out = store.status()
        elif args.cmd == "claim":
            out = store.claim()
        else:
            out = store.finish(args.code, args.result, args.error)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        store.close()
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
