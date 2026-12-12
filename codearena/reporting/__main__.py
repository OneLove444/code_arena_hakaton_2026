import argparse

from .web import create_app

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--trusted-uploads", action="store_true", help="enable local trusted Python file execution"
    )
    args = parser.parse_args()
    create_app(trusted_uploads=args.trusted_uploads).run(
        host="127.0.0.1", port=8000, threaded=False
    )
