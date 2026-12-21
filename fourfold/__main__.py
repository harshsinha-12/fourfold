"""CLI: python -m fourfold {download,build,validate,backtest}"""
import argparse
import datetime as dt


def main():
    ap = argparse.ArgumentParser(prog="fourfold")
    ap.add_argument("command", choices=["download", "build", "validate", "backtest"])
    ap.add_argument("period", nargs="?", choices=["build", "validate", "locked"])
    ap.add_argument("--start", type=dt.date.fromisoformat)
    ap.add_argument("--end", type=dt.date.fromisoformat)
    args = ap.parse_args()
    if args.command == "download":
        from . import config, download
        download.run(args.start or config.START, args.end)
    elif args.command == "build":
        from . import build
        build.run()
    elif args.command == "backtest":
        from . import backtest
        if not args.period:
            ap.error("backtest needs a period: build, validate or locked")
        backtest.run(args.period)
    else:
        from . import validate
        validate.run()


if __name__ == "__main__":
    main()
