"""Run the Tender AI HTTP API locally with Uvicorn."""

import argparse
import os

from tender_ai.api.app import create_app


def main():
    """CLI: serve the API on the configured host and port."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.getenv("TENDER_API_HOST", "127.0.0.1"))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("TENDER_API_PORT", "8000")),
        help="TCP port (default: 8000)",
    )
    args = parser.parse_args()
    try:
        import uvicorn
    except ImportError:
        parser.exit(1, "Install API dependencies from requirements.txt before serving.\n")
    uvicorn.run(create_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
