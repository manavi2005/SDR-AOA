"""``python -m sdr_studio`` — launch the Studio server.

Usage:
    python -m sdr_studio [--host H] [--port P]
"""
import argparse

from .server import serve


def main():
    ap = argparse.ArgumentParser(prog="sdr_studio", description="SDR Research Studio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8777)
    args = ap.parse_args()
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
