"""Start the local single-worker API without loading OCR models."""

import argparse
from pathlib import Path
from dotenv import load_dotenv
import uvicorn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        type=Path,
        help="Optional local environment file; never copied to frontend",
    )
    parser.add_argument("--data-dir", type=Path, default=Path("runtime-web"))
    parser.add_argument(
        "--frontend-dist",
        type=Path,
        help="Optional built frontend directory for single-origin serving",
    )
    args = parser.parse_args()
    if args.env_file:
        load_dotenv(args.env_file, override=False, interpolate=False)
    from .app import create_app

    uvicorn.run(
        create_app(args.data_dir, frontend_dist=args.frontend_dist),
        host="127.0.0.1",
        port=8080,
        workers=1,
    )


if __name__ == "__main__":
    main()
