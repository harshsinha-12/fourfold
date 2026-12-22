"""CLI: python -m fourfold {download,build,validate,backtest}"""
import argparse
import datetime as dt


def main():
    ap = argparse.ArgumentParser(prog="fourfold")
    ap.add_argument("command", choices=["download", "build", "validate", "backtest", "monthly", "status", "demo", "ai-smoke",
                                        "supabase", "fingerprint"])
    ap.add_argument("period", nargs="?", choices=["build", "validate", "locked"])
    ap.add_argument("--start", type=dt.date.fromisoformat)
    ap.add_argument("--end", type=dt.date.fromisoformat)
    ap.add_argument("--offline", action="store_true", help="monthly: use built data and skip live downloads")
    ap.add_argument("--month", default="2023-11", help="demo month (YYYY-MM, before 2024)")
    ap.add_argument("--accept-revision", metavar="REASON",
                    help="monthly: take corrected data that changes a sealed record; the original is kept")
    ap.add_argument("--ai-command", help="stand-in program for the model, for testing")
    args = ap.parse_args()
    if args.period and args.command != "backtest":
        ap.error("the period argument is only for backtest")
    if args.command in ("monthly", "status", "demo", "ai-smoke", "supabase", "fingerprint"):
        from . import paper
        from .ledger import LedgerError
        root = paper.output_root()
        try:
            if args.command in ("supabase", "fingerprint"):
                from . import supabase
                print(supabase.sync(root) if args.command == "supabase" else supabase.fingerprint(root))
            elif args.command == "status":
                print(paper.status(root))
            elif args.command == "monthly":
                paper.monthly(root, offline=args.offline, command=args.ai_command,
                              accept=args.accept_revision)
            elif args.command == "demo":
                paper.demo(root, args.month)
            else:
                from . import ai
                from .ledger import canonical, exclusive
                folder = root / "demo"
                with exclusive(folder):
                    target = folder / "ai-smoke.json"
                    if target.exists():
                        ap.error(f"smoke request already recorded: {target}")
                    inputs = {"demo": True, "cash_weight": 1, "buying_allowed": True,
                              "stocks": {"Stock A": {"rank": 1, "score": 1.2, "annual_volatility": 0.24,
                                                    "holding_weight": 0, "above_average": True,
                                                    "within_price_limit": True}}}
                    prompt = canonical(inputs)
                    record = {"model": ai.MODEL, "system": ai.SYSTEM, "prompt": prompt}
                    target.write_text(canonical(record))
                    output = ai.invoke(prompt, args.ai_command)
                    raw, cost, error = ai.unwrap(output)
                    actions, invalid = ai.parse(raw, {"Stock A": 0}, {}, {0})
                    target.write_text(canonical(dict(record, reply=output, cost_usd_estimate=cost,
                                                     error=error or invalid, actions=actions)))
                    print(target)
                    if error or invalid:
                        raise SystemExit(error or invalid)
        except (LedgerError, RuntimeError, ValueError) as error:
            raise SystemExit(str(error)) from error
        return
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
