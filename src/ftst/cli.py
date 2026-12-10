"""Command line interface: ``ftst serve``, ``ftst demo`` and ``ftst --version``."""
import argparse
import os
import random
import sys
import time

from ._version import __version__


def _serve(args):
    from .server import serve

    db = args.db
    if not db and args.data_dir:
        db = os.path.join(args.data_dir, "ftst.db")
    serve(host=args.host, port=args.port, db=db, user=args.user, password=args.password,
          retention_days=args.retention_days, quiet=args.quiet)
    return 0


def _demo(args):
    from . import tqdm, trange

    if not os.environ.get("FTST_HOST"):
        print("ftst demo: FTST_HOST is not set, so bars only render here in the terminal.", file=sys.stderr)
    for epoch in trange(args.epochs, desc="epochs", unit="epoch"):
        with tqdm(total=args.steps, desc="epoch {}".format(epoch + 1), leave=False) as bar:
            for _ in range(args.steps):
                time.sleep(args.delay * random.uniform(0.5, 1.5))
                bar.update()
                bar.set_postfix(loss="{:.3f}".format(random.random() / (epoch + 1)))
        tqdm.write("epoch {} done".format(epoch + 1))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="ftst", description="Drop-in replacement for tqdm with a live, self-hosted dashboard.")
    parser.add_argument("--version", action="version", version="ftst " + __version__)
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the dashboard server that ftst progress bars report to")
    serve.add_argument("--host", default=os.environ.get("FTST_BIND", "0.0.0.0"),
                       help="interface to bind (default: 0.0.0.0, env FTST_BIND)")
    serve.add_argument("--port", type=int, default=int(os.environ.get("FTST_PORT", "8765")),
                       help="port to listen on (default: 8765, env FTST_PORT)")
    serve.add_argument("--db", default=os.environ.get("FTST_DB"),
                       help="SQLite file for dashboards and runs (default: ~/.local/share/ftst/ftst.db, env FTST_DB)")
    serve.add_argument("--data-dir", default=os.environ.get("FTST_DATA_DIR"),
                       help="directory for all persistent state, stored as ftst.db inside it "
                            "(env FTST_DATA_DIR; --db wins if both are given)")
    serve.add_argument("--user", default=os.environ.get("FTST_USER"),
                       help="basic auth user (default: env FTST_USER)")
    serve.add_argument("--password", default=os.environ.get("FTST_PASSWORD"),
                       help="basic auth password (default: env FTST_PASSWORD)")
    serve.add_argument("--retention-days", type=float, default=7.0,
                       help="forget runs not heard from for this many days, 0 keeps them (default: 7)")
    serve.add_argument("--quiet", action="store_true", help="do not log every request")
    serve.set_defaults(func=_serve)

    demo = sub.add_parser("demo", help="show a few fake progress bars, handy to try the dashboard")
    demo.add_argument("--epochs", type=int, default=3)
    demo.add_argument("--steps", type=int, default=200)
    demo.add_argument("--delay", type=float, default=0.03, help="average seconds per step")
    demo.set_defaults(func=_demo)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())


def run():
    """Console script entry point."""
    sys.exit(main())
