"""Command line for Harbor.

    harbor-crisis                         start the API on 127.0.0.1:8000
    harbor-crisis serve --host 0.0.0.0 --port 8080
    harbor-crisis report --year 2026      print the SB 243 yearly counts as JSON
    harbor-crisis report --tenant acme    only one tenant's counts
    harbor-crisis invite --note "Dana"    make a one-time sign-up code (HARBOR_SIGNUP_MODE=invite)
    harbor-crisis invites                 list codes and whether each was used
    harbor-crisis reset-password EMAIL    set a temporary password (there is no email service)
"""

import argparse
import json
import sys
import time
from typing import List, Optional

from harbor import __version__


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="harbor-crisis", description="Crisis check and SB 243 evidence for AI chat apps.")
    parser.add_argument("--version", action="version", version=f"harbor-crisis {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="start the API (default)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")

    report = sub.add_parser("report", help="print the yearly SB 243 counts from the audit log")
    report.add_argument("--year", type=int, default=time.gmtime().tm_year)
    report.add_argument("--tenant", default=None, help="API key label; all tenants when left out")

    invite = sub.add_parser("invite", help="create a one-time sign-up code")
    invite.add_argument("--note", default="", help="who the code is for (stored, shown in `invites`)")
    sub.add_parser("invites", help="list sign-up codes")
    reset = sub.add_parser("reset-password", help="give an account a temporary password")
    reset.add_argument("email")

    args = parser.parse_args(argv)

    if args.command in ("invite", "invites", "reset-password"):
        from harbor import accounts

        if args.command == "invite":
            print(accounts.create_invite(args.note))
        elif args.command == "invites":
            print(json.dumps(accounts.list_invites(), indent=2))
        else:
            try:
                print(accounts.admin_reset_password(args.email))
            except accounts.AccountError as e:
                print(e.message, file=sys.stderr)
                return 1
        return 0

    if args.command == "report":
        from harbor import store

        print(json.dumps(store.compliance_report(args.year, label=args.tenant), indent=2))
        return 0

    import uvicorn

    host = getattr(args, "host", "127.0.0.1")
    port = getattr(args, "port", 8000)
    uvicorn.run("harbor.api:app", host=host, port=port, reload=getattr(args, "reload", False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
