// Testy zasad portu (bez wranglera): node cloudflare/test/rules.mjs - te same scenariusze co test_rules.py
import { readFileSync } from "node:fs";
import { BOMB_JOIN_SECONDS, BOMB_LEAVE_GRACE, STAGE_POINTS, Game, newRoom, normSettings, JUDGE_GRACE, LIC_DONE_DELAY, LIC_BID_CAP, licTotal, topScore, topAssign, availability, mergePackData, MODES, BOMB_FUSE, remakeTags, placeMarks, timeOpt, REVEAL_SECONDS, GameError, matchActorPhotos, questionFaces, bestAnswer, answerNames, MANUAL_REVEAL, TM_ITEM_LEN } from "../src/game.js";
import { TOPMAKER_TASKS as tk } from "../src/topmaker_tasks.js";
import { spawnSync } from "node:child_process";
import { scrapeCtx, fetchOne, parseFilmwebCast, parseImdbPage, absFwPhoto, isPlaceholderUrl, chain as scrapeChain, fetchActorImage } from "../src/webscrape.js";
import { mostScore, pathMovies, pickPairFromGraph, localGraph, pickFilmrunPair, poolPeople } from "../src/most.js";

const FX = JSON.parse(readFileSync(new URL("./fixture.json", import.meta.url)));
let T = 1000;
Date.now = () => T * 1000;
let OK = 0;
const check = (c, msg) => { if (!c) { console.log("FAIL: " + msg); process.exit(1); } OK++; console.log("  ok ", msg); };
const clone = x => JSON.parse(JSON.stringify(x));
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function room(n = 3, settings = {}, modes = null) {
  const r = newRoom("TEST", { pack: clone(FX.pack), avail: FX.avail }, 10);
  const g = new Game(r, clone(FX.movies));
  const ps = [..."ABCDEFG"].slice(0, n).map(x => g.addPlayer(x));
  g.configure(modes, null, settings);
  return [g, ps];
}
function adv(g, s, off = []) {
  T += s;
  for (const p of Object.values(g.r.players)) if (!off.includes(p.name)) p.seen = T;
  g.tick();
}
const st = (g, p) => g.state(p, "pl");
let A, B, C, t;

console.log("ustawienia");
const DEF = { time: 0, mode_time: {}, order: "mix", per_mode: false, mode_rounds: {}, answer: "type", mode_answer: {}, judge: "rotate", lic_answer: 30, lic_bid: 10, lic_input: "type", hints: true, final_x: 1, top_n: 5, top_own: 45, top_guess: 45, most_time: 90, titles: "ui", bomb_fuse: "normal", buzz_answer: 8, tm_time: 300, tm_n: 5 };
check(eq(normSettings({}), DEF), "domyślne ustawienia");
let d = normSettings({ time: 5, mode_time: { kadry: 500, licytacja: 40, xx: 3 }, order: "fixed", answer: "voice", mode_answer: { rok: "voice", zoom: "type" }, judge: "vote", lic_answer: 999, lic_bid: 1, final_x: 7, hints: false, mode_rounds: { rok: 50 } });
check(d.time === 10 && eq(d.mode_time, { kadry: 120 }), "czas przycięty do 10..120, licytacja bez nadpisania");
check(eq(d.mode_answer, { zoom: "type" }), "rok nie może być na głos");
check(eq([d.lic_answer, d.lic_bid, d.final_x, d.hints, d.judge], [120, 5, 3, false, "vote"]), "zakresy licytacji, mnożnik, podpowiedzi");
check(normSettings({ time: "abc", lic_answer: null, final_x: true }).time === 0, "śmieci -> domyślne");

console.log("czas i plan");
let [g, ps] = room(1, { time: 20, mode_time: { zoom: 45 }, order: "fixed", per_mode: true, mode_rounds: { kadry: 2, zoom: 1, aktorzy: 1, licytacja: 1 }, lic_answer: 30 }, ["zoom", "kadry", "aktorzy", "licytacja"]);
check(g.totalRounds() === 5, "rundy per tryb sumują się");
g.start();
check(eq(g.r.plan.map(t => t.mode), ["zoom", "kadry", "kadry", "aktorzy", "licytacja"]), "kolejność gospodarza");
check(g.r.plan[0].dur === 45, "nadpisanie czasu trybu");
check(g.r.plan[1].dur === 20 && Math.abs(g.r.plan[1].step - 6.67) < .01, "kadry: czas globalny / 3 etapy");
check(g.r.plan[3].dur === 20 && g.r.plan[3].step === 4, "aktorzy: czas dzielony na aktorów");
check(g.r.plan[4].dur === 30, "licytacja: 30 s na odpowiedź");
let s = st(g, ps[0]);
check(s.duration === 45 && s.settings.time === 20, "stan pokazuje czas rundy i ustawienia");
let [g2] = room(1, {}, ["kadry"]); g2.start();
check(g2.r.plan[0].dur === 45 && g2.r.plan[0].step === 15, "bez nadpisania: domyślne 3x15 s");

console.log("zgadywanie tytułów: bez sędziego, gra sprawdza wpis");
{
  const [gg, [AA, BB]] = room(2, { answer: "voice", judge: "rotate" }, ["zoom"]);
  gg.start();
  s = st(gg, AA);
  check(!s.voice && !gg.isVoice("zoom") && !gg.isVoice("kadry"), "tryby tytułów nie są na głos");
  check(!s.can_claim, "brak zgłoszeń Mam!");
  check(!gg.answer(AA, { claim: true }, "pl").correct && !AA.got, "zgłoszenie głosowe nie zalicza tytułu");
  const typed = gg.answer(AA, { text: "Movie " + gg.r.task.movie.id }, "pl");
  check(typed.correct && AA.got.points > 0, "wpisany tytuł jest sprawdzany przez grę");
}

console.log("licytacja po kolei");
[g, [A, B, C]] = room(3, { lic_bid: 10, lic_answer: 30 }, ["licytacja"]);
g.start();
t = g.r.task;
t.order = [B.id, C.id, A.id];
s = st(g, A);
check(s.sub === "bid" && s.turn === B.id && s.starter === "B", "losowy gracz zaczyna i jest pokazany");
check(s.answer_seconds === 30 && s.bid_seconds === 10, "zasady: 30 s na odpowiedź, 10 s na turę");
check(eq(g.answer(A, { bid: 3 }, "pl"), { ok: false, turn: false }), "nie twoja kolej");
g.answer(B, { bid: 2 }, "pl");
check(st(g, A).turn === C.id && t.leader === B.id, "B: 2, kolej C");
check(g.answer(C, { bid: 2 }, "pl").low, "trzeba podbić");
g.answer(C, { bid: 3 }, "pl");
check(Math.abs(g.nextWake() - (T + 10)) < .01, "alarm DO na koniec tury");
adv(g, 11);
check(t.passed.includes(A.id) && st(g, A).turn === B.id, "timeout A = pas");
g.answer(B, { pass: true }, "pl");
check(t.bidder === C.id && t.bid === 3, "zostaje jeden: wygrywa C z 3");
s = st(g, C);
check(s.sub === "wait_timer" && !s.timer_started && s.duration == null, "timer nie startuje sam");
check(!g.answer(C, { start_timer: true }, "pl").ok, "licytujący nie puszcza timera");
check(st(g, A).can_start_timer && st(g, B).can_start_timer, "przeciwnicy mogą puścić timer");
check(g.answer(A, { start_timer: true }, "pl").ok, "A puszcza timer");
s = st(g, C);
check(s.sub === "timed" && s.duration === 30 && s.left >= 29 && s.left <= 30, "po puszczeniu jest 30 s");
check(!g.answer(B, { start_timer: true }, "pl").ok, "drugi raz nie startuje");
adv(g, 31);
check(g.r.phase === "round" && g.r.task.sub === "verdict", "po czasie werdykt, runda jeszcze trwa");
check(st(g, A).can_verdict && st(g, B).can_verdict && !st(g, C).can_verdict, "oceniają pozostali, nie licytujący");
g.answer(A, { verdict: false }, "pl");
check(g.r.phase === "round", "jeden głos jeszcze nie kończy");
g.answer(B, { verdict: false }, "pl");
check(g.r.phase === "reveal" && !t.success && A.history.at(-1) === 0 && Object.values(g.r.players).every(p => p.history.at(-1) === 0), "werdykt nie: nikt nie dostaje punktów (licytujący 0, reszta 0)");

[g, [A, B]] = room(2, {}, ["licytacja"]); g.start();
let cur = g.r.task.order[0];
g.answer(g.r.players[cur], { bid: 6 }, "pl");
check(g.r.task.bidder === cur, "deklaracja = wszystkie odpowiedzi kończy licytację");
[g, [A, B]] = room(2, {}, ["licytacja"]); g.start();
g.answer(g.r.players[g.r.task.order[0]], { pass: true }, "pl");
g.answer(g.r.players[g.r.task.order[1]], { pass: true }, "pl");
check(g.r.phase === "reveal" && g.r.task.bidder === "", "wszyscy spasowali: brak licytującego");

console.log("licytacja: werdykt sukcesu");
[g, [A, B, C]] = room(3, { lic_bid: 10, lic_answer: 10 }, ["licytacja"]);
g.start(); t = g.r.task;
t.order = [A.id, B.id, C.id];
t.turn = 0;
g.answer(A, { bid: 2 }, "pl"); g.answer(B, { pass: true }, "pl"); g.answer(C, { pass: true }, "pl");
check(t.bidder === A.id && st(g, A).sub === "wait_timer", "A licytuje, czeka na timer");
g.answer(B, { start_timer: true }, "pl");
adv(g, 11);
g.answer(B, { verdict: true }, "pl"); g.answer(C, { verdict: true }, "pl");
check(g.r.phase === "reveal" && t.success && A.history.at(-1) === 400, "werdykt tak: 200 x deklaracja");
check(B.history.at(-1) === 0 && C.history.at(-1) === 0 && B.score === 0 && C.score === 0, "sukces: pozostali dostają 0 pkt (tylko licytujący punktuje)");


console.log("licytacja: dopasowanie na żywo = ocena końcowa");
const ANS = [
  { text: "The Shining", pl: "Lśnienie", aliases: [] },
  { text: "The Green Mile", pl: "Zielona mila", aliases: ["Zielona Mila"] },
  { text: "Forrest Gump", pl: "", aliases: [] },
];
check(bestAnswer("Lśnienie", ANS, [0, 1, 2]) === 0, "dopasowanie: PL z diakrytykami");
check(bestAnswer("Lsnienie", ANS, [0, 1, 2]) === 0, "dopasowanie: PL bez znaków diakrytycznych");
check(bestAnswer("the shining", ANS, [0, 1, 2]) === 0, "dopasowanie: EN niezależnie od wielkości liter");
check(bestAnswer("Zielona mila", ANS, [0, 1, 2]) === 1, "dopasowanie: pole pl i alias");
check(bestAnswer("Obcy", [{ text: "Alien", pl: "Obcy - 8. pasażer Nostromo", aliases: [] }], [0]) === 0,
  "dopasowanie: człon główny polskiego tytułu");
check(bestAnswer("Alien", [{ text: "Alien", pl: "Obcy - 8. pasażer Nostromo", aliases: [] }], [0]) === 0,
  "dopasowanie: oryginał EN przy polskim pl");

[g, [A, B]] = room(2, { lic_answer: 30, answer: "type", titles: "en" }, ["licytacja"]);
g.r.pack.questions = [{ id: 99, prompt_pl: "Filmy", prompt_en: "Films", answers: ANS }];
g.start(); t = g.r.task;
t.order = [A.id, B.id]; t.turn = 0;
g.answer(A, { bid: 2 }, "pl"); g.answer(B, { pass: true }, "pl");
check(!g.answer(A, { text: "the shining" }, "en").correct, "przed timerem wpis nie wchodzi");
g.answer(B, { start_timer: true }, "pl");
check(st(g, A).can_type && st(g, A).has_list && !st(g, B).can_type, "wpisuje licytujący, ma listę");
check(st(g, B).can_verdict && !st(g, A).can_verdict, "Poprawnie od razu u sprawdzającego, nie po czasie");
check(g.answer(A, { text: "the shining" }, "en").correct, "żywe EN w lang=en");
check(g.answer(A, { text: "Zielona mila" }, "en").correct, "żywe PL przy titles=en i lang=en");
check(g.r.phase === "round", "po zebraniu deklaracji jeszcze krótka chwila");
adv(g, LIC_DONE_DELAY + 1);
check(g.r.phase === "reveal" && t.success && st(g, A).untimed,
  "deklaracja z listy: te same dopasowania dają sukces i wyniki");
check(g.revealManual() && MANUAL_REVEAL.includes("licytacja"), "odsłona licytacji czeka na gospodarza");
check(g.nextWake() === null, "odsłona licytacji: bez alarmu samoprzełączenia");
adv(g, 30);
check(g.r.phase === "reveal", "wyniki nie znikają same");
g.next();
check(["final", "round", "lobby"].includes(g.r.phase), "gospodarz klika dalej");

[g, [A, B]] = room(2, { lic_answer: 30, titles: "pl" }, ["licytacja"]);
g.r.pack.questions = [{ id: 99, prompt_pl: "Filmy", prompt_en: "Films", answers: ANS }];
g.start(); t = g.r.task;
t.order = [A.id, B.id]; t.turn = 0;
g.answer(A, { bid: 1 }, "pl"); g.answer(B, { pass: true }, "pl");
g.answer(B, { start_timer: true }, "pl");
check(g.answer(A, { text: "Lśnienie" }, "pl").correct, "żywe Lśnienie w PL");
check(g.answer(A, { text: "zzzz nie ma" }, "pl").correct === false, "brak na liście: źle na żywo");

console.log("licytacja: Poprawnie w trakcie czasu, wyniki bez czekania");
[g, [A, B]] = room(2, { lic_answer: 40 }, ["licytacja"]);
g.r.pack.questions = [{ id: 99, prompt_pl: "Filmy z Tomem Hanksem", prompt_en: "Name films", answers: [] }];
g.start(); t = g.r.task;
t.order = [A.id, B.id]; t.turn = 0;
g.answer(A, { bid: 1 }, "pl"); g.answer(B, { pass: true }, "pl");
g.answer(B, { start_timer: true }, "pl");
const rec = g.answer(A, { text: "Forrest Gump" }, "pl");
check(rec.recorded && rec.correct !== false, "bez listy: wpis nie jest oznaczany jako zły");
check(st(g, B).can_verdict && st(g, B).left > 30, "Poprawnie dostępne, czas jeszcze leci");
g.answer(B, { verdict: true }, "pl");
check(g.r.phase === "reveal" && t.success && st(g, A).untimed,
  "wszyscy ocenili w trakcie czasu: wyniki bez czekania na timer");
adv(g, 30);
check(g.r.phase === "reveal", "wyniki zostają, gospodarz klika dalej");


console.log("mnożnik finału");
[g, [A]] = room(1, { final_x: 2, order: "fixed" }, ["zoom"]);
g.configure(null, 2); g.start(); g.next(); g.next();
check(st(g, A).mult === 2, "ostatnia runda x2");
g.answer(A, { text: "Movie " + g.r.task.movie.id }, "pl");
check(A.got.points === 2 * 600, "punkty podwojone");
console.log("top, custom, zoom, most");
check(topScore([1,2,3,4,5],[1,2,3,4,5]) === 25, "Top: komplet = N*N");
check(topScore([2,1,3,4,5],[1,2,3,4,5]) === 23, "Top: pomyłka o 1 na dwóch miejscach");
check(topScore([5,4,3,2,1],[1,2,3,4,5]) === 13, "Top: odwrotna kolejność = 13");
let asg = topAssign(["A","B"], () => 0); // degenerates? better test structure
asg = topAssign(["A","B"]);
check(asg.A === "B" && asg.B === "A", "Top: przy 2 osobach zgadują siebie nawzajem");
asg = topAssign(["A","B","C","D"]);
check(Object.keys(asg).length === 4 && Object.keys(asg).every(k => asg[k] !== k) && new Set(Object.values(asg)).size === 4, "Top: cykl bez zgadywania siebie");
check(eq(topAssign(["A"]), {}), "Top: jedna osoba — brak celów");

// zoom_frame niezależny
let moviesZ = clone(FX.movies);
moviesZ[0].zoom_frame = 999;
let rz = newRoom("TEST", { pack: clone(FX.pack), avail: FX.avail }, 1);
let gz = new Game(rz, [moviesZ[0]]);
gz.addPlayer("A"); gz.configure(["zoom"], null, {}); gz.start();
check(gz.r.task.frame === 999, "Zoom: osobny kadr, nie frames[1]");
let rz2 = newRoom("TEST", { pack: clone(FX.pack), avail: FX.avail }, 1);
let gz2 = new Game(rz2, [clone(FX.movies[0])]);
gz2.addPlayer("A"); gz2.configure(["zoom"], null, {}); gz2.start();
check(gz2.r.task.frame === FX.movies[0].frames[1], "Zoom: zapas to środkowy kadr z Kadry");

const avLow = availability(FX.pack, FX.movies.slice(0, 3), { top_n: 5 });
check(!avLow.top.ok && avLow.top.need === 5 && avLow.top.reason === "movies", "Top niedostępny, gdy za mało filmów");
const avOk = availability(FX.pack, FX.movies, { top_n: 5 });
check(avOk.top.ok, "Top dostępny przy 8 filmach");

// merge custom: duplikat tytułu+roku odpada, zostaje bogatszy
const aPack = { pack: { id: 1, name: "A", name_en: "A", color: "#111", questions: [{ id: 1, prompt_pl: "q", prompt_en: "q", answers: [1, 2] }] },
  movies: [{ id: 1, title: "Same", year: 2000, frames: [1,2,3], poster: false, cast: [] }] };
const bPack = { pack: { id: 2, name: "B", name_en: "B", color: "#222", questions: [{ id: 2, prompt_pl: "q2", prompt_en: "q2", answers: [1, 2] }] },
  movies: [{ id: 99, title: "Same", year: 2000, frames: [1,2,3], poster: true, cast: [{ name: "X" }, { name: "Y" }, { name: "Z" }], zoom_frame: 7 }, { id: 2, title: "Other", year: 2001, frames: [4,5,6], poster: false, cast: [] }] };
const merged = mergePackData([aPack, bPack]);
check(merged.pack.id === "custom" && merged.pack.source_ids.join(",") === "1,2", "Custom: wirtualny pakiet z source_ids");
check(merged.movies.length === 2, "Custom: duplikat tytułu+roku scalony");
const kept = merged.movies.find(m => m.title === "Same");
check(kept.poster && kept.zoom_frame === 7 && (kept.cast || []).length === 3, "Custom: zostaje bogatsza wersja");
check(merged.pack.questions.length === 2, "Custom: pytania z obu pakietów");

check(mostScore(3, true, true) === 1100, "Most: 3 filmy i premia za pierwsze miejsce");
check(mostScore(3, true, false) === 1000, "Most: 3 filmy bez premii");
check(mostScore(8, true) === 100, "Most: 8 filmów = minimum 100");
check(mostScore(2, false) === 0, "Most: brak dojścia = 0");
const chain = [];
const names = ["Ada", "Ben", "Cora", "Dan"];
for (let i = 0; i < 3; i++) chain.push({ id: 100 + i, title: "Link " + i, year: 2000 + i, poster: false, frames: null,
  cast: [{ name: names[i], source_id: String(10 + i) }, { name: names[i + 1], source_id: String(11 + i) }] });
const pair = pickPairFromGraph(localGraph(chain), () => 0.3);
check(!!pair, "Most: istnieje ścieżka w grafie lokalnym");
const [stt, gl, path] = pair;
check(stt.kind === "person" && gl.kind === "person" && stt.id !== gl.id, "Most: para to dwaj różni aktorzy");
const nmov = pathMovies(path);
check(nmov >= 3 && nmov <= 4, "Most: dobrana ścieżka ma 3–4 filmy");

// przebieg Top w silniku
[g, [A, B]] = room(2, { top_n: 5, order: "fixed" }, ["top"]);
g.start();
check(g.r.task.mode === "top" && g.r.task.sub === "own" && g.r.task.items.length === 5, "Top: start we własnej fazie, 5 filmów");
const ids = g.r.task.items.map(m => m.id);
g.answer(A, { order: ids }, "pl");
g.answer(B, { order: ids.slice().reverse() }, "pl");
check(g.r.task.sub === "guess" && g.r.task.targets[A.id] === B.id && g.r.task.targets[B.id] === A.id, "Top: faza zgadywania, bez self-guess");
g.answer(A, { order: ids.slice().reverse() }, "pl");
g.answer(B, { order: ids }, "pl");
check(g.r.phase === "reveal", "Top: po zgadywaniu odsłona");
check(A.history.at(-1) === 25 && B.history.at(-1) === 25, "Top: oboje zgadli dokładnie, 25 pkt");


console.log("Filmrun: lobby bez czasu, Start/Stop");
{
  const r = newRoom("FR01", { pack: { id: "most", name: "Filmrun", name_en: "Filmrun", slug: "filmrun", color: "#F26B1D", questions: [], modes_off: "" }, avail: { most: { ok: true, have: 1, need: 1, reason: null } } }, 2, "filmrun");
  check(r.kind === "most", "kind filmrun aliasuje most");
  const g = new Game(r, clone(FX.movies));
  const A = g.addPlayer("A"), B = g.addPlayer("B");
  const pair = {
    start: { name: "Ada", photo: "/actor/1.jpg", link: { label: "Filmweb", url: "https://www.filmweb.pl/person/x-1" } },
    goal: { name: "Ben", photo: "/actor/2.jpg", link: { label: "Filmweb", url: "https://www.filmweb.pl/person/x-2" } },
  };
  r.plan = [0, 1].map(() => ({ mode: "most", start: pair.start, goal: pair.goal, started: {}, stopped: {}, winner: null, dur: null, step: null }));
  r.round = 0;
  g.beginRound();
  let s = g.state(A, "pl");
  check(s.duration == null && s.left == null, "Filmrun: brak limitu czasu");
  check(s.can_start && !s.can_stop && s.start.name === "Ada", "przed Startem można tylko wystartować");
  check(!g.answer(A, { stop: true }, "pl").ok, "Stop przed Startem odrzucony");
  const stt = g.answer(A, { start: true }, "pl");
  check(stt.ok && (stt.link || {}).url.includes("filmweb.pl/person/x-1"), "Start zwraca link profilu");
  check(g.state(A, "pl").can_stop && !g.state(B, "pl").can_stop, "tylko ten, kto wystartował, może Stop");
  check(!g.answer(B, { stop: true }, "pl").ok, "B bez Startu nie wygrywa");
  check(g.answer(A, { stop: true }, "pl").ok && g.r.task.winner === A.id, "pierwszy Stop po Starcie wygrywa");
  check(g.r.phase === "reveal" && A.history.at(-1) === 1000 && B.history.at(-1) === 0, "zwycięzca rundy: 1000 pkt");
}
{
  const js = readFileSync(new URL("../../static/game.js", import.meta.url), "utf8");
  check(js.includes("qmark") && js.includes("isCustom"), "karta Custom ma znak zapytania, nie kolaż kadrów");
  check(js.includes("titleHints") && js.includes("titleMatches"), "podpowiedzi tytułów jak we Framed");
  check(js.includes("filmrun-home") && js.includes("filmrun-box"), "Filmrun ma osobny box na stronie głównej");
  check(!js.includes("renderMostEntry(box)"), "Filmrun nie jest doklejany do siatki pakietów");
  const css = readFileSync(new URL("../../static/style.css", import.meta.url), "utf8");
  const cssn = css.replace(/\s+/g, "");
  check(cssn.includes("grid-template-columns:autominmax(0,1fr)auto"), "wyniki: siatka zostawia miejsce na punkty");
  check(css.includes("toplist li::before") && css.includes("content:none"), "Top: bez podwójnych numerów");
  check(cssn.includes(".stage.textstage.lvl{position:static"), "nagłówek rundy w textstage nie nachodzi na pytanie");
  check(cssn.includes(".stage:not(.textstage)img{"), "kadry: pełny kadr nie psuje zdjęć w Filmrun/textstage");
  check(cssn.includes("flex-wrap:nowrap") && css.includes(".fr-pair{"), "Filmrun: para aktorów w jednym rzędzie na pulpicie");
  const pool = poolPeople();
  check(pool.length >= 90 && pool.length <= 110, `pula Filmrun ma ok. 100 household names (jest ${pool.length})`);
  const names = new Set(pool.map(p => p.name));
  for (const n of ["Chris Evans", "Samuel L. Jackson", "Michael B. Jordan"]) {
    check(names.has(n), `pula CF zawiera ${n}`);
  }
  for (const n of ["Joanna Kulig", "Awkwafina", "Kinga Preis"]) {
    check(!names.has(n), `pula CF bez średnio znanego nazwiska: ${n}`);
  }
  const pair = await pickFilmrunPair([], null, "pl", () => 0.1);
  check(pair.start.name && pair.start.name !== pair.goal.name, "pula CF: para to dwie różne osoby");
  check(String(pair.start.imdb_id).startsWith("nm") && Number(pair.start.filmweb_id) > 0, "pula CF: prawdziwe ID");
  check(pair.start.photo.includes("/static/filmrun/photos/") && !(pair.start.link.url.includes("search") || pair.start.link.url.includes("find/?")),
    "pula CF: zdjęcie z assetów i profil, nie wyszukiwarka");
  check(licTotal({ answers: [] }) === LIC_BID_CAP, "licytacja bez listy: pułap deklaracji");
  check(licTotal({ answers: [{}, {}] }) === 2, "licytacja z listą: pułap to liczba odpowiedzi");
}

console.log("remake: etykiety w Ułóż po kolei");
let tags = remakeTags([
  { id: 1, title: "A Nightmare on Elm Street", pl_title: "Koszmar z ulicy Wiązów", year: 1984 },
  { id: 2, title: "Jaws", pl_title: "Szczęki", year: 1975 },
  { id: 3, title: "The Nightmare on Elm Street", pl_title: "Koszmar z ulicy Wiązów", year: 2010 },
  { id: 4, title: "Alien", pl_title: "Obcy", year: 1979 },
]);
check(eq(tags, { 1: "starszy", 3: "nowszy" }), "para remake: (starszy)/(nowszy), kinds articles znormalizowane");
tags = remakeTags([
  { id: 1, title: "Halloween", pl_title: "Halloween", year: 1978 },
  { id: 2, title: "Halloween", pl_title: "Halloween", year: 2007 },
  { id: 3, title: "Halloween", pl_title: "Halloween", year: 2018 },
  { id: 4, title: "Jaws", pl_title: "Szczęki", year: 1975 },
]);
check(eq(tags, { 1: "1978", 2: "2007", 3: "2018" }), "3+ wersje: rok w nawiasie, nie dwa 'nowszy'");
tags = remakeTags([
  { id: 1, title: "Completely Different EN", pl_title: "Koszmar z ulicy Wiązów", year: 1984 },
  { id: 2, title: "Other English Title", pl_title: "Koszmar z ulicy Wiązów", year: 2010 },
]);
check(eq(tags, { 1: "starszy", 2: "nowszy" }), "sparowanie po polskim tytule");
check(eq(remakeTags([{ id: 1, title: "Halloween", year: 1978 }, { id: 2, title: "Halloween", year: 1978 }]), {}), "ten sam tytuł i rok: bez etykiety");
[g, ps] = room(1, {}, ["kolejnosc"]);
g.start();
const blank = { aliases: [], frames: [], poster: null, cast: [], quotes: [] };
g.r.task.items = [
  { ...blank, id: 11, title: "A Nightmare on Elm Street", pl_title: "Koszmar z ulicy Wiązów", year: 1984 },
  { ...blank, id: 12, title: "Halloween", pl_title: "Halloween", year: 1978 },
  { ...blank, id: 13, title: "A Nightmare on Elm Street", pl_title: "Koszmar z ulicy Wiązów", year: 2010 },
  { ...blank, id: 14, title: "Jaws", pl_title: "Szczęki", year: 1975 },
];
let stK = g.state(ps[0], "pl");
let by = Object.fromEntries(stK.items.map(m => [m.id, m]));
check(stK.items.every(m => m.year == null), "w rundzie rok jest ukryty");
check(by[11].remake === "starszy" && by[13].remake === "nowszy", "stan rundy ma etykiety remake");
check(!by[12].remake && !by[14].remake, "inne tytuły bez etykiety");
g.endRound();
const byr = Object.fromEntries(g.state(ps[0], "pl").answer.items.map(m => [m.id, m]));
check(byr[11].remake === "starszy" && byr[11].year === 1984, "odsłona: etykieta i rok");

console.log("licytacja: pula pytań bez listy odpowiedzi");
[g, ps] = room(2, { order: "fixed", per_mode: true, mode_rounds: { licytacja: 5 } }, ["licytacja"]);
g.r.pack.questions = Array.from({ length: 13 }, (_, i) => ({
  id: 101 + i, prompt_pl: `Horror ${i + 1}`, prompt_en: `Horror EN ${i + 1}`, answers: [],
}));
g.start();
const seen = [];
for (let i = 0; i < 5; i++) {
  check(g.mode === "licytacja", `runda ${i + 1} to licytacja`);
  seen.push(g.r.task.q.id);
  check(g.state(ps[0], "pl").prompt === `Horror ${seen[seen.length - 1] - 100}`, "prompt z puli pytań bez odpowiedzi");
  g.endRound();
  g.next();
}
check(new Set(seen).size === 5 && seen.length === 5, `5 rund, 5 różnych pytań z puli 13 (${seen})`);

{
console.log("czas wyłączony i język tytułów");
check(normSettings({}).titles === "ui", "domyślny język tytułów: ui");
check(normSettings({ titles: "pl" }).titles === "pl", "tytuły: tylko pl");
check(normSettings({ titles: "en" }).titles === "en", "tytuły: tylko en");
check(normSettings({ titles: "both" }).titles === "both", "tytuły: oba");
check(normSettings({ titles: "xx" }).titles === "ui", "zły język tytułów -> ui");
check(timeOpt(-1) === -1 && normSettings({ time: -1 }).time === -1, "czas: -1 = bez limitu");
check(normSettings({ time: "off" }).time === -1, "czas: off = bez limitu");
check(eq(normSettings({ mode_time: { zoom: -1, rok: 40 } }).mode_time, { zoom: -1, rok: 40 }), "nadpisanie trybu: -1 zostaje");
check(normSettings({ top_own: -1, top_guess: "bez" }).top_own === -1 && normSettings({ top_own: -1, top_guess: "bez" }).top_guess === -1, "top: bez limitu");

[g, [A, B]] = room(2, { time: -1 }, ["zoom"]);
g.start();
check(g.r.plan[0].dur == null && !g.hasTimer(), "zoom bez limitu: dur=null");
let sOff = st(g, A);
check(sOff.untimed && sOff.duration == null && sOff.can_end && sOff.settings.titles === "ui", "stan: untimed, can_end, titles w ustawieniach");
const title = "Movie " + g.r.task.movie.id;
check(g.answer(A, { text: title }, "pl").correct, "A zgaduje bez zegara");
check(g.answer(B, { text: title }, "pl").correct, "B też zgaduje");
adv(g, 5);
check(g.r.phase === "round", "wszyscy odpowiedzieli, runda bez czasu nie kończy się sama");
g.next();
check(g.r.phase === "reveal" && st(g, A).untimed, "odsłona czeka na gospodarza");
adv(g, 30);
check(g.r.phase === "reveal", "odsłona bez czasu nie przechodzi sama");
g.next();
check(g.r.phase === "round" && g.r.round === 1, "host puszcza następną rundę");

[g, [A]] = room(1, { time: 30, mode_time: { rok: -1 } }, ["rok", "zoom"]);
g.start();
const durs = Object.fromEntries(g.r.plan.map(t => [t.mode, t.dur]));
check(durs.rok == null && durs.zoom === 30, "limit tylko w wybranym trybie, rok bez czasu, zoom 30 s");

[g, [A]] = room(1, { time: -1 }, ["licytacja"]);
g.start();
check(g.r.plan[0].dur === 30 && g.r.task.step === 10, "globalny brak czasu nie psuje zegara licytacji");

[g, [A]] = room(1, { time: -1 }, ["kadry"]);
g.start();
check(g.r.task.dur == null && (g.r.task.stage || 0) === 0, "kadry bez czasu startują od etapu 0");
check(st(g, A).can_advance && st(g, A).stage === 0, "host może podać kolejny kadr");
g.advance(A);
check(g.r.task.stage === 1 && st(g, A).stage === 1, "advance: kolejny kadr");
g.advance(A);
check(g.r.task.stage === 2 && !st(g, A).can_advance, "ostatni kadr, brak dalszego advance");

console.log("porównanie wyników Top i Ułóż po kolei");
check(eq(placeMarks([1, 2, 3, 4], [1, 2, 3, 4]), ["ok", "ok", "ok", "ok"]), "identyczny układ: wszystko zielone");
check(eq(placeMarks([1, 3, 2, 4], [1, 2, 3, 4]), ["ok", "bad", "bad", "ok"]), "złe miejsca: czerwone, dobre: zielone");
check(eq(placeMarks([4, 3, 2, 1], [1, 2, 3, 4]), ["bad", "bad", "bad", "bad"]), "odwrotny układ: wszystko czerwone");
check(eq(placeMarks([1, 2], [1, 2, 3]), ["ok", "ok"]), "krótszy układ gracza");
check(eq(placeMarks([], [1, 2]), []), "brak układu: puste oznaczenia");

[g, [A]] = room(1, { time: -1 }, ["kolejnosc"]);
g.start();
const items = g.r.task.items;
const right = items.slice().sort((a, b) => a.year - b.year).map(m => m.id);
let wrong = right.slice().reverse();
if (eq(wrong, right)) wrong = right.slice(1).concat(right.slice(0, 1));
g.answer(A, { order: wrong }, "pl");
g.next();
const ans = st(g, A).answer;
check(ans.order && ans.correct && ans.marks, "odsłona układu: lewa (order) i prawa (correct) plus marks");
check(eq(ans.order.map(m => m.id), wrong), "lewa kolumna to układ gracza");
check(eq(ans.correct.map(m => m.id), right), "prawa kolumna to poprawna kolejność");
check(eq(ans.marks, placeMarks(wrong, right)), "marks ok/bad po pozycjach");
check(ans.marks.every(m => m === "ok" || m === "bad"), "oznaczenia tylko ok albo bad");

[g, [A, B]] = room(2, { time: -1, top_n: 3, top_own: -1, top_guess: -1 }, ["top"]);
g.start();
const ids = g.r.task.items.map(m => m.id);
const ownA = ids.slice(), ownB = ids.slice().reverse();
check(g.answer(A, { order: ownA }, "pl").ok !== false, "A zapisuje topkę");
check(g.answer(B, { order: ownB }, "pl").ok !== false, "B zapisuje topkę");
adv(g, 2);
check(g.r.task.sub === "own" && g.r.phase === "round", "top bez czasu: own nie przechodzi samo do zgadywania");
g.advance(A);
check(g.r.task.sub === "guess", "host przechodzi do zgadywania");
const tgt = g.r.task.targets[A.id];
const truth = g.r.task.own[tgt];
let guess = truth.slice().reverse();
if (eq(guess, truth)) guess = truth.slice(1).concat(truth.slice(0, 1));
g.answer(A, { order: guess }, "pl");
g.answer(B, { order: g.r.task.own[g.r.task.targets[B.id]] }, "pl");
adv(g, 2);
check(g.r.phase === "round", "top guess bez czasu nie kończy się sam po odpowiedziach");
g.next();
const mine = st(g, A).answer.mine;
check(mine.guess && mine.truth && mine.marks, "odsłona top: twój układ, poprawna topka, marks");
check(eq(mine.guess.map(m => m.id), guess), "lewa: układ gracza");
check(eq(mine.truth.map(m => m.id), truth), "prawa: poprawna topka");
check(eq(mine.marks, placeMarks(guess, truth)), "top marks ok/bad");

console.log("wyniki Top i Ułóż po kolei czekają na gospodarza");
for (const cfg of [{ time: -1 }, { time: 30 }, { time: -1, top_own: 30, top_guess: 30 }]) {
  [g, [A, B]] = room(2, { ...cfg, top_n: 3 }, ["top"]);
  g.start();
  const tids = g.r.task.items.map(m => m.id);
  g.answer(A, { order: tids }, "pl"); g.answer(B, { order: tids.slice().reverse() }, "pl");
  adv(g, 1);
  if (g.r.task.sub === "own") g.advance(A);
  for (const P of [A, B]) g.answer(P, { order: tids }, "pl");
  adv(g, 1);
  if (g.r.phase === "round") g.next();
  check(g.r.phase === "reveal" && st(g, A).untimed && g.nextWake() === null, `Top ${JSON.stringify(cfg)}: odsłona ręczna, bez alarmu`);
  adv(g, REVEAL_SECONDS + 60);
  check(g.r.phase === "reveal" && g.r.round === 0, `Top ${JSON.stringify(cfg)}: wyniki nie przeskakują same`);
}
for (const cfg of [{ time: -1 }, { time: 30 }]) {
  [g, [A]] = room(1, cfg, ["kolejnosc"]);
  g.configure(null, 2, null); g.start();
  g.answer(A, { order: g.r.task.items.map(m => m.id) }, "pl");
  adv(g, 1);
  if (g.r.phase === "round") g.next();
  adv(g, REVEAL_SECONDS + 60);
  check(g.r.phase === "reveal" && g.r.round === 0, `Ułóż po kolei ${JSON.stringify(cfg)}: wyniki czekają na gospodarza`);
  g.next();
  check(g.r.phase === "round" && g.r.round === 1, "gospodarz puszcza kolejną rundę");
}
[g, [A]] = room(1, { time: 20 }, ["zoom"]);
g.start(); g.next();
check(g.r.phase === "reveal" && !st(g, A).untimed && g.nextWake() !== null, "Zoom z czasem: odsłona dalej automatyczna");

console.log("Filmrun: Wylosuj jeszcze raz");
{
  const r = newRoom("FR02", { pack: { id: "most", name: "Filmrun", name_en: "Filmrun", slug: "filmrun", color: "#F26B1D", questions: [], modes_off: "" }, avail: { most: { ok: true, have: 1, need: 1, reason: null } } }, 1, "filmrun");
  const g2 = new Game(r, clone(FX.movies));
  const A2 = g2.addPlayer("A"), B2 = g2.addPlayer("B");
  const p0 = await pickFilmrunPair([], null, "pl");
  r.plan = [{ mode: "most", start: p0.start, goal: p0.goal, started: {}, stopped: {}, winner: null, dur: null, step: null }];
  r.round = 0; g2.beginRound();
  check(g2.state(A2, "pl").can_reroll && !g2.state(B2, "pl").can_reroll, "przycisk losowania tylko u gospodarza");
  g2.answer(B2, { start: true }, "pl");
  const p1 = await pickFilmrunPair([], null, "pl", Math.random, [p0.start.imdb_id, p0.goal.imdb_id]);
  let threw = false;
  try { g2.mostReroll(B2, p1); } catch (e) { threw = e instanceof GameError && e.code === 403; }
  check(threw && r.task.start.id === p0.start.id, "nie-gospodarz nie może losować (403), para bez zmian");
  let fine = true;
  for (let i = 0; i < 15; i++) {
    const prev = [r.task.start.imdb_id, r.task.goal.imdb_id];
    const np = await pickFilmrunPair([], null, "pl", Math.random, prev);
    const out = g2.mostReroll(A2, np);
    const ids = [r.task.start.imdb_id, r.task.goal.imdb_id];
    if (!out.ok || ids[0] === ids[1] || ids.some(x => prev.includes(x))) fine = false;
  }
  check(fine, "15 losowań: zawsze dwie nowe osoby, różne od poprzedniej pary");
  const sB = g2.state(B2, "pl");
  check(sB.start.id === r.task.start.id && sB.rerolls === 15, "wszyscy gracze widzą nową parę");
  check(!sB.started_names.length && sB.can_start, "losowanie zeruje Start graczy");
  g2.answer(A2, { start: true }, "pl"); g2.answer(A2, { stop: true }, "pl");
  check(!g2.mostReroll(A2, p1).ok, "po zwycięstwie nie da się losować");
  const roomJs = readFileSync(new URL("../src/room.js", import.meta.url), "utf8");
  check(/ACTIONS_HOST = new Set\([^)]*"reroll"/.test(roomJs), "DO: reroll jest akcją tylko dla gospodarza");
}

console.log("panel w chmurze: pobieranie plakatów i obsady (atrapa HTTP)");
{
  const JPG = new Uint8Array(2000); JPG.set([0xFF, 0xD8, 0xFF, 0xE0]);
  const fwPage = `<div class="filmFullCastSection__item castRoleListElement"><a href="/person/Bruce+Willis-121"><img class="simplePoster__image" src="https://fwcdn.pl/ppo/01/21/121/449.1.jpg" alt="x"></a>
    <a href="/person/Bruce+Willis-121" data-person-source>Bruce Willis</a><a href="/character/John+McClane-1">John McClane</a></div>
    <div class="filmFullCastSection__item castRoleListElement"><a href="/person/Alan+Rickman-58">x</a><a href="/person/Alan+Rickman-58" data-person-source>Alan Rickman</a>
    <img src="https://fwcdn.pl/front/assets/images/t.gif"><a href="/character/Hans-2">Hans Gruber</a></div>`;
  const cast = parseFilmwebCast(fwPage, 6);
  check(cast.length === 2 && cast[0].name === "Bruce Willis" && cast[0].character === "John McClane" && cast[0].source_id === "121", "Filmweb: imię, rola i id osoby");
  check(cast[0].photo_url && cast[0].photo_url.includes("/ppo/") && !cast[1].photo_url, "Filmweb: zdjęcie z /ppo/, placeholder t.gif pominięty");
  check(isPlaceholderUrl("https://fwcdn.pl/front/assets/images/t.gif") && absFwPhoto("/ppo/1/2.$.jpg") === "https://fwcdn.pl/ppo/1/2.2.jpg", "Filmweb: placeholdery i adresy zdjęć");
  const ld = parseImdbPage('<script type="application/ld+json">{"image":"https://m.media-amazon.com/images/M/x._V1_.jpg","actor":[{"name":"Keanu Reeves","url":"/name/nm0000206/"}]}</script>');
  check(ld.ld.image.includes("media-amazon") && ld.ld.actor[0].name === "Keanu Reeves", "IMDb: JSON-LD ze strony tytułu");
  check(eq(scrapeChain("poster", "auto", false), ["imdb", "filmweb"]) && eq(scrapeChain("cast", "auto", true), ["filmweb", "imdb", "tmdb"]), "kolejność źródeł jak lokalnie (TMDB tylko z kluczem)");
  const calls = [];
  const fake = async (url) => {
    calls.push(url);
    const ok = (body, type = "application/json") => new Response(typeof body === "string" ? body : body, { status: 200, headers: { "Content-Type": type } });
    if (url.includes("v3.sg.media-imdb.com")) return ok(JSON.stringify({ d: [{ id: "tt0095016", l: "Die Hard", y: 1988, qid: "movie", s: "Bruce Willis, Alan Rickman", i: { imageUrl: "https://m.media-amazon.com/images/M/die._V1_.jpg" } }] }));
    if (url.includes("www.imdb.com/title/")) return new Response("<html>awsWafChallenge</html>", { status: 202 });
    if (url.includes("media-amazon.com") || url.includes("fwcdn.pl")) return ok(JPG, "image/jpeg");
    if (url.includes("/api/v1/live/search")) return ok(JSON.stringify({ searchHits: [{ type: "film", id: 1234 }] }));
    if (url.includes("/api/v1/title/1234/info")) return ok(JSON.stringify({ title: "Szklana pułapka", originalTitle: "Die Hard", year: 1988, posterPath: "/12/34/1234/7.$.jpg" }));
    if (url.includes("/cast/actors")) return ok(fwPage, "text/html");
    return new Response("nope", { status: 404 });
  };
  const movie = { title: "Die Hard", year: 1988, pl_title: "Szklana pułapka" };
  let ctx = scrapeCtx({}, fake);
  const [img, meta, used] = await fetchOne(ctx, "poster", "auto", movie);
  check(used === "imdb" && img.byteLength === 2000 && meta.url.endsWith("._V1_SX600.jpg") && meta.note.includes("WAF"), "plakat: IMDb z obrazkiem z podpowiedzi, gdy strona tytułu ma WAF");
  ctx = scrapeCtx({}, fake);
  const [img2, meta2, used2] = await fetchOne(ctx, "poster", "filmweb", movie);
  check(used2 === "filmweb" && meta2.url === "https://fwcdn.pl/fpo/12/34/1234/7.3.jpg" && img2.byteLength === 2000, "plakat: Filmweb, rozmiar $ -> 3");
  ctx = scrapeCtx({}, fake);
  const [c3, , used3] = await fetchOne(ctx, "cast", "auto", movie, 6);
  check(used3 === "filmweb" && c3.length === 2 && c3[0].name === "Bruce Willis", "obsada: auto zaczyna od Filmwebu");
  ctx = scrapeCtx({}, fake);
  let err = null;
  try { await fetchOne(ctx, "cast", "imdb", movie, 6); } catch (e) { err = e; }
  check(err && /blocked/.test(err.message) && /2 stars/.test(err.message), "obsada IMDb: WAF + tylko 2 gwiazdy = czytelny błąd");
  ctx = scrapeCtx({}, fake); ctx.budget = 1;
  err = null;
  try { await fetchOne(ctx, "poster", "imdb", movie); } catch (e) { err = e; }
  check(err && /limit/.test(err.message), "limit zapytań na kliknięcie (plan Free) zatrzymuje pobieranie");
  ctx = scrapeCtx({}, fake);
  const why = [];
  check(await fetchActorImage(ctx, "https://fwcdn.pl/front/assets/images/t.gif", why) === null && why[0] === "placeholder", "zdjęcie: placeholder odrzucony bez pobierania");
}
{
  const adminJs = readFileSync(new URL("../src/admin_api.js", import.meta.url), "utf8");
  const indexJs = readFileSync(new URL("../src/index.js", import.meta.url), "utf8");
  check(!/ApiError\(403, "Zaloguj się"\)/.test(adminJs + indexJs) && /ApiError\(401, "Zaloguj się"\)/.test(adminJs), "brak sesji = 401 (panel pokazuje logowanie zamiast pustej strony)");
  check(!adminJs.includes("Pobieranie plakatów z IMDb/Filmweb/TMDB działa tylko lokalnie") && adminJs.includes("webPoster") && adminJs.includes("webCast"), "chmura: POST plakat/obsada pobiera, nie 405");
  const { isBasePack } = await import("../src/admin_api.js").catch(() => ({}));
  if (isBasePack) check(isBasePack({ id: 3 }) && !isBasePack({ id: "custom", custom: true }), "panel pomija wpis custom z packs.json");
  else check(/filter\(isBasePack\)/.test(adminJs), "panel pomija wpis custom z packs.json");
  const ui = readFileSync(new URL("../../static/admin.js", import.meta.url), "utf8");
  check(ui.includes("bindWebCloud") && ui.includes("CLOUD_FRAMES_PL") && /status === 403 && d\.key === "Zaloguj się"/.test(ui), "panel: pobieranie film po filmie, komunikat o kadrach, logowanie przy 401/403");
}

}
console.log("Bomba: trzech graczy, Dołącz, sędzia ocenia, ukryty lont, wybuch");
{
  const [g, [A, B, C]] = room(3, { bomb_fuse: "normal" }, ["bomba"]);
  g.configure(null, 2, null);
  g.start();
  const t = g.r.task;
  check(t.mode === "bomba" && t.sub === "join" && t.joined.length === 0, "runda zaczyna się od ekranu Dołącz");
  let s = st(g, B);
  check(s.can_join && s.prompt && s.holder === null && s.judge === null && !("examples" in s), "wszyscy widzą temat i Dołącz, sędziego jeszcze nie ma");
  check(s.join_left > 0 && s.join_left <= BOMB_JOIN_SECONDS, "odliczanie dołączania");
  check(g.nextWake() === t.join_end, "alarm DO na koniec dołączania");
  check(g.answer(B, { join: true }, "pl").ok && eq(t.joined, [B.id]) && t.sub === "join", "pierwszy dołącza, lont jeszcze nie rusza");
  check(g.answer(B, { join: true }, "pl").already && eq(t.joined, [B.id]), "drugie kliknięcie tego samego gracza nic nie zmienia");
  check(!st(g, B).can_join && st(g, C).can_join, "dołączony nie widzi już przycisku");
  check(g.answer(C, { join: true }, "pl").ok && t.sub === "live", "drugi dołącza: lont rusza");
  check(eq(t.joined, [B.id, C.id]) && t.judge === A.id, "sędzią jest trzeci gracz (gospodarz)");
  check(!g.answer(A, { join: true }, "pl").ok && !st(g, A).can_join, "trzeci nie może już dołączyć");
  check(t.fuse >= 20 && t.fuse <= 45, "lont normalny 20-45 s");
  check(g.nextWake() === Math.min(...t.heat_at), "alarm DO na najbliższą zmianę tempa tykania");
  const sA = st(g, A), sB = st(g, B);
  check(sA.can_judge && sA.role === "judge" && "examples" in sA && sA.prompt, "sędzia widzi przykładowe odpowiedzi");
  check(!sB.can_judge && sB.role === "bomb" && !("examples" in sB), "gracze z bombą nie widzą przykładów");
  check(!JSON.stringify(sB).includes("fuse_end") && sB.left === null && sB.duration === null, "dokładny czas wybuchu nie trafia do graczy");
  const h0 = t.holder, o0 = t.joined.find(x => x !== h0), P = id => g.r.players[id];
  check([B.id, C.id].includes(h0) && st(g, P(h0)).can_pass && !sA.can_pass, "bombę ma jeden z dwóch graczy, sędzia jej nie podaje");
  check(!g.answer(A, { pass: true }, "pl").ok && !g.answer(P(o0), { pass: true }, "pl").ok, "podać może tylko trzymający");
  check(!g.answer(P(h0), { verdict: true }, "pl").ok, "trzymający nie ocenia sam siebie");
  adv(g, 2);
  check(g.answer(P(h0), { pass: true }, "pl").ok && t.sub === "check", "Podaj bombę zatrzymuje lont");
  check(!g.answer(P(h0), { verdict: true }, "pl").ok && !g.answer(P(o0), { verdict: true }, "pl").ok, "wyniku nie zalicza gracz z bombą");
  check(st(g, A).can_verdict && !st(g, P(h0)).can_verdict, "pytanie Poprawnie? tylko u sędziego");
  check(g.nextWake() === null || g.nextWake() > T, "w pauzie lont nie ma alarmu wybuchu");
  check(g.answer(A, { verdict: true }, "pl").ok && t.holder === o0 && t.sub === "live", "Tak: bomba do drugiego gracza i tyka dalej");
  check(!g.answer(A, { verdict: true }, "pl").ok, "podwójne kliknięcie nie przerzuca bomby drugi raz");
  check(eq(t.answers, { [h0]: 1 }) && t.passes === 1, "+1 dla odpowiadającego");
  adv(g, 1);
  g.answer(P(o0), { pass: true }, "pl");
  check(g.answer(A, { verdict: false }, "pl").ok && t.holder === o0 && t.sub === "live" && eq(t.wrong, { [o0]: 1 }), "Nie: bomba wraca do tego samego gracza, lont tyka");
  const heats = [];
  while (g.r.phase === "round") { heats.push(st(g, B).heat); adv(g, 0.5); }
  check(eq(heats, heats.slice().sort()) && heats[heats.length - 1] === 3, "tykanie przyspiesza (heat 0..3)");
  check(g.r.phase === "reveal" && t.exploded && t.loser === o0, "wybuch: przegrywa trzymający");
  const pts = Object.fromEntries(Object.values(g.r.players).map(p => [p.id, p.history[p.history.length - 1]]));
  check(pts[o0] === 0, "trzymający bombę bez zaliczonych odpowiedzi dostaje 0");
  check(pts[h0] === 600, "drugi gracz z bombą: +500 za przeżycie i +100 za zaliczoną odpowiedź");
  check(pts[A.id] === 0, "sędzia dostaje 0");
  s = st(g, A);
  check(s.untimed && s.answer.exploded && s.answer.judge_name === "A" && g.nextWake() === null, "odsłona czeka na gospodarza");
  { const role = Object.fromEntries(s.answer.results.map(x => [x.id, x.role])); check(role[A.id] === "judge" && role[h0] === "bomb" && role[o0] === "bomb", "odsłona: role graczy"); }
  g.next();
  check(g.r.phase === "round" && g.r.round === 1 && g.r.task.sub === "join", "kolejna runda, znowu Dołącz");
  check(g.mult() === g.cfg.final_x, "ostatnia runda z mnożnikiem");
}

console.log("Bomba: kto wybiera, limit czasu, więcej niż trzech graczy");
{
  let [g, [A, B, C, D, E]] = room(3, { bomb_fuse: "short" }, ["bomba"]); g.start();
  adv(g, 14);
  check(g.r.task.sub === "join", "przed upływem czasu nikt nie jest dolosowany");
  adv(g, 2);
  let t = g.r.task;
  check(t.sub === "live" && new Set(t.joined).size === 2 && !t.joined.includes(t.judge), "po czasie brakujący są dolosowani, trzeci sędziuje");
  check(t.fuse >= 15 && t.fuse <= 30, "krótki lont 15-30 s");
  [g, [A, B, C]] = room(3, {}, ["bomba"]); g.start(); g.answer(C, { join: true }, "pl");
  adv(g, 16);
  check(g.r.task.sub === "live" && g.r.task.joined[0] === C.id && g.r.task.joined.length === 2, "jeden chętny: drugiego losujemy, pierwszy zostaje");
  [g, [A, B, C, D, E]] = room(5, {}, ["bomba"]); g.start();
  g.answer(C, { join: true }, "pl"); g.answer(D, { join: true }, "pl");
  check(g.r.task.judge === A.id, "powyżej trzech: sędzią gospodarz, jeśli nie dołączył");
  check(!g.answer(E, { join: true }, "pl").ok && st(g, E).role === "watch" && !st(g, E).can_judge, "pozostali tylko patrzą");
  [g, [A, B, C, D]] = room(4, { bomb_fuse: "long" }, ["bomba"]); g.start();
  g.answer(A, { join: true }, "pl"); g.answer(D, { join: true }, "pl");
  check(g.r.task.judge === B.id, "gospodarz dołączył: sędzią najwcześniejszy gracz bez bomby");
  adv(g, 3, ["B"]); adv(g, 22, ["B"]);
  check(g.r.phase === "round" && g.bombJudge() === C.id && st(g, C).can_judge, "sędzia wyszedł: zastępuje go następny gracz bez bomby");
  g.answer(g.r.players[g.r.task.holder], { pass: true }, "pl");
  check(g.answer(C, { verdict: true }, "pl").ok, "zastępca może ocenić");
  [g, [A, B, C]] = room(3, { bomb_fuse: "long" }, ["bomba"]); g.start(); g.answer(B, { join: true }, "pl"); g.answer(C, { join: true }, "pl");
  g.answer(g.r.players[g.r.task.holder], { pass: true }, "pl");
  adv(g, 22, ["A"]);
  check(g.r.phase === "round" && g.r.task.gone_since != null, "brak sędziego: runda czeka chwilę, zanim się przerwie");
  check(Math.abs(g.nextWake() - (g.r.task.gone_since + BOMB_LEAVE_GRACE)) < 1e-6, "alarm DO na koniec karencji");
  adv(g, BOMB_LEAVE_GRACE + 1, ["A"]);
  check(g.r.phase === "reveal" && g.r.task.aborted === "players" && !g.r.task.exploded, "brak sędziego i zastępcy: runda przerwana");
  [g, [A, B, C]] = room(3, { bomb_fuse: "long" }, ["bomba"]); g.start(); g.answer(A, { join: true }, "pl"); g.answer(B, { join: true }, "pl");
  adv(g, 1); g.answer(g.r.players[g.r.task.holder], { pass: true }, "pl"); g.answer(C, { verdict: true }, "pl");
  adv(g, 22, ["B"]);
  check(g.r.phase === "round", "gracz z bombą zniknął: chwila na powrót");
  adv(g, BOMB_LEAVE_GRACE + 1, ["B"]);
  check(g.r.phase === "reveal" && g.r.task.aborted === "left" && !g.r.task.exploded, "gracz z bombą wyszedł: koniec rundy");
  const sum = Object.values(g.r.players).reduce((a, p) => a + p.history.at(-1), 0);
  check(sum === 100 && st(g, A).answer.aborted === "left", "przerwana runda: zostają tylko zaliczone +100, bez bonusu za wybuch");
  [g, [A, B, C]] = room(3, {}, ["bomba"]); g.start(); g.answer(A, { join: true }, "pl");
  adv(g, 22, ["B"]); adv(g, BOMB_LEAVE_GRACE + 1, ["B"]);
  check(g.r.phase === "reveal" && g.r.task.aborted === "players", "w trakcie dołączania zostało mniej niż trzech graczy: runda przerwana");
  [g, [A, B, C]] = room(3, { bomb_fuse: "long" }, ["bomba"]); g.start(); g.answer(B, { join: true }, "pl"); g.answer(C, { join: true }, "pl");
  adv(g, 22, ["B"]); adv(g, 5);
  check(g.r.phase === "round" && g.r.task.gone_since === null && !g.r.task.aborted, "gracz wrócił w czasie karencji: runda trwa");
}

console.log("Bomba: wymaga co najmniej trzech graczy");
{
  let [g, [A, B]] = room(2, {}, ["bomba"]);
  const av = st(g, A).avail.bomba;
  check(!av.ok && av.reason === "players" && av.need === 3 && av.have === 2, "z dwójką Bomba niedostępna, komunikat o graczach");
  check(!st(g, A).modes.includes("bomba"), "Bomba nie jest zaznaczona przy dwóch graczach");
  g.configure(["bomba", "kadry"]);
  check(eq(st(g, A).modes, ["kadry"]), "nie da się wybrać Bomby w dwie osoby");
  g.configure(["bomba"]);
  check(!st(g, A).modes.includes("bomba"), "samej Bomby też nie");
  g.configure(null, 30); g.start();
  check(g.r.plan.every(t => t.mode !== "bomba"), "start w dwie osoby nigdy nie losuje Bomby");
  const r = newRoom("TEST", { pack: clone(FX.pack), avail: FX.avail }, 10);
  g = new Game(r, clone(FX.movies));
  g.addPlayer("A"); g.addPlayer("B"); g.configure(["bomba"]); r.modes = ["bomba"];
  let err = null; try { g.start(); } catch (e) { err = e; }
  check(err && err.key === "Bomba potrzebuje co najmniej 3 graczy", "sama Bomba w dwie osoby: start odrzucony");
  const C3 = g.addPlayer("C");
  check(st(g, g.r.players[r.host]).avail.bomba.ok && eq(st(g, g.r.players[r.host]).modes, ["bomba"]), "trzeci gracz odblokowuje Bombę");
  g.start();
  check(g.r.task.mode === "bomba", "z trzema graczami Bomba startuje");
}
console.log("Bomba: dostępność i kategorie");
{
  const pk = clone(FX.pack); pk.bombs = [];
  const av = availability(pk, FX.movies);
  check(!av.bomba.ok && av.hotbuzz.ok, "Bomba wymaga kategorii, Hot buzz 5 filmów z muzyką");
  const ms = clone(FX.movies); ms.slice(4).forEach(m => { m.music = false; });
  check(!availability(FX.pack, ms).hotbuzz.ok, "mniej niż 5 filmów z muzyką: niedostępny");
  const mg = mergePackData([{ pack: FX.pack, movies: FX.movies }, { pack: { id: 2, name: "B", bombs: [{ id: 7, prompt_pl: "x", prompt_en: "x", answers: [] }] }, movies: [] }]);
  check(mg.pack.bombs.length === FX.pack.bombs.length + 1, "Custom łączy kategorie Bomby");
}


console.log("Zdjęcia aktorów przy pytaniu");
const CAT = [
  {id:1,name:"Tom Hanks"},{id:2,name:"Samuel L. Jackson"},{id:3,name:"Meg Ryan"},
  {id:4,name:"Pedro Almodóvar"},{id:5,name:"John Carpenter"},{id:6,name:"Brad Pitt"},
  {id:7,name:"Angelina Jolie"},{id:8,name:"Robert De Niro"},{id:9,name:"Michael Jackson"},{id:10,name:"Cher"},
];
const actorIds = (pl, en="") => matchActorPhotos(pl, en, CAT).map(a => a.id);
check(eq(actorIds("Filmy z Tomem Hanksem"), [1]), "odmiana: z Tomem Hanksem");
check(eq(actorIds("Name films with Samuel L. Jackson"), [2]), "EN: Samuel L. Jackson");
check(eq(actorIds("Filmy z Tomem Hanksem i Meg Ryan"), [1, 3]), "dwóch aktorów");
check(eq(actorIds("Filmy Almodóvara"), [4]), "samo nazwisko, jednoznaczne");
check(eq(actorIds("filmy Jacksona"), []) && eq(actorIds("Horrory z duchami", "Horror films with ghosts"), []), "wieloznaczne / bez aktora");
check(questionFaces({prompt_pl:"Filmy z Tomem Hanksem", actors:[]}, CAT).length === 0, "pusta lista wyłącza wykrywanie");
check(questionFaces({prompt_pl:"Horrory z duchami", actors:[1]}, CAT)[0].photo === "/actor/1.jpg", "jawny wybór");
{
  const [g, [A, B]] = room(3, {}, ["bomba"]);
  g.actors = CAT;
  g.r.pack.bombs = [{id:99, prompt_pl:"Filmy z Tomem Hanksem", prompt_en:"Name films with Tom Hanks", answers:[], actors:null}];
  g.start();
  const faces = st(g, B).faces;
  check(faces && faces.length === 1 && faces[0].id === 1, "stan rundy ma zdjęcie aktora");
}

console.log("Bomba: Podaj bombę zatrzymuje lont na serwerze");
{
  let [g, [A, B, C]] = room(3, { bomb_fuse: "short" }, ["bomba"]);
  g.start(); g.answer(B, { join: true }, "pl"); g.answer(C, { join: true }, "pl");
  const left0 = g.r.task.fuse_end - T;
  adv(g, 3);
  const h = g.r.task.holder, P = id => g.r.players[id];
  check(g.answer(P(h), { pass: true }, "pl").ok && g.r.task.sub === "check", "trzymający pauzuje lont");
  const sB = st(g, B), raw = JSON.stringify(sB);
  check(sB.paused && st(g, A).can_verdict && sB.holder_name === P(h).name, "pauza widoczna dla wszystkich, pytanie u sędziego");
  check(!/"fuse_left"|"heat_left"|"fuse_end"|"heat_at"|"lit_at"|"fuse":/.test(raw), "pozostały czas lontu nie wycieka");
  adv(g, 40);
  check(g.r.phase === "round" && g.r.task.sub === "check" && !g.r.task.exploded, "zatrzymany lont nie wybucha mimo upływu czasu");
  check(!g.answer(P(h), { pass: true }, "pl").ok, "w pauzie nie da się podać drugi raz");
  check(g.answer(A, { verdict: false }, "pl").ok && g.r.task.sub === "live" && g.r.task.holder === h, "werdykt wznawia lont");
  const rem = g.r.task.fuse_end - T;
  check(Math.abs(rem - (left0 - 3)) < 0.05, "wznawia z tym samym ukrytym pozostałym czasem");
  check(st(g, A).last === "bad", "po Nie stan zawiera błąd do mignięcia");
  adv(g, rem + 0.1);
  check(g.r.phase === "reveal" && g.r.task.exploded && g.r.task.loser === h, "po wznowieniu lont wybucha u tego samego gracza");
  [g, [A, B, C]] = room(3, { bomb_fuse: "short" }, ["bomba"]); g.start(); g.answer(B, { join: true }, "pl"); g.answer(C, { join: true }, "pl");
  adv(g, 10); const h2 = g.r.task.holder;
  adv(g, 100);
  check(g.r.task.exploded && !g.answer(g.r.players[h2], { pass: true }, "pl").ok, "po wybuchu Podaj bombę nie działa");
  check(!("bomb_check" in normSettings({})), "ustawienie Sprawdzam usunięte");
}

console.log("Punkty: Zoom i Plakat do 500, Hot buzz stałe 500");
for (const mode of ["zoom", "plakat"]) {
  let [g, [A, B]] = room(2, { time: 20 }, [mode]); g.start();
  const tp = el => g.titlePoints(g.r.task, el)[0];
  check(g.r.task.dur === 20 && tp(0) === 500, `${mode}: start 500`);
  check(tp(10) === Math.trunc(500 * 0.65), `${mode}: w połowie 325`);
  check(tp(20) === 150 && tp(99) === 150, `${mode}: koniec rundy 150`);
  g.award(A, 0); check(A.got.points === 600 && A.score === 600, `${mode}: pierwszy +100, razem 600`);
  g.award(B, 20); check(B.got.points === 150, `${mode}: kolejny bez premii: 150`);
  [g, [A]] = room(1, { time: -1 }, [mode]); g.start();
  check(g.titlePoints(g.r.task, 5)[0] === 500, `${mode}: bez limitu czasu 500`);
}
{
  let [g, [A]] = room(1, { time: 20 }, ["kadry"]); g.start();
  check(g.titlePoints(g.r.task, 0)[0] === 1000 && eq(STAGE_POINTS, [1000, 600, 300]), "kadry bez zmian (1000/600/300)");
  [g, [A]] = room(1, { time: 20 }, ["aktorzy"]); g.start();
  check(g.titlePoints(g.r.task, 0)[0] === 1000, "aktorzy bez zmian");
}

console.log("Hot buzz: muzyka, buzzer, blokada po pudle");
{
  let [g, [A, B, C]] = room(3, { buzz_answer: 8 }, ["hotbuzz"]);
  g.start();
  let t = g.r.task;
  check(t.movie.music && t.clip === `/music/${t.movie.id}.mp3` && t.sub === "ready", "runda z klipem, czeka na start");
  check(g.answer(B, { ready: true }, "pl").ok && st(g, A).ready.includes(B.id), "gotowość gracza");
  check(!g.answer(B, { start: true }, "pl").ok, "tylko gospodarz startuje");
  g.answer(A, { start: true }, "pl");
  check(st(g, B).playing && st(g, B).music_pos < 0, "start z wyprzedzeniem");
  check(!g.answer(B, { buzz: true }, "pl").ok, "buzzer przed muzyką nie działa");
  adv(g, 5);
  check(Math.abs(st(g, B).music_pos - 4) < 0.01, "pozycja liczona przez serwer");
  check(g.answer(B, { buzz: true }, "pl").ok && g.r.task.sub === "answer", "pierwszy buzzer");
  check(!g.answer(C, { buzz: true }, "pl").ok, "drugi w tym czasie nie działa");
  check(g.nextWake() === g.r.task.answer_end, "alarm DO na koniec czasu odpowiedzi");
  const s = st(g, C);
  check(!s.playing && s.buzzer_name === "B" && s.answer_left === 8, "muzyka pauzuje, 8 s na wpisanie");
  check(!g.answer(C, { text: "Movie 1" }, "pl").ok, "wpisuje tylko ten, kto wcisnął");
  check(g.answer(B, { text: "zupełnie nie to" }, "pl").correct === false && g.r.task.locked.includes(B.id) && g.r.task.sub === "play", "pudło: blokada, muzyka dalej");
  check(!g.answer(B, { buzz: true }, "pl").ok, "zablokowany nie wciska");
  adv(g, 2);
  check(g.answer(C, { buzz: true }, "pl").ok, "inni mogą wcisnąć");
  adv(g, 9);
  check(g.r.task.locked.includes(C.id) && g.r.task.sub === "play", "brak odpowiedzi = pudło");
  adv(g, 1);
  const pos = g.buzzPos();
  g.answer(A, { buzz: true }, "pl");
  const res = g.answer(A, { text: g.r.task.movie.pl_title }, "pl");
  const want = 500;
  check(res.correct && res.points === want * g.mult(), "dobry tytuł: stałe 500 bez względu na moment buzzera");
  check(g.r.phase === "reveal" && A.history.at(-1) === want * g.mult() && B.history.at(-1) === 0, "punkty tylko dla zgadującego");
  const an = st(g, B).answer;
  check(an.winner_name === "A" && an.title && an.tries.length === 3, "odsłona: tytuł, zwycięzca, próby");
  [g, [A, B]] = room(2, {}, ["hotbuzz"]); g.start(); g.answer(A, { start: true }, "pl");
  adv(g, 2); g.answer(A, { buzz: true }, "pl"); g.answer(A, { text: "nope" }, "pl");
  adv(g, 1); g.answer(B, { buzz: true }, "pl"); g.answer(B, { text: "nope" }, "pl");
  check(g.r.phase === "reveal" && !g.r.task.winner, "wszyscy zablokowani: koniec bez punktów");
  [g, [A, B]] = room(2, {}, ["hotbuzz"]); g.start(); g.answer(A, { start: true }, "pl");
  check(Math.abs(g.nextWake() - (g.r.task.play_start + g.r.task.clip_len)) < 1e-6, "alarm DO na koniec klipu");
  adv(g, 30);
  check(g.r.phase === "reveal" && st(g, A).untimed, "koniec klipu: koniec rundy");
  check(normSettings({ buzz_answer: 99 }).buzz_answer === 20 && normSettings({ bomb_fuse: "x" }).bomb_fuse === "normal", "zakresy ustawień");
}
console.log("odpowiedzi: duplikat i spóźnienie bez fałszywego błędu");
{
  let [g, [A, B]] = room(2, {}, ["kadry"]); g.start(); const t = g.r.task;
  const title = t.movie.title;
  const r1 = g.answer(A, { text: title }, "en"), sc = A.score;
  const r2 = g.answer(A, { text: title }, "en");
  check(r1.correct && r1.points > 0 && sc > 0, "kadry: pierwsza odpowiedź przyjęta z punktami");
  check(r2.ok === true && r2.correct === true && r2.already === true && A.score === sc, "kadry: drugie wysłanie: ok + already, bez drugich punktów i bez błędu");
  check(g.answer(B, { text: "zzzz nie ma takiego" }, "en").correct === false, "kadry: zła odpowiedź to nadal correct=false");
  g.next();
  const late = g.answer(B, { text: title }, "en");
  check(late.ok === false && late.reason === "late", "po końcu rundy odpowiedź dostaje reason=late");

  [g, [A, B]] = room(2, {}, ["rok"]); g.start();
  const y = g.r.task.movie.year;
  check(g.answer(A, { year: y }, "pl").ok === true && A.ans === y, "rok: odpowiedź przyjęta");
  const dd = g.answer(A, { year: y + 3 }, "pl");
  check(dd.ok === true && dd.already === true && A.ans === y, "rok: drugie wysłanie to ok + already, wartość bez zmian");

  [g, [A, B]] = room(2, { lic_answer: 30 }, ["licytacja"]);
  g.r.pack.questions = [{ id: 99, prompt_pl: "Filmy", prompt_en: "Films", answers: ANS }];
  g.start();
  g.r.task.order = [A.id, B.id]; g.r.task.turn = 0;
  g.answer(A, { bid: 2 }, "pl"); g.answer(B, { pass: true }, "pl");
  const pre = g.answer(A, { text: "Lśnienie" }, "pl");
  check(pre.ok === false && pre.reason === "late", "licytacja: wpis przed timerem dostaje reason");
  g.answer(B, { start_timer: true }, "pl");
  const nb = g.answer(B, { text: "Lśnienie" }, "pl");
  check(nb.ok === false && nb.reason === "late", "licytacja: wpis od nie-licytującego dostaje reason");
}

console.log("licytacja: punkty dostaje tylko odpowiadający");
{
  let [g, [A, B, C]] = room(3, { lic_answer: 30 }, ["licytacja"]);
  g.r.pack.questions = [{ id: 99, prompt_pl: "Filmy", prompt_en: "Films", answers: ANS }];
  g.start(); let t = g.r.task;
  t.order = [A.id, B.id, C.id]; t.turn = 0;
  g.answer(A, { bid: 2 }, "pl"); g.answer(B, { pass: true }, "pl"); g.answer(C, { pass: true }, "pl");
  g.answer(B, { start_timer: true }, "pl");
  g.answer(A, { text: "Lśnienie" }, "pl"); g.answer(A, { text: "Zielona mila" }, "pl");
  adv(g, LIC_DONE_DELAY + 1);
  check(g.r.phase === "reveal" && t.success, "sukces z listy");
  check(eq([A.score, B.score, C.score], [400, 0, 0]), `sukces: tylko odpowiadający 200 x deklaracja, reszta 0 (${A.score}, ${B.score}, ${C.score})`);

  [g, [A, B, C]] = room(3, { lic_answer: 30 }, ["licytacja"]);
  g.r.pack.questions = [{ id: 99, prompt_pl: "Filmy", prompt_en: "Films", answers: ANS }];
  g.start(); t = g.r.task;
  t.order = [A.id, B.id, C.id]; t.turn = 0;
  g.answer(A, { bid: 3 }, "pl"); g.answer(B, { pass: true }, "pl"); g.answer(C, { pass: true }, "pl");
  g.answer(B, { start_timer: true }, "pl");
  g.answer(A, { text: "Lśnienie" }, "pl");
  adv(g, 31);
  g.answer(B, { verdict: false }, "pl"); g.answer(C, { verdict: false }, "pl");
  check(g.r.phase === "reveal" && !t.success, "porażka po czasie (1 z 3 odpowiedzi)");
  check(eq([A.score, B.score, C.score], [0, 0, 0]) && [A, B, C].every(p => p.history.at(-1) === 0), "porażka: nikt nie dostaje punktów");
}

console.log("Topmaker: lista zadań");
check(tk.length >= 80 && new Set(tk.map(x => x.id)).size === tk.length, `zadań: ${tk.length}, identyfikatory unikalne`);
check(tk.every(x => x.pl && x.en && x.cat), "każde zadanie ma tekst PL i EN oraz kategorię");
check(eq(tk.filter(x => x.cat === "year").map(x => +x.id.split("-")[1]).sort(), Array.from({ length: 27 }, (_, i) => 2000 + i)), "27 zadań: każdy rok 2000-2026");
{
  const py = spawnSync("python3", ["-c", "import json,topmaker_tasks as t;print(json.dumps(t.TASKS))"], { cwd: new URL("../../", import.meta.url).pathname, encoding: "utf8" });
  if (py.status === 0) check(eq(JSON.parse(py.stdout), tk), "lista zadań w JS = lista w Pythonie (topmaker_tasks.py)");
  else console.log("  (pominięto porównanie z Pythonem: brak python3)");
}

console.log("Topmaker: ustawienia i plan");
const TMPACK = { id: "topmaker", slug: "topmaker", name: "Topmaker", name_en: "Topmaker", color: "#7A4DFF", questions: [], modes_off: "" };
function tmroom(n = 3, settings = {}, rounds = 2) {
  const r = newRoom("TEST", { pack: clone(TMPACK), avail: { topmaker: { ok: true } } }, rounds, "topmaker");
  const g = new Game(r, []);
  const ps = ["A", "B", "C", "D", "E", "F", "G", "H", "I"].slice(0, n).map(x => g.addPlayer(x));
  g.configure(null, null, settings);
  return [g, ps];
}
{
  let d = normSettings({ tm_time: 5, tm_n: 1 });
  check(d.tm_time === 60 && d.tm_n === 3, "czas topki min. 60 s, miejsc min. 3");
  d = normSettings({ tm_time: 99999, tm_n: 99 });
  check(d.tm_time === 1800 && d.tm_n === 10, "czas topki max. 1800 s, miejsc max. 10");
  check(normSettings({ tm_time: -1 }).tm_time === -1 && normSettings({ tm_time: "off" }).tm_time === -1, "bez limitu czasu");
  let [g, [A, B, C]] = tmroom(3, { tm_n: 4 }, 3);
  check(eq(g.r.modes, ["topmaker"]), "gra osobna: jeden tryb, bez trybów pakietu");
  g.start();
  const ids = g.r.plan.map(x => x.task.id);
  check(g.r.plan.length === 3 && new Set(ids).size === 3 && g.r.plan.every(x => x.mode === "topmaker"), "3 rundy, różne zadania");
  check(g.r.plan[0].dur === 300 && g.r.plan[0].n === 4, "5 minut i 4 pola");
  let s = st(g, A);
  check(s.mode === "topmaker" && s.sub === "write" && s.n === 4 && s.duration === 300 && !s.untimed, "stan: pisanie z zegarem");
  check(s.task.text === g.r.plan[0].task.pl && g.state(A, "en").task.text === g.r.plan[0].task.en, "zadanie po polsku i angielsku");
  check(s.can_change && !st(g, B).can_change, "zmiana zadania tylko dla gospodarza");
  const [g2] = tmroom(2, { tm_time: -1 }); g2.start();
  check(g2.r.plan[0].dur === null && st(g2, g2.r.players[g2.r.host]).untimed, "bez limitu: gospodarz kończy pisanie");
}

console.log("Topmaker: szkic, wysyłanie, zmiana zadania");
{
  const [g, [A, B, C]] = tmroom(3, { tm_n: 5 });
  g.start(); const t = g.r.task;
  const v0 = g.r.version;
  check(eq(g.answer(A, { draft: ["  Heat ", "", "Se7en", "x".repeat(200)] }, "pl"), { ok: true }), "szkic zapisany");
  check(g.r.version === v0, "szkic nie podbija wersji (nic nie jest rozsyłane)");
  check(eq(st(g, A).mine.draft, ["Heat", "", "Se7en", "x".repeat(TM_ITEM_LEN), ""]), "szkic przycięty i uzupełniony do 5 pól (puste miejsca zostają)");
  check(eq(st(g, B).mine.draft, ["", "", "", "", ""]), "cudzego szkicu nie widać");
  check(g.answer(A, { submit: ["", "  "] }, "pl").reason === "empty", "pusta topka nie przechodzi");
  check(g.answer(A, { submit: ["Heat", "se7en", "Heat", "The Heat", "Alien", "Aliens", "Sześć"] }, "pl").ok, "wysłanie topki");
  check(eq(t.tops[A.id], ["Heat", "se7en", "Alien", "Aliens", "Sześć"]), "powtórki odpadają, max 5 wpisów, kolejność zachowana");
  const s = st(g, B);
  check(eq(s.submitted, ["A"]) && s.players.find(p => p.id === A.id).done, "widać kto już wysłał");
  check(st(g, A).mine.submitted && st(g, A).mine.top[0] === "Heat", "autor widzi swoją wysłaną topkę");
  g.answer(A, { draft: ["zmiana"] }, "pl");
  check(t.tops[A.id][0] === "Heat", "szkic po wysłaniu nic nie zmienia");
  check(!st(g, g.r.players[g.r.host]).can_change && eq(g.answer(A, { reroll: true }, "pl"), { ok: false }), "po wysłaniu pierwszej topki zadania nie da się zmienić");
  g.answer(A, { edit: true }, "pl");
  check(!(A.id in t.tops) && st(g, A).mine.draft[0] === "Heat", "popraw: topka wraca do szkicu");
  let thrown = false;
  try { g.answer(B, { reroll: true }, "pl"); } catch (e) { thrown = e instanceof GameError && e.code === 403; }
  check(thrown, "gracz nie zmienia zadania");
  const old = t.task.id; T += 20;
  check(g.answer(A, { reroll: true }, "pl").ok && t.task.id !== old && g.r.t0 === T && eq(t.drafts, {}), "losowanie innego zadania: nowe zadanie, czas od nowa, szkice czyste");
  check(g.answer(A, { pick: "year-2020" }, "pl").ok && t.task.id === "year-2020", "wybór z listy");
  check(eq(g.answer(A, { pick: "nie-ma" }, "pl"), { ok: false }) && t.task.id === "year-2020", "nieznane zadanie ignorowane");
  check(g.answer(A, { custom: "  Najlepsze   filmy o psach " }, "pl").ok && t.task.pl === "Najlepsze filmy o psach", "własne zadanie");
}

console.log("Topmaker: koniec pisania, ocenianie, wyniki");
{
  let [g, [A, B, C]] = tmroom(3, { tm_time: 180, tm_n: 5, final_x: 2 }, 2);
  g.start(); let t = g.r.task;
  g.answer(A, { submit: ["Heat", "Se7en"] }, "pl");
  g.answer(B, { draft: ["Alien", "Aliens", ""] }, "pl");
  adv(g, 100, ["C"]);
  check(st(g, A).sub === "write", "przed końcem czasu nadal pisanie");
  adv(g, 90);
  let s = st(g, A);
  check(s.sub === "rate" && s.untimed, "po czasie ocenianie, bez zegara");
  check(eq(Object.keys(t.tops).sort(), [A.id, B.id].sort()) && eq(t.tops[B.id], ["Alien", "Aliens"]), "szkic gracza, który nie kliknął gotowe, staje się topką; pusty gracz bez topki");
  check(eq([...t.order].sort(), [A.id, B.id].sort()), "do oceny tylko dwie topki");
  check(s.tops.every(x => eq(Object.keys(x).sort(), ["idx", "items", "mine", "stars"])) && s.tops.filter(x => x.mine).length === 1, "topki anonimowe, jedna oznaczona jako moja");
  const mineIdx = s.tops.find(x => x.mine).idx;
  check(eq(g.answer(A, { rate: { idx: mineIdx, stars: 5 } }, "pl"), { ok: false }), "własnej topki nie oceniasz");
  let bad = 0;
  for (const rate of [{ idx: 0, stars: 9 }, { idx: 7, stars: 3 }]) { try { g.answer(A, { rate }, "pl"); } catch (e) { if (e instanceof GameError) bad++; } }
  check(bad === 2, "gwiazdki 1-5 i poprawny indeks");
  check(g.answer(A, { submit: ["spóźnione"] }, "pl").reason === "late", "wysłanie po końcu pisania: reason late");
  const idx = pid => t.order.indexOf(pid);
  check(st(g, C).my_done === false && st(g, C).players.find(p => p.id === C.id).done === false, "C musi ocenić dwie cudze topki");
  g.answer(A, { rate: { idx: idx(B.id), stars: 2 } }, "pl");
  check(st(g, A).my_done, "A ocenił jedyną cudzą topkę");
  g.answer(B, { rate: { idx: idx(A.id), stars: 5 } }, "pl");
  g.answer(C, { rate: { idx: idx(A.id), stars: 4 } }, "pl");
  check(g.r.phase === "round", "ocenianie trwa, dopóki C nie oceni obu");
  g.answer(C, { rate: { idx: idx(B.id), stars: 3 } }, "pl");
  check(g.r.phase === "reveal", "wszyscy ocenili: koniec rundy");
  const a = st(g, A).answer;
  const ra = a.tops.find(x => x.name === "A"), rb = a.tops.find(x => x.name === "B");
  check(eq([ra.sum, ra.votes, ra.avg, ra.winner], [9, 2, 4.5, true]), "A: 5+4 = 9, średnia 4.5, wygrywa");
  check(eq([rb.sum, rb.votes, rb.avg, rb.winner], [5, 2, 2.5, false]), "B: 2+3 = 5, średnia 2.5");
  check(eq(a.winners, ["A"]) && a.tops[0].name === "A", "zwycięzca na pierwszym miejscu");
  check(ra.points === 750 && rb.points === 250, "punkty: średnia x 100, +300 dla zwycięzcy");
  check(eq([A, B, C].map(p => p.score), [750, 250, 0]) && eq([A, B, C].map(p => p.history.at(-1)), [750, 250, 0]), "punkty trafiają na konta");
  check(eq(ra.stars.map(x => x.join(":")).sort(), ["B:5", "C:4"]), "w wynikach widać, kto ile dał");
  check(g.revealManual(), "wyniki czekają na gospodarza");
  adv(g, 500);
  check(g.r.phase === "reveal", "bez automatycznego przejścia");
  g.next();
  check(g.r.phase === "round" && g.r.round === 1 && g.r.task.sub === "write" && eq(g.r.task.tops, {}), "dalej: nowa runda z nowym zadaniem");
  g.answer(A, { submit: ["Heat"] }, "pl"); g.answer(B, { submit: ["Alien"] }, "pl"); g.answer(C, { submit: ["Tenet"] }, "pl");
  check(g.r.task.sub === "rate", "wszyscy wysłali: od razu ocenianie");
  for (const p of [A, B, C]) for (const x of st(g, p).tops) if (!x.mine) g.answer(p, { rate: { idx: x.idx, stars: 4 } }, "pl");
  check(g.r.phase === "reveal" && eq([A, B, C].map(p => p.history.at(-1)), [1400, 1400, 1400]), "remis: wszyscy wygrywają, finał x2");
  g.next();
  check(g.r.phase === "final" && A.score === 750 + 1400, "po ostatniej rundzie wyniki końcowe");
}

console.log("Topmaker: gospodarz kończy, zaokrąglanie, gracz offline, jeden gracz");
{
  let [g, [A, B, C]] = tmroom(3, { tm_time: -1 });
  g.start(); let t = g.r.task;
  g.answer(A, { submit: ["Heat"] }, "pl");
  adv(g, 9999, ["B", "C"]);
  check(g.r.task.sub === "write", "bez limitu i nie wszyscy wysłali: pisanie czeka (offline nie liczy się jako gotowy)");
  g.answer(B, { submit: ["Alien"] }, "pl");
  g.advance(g.r.players[g.r.host]);
  check(t.sub === "rate", "gospodarz przechodzi do oceniania");
  g.answer(A, { rate: { idx: t.order.indexOf(B.id), stars: 5 } }, "pl");
  g.next();
  check(g.r.phase === "reveal", "gospodarz kończy ocenianie przed czasem");
  let rb = st(g, A).answer.tops.find(x => x.name === "B");
  check(eq([rb.votes, rb.avg, rb.winner], [1, 5, true]), "liczą się tylko oddane głosy");

  let ps9;
  [g, ps9] = tmroom(9);
  g.start();
  g.answer(ps9[0], { submit: ["Heat"] }, "pl");
  g.next();
  ps9.slice(1).forEach((p, i) => g.answer(p, { rate: { idx: 0, stars: i === 0 ? 2 : 1 } }, "pl"));
  const r1 = st(g, ps9[0]).answer.tops[0];
  check(eq([r1.sum, r1.votes, r1.avg, r1.points], [9, 8, 1.13, 113 + 300]), "9/8 = 1.125 zaokrąglone w górę do 1.13 (113 pkt, tak samo jak w Pythonie)");

  [g, [A]] = tmroom(1);
  g.start();
  g.answer(A, { submit: ["Heat"] }, "pl");
  check(g.r.phase === "reveal" && A.score === 0, "jeden gracz: nie ma kogo oceniać, od razu wyniki (0 pkt)");

  [g, [A, B]] = tmroom(2);
  g.start();
  g.next();
  check(g.r.phase === "reveal" && eq(st(g, A).answer.tops, []), "nikt nic nie wpisał: runda bez topek");

  [g, [A, B, C]] = tmroom(3);
  g.start(); t = g.r.task;
  g.answer(A, { submit: ["Heat"] }, "pl"); g.answer(B, { submit: ["Alien"] }, "pl"); g.answer(C, { submit: ["Tenet"] }, "pl");
  g.answer(A, { rate: { idx: t.order.indexOf(B.id), stars: 5 } }, "pl");
  g.answer(C, { rate: { idx: t.order.indexOf(B.id), stars: 1 } }, "pl");
  delete g.r.players[C.id];
  g.next();
  rb = st(g, A).answer.tops.find(x => x.name === "B");
  check(eq([rb.votes, rb.sum], [1, 5]), "głosy gracza, który wyszedł, nie liczą się");
}

console.log("remake: różne zapisy tego samego tytułu, Top i kolejność");
check(eq(remakeTags([
  { id: 1, title: "The Texas Chain Saw Massacre", pl_title: "Teksańska masakra piłą mechaniczną", year: 1974 },
  { id: 2, title: "The Texas Chainsaw Massacre", pl_title: "", year: 2003 },
  { id: 3, title: "Alien", pl_title: "Obcy", year: 1979 },
]), { 1: "starszy", 2: "nowszy" }), "Teksańska masakra 1974/2003: starszy/nowszy mimo innej pisowni oryginału");
check(eq(remakeTags([{ id: 1, title: "Pet Sematary", year: 1989 }, { id: 2, title: "Pet Semetary", year: 2019 }]), { 1: "starszy", 2: "nowszy" }), "pisownia różniąca się o jedną literę też się paruje");
check(eq(remakeTags([
  { id: 1, title: "Halloween", year: 1978 }, { id: 2, title: "Halloween II", year: 1981 },
  { id: 3, title: "Scream", year: 1996 }, { id: 4, title: "Scream 2", year: 1997 },
  { id: 5, title: "Ghostbusters", year: 1984 }, { id: 6, title: "Ghostbusters Afterlife", year: 2021 },
]), {}), "kontynuacje (dopisek na końcu) to nie remake");
{
  let g, A;
  [g, [A]] = room(1, {}, ["top"]);
  g.start();
  const blank = { aliases: [], frames: [], poster: null, cast: [], quotes: [] };
  g.r.task.items = [
    { ...blank, id: 21, title: "The Fly", pl_title: "Mucha", year: 1958 },
    { ...blank, id: 22, title: "Jaws", pl_title: "Szczęki", year: 1975 },
    { ...blank, id: 23, title: "The Fly", pl_title: "Mucha", year: 1986 },
    { ...blank, id: 24, title: "Alien", pl_title: "Obcy", year: 1979 },
    { ...blank, id: 25, title: "Heat", pl_title: "Gorączka", year: 1995 },
  ];
  const byt = Object.fromEntries(st(g, A).items.map(m => [m.id, m]));
  check(byt[21].remake === "starszy" && byt[23].remake === "nowszy" && !byt[22].remake, "Top: remake'i też mają starszy/nowszy");
  g.endRound();
  const byr = Object.fromEntries(st(g, A).answer.items.map(m => [m.id, m]));
  check(byr[21].remake === "starszy" && byr[23].remake === "nowszy", "Top, wyniki: starszy/nowszy");
}

console.log("licytacja: odpowiadający wpisuje albo mówi na głos");
check(normSettings({}).lic_input === "type" && normSettings({ lic_input: "x" }).lic_input === "type" && normSettings({ lic_input: "voice" }).lic_input === "voice", "ustawienie lic_input: domyślnie wpisuje");
{
  const licReady = settings => {
    const [g, [A, B, C]] = room(3, { lic_bid: 10, lic_answer: 30, ...settings }, ["licytacja"]);
    g.start(); const t = g.r.task;
    t.order = [A.id, B.id, C.id];
    g.answer(A, { bid: 2 }, "pl"); g.answer(B, { pass: true }, "pl"); g.answer(C, { pass: true }, "pl");
    g.answer(B, { start_timer: true }, "pl");
    return [g, [A, B, C]];
  };
  let [g, [A, B, C]] = licReady({});
  let sa = st(g, A);
  check(sa.sub === "timed" && sa.can_type && sa.input_mode === "type" && ![A, B, C].some(p => st(g, p).can_count) && sa.answers == null, "domyślnie: odpowiadający wpisuje, nikt nie dostaje listy do odhaczania");
  [g, [A, B, C]] = licReady({ lic_input: "voice" });
  sa = st(g, A); const sb = st(g, B), sc = st(g, C);
  check(sa.input_mode === "voice" && !sa.can_type && !sa.can_count && sa.answers == null, "na głos: odpowiadający nie wpisuje i nie widzi listy");
  const judges = [sb, sc].filter(x => x.can_count);
  check(judges.length === 1 && judges[0].answers.length === 6 && !judges[0].answers.some(a => a.on), "na głos: sędzia widzi listę odpowiedzi do odhaczania");
  check(!g.answer(A, { text: "Answer 0" }, "pl").ok, "na głos: wpisana odpowiedź jest odrzucona");
  const J = sb.can_count ? B : C;
  check(g.answer(J, { mark: 0 }, "pl").ok && st(g, J).answers[0].on && st(g, A).count === 1, "sędzia odhacza odpowiedź, licznik rośnie");
  check(g.answer(J, { mark: 0 }, "pl").ok && !st(g, J).answers[0].on, "ponowne kliknięcie cofa odhaczenie");
  check(!g.answer(A, { mark: 1 }, "pl").ok, "odpowiadający sam sobie nie odhacza");
  g.answer(J, { mark: 0 }, "pl"); g.answer(J, { mark: 1 }, "pl");
  adv(g, 4);
  check(g.r.phase === "reveal" && g.r.task.success && A.history.at(-1) === 400 && B.history.at(-1) === 0 && C.history.at(-1) === 0, "na głos: deklaracja odhaczona = sukces, 200 x 2 tylko dla odpowiadającego");
  [g, [A, B, C]] = licReady({ lic_input: "voice" });
  adv(g, 31);
  g.answer(B, { verdict: false }, "pl"); g.answer(C, { verdict: false }, "pl");
  check(g.r.phase === "reveal" && !g.r.task.success && Object.values(g.r.players).every(p => p.history.at(-1) === 0), "na głos: werdykt nie = 0 dla wszystkich");
  [g, [A, B, C]] = licReady({ lic_input: "voice" });
  g.answer(B, { verdict: true }, "pl"); g.answer(C, { verdict: true }, "pl");
  check(g.r.phase === "reveal" && g.r.task.success && A.history.at(-1) === 400 && B.history.at(-1) === 0, "na głos: werdykt tak = 200 x deklaracja tylko dla odpowiadającego");
}

console.log(`\nOK: ${OK} sprawdzeń`);
