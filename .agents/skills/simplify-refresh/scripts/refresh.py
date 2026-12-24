"""Refresh a Simplify MCP checkout's .env using masked input."""

import asyncio
import os
import re
import sys
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx


def main() -> None:
    env = Path(".env")
    if not Path("simplify/session.py").is_file() or not Path("server.py").is_file():
        sys.exit("Run this from the Simplify MCP server directory.")
    if env.is_symlink():
        sys.exit("Use a regular .env file.")
    gui = sys.argv[1:] == ["--gui"]
    if sys.argv[1:] and not gui:
        sys.exit("Use --gui or no arguments. Keep cookie values off the command line.")
    if not gui and not sys.stdin.isatty():
        sys.exit("Use a local terminal or --gui.")

    sys.path.insert(0, str(Path.cwd()))
    from simplify.session import TrackerError
    from simplify.tracker import fetch_tracker_page

    warnings.simplefilter("error", GetPassWarning)
    print(f"Updating {env.absolute()} after verification.")
    keys = ("SIMPLIFY_REFRESH", "SIMPLIFY_CSRF")
    for key in keys:
        if gui:
            try:
                from tkinter import TclError
                from tkinter.simpledialog import askstring
            except ImportError:
                sys.exit("Tk is unavailable. Run without --gui in a private terminal.")
            try:
                value = askstring("Simplify MCP", f"{env.absolute()}\nPaste {key}", show="*")
            except TclError:
                sys.exit("No desktop available. Run without --gui in a private terminal.")
            if value is None:
                sys.exit("Cancelled. Nothing was saved.")
        else:
            value = getpass(f"{key} (hidden): ")
        value = value.strip()
        if not re.fullmatch(r"[a-zA-Z0-9_.~%+=:/|-]+", value):
            sys.exit("Paste just the cookie value. Nothing was saved.")
        os.environ[key] = value

    async def verify() -> None:
        async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
            await fetch_tracker_page(client, 0)

    try:
        asyncio.run(verify())
    except TrackerError as error:
        sys.exit(f"Nothing was saved. {error}")

    text = env.read_text(encoding="utf-8") if env.exists() else ""
    for key in keys:
        entry = f"{key}={os.environ[key]}"
        text, count = re.subn(rf"(?m)^[ \t]*(?:export[ \t]+)?{key}[ \t]*=.*$", entry, text)
        if not count:
            text += ("" if not text or text.endswith("\n") else "\n") + entry + "\n"

    with TemporaryDirectory(dir=".", prefix=".env.") as folder:
        temp = Path(folder) / ".env"
        temp.touch(mode=0o600)
        temp.write_text(text, encoding="utf-8")
        temp.replace(env)
    print("Simplify verified. Restart the Simplify MCP server to use the saved session.")


if __name__ == "__main__":
    main()
