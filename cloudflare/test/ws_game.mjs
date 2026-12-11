// Test end-to-end przeciw `wrangler dev`: dwóch graczy po WebSocket przechodzi grę w kilku trybach.
// node test/ws_game.mjs [http://127.0.0.1:8788] [packId]
import WebSocket from "ws";
import fs from "node:fs";
const BASE = process.argv[2] || "http://127.0.0.1:8788", PACK = +(process.argv[3] || 1);
const data = JSON.parse(fs.readFileSync(new URL(`../build/data/pack-${PACK}.json`, import.meta.url)));
const byFrame = new Map(), byId = new Map();
for (const m of data.movies) { byId.set(m.id, m); for (const f of m.frames || []) byFrame.set(f, m); }
const post = (p, b) => fetch(BASE + p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then(r => r.json());
const sleep = ms => new Promise(r => setTimeout(r, ms));
const log = [];
const check = (ok, msg) => { log.push((ok ? "OK   " : "FAIL ") + msg); if (!ok) process.exitCode = 1; };

function client(code, me, lang) {
  const ws = new WebSocket(`${BASE.replace("http", "ws")}/api/rooms/${code}/ws?pid=${me.pid}&token=${encodeURIComponent(me.token)}&lang=${lang}`);
  const c = { ws, s: null, n: 0, pend: {}, states: 0 };
  ws.on("message", raw => { const m = JSON.parse(raw); if (m.t === "state") { c.s = m.s; c.states++; } else if (m.t === "r") c.pend[m.id]?.(m); });
  c.rpc = (a, b = {}) => new Promise(res => { const id = ++c.n; c.pend[id] = res; ws.send(JSON.stringify({ id, a, b })); });
  c.open = new Promise(r => ws.on("open", r));
  return c;
}
async function until(c, f, ms = 15000) { const t = Date.now(); while (!f(c.s)) { if (Date.now() - t > ms) throw new Error("timeout " + JSON.stringify(c.s && [c.s.phase, c.s.mode, c.s.sub])); await sleep(50); } }

// licytacja ma teraz timer od przeciwnika i werdykt - jej przebieg sprawdza test/rules.mjs
const modes = ["kadry", "rok", "kolejnosc", "aktorzy", "zoom", "plakat", "top"].filter(k => data.avail[k].ok);
const cr = await post("/api/rooms", { pack_id: PACK, rounds: modes.length, modes, name: "Ala" });
check(cr.code && cr.pid, `create room ${cr.code}`);
const jn = await post(`/api/rooms/${cr.code}/join`, { name: "Bob" });
check(jn.pid && jn.pid !== cr.pid, "join second player");
const A = client(cr.code, cr, "pl"), B = client(cr.code, jn, "en");
await Promise.all([A.open, B.open]);
await until(A, s => s && s.players.length === 2 && s.players.every(p => p.online));
check(true, "both online via WS (server push)");
const bad = await B.rpc("start"); check(!bad.ok && bad.code === 403, "non-host start rejected: " + bad.error);
await A.rpc("setup", { modes, rounds: modes.length });
await A.rpc("start");
const seen = new Set();
for (;;) {
  await until(A, s => ["round", "final"].includes(s.phase));
  const s = A.s; if (s.phase === "final") break;
  const round = s.round, mode = s.mode; seen.add(mode);
  if (["kadry", "zoom", "plakat", "aktorzy"].includes(mode)) {
    let m = mode === "kadry" ? byFrame.get(s.frames[0]) : mode === "zoom" ? byFrame.get(+s.img.match(/(\d+)\.jpg/)[1]) :
      mode === "plakat" ? byId.get(+s.img.match(/(\d+)\.jpg/)[1]) : mode === "cytat" ? data.movies.find(x => (x.quotes || []).some(q => q.text === s.quote)) : data.movies.find(x => x.cast.length && x.cast[0].name === (s.cast[0].name || s.cast[0]));
    const t0 = Date.now();
    const w = await B.rpc("guess", { text: "zzzz nie ma takiego" }); check(w.ok && !w.d.correct, `${mode}: wrong answer rejected`);
    check(Date.now() - t0 < 1500, `${mode}: answer round trip ${Date.now() - t0} ms`);
    const txt = m.pl_title || m.title;
    const r = await A.rpc("guess", { text: txt.toLowerCase() }); check(r.ok && r.d.correct, `${mode}: PL answer "${txt}" accepted, ${r.d && r.d.points} pts`);
    const dup = await A.rpc("guess", { text: txt.toLowerCase() }); check(dup.ok && dup.d.ok && dup.d.correct && dup.d.already, `${mode}: duplicate send is ok+already, not an error`);
    const r2 = await B.rpc("guess", { text: m.title }); check(r2.ok && r2.d.correct, `${mode}: EN answer "${m.title}" accepted`);
  } else if (mode === "rok") {
    const m = byId.get(s.movie.id);
    await A.rpc("guess", { year: m.year }); await B.rpc("guess", { year: m.year - 7 });
  } else if (mode === "kolejnosc") {
    const ids = s.items.map(i => i.id).sort((x, y) => byId.get(x).year - byId.get(y).year);
    await A.rpc("guess", { order: ids }); await B.rpc("guess", { order: ids.slice().reverse() });
  } else if (mode === "top") {
    const ids = s.items.map(i => i.id);
    await A.rpc("guess", { order: ids }); await B.rpc("guess", { order: ids.slice().reverse() });
    await until(A, s => s.sub === "guess" || s.phase !== "round");
    if (A.s.phase === "round") { await A.rpc("guess", { order: ids }); await B.rpc("guess", { order: ids }); }
  } else if (mode === "licytacja") {
    const q = data.pack.questions.find(q => q.prompt_pl === s.prompt || q.prompt_en === s.prompt);
    check(s.sub === "bid" && [cr.pid, jn.pid].includes(s.turn) && s.starter, `licytacja: random starter ${s.starter}`);
    const wrongTurn = s.turn === cr.pid ? B : A;
    const wt = await wrongTurn.rpc("guess", { bid: 1 }); check(wt.ok && wt.d.turn === false, "licytacja: out-of-turn bid rejected");
    if (s.turn === cr.pid) { await A.rpc("guess", { bid: 2 }); const lo = await B.rpc("guess", { bid: 1 }); check(lo.d.low, "licytacja: lower bid rejected"); await B.rpc("guess", { pass: true }); }
    else { await B.rpc("guess", { pass: true }); await A.rpc("guess", { bid: 2 }); }
    await until(A, s => s.phase !== "round" || s.sub === "type");
    check(A.s.sub === "type" && A.s.bidder === cr.pid && A.s.duration === 30, "licytacja: Ala wins with 2, 30 s to answer");
    const nb = await B.rpc("guess", { text: q.answers[0].text }); check(nb.ok && nb.d.ok === false, "licytacja: non-bidder cannot answer");
    const ans = q.answers.map(a => a.pl || a.text);
    for (const t of ans.slice(0, 2)) { const r = await A.rpc("guess", { text: t }); check(r.d.correct, `licytacja: answer "${t}"`); }
  }
  await until(A, s => s.phase === "reveal" || s.phase === "final" || s.round !== round);
  if (A.s.phase === "reveal") {
    await until(B, s => s.phase === "reveal");
    if (mode === "licytacja") check(A.s.answer.success, "licytacja: bid fulfilled");
    if (mode === "top" || mode === "kolejnosc") {
      check(A.s.untimed, `${mode}: wyniki czekają na gospodarza (untimed)`);
      await sleep(16000);
      check(A.s.phase === "reveal" && A.s.round === round, `${mode}: po 16 s dalej ekran wyników`);
    }
    const sc = Object.fromEntries(A.s.players.map(p => [p.name, p.score]));
    log.push(`     round ${round} ${mode}: scores ${JSON.stringify(sc)}`);
    await A.rpc("next");
  }
}
check(modes.every(m => seen.has(m)), `played modes: ${[...seen].join(", ")}`);
check(B.s.phase === "final" && B.states > 5, `B received ${B.states} pushed states, final reached`);
B.ws.close(); await sleep(400);
check(A.s.players.find(p => p.name === "Bob").online === false, "B disconnect visible to A");
const B2 = client(cr.code, jn, "en"); await B2.open; await until(B2, s => s && s.phase === "final");
await until(A, s => s.players.find(p => p.name === "Bob").online);
check(true, "B reconnect restores state");
const bogus = new WebSocket(`${BASE.replace("http", "ws")}/api/rooms/${cr.code}/ws?pid=${jn.pid}&token=wrong`);
const closeCode = await new Promise(r => bogus.on("close", c => r(c)));
check(closeCode === 4403, "bad token closed with 4403");
A.ws.close(); B2.ws.close();

// (odpowiedzi na głos zostały usunięte z gry, więc nie ma już drugiej gry "voice")

// Filmrun: "Wylosuj jeszcze raz" tylko dla gospodarza, nowa para trafia do wszystkich
{
  const c3 = await post("/api/rooms", { kind: "filmrun", pack_id: "most", rounds: 1, name: "Ala" });
  const j3 = await post(`/api/rooms/${c3.code}/join`, { name: "Bob" });
  const FA = client(c3.code, c3, "pl"), FB = client(c3.code, j3, "pl");
  await Promise.all([FA.open, FB.open]);
  await until(FA, s => s && s.players.length === 2);
  await FA.rpc("start");
  await until(FB, s => s.phase === "round" && s.mode === "most");
  check(FA.s.can_reroll && !FB.s.can_reroll, "filmrun: przycisk losowania tylko u gospodarza");
  const before = [FB.s.start.id, FB.s.goal.id];
  const no = await FB.rpc("reroll"); check(!no.ok && no.code === 403, "filmrun: losowanie od gracza odrzucone (403)");
  await FB.rpc("guess", { start: true });
  const yes = await FA.rpc("reroll"); check(yes.ok && yes.d.ok, "filmrun: gospodarz losuje nową parę");
  await until(FB, s => s.start && s.start.id !== before[0] && s.goal.id !== before[1]);
  const after = [FB.s.start.id, FB.s.goal.id];
  check(!after.some(x => before.includes(x)) && after[0] !== after[1], `filmrun: Bob widzi nową parę ${after.join(" -> ")}`);
  check(FB.s.can_start && !(FB.s.started_names || []).length && FB.s.rerolls === 1, "filmrun: Start wyzerowany po losowaniu");
  FA.ws.close(); FB.ws.close();
}


// Licytacja: wpis na żywo / Poprawnie od razu, wyniki czekają na gospodarza
{
  const cl = await post("/api/rooms", { pack_id: PACK, rounds: 1, modes: ["licytacja"], name: "Ala" });
  const jl = await post(`/api/rooms/${cl.code}/join`, { name: "Bob" });
  const LA = client(cl.code, cl, "pl"), LB = client(cl.code, jl, "en");
  await Promise.all([LA.open, LB.open]);
  await until(LA, s => s && s.players.length === 2 && s.players.every(p => p.online));
  await LA.rpc("setup", { modes: ["licytacja"], rounds: 1, settings: { order: "fixed", lic_answer: 30 } });
  await LA.rpc("start");
  await until(LA, s => s.phase === "round" && s.mode === "licytacja" && s.sub === "bid");
  const first = LA.s.turn === cl.pid ? LA : LB, second = first === LA ? LB : LA;
  await first.rpc("guess", { bid: 1 });
  await second.rpc("guess", { pass: true });
  await until(LA, s => s.sub === "wait_timer");
  const opp = LA.s.bidder === cl.pid ? LB : LA;
  const bidr = LA.s.bidder === cl.pid ? LA : LB;
  await opp.rpc("guess", { start_timer: true });
  await until(LA, s => s.sub === "timed");
  check(opp.s.can_verdict && !bidr.s.can_verdict, "licytacja: Poprawnie od razu u sprawdzającego");
  if (bidr.s.can_type && bidr.s.has_list) {
    const q = (data.pack.questions || []).find(q => q.prompt_pl === bidr.s.prompt || q.prompt_en === bidr.s.prompt) || (data.pack.questions || [])[0];
    const titles = (q && q.answers || []).map(a => a.pl || a.text).filter(Boolean);
    const r1 = await bidr.rpc("guess", { text: titles[0] || "zzzz" });
    check(r1.d && r1.d.correct, `licytacja: żywe dopasowanie "${titles[0]}"`);
  }
  const early = await opp.rpc("guess", { verdict: true });
  check(early.ok && early.d && early.d.ok !== false, "licytacja: werdykt w trakcie czasu");
  await until(LA, s => s.phase === "reveal", 8000);
  check(LA.s.untimed, "licytacja: wyniki czekają na gospodarza");
  await sleep(8000);
  check(LA.s.phase === "reveal", "licytacja: po 8 s dalej ekran wyników");
  await LA.rpc("next");
  LA.ws.close(); LB.ws.close();
}

// Bomba i Hot buzz: lont liczy serwer (alarm DO), klip z /music/, buzzer i blokada
if (data.avail.bomba && data.avail.bomba.ok && data.avail.hotbuzz && data.avail.hotbuzz.ok) {
  const c4 = await post("/api/rooms", { pack_id: PACK, rounds: 2, modes: ["bomba", "hotbuzz"], name: "Ala" });
  const j4 = await post(`/api/rooms/${c4.code}/join`, { name: "Bob" });
  const k4 = await post(`/api/rooms/${c4.code}/join`, { name: "Cyc" });
  const NA = client(c4.code, c4, "pl"), NB = client(c4.code, j4, "en"), NC = client(c4.code, k4, "pl");
  await Promise.all([NA.open, NB.open, NC.open]);
  await until(NA, s => s && s.players.length === 3 && s.players.every(p => p.online));
  const byPid = { [c4.pid]: NA, [j4.pid]: NB, [k4.pid]: NC };
  await NA.rpc("setup", { modes: ["bomba", "hotbuzz"], rounds: 2, settings: { bomb_fuse: "short", buzz_answer: 6 } });
  await NA.rpc("start");
  const played = new Set();
  for (;;) {
    await until(NA, s => ["round", "final"].includes(s.phase));
    if (NA.s.phase === "final") break;
    const round = NA.s.round, mode = NA.s.mode; played.add(mode);
    if (mode === "bomba") {
      await until(NB, s => s.phase === "round" && s.mode === "bomba");
      check(NA.s.sub === "join" && NA.s.can_join && NB.s.can_join && NC.s.can_join && NA.s.prompt, "bomba: wszyscy widzą temat i Dołącz");
      const early = await NB.rpc("guess", { pass: true }); check(!(early.ok && early.d && early.d.ok), "bomba: w fazie Dołącz nie ma podawania");
      const j1 = await NB.rpc("guess", { join: true }); check(j1.ok && j1.d && j1.d.ok, "bomba: Bob dołącza");
      await until(NA, s => s.joined && s.joined.length === 1);
      check(NA.s.sub === "join" && !NB.s.can_join && NC.s.can_join, "bomba: po jednym dołączeniu lont jeszcze nie rusza");
      const j2 = await NC.rpc("guess", { join: true }); check(j2.ok && j2.d && j2.d.ok, "bomba: Cyc dołącza");
      await until(NA, s => s.sub === "live");
      const j3 = await NA.rpc("guess", { join: true }); check(!(j3.ok && j3.d && j3.d.ok) && !NA.s.can_join, "bomba: trzecia osoba nie dołączy");
      check(NA.s.can_judge && NA.s.role === "judge" && !NB.s.can_judge && Array.isArray(NA.s.examples) && !("examples" in NB.s) && !("examples" in NC.s), "bomba: sędzia (Ala) widzi przykłady, gracze nie");
      const raw = JSON.stringify(NB.s);
      check(!/"fuse_end"|"heat_at"|"lit_at"|"fuse":|"fuse_left"|"heat_left"/.test(raw), "bomba: stan nie zdradza czasu lontu");
      const h0 = NA.s.holder, H0 = byPid[h0], O0 = h0 === j4.pid ? NC : NB;
      const notHolder = await O0.rpc("guess", { pass: true }); check(!(notHolder.ok && notHolder.d && notHolder.d.ok), "bomba: podać może tylko trzymający");
      const judgePass = await NA.rpc("guess", { pass: true }); check(!(judgePass.ok && judgePass.d && judgePass.d.ok), "bomba: sędzia nie podaje bomby");
      await sleep(700);
      await H0.rpc("guess", { pass: true });
      await until(NA, s => s.paused || s.sub === "check");
      check(NA.s.paused && NB.s.paused && NC.s.paused && NA.s.can_verdict && !NB.s.can_verdict && !NC.s.can_verdict, "bomba: pauza u wszystkich, Poprawnie? tylko u sędziego");
      const pRaw = JSON.stringify(NA.s) + JSON.stringify(NB.s);
      check(!/"fuse_end"|"heat_at"|"lit_at"|"fuse":|"fuse_left"|"heat_left"/.test(pRaw), "bomba: pauza nie wycieka pozostałym czasem");
      const selfV = await H0.rpc("guess", { verdict: true }); check(!(selfV.ok && selfV.d && selfV.d.ok), "bomba: gracz nie ocenia sam siebie");
      await sleep(3000);
      check(NA.s.phase === "round" && NA.s.sub === "check", "bomba: zatrzymany lont nie wybucha przez 3 s");
      await NA.rpc("guess", { verdict: true });
      await until(NA, s => s.sub === "live" && s.holder !== h0);
      check(NA.s.passes === 1 && !NA.s.paused, "bomba: Tak przekazuje bombę drugiemu graczowi, lont tyka");
      const h1 = NA.s.holder, H1 = byPid[h1];
      await sleep(700);
      await H1.rpc("guess", { pass: true });
      await until(NA, s => s.sub === "check");
      await NA.rpc("guess", { verdict: false });
      await until(NA, s => s.sub === "live");
      check(NA.s.holder === h1 && NA.s.misses >= 1, "bomba: Nie - ta sama osoba trzyma bombę");
      const t0 = Date.now(), heats = new Set();
      while (NA.s.phase === "round" && Date.now() - t0 < 40000) { heats.add(NA.s.heat); await sleep(200); }
      await until(NA, s => s.phase === "reveal", 5000);
      const el = (Date.now() - t0) / 1000;
      check(NA.s.answer && NA.s.answer.exploded && NA.s.answer.loser === h1, `bomba: wybuch z alarmu serwera po ~${el.toFixed(0)} s, przegrywa trzymający`);
      check(heats.size >= 2, `bomba: tykanie przyspiesza (fazy ${[...heats].join(",")})`);
      const res = NA.s.answer.results || [], lo = res.find(x => x.lost), ot = res.find(x => x.role === "bomb" && !x.lost), jd = res.find(x => x.role === "judge");
      check(lo && ot && jd && lo.points === 0 && ot.points === 600 && jd.points === 0, `bomba: drugi gracz +${ot && ot.points}, przegrany +${lo && lo.points}, sędzia +${jd && jd.points}`);
    } else if (mode === "hotbuzz") {
      await until(NB, s => s.phase === "round" && s.mode === "hotbuzz");
      const id = +NA.s.clip.match(/(\d+)\.mp3/)[1], m = byId.get(id);
      const mp3 = await fetch(BASE + NA.s.clip);
      const buf = new Uint8Array(await mp3.arrayBuffer());
      check(mp3.ok && buf.length > 50000 && /audio/.test(mp3.headers.get("content-type") || ""), `hotbuzz: klip ${NA.s.clip} (${buf.length} B)`);
      await NA.rpc("guess", { ready: true }); await NB.rpc("guess", { ready: true });
      await NA.rpc("guess", { start: true });
      await until(NA, s => s.sub === "play");
      const early = await NB.rpc("guess", { buzz: true }); check(early.d && early.d.early, "hotbuzz: buzzer przed startem muzyki odrzucony");
      await sleep(1200);
      const bz = await NB.rpc("guess", { buzz: true }); check(bz.d && bz.d.buzzer, "hotbuzz: Bob pierwszy na buzzerze");
      await until(NA, s => s.sub === "answer");
      check(NA.s.buzzer === j4.pid && NA.s.playing === false, "hotbuzz: muzyka stoi, Bob odpowiada");
      const w = await NB.rpc("guess", { text: "zzzz" }); check(w.d && w.d.correct === false, "hotbuzz: zła odpowiedź");
      await until(NA, s => s.sub === "play");
      const lk = await NB.rpc("guess", { buzz: true }); check(lk.d && lk.d.locked, "hotbuzz: Bob zablokowany do końca rundy");
      await sleep(900);
      await NA.rpc("guess", { buzz: true });
      const ok = await NA.rpc("guess", { text: (m.pl_title || m.title).toLowerCase() });
      check(ok.d && ok.d.correct && ok.d.points === 500, `hotbuzz: Ala "${m.pl_title || m.title}" stałe +${ok.d && ok.d.points}`);
    }
    await until(NA, s => s.phase === "reveal" || s.round !== round);
    if (NA.s.phase === "reveal") { check(NA.s.untimed, `${mode}: wyniki czekają na gospodarza`); await NA.rpc("next"); }
  }
  check(played.has("bomba") && played.has("hotbuzz"), "rozegrano Bombę i Hot buzz");
  NA.ws.close(); NB.ws.close(); NC.ws.close();
  // dwie osoby: Bomba niedostępna; trzy osoby bez klikania: po 15 s alarm DO dolosowuje graczy
  const c5 = await post("/api/rooms", { pack_id: PACK, rounds: 1, modes: ["bomba"], name: "Ala" });
  const j5 = await post(`/api/rooms/${c5.code}/join`, { name: "Bob" });
  const PA = client(c5.code, c5, "pl"), PB = client(c5.code, j5, "pl");
  await Promise.all([PA.open, PB.open]);
  await until(PA, s => s && s.players.length === 2 && s.players.every(p => p.online));
  check(!PA.s.avail.bomba.ok && PA.s.avail.bomba.reason === "players" && !PA.s.modes.includes("bomba"), "bomba: w dwie osoby niedostępna");
  const k5 = await post(`/api/rooms/${c5.code}/join`, { name: "Cyc" });
  const PC = client(c5.code, k5, "pl"); await PC.open;
  await until(PA, s => s && s.players.length === 3 && s.avail.bomba.ok);
  await PA.rpc("setup", { modes: ["bomba"], rounds: 1, settings: { bomb_fuse: "long" } });
  await PA.rpc("start");
  await until(PA, s => s.phase === "round" && s.mode === "bomba" && s.sub === "join");
  const tj = Date.now();
  await until(PA, s => s.sub === "live", 25000);
  const tl = (Date.now() - tj) / 1000;
  check(tl > 12 && tl < 22 && PA.s.joined.length === 2 && PA.s.judge, `bomba: bez klikania alarm DO dolosowuje graczy po ~${tl.toFixed(0)} s`);
  PA.ws.close(); PB.ws.close(); PC.ws.close();
} else check(false, "build bez Bomby/Hot buzz - zbuduj z bazy z muzyką");
// Topmaker: gra osobna (bez pakietów) przez prawdziwe WebSockety Durable Object
{
  const tasks = await fetch(BASE + "/api/topmaker/tasks").then(r => r.json());
  check(Array.isArray(tasks) && tasks.length >= 80 && tasks.every(x => x.id && x.pl && x.en), `topmaker: /api/topmaker/tasks oddaje ${tasks.length} zadań`);
  const tc = await post("/api/rooms", { kind: "topmaker", pack_id: "topmaker", rounds: 1, name: "Ala", settings: { tm_time: 60, tm_n: 3 } });
  check(tc.code && tc.pid, `topmaker: pokój ${tc.code}`);
  const tj = await post(`/api/rooms/${tc.code}/join`, { name: "Bob" });
  const TA = client(tc.code, tc, "pl"), TB = client(tc.code, tj, "en");
  await Promise.all([TA.open, TB.open]);
  await until(TA, s => s && s.players.length === 2 && s.players.every(p => p.online));
  check(TA.s.kind === "topmaker" && TA.s.pack.name === "Topmaker" && TA.s.settings.tm_n === 3 && TA.s.settings.tm_time === 60, "topmaker: lobby z ustawieniami gry osobnej");
  await TA.rpc("start");
  await until(TA, s => s.phase === "round" && s.mode === "topmaker");
  await until(TB, s => s.phase === "round" && s.mode === "topmaker");
  check(TA.s.sub === "write" && TA.s.n === 3 && TA.s.duration === 60 && TA.s.task.text && TB.s.task.text !== TA.s.task.text, "topmaker: pisanie, 3 pola, 60 s, zadanie PL i EN");
  const states0 = TB.states;
  const d1 = await TB.rpc("guess", { draft: ["Alien", "", ""] });
  check(d1.ok, "topmaker: szkic przyjęty");
  await sleep(300);
  check(TB.states === states0, "topmaker: szkic nie jest rozsyłany do graczy");
  TB.ws.close();
  await sleep(300);
  const TB2 = client(tc.code, tj, "en"); await TB2.open;
  await until(TB2, s => s && s.mode === "topmaker");
  check(TB2.s.mine.draft[0] === "Alien", "topmaker: po ponownym połączeniu szkic wraca z serwera");
  const sub = await TA.rpc("guess", { submit: ["Heat", "Se7en", "Zodiac"] });
  check(sub.ok && sub.d.ok, "topmaker: Ala wysyła topkę");
  await until(TB2, s => (s.submitted || []).includes("Ala"));
  check(TB2.s.players.find(p => p.name === "Ala").done, "topmaker: widać, kto wysłał");
  await TA.rpc("advance");
  await until(TA, s => s.sub === "rate");
  await until(TB2, s => s.sub === "rate");
  check(TB2.s.tops.length === 2 && TB2.s.tops.some(x => x.items[0] === "Heat") && TB2.s.tops.some(x => x.items[0] === "Alien"), "topmaker: szkic Boba stał się topką, tops anonimowe");
  const theirs = x => !x.mine;
  const bi = TB2.s.tops.find(theirs).idx, ai = TA.s.tops.find(theirs).idx;
  const own = await TA.rpc("guess", { rate: { idx: TA.s.tops.find(x => x.mine).idx, stars: 5 } });
  check(own.ok && own.d.ok === false, "topmaker: własnej topki nie oceniasz");
  await TB2.rpc("guess", { rate: { idx: bi, stars: 5 } });
  await TA.rpc("guess", { rate: { idx: ai, stars: 3 } });
  await until(TA, s => s.phase === "reveal");
  const ans = TA.s.answer;
  check(ans.mode === "topmaker" && ans.tops.length === 2 && ans.winners.join() === "Ala", "topmaker: wyniki, wygrywa Ala (5 gwiazdek)");
  const ta = ans.tops.find(x => x.name === "Ala"), tb = ans.tops.find(x => x.name === "Bob");
  check(ta.points === 800 && tb.points === 300 && TA.s.untimed, `topmaker: punkty ${ta.points}/${tb.points}, wyniki czekają na gospodarza`);
  await TA.rpc("next");
  await until(TA, s => s.phase === "final");
  check(TA.s.players.find(p => p.name === "Ala").score === 800, "topmaker: wyniki końcowe");
  TA.ws.close(); TB2.ws.close();
}
console.log(log.join("\n"));
