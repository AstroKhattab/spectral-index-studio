"""Command line: open the app, or fit a catalogue without it."""
from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import webbrowser

from . import CITATION, __version__


def free_port(host, port):
    for p in [port, *range(port + 1, port + 40), 0]:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as s:
            try:
                s.bind((host, p))
                return s.getsockname()[1]
            except OSError:
                continue
    raise SystemExit("No free port was found.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="spectral-index-studio", description="Spectral index fitting for one source or for millions.",
                                 epilog="Please cite: " + CITATION)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="command")
    a = sub.add_parser("app", help="open the app in the browser (the default)")
    for p in (ap, a):
        p.add_argument("--port", type=int, default=8642)
        p.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 only inside a container or a trusted network")
        p.add_argument("--no-browser", action="store_true")
        p.add_argument("--stop-with-stdin", action="store_true", help=argparse.SUPPRESS)       # used by the Mac app
    f = sub.add_parser("fit", help="fit a catalogue and save it with the new columns")
    f.add_argument("catalogue")
    f.add_argument("-o", "--output", required=True, help="csv, tsv, xlsx, fits, vot, ecsv or parquet")
    f.add_argument("--model", default="powerlaw", help="powerlaw, curved, freefree, ffa_ext, ffa_int, ssa, syn_th, cutoff or auto")
    f.add_argument("--nu0", type=float, default=1000.0, help="reference frequency in MHz")
    f.add_argument("--space", choices=("flux", "log"), default="flux")
    f.add_argument("--errors", choices=("absolute", "scaled", "inflate"), default="absolute")
    f.add_argument("--cal", type=float, default=0.0, help="calibration error in percent, added in quadrature")
    f.add_argument("--default-err", type=float, default=10.0, help="error in percent for readings that have none")
    f.add_argument("--sheet")
    x = ap.parse_args(argv)
    if x.command == "fit":
        return fit(x)
    import uvicorn

    from .server import create_app
    port = free_port(x.host, x.port)
    url = f"http://127.0.0.1:{port}/"
    print(f"Spectral Index Studio {__version__} is running at {url}\nPress Ctrl+C to stop.", flush=True)
    if x.stop_with_stdin:
        threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()
    if not x.no_browser:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    uvicorn.run(create_app(["*"] if x.host not in ("127.0.0.1", "localhost", "::1") else None), host=x.host, port=port, log_level="warning")
    return 0


def fit(x):
    from .catalogue import Catalogue
    from .io import TableError
    try:
        c = Catalogue.open(x.catalogue, x.sheet)
        m = c.guess()
        m["cal"], m["default_err"] = x.cal, x.default_err
        c.map(m)
        cov = c.coverage()
        print(f"{c.name}: {cov['sources']:,} sources, {cov['readings']:,} readings")
        for b in (m.get("bands") or []):
            print(f"   {b['flux']}  ->  {b['freq']} {b['freq_unit']}, {b['flux_unit']}{'' if b['unit_known'] else ' (assumed)'}, error: {b['err'] or 'none'}")
        c.fit(model=x.model, nu0=x.nu0, space=x.space, errors=x.errors)
        n = c.class_counts()
        print(f"   fitted {n['all'] - n['none']:,}, not fitted {n['none']:,}")
        c.export(x.output)
        print(f"saved {x.output}\nPlease cite: {CITATION}")
        return 0
    except TableError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
