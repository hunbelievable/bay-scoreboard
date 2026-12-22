// The dashboard's data, read from bay-api's /v1 and put into the shapes the pages draw.
// Nothing is computed here: scores, statistics and the turn are the API's (bay-rules's);
// this only renames and regroups. The to* functions take the API's answers and nothing else.
//
//   V1.setBase('http://host:7486')
//   V1.live()  V1.scoreboard(roundId)  V1.rounds()  V1.shots(limit)
//   V1.playerShots(roundId, player, hole)  V1.holeMap(roundId, hole)
const V1 = (() => {
  let base = `${location.protocol}//${location.hostname}:7486`;

  const iso = epoch => epoch == null ? null : new Date(epoch * 1000).toISOString();
  const byKey = (list, key, value) => Object.fromEntries(list.map(x => [String(x[key]), value(x)]));
  const label = (round, p) => round?.players.find(x => x.index === p)?.name ?? `Player ${p + 1}`;
  const names = round => byKey(round.players, 'index', p => p.name ?? `Player ${p.index + 1}`);
  const entry = h => ({ score: h.strokes, to_par: h.to_par, conceded: h.conceded, in_progress: h.in_progress });

  // ── shapes ──────────────────────────────────────────────────────────────

  function toLive(state) {
    const r = state.round;
    if (!r) return { round_id: null, course: null, players: [] };
    const s = state.last_shot, t = state.turn, to = t?.distance ?? {};
    return {
      round_id: r.id, course: r.course, course_name: r.course_name ?? '', started_at: iso(r.started_at),
      players: r.players.map(p => p.index), player_names: names(r), ended_at: iso(r.ended_at),
      last_shot: s && {
        id: s.id, player: s.player, hole: s.hole, distance_to_pin: s.result.distance_to_pin_m,
        on_green: s.result.on_green, holed: s.result.holed, surface: s.result.first_bounce_surface,
        putt: s.result.putt, carry: s.result.carry_yd, launch_speed: s.launch.ball_speed_mph,
        club_speed: s.club?.speed_mph ?? null,
      },
      up_next: t && {
        hole: t.hole, player: { player: t.player.index, name: t.player.name },
        on_tee: t.on_tee, on_green: t.on_green, shot_number: t.shot_number,
        distance_m: to.to_pin_m, distance_yd: to.to_pin_yd,
        next_up: t.next_up && { player: t.next_up.index, name: t.next_up.name, hole: t.next_up.hole },
      },
    };
  }

  // The handicaps answer as the pages draw it, or null when nobody has a handicap the API knows of (or the
  // API predates the route). `counts`: GSPro has logged handicap strokes this round, i.e. its own handicap
  // scoring is on. Per player: hcp as GSPro prints it, and per hole the pops, GSPro's own figure once played,
  // and the net score of a finished hole. Nothing is worked out here.
  function toHandicaps(h) {
    const known = h && h.players.filter(p => p.source);
    if (!known || !known.length) return null;
    return {
      counts: h.gspro_counts,
      players: byKey(known, 'index', p => ({
        hcp: p.hcp, source: p.source, net_strokes: p.net_strokes, net_to_par: p.net_to_par, net_holes: p.net_holes,
        holes: byKey(p.holes, 'hole', x => ({ pops: x.pops, gspro_pops: x.gspro_pops, net: x.net })),
      })),
    };
  }

  // `card`, `stats`, `pace`: the round's three answers, or null while the scoring service has
  // not worked the round out. `hcp`: the handicaps answer, or null.
  function toScoreboard(round, card, stats, pace, hcp = null) {
    const head = {
      round_id: round.id, round_started_at: iso(round.started_at), round_ended_at: iso(round.ended_at),
      course: round.course, course_name: round.course_name ?? '', player_names: names(round),
    };
    if (!card || !stats || !pace) {
      return {
        ...head, context: 'not_ready', players: [], holes: [], completed_holes: [], pars: {}, scores: {},
        skins_won: {}, hole_winner: {}, skins_pending: 0, teams: null, ctp: {}, gir: {}, fir: {},
        fir_eligible: 0, putts: {}, longest_drive: {}, sand_save: {}, proximity: {}, timers: {},
        handicaps: null,
      };
    }
    const scored = card.players.filter(p => p.totals);
    const players = scored.map(p => p.index);
    const stat = byKey(stats.players, 'index', p => p);
    const timer = byKey(pace.players, 'index', p => p);
    const each = value => Object.fromEntries(players.map(p => [String(p), value(stat[p], p)]));
    const teamSkins = byKey(stats.team_skins ?? [], 'team', t => t.skins_won);
    return {
      ...head,
      players,
      holes: card.holes.map(h => h.hole),
      completed_holes: card.holes_completed,
      pars: byKey(card.holes, 'hole', h => h.par),
      scores: byKey(scored, 'index', p => byKey(p.holes, 'hole', entry)),
      skins_won: each(s => s?.skins_won ?? 0),
      hole_winner: byKey(stats.skins.holes, 'hole', h => h.winner == null ? null : String(h.winner)),
      skins_pending: stats.skins.pending,
      handicaps: toHandicaps(hcp),
      teams: card.teams && card.teams.map((t, i) => ({
        team: t.team, label: `Team ${i + 1}`, players: t.players,
        scores: byKey(t.holes, 'hole', entry),
        skins: teamSkins[t.team] ?? 0,
        balls_used: Object.fromEntries(t.players.map(p => [String(p),
          byKey(t.balls_used.filter(b => b.player === p), 'hole', b => b.balls)])),
      })),
      ctp: byKey(stats.closest_to_pin, 'hole',
                 h => h.entries.map(e => ({ player: e.player, dist: e.distance_to_pin_m }))),
      gir: each(s => s?.gir ?? 0),
      fir: each(s => s?.fir ?? 0),
      fir_eligible: stats.fir_eligible,
      putts: each(s => s?.putts ?? 0),
      longest_drive: each(s => s?.longest_drive_yd ?? null),
      sand_save: each(s => ({ saves: s?.sand.saves ?? 0, opp: s?.sand.opportunities ?? 0 })),
      proximity: each(s => Object.fromEntries((s?.proximity ?? [])
        .map(b => [`${b.from_yd}-${b.to_yd}`, b.average_left_m]))),
      timers: each((s, p) => {
        const t = timer[p];
        return { avg_prep_s: t?.avg_prep_s ?? null, max_prep_s: t?.max_prep_s ?? null,
                 total_prep_s: t?.total_prep_s ?? null, shots_timed: t?.shots_timed ?? 0,
                 last_fired_at: iso(t?.last_fired_at) };
      }),
    };
  }

  function toRounds(list) {
    return list.map(r => ({
      round_id: r.id, course: r.course, course_name: r.course_name ?? '', started_at: iso(r.started_at),
      player_count: r.players.length, holes_played: r.holes_played,
      player_names: byKey(r.players.filter(p => p.name != null), 'index', p => p.name),
      synthetic: r.synthetic,
    }));
  }

  // Shots in the order the API gave them; `id` numbers them in the order played.
  function toShots(list, newestFirst = false) {
    return list.map((s, i) => ({
      id: newestFirst ? list.length - i : i + 1,
      player: s.player, hole: s.hole, shot_seq: s.shot_in_hole,
      distance_to_pin: s.result.distance_to_pin_m, surface: s.result.first_bounce_surface,
      carry: s.result.carry_yd, launch_speed: s.launch.ball_speed_mph, vla: s.launch.vla_deg,
      hla: s.launch.hla_deg, total_spin: s.launch.total_spin_rpm,
      club_name: s.club?.name ?? null, club_speed: s.club?.speed_mph ?? null, club_path: s.club?.path_deg ?? null,
      hazard: s.result.hazard, hazard_water: s.result.water, mulligan: s.result.mulligan,
      putt: s.result.putt, holed: s.result.holed, on_green: s.result.on_green,
    }));
  }

  // `hole`: /v1/rounds/{id}/holes/{n}, or null when the round has no such hole.
  function toHoleMap(round, number, hole, shots) {
    const flat = p => p && { x: p.x, z: p.z };
    const pins = (hole?.pins ?? []).map(p => ({ day: p.day, ...flat(p.position) }));
    const active = (hole?.pins ?? []).findIndex(p => p.active);
    const known = hole && (hole.tees.length || hole.aim_points.length || hole.green_center || pins.length);
    const byPlayer = {};
    for (const s of shots) {
      (byPlayer[s.player] ??= []).push({
        n: s.shot_in_hole, x: s.result.position?.x ?? null, z: s.result.position?.z ?? null,
        surface: s.result.first_bounce_surface, dtp: s.result.distance_to_pin_m, carry: s.result.carry_yd,
        holed: s.result.holed, putt: s.result.putt, on_green: s.result.on_green,
      });
    }
    return {
      hole: number, par: hole?.par ?? null,
      geo: !known ? {} : {
        green_center: flat(hole.green_center), pins,
        tees: byKey(hole.tees, 'name', t => flat(t.position)),
        aim1: flat(hole.aim_points[0] ?? null), aim2: flat(hole.aim_points[1] ?? null),
        hazards: hole.hazards.map(h => ({ island_green: h.island_green, coords: h.outline })),
        active_pin: active < 0 ? null : pins[active],
      },
      shots: byPlayer,
      player_names: Object.fromEntries(Object.keys(byPlayer).map(p => [p, label(round, Number(p))])),
    };
  }

  // ── requests ────────────────────────────────────────────────────────────

  // The answer, or null for the statuses in `empty`; anything else throws.
  async function get(path, empty = []) {
    const r = await fetch(base + path, { cache: 'no-store' });
    if (r.ok) return r.json();
    if (empty.includes(r.status)) return null;
    throw new Error(`API ${r.status} for ${path}`);
  }

  // One /v1/state serves the requests made within the same second.
  let held = null, heldAt = 0;
  function state() {
    if (!held || Date.now() - heldAt > 1000) {
      heldAt = Date.now();
      held = get('/v1/state').catch(e => { held = null; throw e; });
    }
    return held;
  }

  async function pages(path, most = Infinity) {
    const out = [];
    let after = null;
    do {
      const page = await get(path + (after ? `&after=${encodeURIComponent(after)}` : ''));
      out.push(...page.data);
      after = page.next;
    } while (after && out.length < most);
    return out;
  }

  return {
    setBase: url => { base = url; held = null; },
    // The live event stream (server-sent events), for an EventSource.
    eventsUrl: () => base + '/v1/events',
    toLive, toScoreboard, toHandicaps, toRounds, toShots, toHoleMap,

    live: async () => toLive(await state()),

    async scoreboard(roundId) {
      const round = roundId ? await get(`/v1/rounds/${roundId}`) : (await state()).round;
      if (!round) return { round_id: null, players: [], holes: [], scores: {} };
      // 503: the scoring service has not worked this round out
      const [card, stats, pace] = await Promise.all(['scorecard', 'stats', 'pace']
        .map(what => get(`/v1/rounds/${round.id}/${what}`, [503])));
      // 404: an API from before handicaps; 503: not worked out yet. Either way the page just has none.
      const hcp = await get(`/v1/rounds/${round.id}/handicaps`, [404, 503]).catch(() => null);
      return toScoreboard(round, card, stats, pace, hcp);
    },

    rounds: async () => toRounds(await pages('/v1/rounds?limit=500')),

    // The current round's latest shots, newest first.
    async shots(limit) {
      const round = (await state()).round;
      if (!round) return [];
      const page = await get(`/v1/rounds/${round.id}/shots?order=desc&limit=${limit}`);
      return toShots(page.data, true);
    },

    playerShots: async (roundId, player, hole) =>
      toShots(await pages(`/v1/rounds/${roundId}/shots?player=${player}&hole=${hole}&limit=500`)),

    async holeMap(roundId, hole) {
      const [round, geometry, shots] = await Promise.all([
        get(`/v1/rounds/${roundId}`),
        get(`/v1/rounds/${roundId}/holes/${hole}`, [404]),
        pages(`/v1/rounds/${roundId}/shots?hole=${hole}&limit=500`),
      ]);
      return toHoleMap(round, hole, geometry, shots);
    },
  };
})();
