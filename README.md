# ftst

**A drop-in replacement for [tqdm](https://github.com/tqdm/tqdm) that also streams every progress bar to a live, self-hosted dashboard.**

```diff
- from tqdm import tqdm
+ from ftst import tqdm
```

Your bars keep rendering in the terminal exactly as before. Set `FTST_HOST` and they also show up, live, in a
modern glass-style web dashboard served by `ftst serve` on your own server, from every machine and process at once.

![Dashboard](https://raw.githubusercontent.com/NayerAI/ftst/main/docs/dashboard.png)

## Install

```bash
pip install ftst        # or: uv add ftst
```

Python 3.9+. The only dependency is tqdm itself.

## Drop-in mode

`ftst.tqdm` is a subclass of `tqdm.tqdm`, so every argument, method and integration keeps working:

| tqdm | ftst |
| --- | --- |
| `from tqdm import tqdm, trange` | `from ftst import tqdm, trange` |
| `from tqdm.auto import tqdm` | `from ftst.auto import tqdm` |
| `from tqdm.autonotebook import tqdm` | `from ftst.autonotebook import tqdm` |
| `from tqdm.notebook import tqdm, tnrange` | `from ftst.notebook import tqdm, tnrange` |
| `from tqdm.asyncio import tqdm` | `from ftst.asyncio import tqdm` |
| `from tqdm.std import tqdm` | `from ftst.std import tqdm` |
| `from tqdm.gui import tqdm` | `from ftst.gui import tqdm` |
| `from tqdm.contrib import tenumerate, tzip, tmap` | `from ftst.contrib import tenumerate, tzip, tmap` |
| `from tqdm.contrib.concurrent import thread_map, process_map` | `from ftst.contrib.concurrent import thread_map, process_map` |
| `from tqdm.contrib.logging import logging_redirect_tqdm` | `from ftst.contrib.logging import logging_redirect_tqdm` |

That includes `total=`, `desc=`, `unit=`/`unit_scale=`, `leave=`, `position=` (nested bars), `postfix=`,
`bar_format=`, `disable=`, context managers, manual `update()`, `set_description()`, `set_postfix()`,
`reset()`, `tqdm.write()`, `tqdm.pandas()`, and updating a bar from threads or `multiprocessing.Pool` callbacks.
Anything you pass as `tqdm_class=` can be an ftst class too.

When `FTST_HOST` is **not** set, ftst does nothing beyond what tqdm does.

## Reporting to a dashboard

Set these where your program runs:

| Variable | Meaning |
| --- | --- |
| `FTST_HOST` | URL of your `ftst serve` instance, e.g. `https://progress.example.org` or `myserver:8765` (http is assumed without a scheme) |
| `FTST_USER` | basic auth user, checked by the reverse proxy in front of `ftst serve` |
| `FTST_PASSWORD` | basic auth password, checked by the reverse proxy |
| `FTST_API` | the API key of your dashboard (create one in the web UI) |
| `FTST_NAME` | *optional* label for this run in the dashboard (defaults to the script name) |
| `FTST_INTERVAL` | *optional* seconds between reports, default `1` |
| `FTST_TIMEOUT` | *optional* network timeout in seconds, default `3` |
| `FTST_QUIET` | *optional* `1` hides the one-line warning printed if the server can't be reached |

How it works and what it guarantees:

- **Never breaks your program.** Reporting runs in a single daemon thread per process. The hot path
  (`update()`, iteration) does no extra work at all; the thread reads each bar's state about once a second.
  Network errors, timeouts, a wrong password or an unknown key are swallowed (one warning line, then silence,
  with exponential back-off up to 30 s).
- **Bounded exit.** At interpreter exit ftst tries once to send the final state, waiting at most 2 seconds, and
  skips it entirely if the server has been unreachable.
- **Multiprocessing aware.** Each process (including forked `Pool` workers that create their own bars) reports
  as its own run with host name, pid and command line.

Try it with the built-in demo:

```bash
export FTST_HOST=http://myserver:8765 FTST_USER=me FTST_PASSWORD=secret FTST_API=ftst_...
ftst demo
```

## `ftst serve`

```bash
ftst serve --port 8765 --data-dir /var/lib/ftst
```

| Flag | Env | Default |
| --- | --- | --- |
| `--host` | `FTST_BIND` | `0.0.0.0` |
| `--port` | `FTST_PORT` | `8765` |
| `--data-dir` | `FTST_DATA_DIR` | stores `ftst.db` there |
| `--db` | `FTST_DB` | `~/.local/share/ftst/ftst.db` (wins over `--data-dir`) |
| `--retention-days` |  | `7` (runs not heard from for this long are deleted; `0` keeps them) |
| `--quiet` |  | log every request unless set |

The server uses only the Python standard library (`http.server` + SQLite).

**Authentication is left to a reverse proxy.** `ftst serve` has no login of its own; the clients send
`FTST_USER` / `FTST_PASSWORD` as HTTP basic auth, which your proxy checks. With Caddy:

```caddy
progress.example.org {
    basic_auth {
        # generate the hash with: caddy hash-password
        me $2a$14$...
    }
    reverse_proxy 127.0.0.1:8765
}
```

The browser asks for the same user and password when you open the dashboard. Bind `ftst serve` to
`127.0.0.1` (`--host 127.0.0.1`) or a private network so it is only reachable through the proxy.

### The dashboard

Open the server in a browser. On the first visit you choose:

- **Create new dashboard**: you get a fresh API key and a ready-to-copy `export` snippet for `FTST_API`.
- **Join dashboard**: paste an existing key to see that dashboard.

The browser remembers the key (localStorage), so later visits go straight to your dashboard. The key button in
the top bar shows the key and setup snippet again, and lets you leave the dashboard. You can also open
`https://your-server/?key=ftst_...` to join directly.

Each dashboard is identified by its API key, which separates users of a shared server. Keys are stored as
SHA-256 hashes. Runs show as cards with their status (running, idle, finished, stopped if the process exited with
unfinished bars, lost if it stopped reporting), and every bar shows percentage, counts, rate, elapsed time, ETA
and its postfix values. The layout adapts from phones to wide screens, and to light and dark mode.

### HTTP API

All endpoints take the dashboard key in the `X-FTST-API` header.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/dashboards` | create a dashboard, returns `{"key": ...}`; with a body `{"key": "..."}` (16-200 characters) it registers that key instead, so another tool can share its API key with ftst (idempotent) |
| `POST` | `/api/dashboards/check` | 200 if the key exists, 404 otherwise |
| `POST` | `/api/report` | used by the client: `{"run": {...}, "bars": [...]}` |
| `GET` | `/api/dashboard` | runs and bars of the dashboard |
| `DELETE` | `/api/runs/<id>` | remove one run |
| `DELETE` | `/api/runs?finished=1` | remove every run that is no longer running |
| `GET` | `/healthz` | health check |

## Development

```bash
uv sync
uv run pytest
```

## Publishing to PyPI

1. Create an account on [pypi.org](https://pypi.org) and an API token under
   *Account settings → API tokens* (scope it to the `ftst` project after the first upload).
2. Bump the version in **both** `pyproject.toml` and `src/ftst/_version.py`.
3. Build and check:

   ```bash
   rm -rf dist
   uv build                       # writes dist/ftst-X.Y.Z.tar.gz and dist/ftst-X.Y.Z-py3-none-any.whl
   uvx twine check dist/*
   ```

4. Optional dry run on TestPyPI:

   ```bash
   uv publish --publish-url https://test.pypi.org/legacy/ --token pypi-...
   pip install -i https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple ftst
   ```

5. Publish:

   ```bash
   uv publish --token pypi-...     # or set UV_PUBLISH_TOKEN
   ```

To publish from GitHub Actions without a token, add a
[trusted publisher](https://docs.pypi.org/trusted-publishers/) for this repo on PyPI and run `uv publish`
in a workflow with `permissions: id-token: write`.

## License

MIT
