"""Tests that need neither GSPro nor bay-capture: the page routes, /config, and that no page
still assumes its data lives on its own origin.

    python -m unittest discover -s tests -t .
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["GSPRO_SCOREBOARD_CONFIG"] = str(Path(__file__).parent / "no_such_override.toml")   # defaults only

import scoreboard_config  # noqa: E402
import scoreboard_server  # noqa: E402

PAGES = sorted((ROOT / "web").glob("*.html"))


class Config(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(scoreboard_config.get("server.port"), 7485)
        self.assertEqual(scoreboard_config.get("datacollect.port"), 7480)


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), scoreboard_server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def get(self, path):
        return urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5)

    def test_every_dashboard_tab_has_its_own_url_and_serves_the_one_page(self):
        pages = {self.get(p).read() for p in scoreboard_server.DASHBOARD}
        self.assertEqual(len(pages), 1)
        self.assertIn(b"GSPro Live", pages.pop())

    def test_verify_and_league_pages(self):
        self.assertIn(b"Verify", self.get("/verify").read())
        self.assertIn(b"standings", self.get("/league").read())

    def test_installable_as_an_app(self):
        r = self.get("/manifest.webmanifest")
        self.assertEqual(r.headers["Content-Type"], "application/manifest+json")
        self.assertEqual(json.loads(r.read())["start_url"], "/")
        for icon in ("/icon-192.png", "/icon-512.png"):
            self.assertTrue(self.get(icon).read().startswith(b"\x89PNG"))

    def test_config_gives_the_ports_the_pages_talk_to(self):
        c = json.loads(self.get("/config").read())
        self.assertEqual(c["ports"], {"api": 7486, "data": 7480, "ops": 7481, "tv": 7482, "floor": 7483})
        self.assertIn("embed_url", c["league"])

    def test_the_data_layer_is_served(self):
        r = self.get("/data.js")
        self.assertIn("javascript", r.headers["Content-Type"])
        self.assertIn(b"/v1/state", r.read())

    def test_the_dashboard_reads_only_the_public_api(self):
        """Verify alone still talks to the capture project, where its marks are saved."""
        page = self.get("/").read().decode("utf-8")
        for old in ("/api/live", "/api/scoreboard", "/api/shots", "/api/rounds", "/api/hole_map"):
            self.assertNotIn(old, page)
            self.assertNotIn(old.encode(), self.get("/data.js").read())

    def test_unknown_path_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/nope")
        self.assertEqual(e.exception.code, 404)


class Pages(unittest.TestCase):
    def test_no_page_reads_data_from_its_own_origin(self):
        """The data lives in bay-capture now: a relative /api/ fetch would 404 here."""
        for page in PAGES:
            html = page.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"fetch\(\s*['\"`]/(api|config)/", html), page.name)   # /config is this server's
            self.assertNotIn("/floor_cast", html, page.name)          # the floor is its own service
            self.assertNotRegex(html, r"//localhost|localhost:", page.name)

    def test_the_data_layer_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--check", str(ROOT / "web" / "data.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_every_page_script_parses(self):
        """A stray brace stops a whole page and nothing else would notice."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        with tempfile.TemporaryDirectory() as d:
            for page in PAGES:
                for i, js in enumerate(re.findall(r"<script>(.*?)</script>", page.read_text(encoding="utf-8"), re.S)):
                    f = Path(d) / f"{page.stem}{i}.js"
                    f.write_text(js, encoding="utf-8")
                    r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, f"{page.name}: {r.stderr}")


class Handicaps(unittest.TestCase):
    """data.js only reshapes the API's handicaps answer: it must keep the API's figures and drop players
    the API knows nothing of."""

    def run_js(self, body):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        js = ("globalThis.location = { protocol: 'http:', hostname: 'x' };\n"
              + (ROOT / "web" / "data.js").read_text(encoding="utf-8") + "\nglobalThis.V1 = V1;\n" + body)
        r = subprocess.run([node, "-e", js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_players_with_a_handicap_keep_the_apis_figures(self):
        out = self.run_js("""
          const h = V1.toHandicaps({ gspro_counts: true, players: [
            { index: 3, name: 'A', hcp: -25, source: 'profile', net_strokes: 12, net_to_par: 4, net_holes: 2,
              holes: [{ hole: 1, pops: 2, gspro_pops: 2, source: 'gspro', net: 7 }, { hole: 7, pops: 2, gspro_pops: null, source: 'computed', net: null }] },
            { index: 0, name: 'B', hcp: null, source: null, net_strokes: null, net_to_par: null, net_holes: 0, holes: [] }] });
          console.log(JSON.stringify(h));""")
        self.assertTrue(out["counts"])
        self.assertEqual(list(out["players"]), ["3"])                       # the player with nothing known is left out
        self.assertEqual(out["players"]["3"]["holes"]["7"], {"pops": 2, "gspro_pops": None, "net": None})
        self.assertEqual(out["players"]["3"]["net_strokes"], 12)

    def test_no_handicaps_is_null(self):
        out = self.run_js("""
          console.log(JSON.stringify([V1.toHandicaps(null),
            V1.toHandicaps({ gspro_counts: false, players: [{ index: 0, source: null, holes: [] }] })]));""")
        self.assertEqual(out, [None, None])


class LiveStatBar(unittest.TestCase):
    """The CARRY / BALL SPEED / CLUB SPEED tiles and the ROUND clock were filled only by the Shot List
    and Scoreboard tabs' own refreshes, and the Shot List showed P1/P2 for players."""

    run_js = Handicaps.run_js

    def test_live_carries_the_last_shots_figures(self):
        out = self.run_js("""
          const live = V1.toLive({ round: { id: 'r', course: 'c', started_at: 100, ended_at: null,
                                            players: [{ index: 0, name: 'A' }] },
            turn: null, last_shot: { id: 's9', player: 0, hole: 3, launch: { ball_speed_mph: 166.1 },
              club: { speed_mph: 112.4 }, result: { carry_yd: 276.46, putt: false, holed: false, on_green: false,
              distance_to_pin_m: 50, first_bounce_surface: 'fairway' } } });
          console.log(JSON.stringify(live.last_shot));""")
        self.assertEqual((out["id"], out["putt"], out["carry"], out["launch_speed"], out["club_speed"]),
                         ("s9", False, 276.46, 166.1, 112.4))

    def test_every_tab_fills_the_tiles_and_the_clock_from_the_live_answer(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        live = html[html.index("async function refreshLive()"):html.index("// ── Scoreboard ──")]
        self.assertIn("refreshShotTiles(d)", live)
        self.assertIn("roundStartedAt = d.started_at", live)
        self.assertIn("roundEndedAt   = d.ended_at", live)
        tick = html[html.index("async function tick()"):html.index("function refreshSoon(")]
        self.assertIn("await refreshLive();", tick.split("if (activeTab")[0])  # before any tab test: every tab

    def test_the_shot_list_names_its_players(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        shots = html[html.index("function renderShots("):html.index("// ── Timers ──")]
        self.assertIn("livePlayerNames[String(s.player)]", shots)
        self.assertNotIn("P${(s.player", shots)


class OpsOutageBanner(unittest.TestCase):
    """The Ops tab shows Ops's outage line as a banner, once, above the problems."""

    def test_the_ops_tab_shows_the_outage_banner(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        ops = html[html.index("function renderOps()"):]
        self.assertIn("d.outage && d.outage.text", ops)
        self.assertIn("'ops-outage'", ops)
        self.assertIn("!(outage && p.outage)", ops)                 # not repeated in the problem list
        self.assertLess(ops.index("'ops-outage'"), ops.index("'ops-problem '"))
        self.assertIn(".ops-outage {", html)


class EventRefresh(unittest.TestCase):
    """The page reads on bay-api's events: bursts make one read, a dropped stream is opened again."""

    def run_js(self, body):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        code = html[html.index("function refreshSoon("):html.index("let streamUp")]
        js = ("""
          const timers = []; globalThis.setTimeout = (f, ms) => { timers.push({ f, ms }); return timers.length; };
          const runTimers = async () => { while (timers.length) { await timers.shift().f(); await null; } };
          const made = [];
          globalThis.EventSource = class { constructor(url) { this.url = url; this.on = {}; this.readyState = 0; made.push(this); }
            addEventListener(t, f) { this.on[t] = f; } close() { this.closed = true; } };
          EventSource.CLOSED = 2;
          const onDoc = {}; globalThis.document = { hidden: false, addEventListener(t, f) { onDoc[t] = f; } };
          let ticks = 0, release = null;
          async function tick() { ticks++; await new Promise(r => { release = r; }); }
        """ + code + body)
        r = subprocess.run([node, "-e", js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_a_burst_of_events_makes_one_read_and_one_more_for_what_came_during_it(self):
        out = self.run_js("""
          (async () => {
            refreshSoon(); refreshSoon(); refreshSoon();
            const waiting = timers.length;
            const run1 = timers.shift().f();                 // one read starts
            const first = ticks;
            refreshSoon(); refreshSoon();                    // events while it runs
            await timers.shift().f();                        // finds it running: one more is owed
            release(); await run1;                           // the first ends and asks for the one more
            const run2 = timers.shift().f(); release(); await run2;
            console.log(JSON.stringify({ waiting, first, after: ticks, left: timers.length }));
          })();""")
        self.assertEqual((out["waiting"], out["first"], out["after"], out["left"]), (1, 1, 2, 0))

    def test_the_stream_is_followed_and_opened_again_when_refused(self):
        out = self.run_js("""
          const seen = [], links = [];
          followApiEvents(() => 'http://x:7486/v1/events', ['shot.recorded', 'turn.changed'], e => seen.push(e.type), up => links.push(up));
          const es = made[0];
          es.onopen(); es.on['shot.recorded']({ type: 'shot.recorded' }); es.on['turn.changed']({ type: 'turn.changed' });
          es.readyState = 0; es.onerror();                   // the browser reconnects by itself
          const before = made.length + timers.length;
          es.readyState = 2; es.onerror();                   // refused: opened again after a pause
          const pause = timers[0].ms; timers.shift().f();
          console.log(JSON.stringify({ url: es.url, seen, links, before, after: made.length, closed: !!es.closed, pause,
                                       types: Object.keys(made[1].on) }));""")
        self.assertEqual(out["url"], "http://x:7486/v1/events")
        self.assertEqual(out["seen"], ["shot.recorded", "turn.changed"])
        self.assertEqual(out["links"], [True, False, False])
        self.assertEqual((out["before"], out["after"], out["closed"], out["pause"]), (1, 2, True, 2000))
        self.assertEqual(out["types"], ["shot.recorded", "turn.changed"])

    def test_the_page_follows_the_round_and_reads_slowly_while_the_stream_is_up(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("setInterval(tick,", html)
        live = html[html.index("const LIVE_EVENTS"):html.index("setInterval(tickClock")]
        for t in ("round.started", "round.ended", "turn.changed", "shot.recorded", "shot.rested", "hole.completed"):
            self.assertIn("'%s'" % t, live)
        self.assertIn("streamUp || document.hidden ? 30000 : 3000", live)
        tv = html[html.index("async function refreshTvPanel()"):html.index("// Broadcast-style panel")]
        self.assertNotIn("setTimeout", tv)                                  # the TV panel reads on events

    def test_a_tab_behind_another_holds_no_stream(self):
        out = self.run_js("""
          const links = [];
          followApiEvents(() => 'http://x:7486/v1/events', ['turn.changed'], () => {}, up => links.push(up));
          made[0].onopen();
          document.hidden = true; onDoc.visibilitychange();
          const closed = !!made[0].closed, whileHidden = made.length;
          document.hidden = false; onDoc.visibilitychange(); onDoc.visibilitychange();
          console.log(JSON.stringify({ links, closed, whileHidden, after: made.length }));""")
        self.assertEqual((out["links"], out["closed"]), ([True, False], True))
        self.assertEqual((out["whileHidden"], out["after"]), (1, 2))


if __name__ == "__main__":
    unittest.main()
