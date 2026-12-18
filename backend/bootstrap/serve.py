"""Start the local HTTP server with a validated authentication configuration."""

import argparse
import os

import uvicorn

from adapters.http_boundary import loopback_host


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8010")))
    args = parser.parse_args()
    docker_local = os.getenv("MV_DOCKER_LOCAL") == "1" and args.host == "0.0.0.0"
    if os.getenv("COOKIE_SECURE") == "0" and (
        (not loopback_host(args.host) and not docker_local)
        or os.getenv("APP_ENV") != "local"
        or os.getenv("PUBLIC_BASE_URL")
        or os.getenv("K_SERVICE")
    ):
        parser.error("Non-Secure cookies require APP_ENV=local and an explicit HTTP loopback bind")
    uvicorn.run("bootstrap.app:app", host=args.host, port=args.port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
