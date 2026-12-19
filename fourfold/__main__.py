"""CLI: python -m fourfold {download,build,validate}"""
import argparse
import datetime as dt


def main():
    ap = argparse.ArgumentParser(prog="fourfold")
    ap.add_argument("command", choices=["download", "build", "validate"])
    ap.add_argument("--start", type=dt.date.fromisoformat)
    ap.add_argument("--end", type=dt.date.fromisoformat)
    args = ap.parse_args()
    if args.command == "download":
        from . import config, download
        download.run(args.start or config.START, args.end)
    elif args.command == "build":
        from . import build
        build.run()
    else:
        from . import validate
        validate.run()


if __name__ == "__main__":
    main()
