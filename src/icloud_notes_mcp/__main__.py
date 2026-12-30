"""CLI entry: MCP stdio server or local login helpers."""

from __future__ import annotations

import argparse
import json
import sys

from icloud_notes_mcp.session import auth_status, login_interactive, logout


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="icloud-notes-mcp",
        description="Read-only MCP server for iCloud Notes.",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="serve",
        choices=("serve", "login", "status", "logout"),
    )
    parser.add_argument(
        "--password",
        action="store_true",
        help="Парольный вход вместо ключа доступа в Chrome.",
    )
    args = parser.parse_args(argv)

    if args.command == "serve":
        from icloud_notes_mcp.server import run

        run()
        return
    if args.command == "login":
        login_interactive(password_login=args.password)
        return
    if args.command == "logout":
        logout()
        return
    json.dump(auth_status(), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
