# bay-scoreboard

The dashboard pages for the sim: Scoreboard, Shot List, History, the TV tab, the Ops tab, Verify
(mark each shot right or wrong against GSPro's own screen) and League (an embedded standings
page). Static pages served by one small standard-library process; no database, no scoring.

Split out of bay-capture (`dashboard/index.html`, `verify.html`, `league.html`) on
2026-11-18. The data stays there: the pages read bay-capture's `/api/*` from the host they were
opened on. The scoring logic (scoreboard, skins, GIR/FIR, stats) is
[bay-rules](../bay-rules)'s, served by bay-capture's API; these pages are a front end over it.

**When the pages read.** The Scoreboard, Shot List and TV tabs read bay-api once at load, then when its event stream
(`/v1/events`) says something happened (a shot, its resting surface, the turn, a hole, a round), when a tab is opened,
and every 30 s in case an event was missed. While the stream is down they read every 3 s. A tab left open behind
another holds no stream and reads every 30 s.

**Setting up:** with an AI agent, following [SETUP.md](../bay-capture/SETUP.md) in bay-capture.

## Run

```
python scoreboard_server.py            # http://<this PC>:7485/
python scoreboard_server.py --port N   # a spare port, for testing
python scoreboard_config.py            # what settings are in effect
python -m unittest discover -s tests -t .
```

| Path | What |
|---|---|
| `/`, `/scoreboard`, `/shots`, `/history`, `/tv`, `/ops` | the dashboard: one page, one URL per tab, so reloads keep the tab, Back works and a display can bookmark `/tv` |
| `/verify` | shot check; `/league` | embedded standings (`[league] embed_url`) |
| `/manifest.webmanifest`, `/icon-*.png` | installable as an app (no browser bars, Wake Lock on TV displays) |
| `/config` | the ports the pages talk to (bay-api, bay-capture, Ops, bay-tv, bay-floor) and the league page |
| `/data.js` | the dashboard's data layer over `/v1` |
| `/health` | that it is up |

## The TV tab's layout

It follows the shape of GSPro's picture, which is never stretched.

- **4:3:** the scoreboard sits beside the picture.
- **16:9 or 16:10:** the picture fills the screen. The ▤ button (bottom right, shown for a few
  seconds after a tap or mouse move) puts the scoreboard beside a smaller picture. Each display
  remembers its choice.

## Where the data comes from

[bay-api](../bay-api)'s `/v1`, read through `web/data.js`, which only renames and regroups the
answers into what the pages draw. It needs bay-capture (collectors and projector),
bay-rules and bay-api running. The Verify page alone reads bay-capture's API.

## Configure

`config.example.toml` has the documented defaults; `config.toml` (git-ignored) this machine's
values (the league embed). Each `[…] port` is the port that service listens on: keep it equal to
that service's own setting. bay-capture's `[ports] scoreboard` holds this service's port.

Wake Lock and "install as app" need a secure origin, so on each Android / DeX device the address
(`http://<PC>:7485`) is added to `chrome://flags` -> "Insecure origins treated as secure". Moving
the pages here changed that origin from `:7480`; bay-capture's old page addresses redirect here.

## Demo without GSPro

`python tests/run_fixtures.py --demo` in bay-capture builds a demo database and prints how to
serve bay-api over it and these pages together (`GSPRO_SCOREBOARD_CONFIG=local\demo\scoreboard.toml`,
port 7495).

## Network

Listens on your home network, with no password: anything on that network can open the pages. Do not
forward the port or use guest or public Wi-Fi. Web pages outside the suite are refused
(`webguard.py`); see "Your home network only" in
[bay-capture](../bay-capture/README.md).

## Used by

[bay-ops](../bay-ops) starts and watches it (`[services.external.scoreboard]`) and opens the
Chrome windows on it (`start_managed.bat`, `open_windows.py`).

## Licence

Copyright (C) 2026 hunbelievable.

Code: [GNU AGPL-3.0-or-later](LICENSE). Writing and measurements (this README and `docs/`): [CC BY-SA 4.0](LICENSE-DOCS).
Use it, change it, share it. Anything built from it must be released under the same terms, with its source,
including a modified copy that is run as a hosted service.

GSPro, Uneekor and SGT are trademarks of their respective owners. This project is
independent and not affiliated with or endorsed by any of them.
