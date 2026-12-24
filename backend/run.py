from __future__ import annotations

import argparse
from app.core.config import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the BinZate LAN transfer service")
    parser.add_argument("--show-token", action="store_true", help="Print the local temporary LAN access token")
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.show_token:
        print(settings.get_or_create_token())
        return
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False, access_log=False, log_level="info")


if __name__ == "__main__":
    main()
