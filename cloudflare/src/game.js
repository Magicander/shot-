// game.js - port silnika gry z rooms.py (te same zasady i punktacja). Stan to zwykły obiekt JSON,
// więc Durable Object może go zapisać w swoim SQLite i odtworzyć po hibernacji.
import { TOPMAKER_TASKS } from "./topmaker_tasks.js";

export const STAGE_SECONDS = 15;
export const REVEAL_SECONDS = 9;
export const MANUAL_REVEAL = ["top", "kolejnosc", "licytacja", "bomba", "hotbuzz", "topmaker"];   // wyniki tych trybów zawsze czekają na gospodarza
export const STAGE_POINTS = [1000, 600, 300];
export const FIRST_BONUS = 100;
export const MAX_PLAYERS = 16;
export const MAX_ROUNDS = 30;
export const TOP_N = 5;
export const TOP_N_MIN = 3, TOP_N_MAX = 8;
export const TOP_OWN = 45, TOP_GUESS = 45, MOST_TIME = 90;
export const LIC_BID_CAP = 30;
// Topmaker: ułóż topkę do zadania, potem oceń cudze gwiazdkami (gra osobna, jak Filmrun)
export const STANDALONE = ["most", "topmaker"];
export const TM_N = 5, TM_N_MIN = 3, TM_N_MAX = 10, TM_TIME = 300;
export const TM_WIN_BONUS = 300, TM_ITEM_LEN = 60;
export const MODES = ["kadry", "zoom", "licytacja", "rok", "kolejnosc", "plakat", "aktorzy", "top", "bomba", "hotbuzz"];
// Bomba: ukryty, losowy lont (s); Hot buzz: muzyka + buzzer (jak w rooms.py)
export function exampleLabel(a) {
  if (typeof a === "string") return a;
  const al = [...new Set([...(a.aliases || []), ...(a.pl ? [a.pl] : [])].filter(x => x && x !== a.text))];
  return (a.text || "") + (al.length ? ` (${al.join(", ")})` : "");
}
export const BOMB_FUSE = { short: [15, 30], normal: [20, 45], long: [35, 60] };
// BOMB_SURVIVE: drugi gracz z bombą po wybuchu; BOMB_JOIN_SECONDS: czas na Dołącz, potem losowanie brakujących;
// BOMB_LEAVE_GRACE: tyle trwa brak gracza z bombą lub sędziego, zanim runda zostanie przerwana
export const BOMB_SURVIVE = 500, BOMB_ANSWER = 100, BOMB_MIN_PLAYERS = 3, BOMB_JOIN_SECONDS = 15, BOMB_LEAVE_GRACE = 10;
export const BUZZ_MIN_MUSIC = 5, BUZZ_LEAD = 1.0, BUZZ_POINTS = 500, CLIP_DEFAULT = 25;
export const TITLE_MAX = { zoom: 500, plakat: 500 };   // Zoom i Plakat: max punktów, liniowo do 30% (150) pod koniec
export const DURATION = { kadry: 3 * STAGE_SECONDS, zoom: 30, plakat: 30, top: TOP_OWN, rok: 25, kolejnosc: 40 };
export const ACTOR_SECONDS = 6;
export const MAX_ACTORS = 8;
export const BID_SECONDS = 15;
export const ORDER_N = 4;
export function licTotal(q) {
  const n = ((q && q.answers) || []).length;
  return n >= 2 ? n : LIC_BID_CAP;
}

function castView(members) {
  return (members || []).map(c => {
    if (typeof c === "string") return { name: c, photo: null };
    const pid = c.photo_id;
    return { name: c.name || "", photo: pid ? `/actor/${pid}.jpg` : null };
  });
}

export const TITLE_MODES = new Set(["kadry", "zoom", "plakat", "aktorzy"]);
export const VOICE_MODES = new Set([...TITLE_MODES, "licytacja"]);
export const JUDGE_GRACE = 15;
export const LIC_DONE_DELAY = 3;

const toInt = (v, lo, hi, dflt) => {
  const n = Math.trunc(Number(v));
  if (v === null || v === undefined || v === "" || typeof v === "boolean" || !Number.isFinite(n)) return dflt;
  return Math.max(lo, Math.min(n, hi));
};
const isObj = x => x && typeof x === "object" && !Array.isArray(x);

export function timeOpt(v, dflt = 0) {
  if (v === "off" || v === "none" || v === "bez") return -1;
  if (typeof v === "string" && ["off", "none", "bez"].includes(v.trim().toLowerCase())) return -1;
  const n = toInt(v, -1, 120, dflt);
  if (n < 0) return -1;
  if (n === 0) return 0;
  return Math.max(10, n);
}
export function phaseLimit(v, lo, hi, dflt) {
  if (v === "off" || v === "none" || v === "bez") return -1;
  if (typeof v === "string" && ["off", "none", "bez"].includes(v.trim().toLowerCase())) return -1;
  const raw = toInt(v, -9999, 9999, dflt);
  if (raw === -1) return -1;
  return toInt(v, lo, hi, dflt);
}
export function placeMarks(got, right) {
  const g = got || [], r = right || [];
  return g.map((id, i) => (i < r.length && id === r[i]) ? "ok" : "bad");
}

// to samo co norm_settings w rooms.py
export function normSettings(d) {
  d = isObj(d) ? d : {};
  const mt = isObj(d.mode_time) ? d.mode_time : {}, mr = isObj(d.mode_rounds) ? d.mode_rounds : {}, ma = isObj(d.mode_answer) ? d.mode_answer : {};
  const pick = (src, ok, fn) => { const o = {}; for (const k of MODES) if (k in src && ok(k)) o[k] = fn(src[k]); return o; };
  const modeTime = {};
  for (const k of MODES) {
    if (k in mt && k !== "licytacja") {
      const mv = timeOpt(mt[k], 0);
      if (mv !== 0) modeTime[k] = mv;
    }
  }
  return {
    time: timeOpt(d.time, 0),
    mode_time: modeTime,
    order: d.order === "fixed" ? "fixed" : "mix",
    per_mode: !!d.per_mode,
    mode_rounds: pick(mr, () => true, v => toInt(v, 1, 10, 1)),
    answer: d.answer === "voice" ? "voice" : "type",
    mode_answer: pick(ma, k => VOICE_MODES.has(k) && ["type", "voice"].includes(ma[k]), v => v),
    judge: ["rotate", "host", "vote"].includes(d.judge) ? d.judge : "rotate",
    lic_answer: toInt(d.lic_answer, 10, 120, 30),
    lic_bid: toInt(d.lic_bid, 5, 60, 10),
    lic_input: d.lic_input === "voice" ? "voice" : "type",     // Licytacja: odpowiadający wpisuje albo mówi na głos
    hints: d.hints !== false,
    final_x: toInt(d.final_x, 1, 3, 1),
    top_n: toInt(d.top_n, TOP_N_MIN, TOP_N_MAX, TOP_N),
    top_own: phaseLimit(d.top_own, 15, 180, TOP_OWN),
    top_guess: phaseLimit(d.top_guess, 15, 180, TOP_GUESS),
    most_time: toInt(d.most_time, 30, 180, MOST_TIME),
    titles: ["ui", "pl", "en", "both"].includes(d.titles) ? d.titles : "ui",
    bomb_fuse: Object.prototype.hasOwnProperty.call(BOMB_FUSE, d.bomb_fuse) ? d.bomb_fuse : "normal",
    buzz_answer: toInt(d.buzz_answer, 4, 20, 8),
    tm_time: phaseLimit(d.tm_time, 60, 1800, TM_TIME),
    tm_n: toInt(d.tm_n, TM_N_MIN, TM_N_MAX, TM_N),
  };
}

// wpisy topki: bez nadmiarowych spacji, max n; pusty wpis i powtórka odpadają (szkic: keepEmpty zostawia puste pola)
export function tmClean(raw, n, keepEmpty = false) {
  const items = (Array.isArray(raw) ? raw : []).slice(0, 50)
    .map(x => (typeof x === "string" ? x : "").replace(/\s+/g, " ").trim().slice(0, TM_ITEM_LEN));
  if (keepEmpty) { const out = items.slice(0, n); while (out.length < n) out.push(""); return out; }
  const out = [], seen = new Set();
  for (const x of items) {
    const key = normTitle(x);
    if (x && !seen.has(key)) { seen.add(key); out.push(x); }
  }
  return out.slice(0, n);
}

export function topNeed(cfg) {
  if (!cfg) return TOP_N;
  return toInt(cfg.top_n, TOP_N_MIN, TOP_N_MAX, TOP_N);
}

export function topScore(guess, truth) {
  const n = (truth || []).length;
  const pos = new Map((truth || []).map((mid, i) => [mid, i]));
  let s = 0;
  (guess || []).forEach((mid, i) => { if (pos.has(mid)) s += Math.max(0, n - Math.abs(i - pos.get(mid))); });
  return s;
}

export function topAssign(pids, rng = Math.random) {
  const ids = [...pids];
  if (ids.length < 2) return {};
  for (let i = ids.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [ids[i], ids[j]] = [ids[j], ids[i]];
  }
  const out = {};
  for (let i = 0; i < ids.length; i++) out[ids[i]] = ids[(i + 1) % ids.length];
  return out;
}

function movieRichness(m) {
  return (m.frames ? 1 : 0) + (m.poster ? 1 : 0) + ((m.cast || []).length >= 3 ? 1 : 0) + (m.zoom_frame ? 1 : 0);
}

export function mergePackData(datas) {
  if (!datas || !datas.length) throw new GameError(400, "Wybierz przynajmniej jeden pakiet");
  const movies = [], questions = [], bombs = [], seen = new Map(), qseen = new Set();
  const packs = [];
  for (const data of datas) {
    const pack = data.pack || data;
    packs.push(pack);
    for (const m of (data.movies || [])) {
      const key = `${normTitle(m.title)}|${m.year || -1}`;
      const old = seen.get(key);
      if (!old) { seen.set(key, m); movies.push(m); }
      else if (movieRichness(m) > movieRichness(old)) {
        movies[movies.indexOf(old)] = m;
        seen.set(key, m);
      }
    }
    for (const q of (pack.questions || [])) {
      if (!qseen.has(q.id)) { qseen.add(q.id); questions.push(q); }
    }
    for (const q of (pack.bombs || [])) {
      if (!qseen.has(q.id)) { qseen.add(q.id); bombs.push(q); }
    }
  }
  const pack = {
    id: "custom", slug: "custom", name: "Custom", name_en: "Custom",
    description: packs.map(p => p.name).join(" + "),
    description_en: packs.map(p => p.name_en || p.name).join(" + "),
    color: packs[0].color || "#1B1712",
    modes_off: "", questions, bombs, source_ids: packs.map(p => p.id),
  };
  return { pack, movies };
}

export function availability(pack, movies, cfg = null) {
  const off = new Set(String((pack && pack.modes_off) || "").split(",").filter(Boolean));
  const framed = movies.filter(m => m.frames && m.frames.length).length;
  const zoomed = movies.filter(m => m.zoom_frame || (m.frames && m.frames.length)).length;
  const years = new Set(movies.map(m => m.year).filter(Boolean));
  const tn = topNeed(cfg);
  const info = {
    kadry: [framed, 1, "frames"],
    zoom: [zoomed, 1, "frames"],
    licytacja: [(pack.questions || []).length || (movies.length >= 5 ? 1 : 0), 1, "questions"],
    rok: [movies.filter(m => m.year).length, 3, "years"],
    kolejnosc: [years.size, 4, "years"],
    plakat: [movies.filter(m => m.poster).length, 3, "posters"],
    aktorzy: [movies.filter(m => (m.cast || []).length >= 3).length, 3, "cast"],
    top: [movies.length, tn, "movies"],
    bomba: [(pack.bombs || []).length, 1, "bombs"],
    hotbuzz: [movies.filter(m => m.music).length, BUZZ_MIN_MUSIC, "music"],
  };
  const out = {};
  for (const k of MODES) {
    const [have, need, what] = info[k];
    const ok = have >= need && !off.has(k);
    out[k] = { ok, have, need, reason: ok ? null : (off.has(k) ? "disabled" : what) };
  }
  return out;
}

export class GameError extends Error {
  constructor(code, msg) { super(msg); this.code = code; this.key = msg; }
}

const now = () => Date.now() / 1000;
const r1 = x => Math.round(x * 10) / 10;
const r2 = x => Math.round(x * 100) / 100;
const rnd = () => Math.random();
const choice = a => a[Math.floor(rnd() * a.length)];
function sample(a, k) {
  const c = a.slice();
  for (let i = c.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [c[i], c[j]] = [c[j], c[i]]; }
  if (k > c.length) throw new GameError(400, "Sample larger than population");
  return c.slice(0, k);
}
function token(bytes) {
  const b = crypto.getRandomValues(new Uint8Array(bytes));
  return [...b].map(x => x.toString(16).padStart(2, "0")).join("");
}

// ------------------------------------------------------------ dopasowanie odpowiedzi
export function normTitle(s) {
  s = String(s || "").replace(/ł/g, "l").replace(/Ł/g, "L").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
  s = s.replace(/&/g, " and ");
  s = s.replace(/[^a-z0-9]+/g, " ").trim();
  s = s.replace(/^(the|a|an) /, "");
  s = s.replace(/ (19|20)\d\d$/, "");
  return s.replace(/ /g, "");
}



export function foldText(s) {
  s = String(s || "").replace(/ł/g, "l").replace(/Ł/g, "L").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
  s = s.replace(/&/g, " and ");
  return s.replace(/[^a-z0-9]+/g, " ").trim();
}

const ACTOR_ENDINGS = ["owie", "ami", "ach", "ego", "emu", "owi", "iem", "ów", "om", "em", "im", "ym", "ie"];

export function actorStems(word) {
  const w = foldText(word);
  if (!w) return new Set();
  const out = new Set([w]);
  for (const e of ACTOR_ENDINGS) if (w.endsWith(e) && w.length - e.length >= 3) out.add(w.slice(0, -e.length));
  if (w.endsWith("a") && w.length >= 5) out.add(w.slice(0, -1));
  if (w.endsWith("u") && w.length >= 5) out.add(w.slice(0, -1));
  return out;
}

export function parseActors(raw) {
  if (raw == null || raw === "" || raw === "auto") return null;
  let vals = raw;
  if (typeof raw === "string") {
    try { vals = JSON.parse(raw); } catch { return null; }
    if (vals == null || vals === "auto") return null;
  }
  if (!Array.isArray(vals)) return null;
  const out = [], seen = new Set();
  for (const x of vals) {
    const i = parseInt(x, 10);
    if (i > 0 && !seen.has(i)) { seen.add(i); out.push(i); }
    if (out.length >= 3) break;
  }
  return out;
}

function nameParts(name) {
  return foldText(name).split(/\s+/).filter(t => t.length >= 2);
}

export function actorsFromMovies(movies, extra) {
  const by = new Map();
  for (const a of extra || []) if (a && a.id && a.name) by.set(+a.id, { id: +a.id, name: a.name });
  for (const m of movies || []) {
    for (const c of m.cast || []) {
      const i = +c.photo_id;
      if (i && !by.has(i) && (c.name || "").trim()) by.set(i, { id: i, name: String(c.name).trim() });
    }
  }
  return [...by.values()];
}

export function matchActorPhotos(promptPl, promptEn, catalog, limit = 3) {
  catalog = (catalog || []).filter(a => a && a.id && String(a.name || "").trim());
  if (!catalog.length) return [];
  const hay = (foldText(promptPl) + " " + foldText(promptEn)).trim();
  const words = hay.split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const stems = words.map(actorStems);
  const lastHits = new Map();
  const parsed = [];
  for (const a of catalog) {
    const parts = nameParts(a.name);
    if (!parts.length) continue;
    const last = parts[parts.length - 1], firsts = parts.slice(0, -1), lst = actorStems(last);
    parsed.push({ a, firsts, lst });
    for (const st of lst) if (st.length >= 4) lastHits.set(st, (lastHits.get(st) || 0) + 1);
  }
  const uniqueLast = (lst, mononym) => {
    const need = mononym ? 4 : 5;
    for (const st of lst) if (st.length >= need && lastHits.get(st) === 1) return true;
    return false;
  };
  const found = [];
  const seen = new Set();
  for (const { a, firsts, lst } of parsed) {
    const idxs = [];
    stems.forEach((st, i) => { if ([...st].some(x => lst.has(x))) idxs.push(i); });
    if (!idxs.length) continue;
    let close = false;
    if (firsts.length) {
      for (const i of idxs) {
        const window = stems.slice(Math.max(0, i - 3), i);
        for (const f of firsts) {
          const fs = actorStems(f);
          if (window.some(st => [...st].some(x => fs.has(x)))) { close = true; break; }
        }
        if (close) break;
      }
    }
    if (!close && !uniqueLast(lst, !firsts.length)) continue;
    if (seen.has(a.id)) continue;
    seen.add(a.id);
    found.push([Math.min(...idxs), a]);
    if (found.length >= limit * 2) break;
  }
  found.sort((x, y) => x[0] - y[0]);
  return found.slice(0, limit).map(x => x[1]);
}

export function questionFaces(q, catalog, limit = 3) {
  const by = new Map((catalog || []).filter(a => a && a.id).map(a => [+a.id, a]));
  const explicit = q && "actors" in q ? parseActors(q.actors) : null;
  const ids = explicit != null
    ? explicit
    : matchActorPhotos((q && q.prompt_pl) || "", (q && q.prompt_en) || "", catalog, limit).map(a => a.id);
  const out = [];
  for (const i of ids.slice(0, limit)) {
    const a = by.get(+i);
    if (a) out.push({ id: +a.id, name: a.name || "", photo: `/actor/${+a.id}.jpg` });
  }
  return out;
}

export function remakeClose(a, b) {
  if (a === b) return true;
  if (Math.min(a.length, b.length) < 10 || Math.abs(a.length - b.length) > 1) return false;
  if (a.startsWith(b) || b.startsWith(a) || a.endsWith(b) || b.endsWith(a)) return false;
  return lev(a, b, 1) <= 1;
}

export function remakeTags(items) {
  const rows = Array.isArray(items) ? items : [];
  const n = rows.length;
  const keys = rows.map(m => {
    const ks = new Set();
    const title = normTitle(m && m.title);
    if (title) ks.add(title);
    const pl = normTitle(m && m.pl_title);
    if (pl) ks.add(pl);
    return ks;
  });
  const parent = Array.from({ length: n }, (_, i) => i);
  const find = i => {
    while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; }
    return i;
  };
  const union = (a, b) => {
    const ra = find(a), rb = find(b);
    if (ra !== rb) parent[rb] = ra;
  };
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (!keys[i].size || !keys[j].size) continue;
      let hit = false;
      for (const x of keys[i]) { for (const y of keys[j]) { if (remakeClose(x, y)) { hit = true; break; } } if (hit) break; }
      if (hit) union(i, j);
    }
  }
  const groups = new Map();
  for (let i = 0; i < n; i++) {
    const r = find(i);
    if (!groups.has(r)) groups.set(r, []);
    groups.get(r).push(i);
  }
  const tags = {};
  for (const g of groups.values()) {
    const dated = g.filter(i => rows[i] && rows[i].year != null);
    const years = new Set(dated.map(i => Number(rows[i].year)));
    if (dated.length < 2 || years.size < 2) continue;
    dated.sort((a, b) => Number(rows[a].year) - Number(rows[b].year) || (rows[a].id || 0) - (rows[b].id || 0));
    if (dated.length === 2) {
      tags[rows[dated[0]].id] = "starszy";
      tags[rows[dated[1]].id] = "nowszy";
    } else {
      for (const i of dated) tags[rows[i].id] = String(Number(rows[i].year));
    }
  }
  return tags;
}

export function lev(a, b, cap = 3) {
  if (Math.abs(a.length - b.length) > cap) return cap + 1;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++)
      cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] !== b[j - 1] ? 1 : 0)));
    prev = cur;
  }
  return prev[prev.length - 1];
}

export function distance(guess, title) {
  const g = normTitle(guess), t = normTitle(title);
  if (!g || !t) return null;
  if (g === t) return 0;
  const allowed = t.length < 4 ? 0 : t.length < 9 ? 1 : t.length < 16 ? 2 : 3;
  const d = lev(g, t, allowed);
  return d <= allowed ? d : null;
}

export function names(movie, lang) {
  const out = [movie.title, ...(movie.aliases || [])];
  if (lang === "pl" && movie.pl_title) {
    const pl = movie.pl_title;
    out.push(pl);
    const m = pl.match(/\s+[-\u2013:]\s+|:\s+|\.\s+/);
    const head = (m ? pl.slice(0, m.index) : pl).trim();
    if (head !== pl && normTitle(head).length >= 3) out.push(head);
  }
  return out;
}

export function movieDistance(guess, movie, lang) {
  const ds = names(movie, lang).map(n => distance(guess, n)).filter(d => d !== null);
  return ds.length ? Math.min(...ds) : null;
}

export function fallbackQuestion(movies) {
  return {
    id: 0, prompt_pl: "Ile filmów z tego pakietu wymienisz?", prompt_en: "How many films from this pack can you name?",
    answers: movies.map(m => ({ text: m.title, aliases: (m.pl_title ? [m.pl_title] : []).concat(m.aliases || []), pl: m.pl_title })),
  };
}

export function answerNames(a) {
  // EN, PL, aliasy i człon główny tytułu. Język UI nie zawęża — live i finisz używają tej samej listy.
  const out = [], seen = new Set();
  const add = s => {
    s = String(s || "").trim();
    if (!s) return;
    const k = normTitle(s);
    if (!k || seen.has(k)) return;
    seen.add(k); out.push(s);
    const m = s.match(/\s+[-\u2013:]\s+|:\s+|\.\s+/);
    const head = (m ? s.slice(0, m.index) : s).trim();
    const hk = normTitle(head);
    if (head !== s && hk.length >= 3 && !seen.has(hk)) { seen.add(hk); out.push(head); }
  };
  if (a && typeof a === "object") {
    add(a.text);
    for (const x of a.aliases || []) add(x);
    add(a.pl);
  }
  return out;
}

export function answerDistance(guess, a) {
  const ds = answerNames(a).map(n => distance(guess, n)).filter(d => d !== null);
  return ds.length ? Math.min(...ds) : null;
}

export function bestAnswer(guess, answers, idxs) {
  const scored = [];
  for (const i of idxs) { const d = answerDistance(guess, answers[i]); if (d !== null) scored.push([d, i]); }
  if (!scored.length) return null;
  scored.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  if (scored.length > 1 && scored[0][0] === scored[1][0] && scored[0][0] > 0) return null;
  return scored[0][1];
}

// --------------------------------------------------------------------- pokój
// pack = {pack:{...,questions}, movies:[...], avail:{...}} z eksportu (deploy_cloudflare.py)
export function newRoom(code, data, rounds, kind = "pack") {
  if (kind === "filmrun" || kind === "bridge") kind = "most";
  const avail = data.avail || {};
  return {
    code, pack: data.pack, avail, kind,
    modes: STANDALONE.includes(kind) ? [kind] : MODES.filter(k => avail[k] && avail[k].ok),
    rounds: Math.max(1, Math.min(parseInt(rounds || 10, 10) || 10, MAX_ROUNDS)),
    cfg: normSettings({}),
    players: {}, order: [], host: null, phase: "lobby", round: 0, plan: [], task: null, t0: 0, feed: [],
    created: now(), touched: now(), version: 0,
  };
}

const ACTORS_CACHE = new WeakMap();

export class Game {
  // r = stan pokoju, movies = filmy pakietu, online = Set pid z otwartym połączeniem (null = wszyscy)
  constructor(r, movies, online = null) {
    this.r = r; this.movies = movies; this.online = online;
    const extra = (r.pack && r.pack.actors) || r.actors || [];
    // lista aktorów zależy tylko od filmów pakietu: liczymy raz na obiekt filmów, nie przy każdej akcji gracza
    let hit = movies && typeof movies === "object" ? ACTORS_CACHE.get(movies) : null;
    if (!hit || hit.extra !== extra) {
      hit = { extra, list: actorsFromMovies(movies, extra) };
      if (movies && typeof movies === "object") ACTORS_CACHE.set(movies, hit);
    }
    this.actors = hit.list;
    if (!r.cfg) r.cfg = normSettings({});          // pokoje sprzed aktualizacji
  }
  get cfg() { return this.r.cfg; }

  event(kind, name, pts = null) {
    const r = this.r;
    r.feed.push({ t: now(), k: kind, name, pts });
    if (r.feed.length > 12) r.feed.splice(0, r.feed.length - 12);
    r.version++;
  }

  addPlayer(name) {
    const r = this.r;
    name = String(name || "").replace(/\s+/g, " ").trim().slice(0, 18) || "Gracz";
    const taken = new Set(Object.values(r.players).map(p => p.name.toLowerCase()));
    const base = name; let n = 2;
    while (taken.has(name.toLowerCase())) { name = `${base} ${n}`; n++; }
    const pid = "p" + token(4);
    r.players[pid] = { id: pid, name, score: 0, token: token(12), seen: now(), got: null, ans: null, wrong: 0, history: [] };
    if (!r.host) r.host = pid;
    this.event("join", name);
    return r.players[pid];
  }

  removePlayer(pid) {
    const r = this.r, p = r.players[pid];
    if (!p) return;
    delete r.players[pid];
    this.event("leave", p.name);
    if (r.host === pid) r.host = Object.keys(r.players)[0] || null;
  }

  isOnline(p) { return !!p && (this.online ? this.online.has(p.id) : now() - p.seen < 20); }
  active() { return Object.values(this.r.players).filter(p => this.isOnline(p)); }
  onlineIds() { return Object.keys(this.r.players).filter(pid => this.isOnline(this.r.players[pid])); }
  pname(pid) { const p = this.r.players[pid]; return p ? p.name : null; }

  // dostępność trybów z uwzględnieniem liczby graczy: Bomba wymaga trzech (dwóch z bombą i sędziego)
  liveAvail() {
    const r = this.r, av = { ...r.avail };
    if (av.bomba && !STANDALONE.includes(r.kind) && av.bomba.ok) {
      const n = this.onlineIds().length;
      if (n < BOMB_MIN_PLAYERS) av.bomba = { ok: false, have: n, need: BOMB_MIN_PLAYERS, reason: "players" };
    }
    return av;
  }
  effModes() {
    const r = this.r;
    if (STANDALONE.includes(r.kind)) return r.modes.slice();
    const av = this.liveAvail();
    return r.modes.filter(k => av[k] && av[k].ok);
  }

  // --- ustawienia
  configure(modes, rounds, settings) {
    const r = this.r;
    if (!["lobby", "final"].includes(r.phase)) return;
    if (modes != null && Array.isArray(modes)) {
      const live = this.liveAvail();
      const chosen = [...new Set(modes.filter(k => MODES.includes(k) && live[k] && live[k].ok))];
      if (chosen.length) r.modes = chosen;
    }
    if (rounds != null) r.rounds = toInt(rounds, 1, MAX_ROUNDS, r.rounds);
    if (settings != null) {
      r.cfg = normSettings(settings);
      if (!STANDALONE.includes(r.kind)) {
        r.avail = availability(r.pack, this.movies, r.cfg);
        if (r.modes && r.modes.length)
          r.modes = r.modes.filter(k => r.avail[k] && r.avail[k].ok).length
            ? r.modes.filter(k => r.avail[k] && r.avail[k].ok)
            : MODES.filter(k => r.avail[k] && r.avail[k].ok);
      }
    }
    r.version++;
  }

  totalRounds() {
    const c = this.cfg, r = this.r;
    if (c.per_mode) return Math.min(MAX_ROUNDS, this.effModes().reduce((s, k) => s + (c.mode_rounds[k] || 1), 0));
    return r.rounds;
  }

  planModes() {
    const c = this.cfg, ms = this.effModes();
    if (c.per_mode) {
      const seq = [];
      for (const k of ms) for (let i = 0; i < (c.mode_rounds[k] || 1); i++) seq.push(k);
      const s = seq.slice(0, MAX_ROUNDS);
      return c.order === "mix" ? sample(s, s.length) : s;
    }
    const order = c.order === "mix" ? sample(ms, ms.length) : ms;
    return Array.from({ length: this.r.rounds }, (_, i) => order[i % order.length]);
  }

  timing(t) {
    const c = this.cfg, mode = t.mode;
    if (mode === "licytacja") return [c.lic_answer, c.lic_bid];
    if (mode === "topmaker") return [c.tm_time === -1 ? null : c.tm_time, null];
    if (mode === "most" || mode === "bomba" || mode === "hotbuzz") return [null, null];
    if (mode === "top") {
      const own = c.top_own, guess = c.top_guess;
      return [own === -1 ? null : own, guess === -1 ? null : guess];
    }
    const s = (mode in c.mode_time) ? c.mode_time[mode] : c.time;
    if (s === -1) return [null, null];
    if (mode === "aktorzy") { const dur = s || ACTOR_SECONDS * t.cast.length; return [dur, r2(dur / t.cast.length)]; }
    const dur = s || DURATION[mode] || 30;
    return [dur, mode === "kadry" ? r2(dur / 3) : null];
  }

  isVoice(mode) {
    // Odpowiedzi na głos przy zgadywaniu tytułów zostały usunięte.
    // Licytacja: ustawienie lic_input. "voice" = odpowiadający tylko mówi, a pozostali oceniają
    // (timer od przeciwnika + werdykt, sędzia może odhaczać odpowiedzi z listy).
    return mode === "licytacja" && this.cfg.lic_input === "voice";
  }

  start(opts = {}) {
    const r = this.r;
    if (!STANDALONE.includes(r.kind) && !this.effModes().length) throw new GameError(400, r.modes.includes("bomba") ? "Bomba potrzebuje co najmniej 3 graczy" : "no modes");
    if (r.kind === "most") {
      if (opts.pairs) r.mostPairs = opts.pairs.slice();
      if (opts.pair) r.mostPair = opts.pair;
      if (opts.pair && !(r.mostPairs && r.mostPairs.length)) r.mostPairs = [opts.pair];
      if (!(r.mostPairs && r.mostPairs.length) && !r.mostPair)
        throw new GameError(400, "Nie udało się dobrać pary aktorów w Filmrun");
    }
    const used = new Set(); r.plan = [];
    const modes = STANDALONE.includes(r.kind) ? Array.from({ length: r.rounds }, () => r.kind) : this.planModes();
    for (const mode of modes) {
      const t = this.makeTask(mode, used);
      if (t) {
        [t.dur, t.step] = this.timing(t);
        if (mode === "top") { t.own_dur = t.dur; t.guess_dur = t.step; t.dur = t.own_dur; }
        else if (mode === "topmaker") t.write_dur = t.dur;
        r.plan.push(t);
      }
    }
    for (const p of Object.values(r.players)) { p.score = 0; p.history = []; }
    r.round = 0; r.feed = [];
    this.beginRound();
  }

  pick(pool, used) {
    const fresh = pool.filter(m => !used.has(m.id));
    const m = choice(fresh.length ? fresh : pool);
    used.add(m.id);
    return m;
  }

  makeTask(mode, used) {
    const ms = this.movies;
    if (mode === "kadry") {
      const m = this.pick(ms.filter(x => x.frames && x.frames.length), used);
      return { mode, movie: m };
    }
    if (mode === "zoom") {
      const m = this.pick(ms.filter(x => x.zoom_frame || (x.frames && x.frames.length)), used);
      const frame = m.zoom_frame || (m.frames && m.frames[1]);
      return { mode, movie: m, frame, ox: Math.round((0.3 + rnd() * 0.4) * 1000) / 1000, oy: Math.round((0.3 + rnd() * 0.4) * 1000) / 1000 };
    }
    if (mode === "plakat") {
      const m = this.pick(ms.filter(x => x.poster), used);
      return { mode, movie: m, style: choice(["pix", "tiles"]), seed: 1 + Math.floor(rnd() * 1e6) };
    }
    if (mode === "aktorzy") {
      const m = this.pick(ms.filter(x => (x.cast || []).length >= 3), used);
      return { mode, movie: m, cast: castView(m.cast.slice(-MAX_ACTORS)) };
    }
    if (mode === "top") {
      const n = topNeed(this.cfg);
      if (ms.length < n) return null;
      return { mode, items: sample(ms, n), sub: "own", own: {}, guess: {}, targets: {} };
    }
    if (mode === "topmaker") {
      const fresh = TOPMAKER_TASKS.filter(x => !used.has("tm:" + x.id));
      const task = choice(fresh.length ? fresh : TOPMAKER_TASKS);
      used.add("tm:" + task.id);
      return { mode, task, n: this.cfg.tm_n, sub: "write", drafts: {}, tops: {}, order: [], votes: {}, result: null };
    }
    if (mode === "most") {
      const pair = (this.r.mostPairs && this.r.mostPairs.length) ? this.r.mostPairs.shift() : this.r.mostPair;
      if (!pair) return null;
      return { mode, start: pair.start, goal: pair.goal, started: {}, stopped: {}, winner: null };
    }
    if (mode === "rok") return { mode, movie: this.pick(ms.filter(x => x.year), used) };
    if (mode === "kolejnosc") {
      const byYear = new Map();
      for (const x of sample(ms, ms.length)) if (x.year && !byYear.has(x.year)) byYear.set(x.year, x);
      return { mode, items: sample([...byYear.values()], ORDER_N) };
    }
    if (mode === "licytacja") {
      const qs = this.r.pack.questions || [];
      const freshQ = qs.filter(q => !used.has("q" + q.id));
      const pool = freshQ.length ? freshQ : qs;
      const q = pool.length ? choice(pool) : fallbackQuestion(ms);
      used.add("q" + q.id);
      return { mode, q, bids: [], bidder: null, bid: 0, found: [], type_end: null };
    }
    if (mode === "bomba") {
      const qs = this.r.pack.bombs || [];
      if (!qs.length) return null;
      const fresh = qs.filter(q => !used.has("b" + q.id));
      const q = choice(fresh.length ? fresh : qs);
      used.add("b" + q.id);
      return { mode, q };
    }
    if (mode === "hotbuzz") {
      const pool = ms.filter(x => x.music);
      if (!pool.length) return null;
      const m = this.pick(pool, used);
      return { mode, movie: m, clip: `/music/${m.id}.mp3`, clip_len: Number(m.music_dur) || CLIP_DEFAULT };
    }
    return null;
  }

  get mode() { return this.r.task ? this.r.task.mode : null; }
  duration() { const d = this.r.task && this.r.task.dur; return d == null ? 0 : d; }
  hasTimer() { const d = this.r.task && this.r.task.dur; return d != null && d > 0; }
  mult() { const r = this.r; return r.plan.length && r.round === r.plan.length - 1 ? this.cfg.final_x : 1; }

  beginRound() {
    const r = this.r;
    const t = r.task = r.plan[r.round];
    r.phase = "round"; r.t0 = now();
    for (const p of Object.values(r.players)) { p.got = null; p.ans = null; p.wrong = 0; }
    const pl = Object.keys(r.players);
    t.voice = this.isVoice(t.mode);
    t.judge0 = pl.length ? pl[r.round % pl.length] : null;
    if (t.mode === "licytacja") {
      const s = pl.length ? Math.floor(rnd() * pl.length) : 0;
      Object.assign(t, { order: pl.slice(s).concat(pl.slice(0, s)), turn: 0, passed: [], leader: null, bids: [], bid: 0, bidder: null,
        found: [], type_end: null, done_at: null, turn_end: r.t0 + t.step });
    } else if (t.mode === "top") {
      Object.assign(t, { sub: "own", own: t.own || {}, guess: {}, targets: {} });
      t.dur = t.own_dur !== undefined ? t.own_dur : this.cfg.top_own;
    } else if (t.mode === "topmaker") {
      Object.assign(t, { sub: "write", drafts: {}, tops: {}, order: [], votes: {}, result: null, n: this.cfg.tm_n });
      t.dur = t.write_dur !== undefined ? t.write_dur : (this.cfg.tm_time === -1 ? null : this.cfg.tm_time);
    } else if (t.mode === "most") {
      t.started = t.started || {};
      t.stopped = t.stopped || {};
      t.winner = null;
    } else if (t.mode === "bomba") {
      Object.assign(t, { sub: "join", joined: [], judge: null, order: [], holder: null, join_end: r.t0 + BOMB_JOIN_SECONDS, passes: 0,
        answers: {}, wrong: {}, lit_at: null, fuse: null, fuse_end: null, heat_at: [], last: null, last_at: 0, loser: null, exploded: false,
        aborted: null, gone_since: null, fuse_left: null, heat_left: null });
    } else if (t.mode === "hotbuzz") {
      Object.assign(t, { sub: "ready", ready: [], offset: 0, play_start: null, buzzer: null, answer_end: null,
        locked: [], tries: [], winner: null, win_pts: 0, buzz_pos: 0 });
    } else if (t.voice) Object.assign(t, { claims: [], peek: [] });
    if (t.dur == null) {
      if (t.mode === "kadry") t.stage = 0;
      else if (t.mode === "aktorzy") t.shown = 1;
    }
    r.version++;
  }

  // --- sędziowanie
  judge() {
    const r = this.r, c = this.cfg;
    if (c.judge === "vote") return null;
    let j = c.judge === "host" ? r.host : r.task.judge0;
    if (!this.isOnline(r.players[j])) j = this.isOnline(r.players[r.host]) ? r.host : (this.onlineIds()[0] ?? null);
    return j;
  }
  voters(claimant) {
    const others = this.onlineIds().filter(pid => pid !== claimant);
    if (!others.length) return [claimant];
    if (this.cfg.judge === "vote") return others;
    const j = this.judge();
    return j && j !== claimant ? [j] : others;
  }
  solo() { return this.onlineIds().length <= 1; }
  plays(p) {
    const t = this.r.task;
    if ((t.peek || []).includes(p.id)) return false;
    return this.cfg.judge === "vote" || this.solo() || p.id !== this.judge();
  }
  pending(pid) { return (this.r.task.claims || []).find(c => c.pid === pid && c.st === "wait") || null; }
  resolve(c) {
    const r = this.r;
    if (!r.players[c.pid]) { c.st = "gone"; return; }
    const vs = this.voters(c.pid);
    const yes = vs.filter(v => c.votes[v] === true).length, no = vs.filter(v => c.votes[v] === false).length;
    if (yes * 2 > vs.length) { c.st = "ok"; this.award(r.players[c.pid], c.el); }
    else if (no * 2 >= vs.length && no) { c.st = "no"; r.players[c.pid].wrong++; this.event("wrong", r.players[c.pid].name); }
  }
  seesSolution(p) {
    const t = this.r.task;
    if (!p || !t.voice || !TITLE_MODES.has(t.mode)) return false;
    if (p.got || t.peek.includes(p.id)) return true;
    if (this.solo()) return !!this.pending(p.id);
    return this.cfg.judge !== "vote" && p.id === this.judge();
  }
  licJudge() {
    const r = this.r, b = r.task.bidder;
    let j = this.judge();
    if (j === null || j === b)
      j = r.host !== b && this.isOnline(r.players[r.host]) ? r.host : (this.onlineIds().find(pid => pid !== b) ?? null);
    return j;
  }
  canCount(p) {
    const t = this.r.task;
    if (!p || !t.voice || !t.bidder) return false;
    const others = this.onlineIds().filter(pid => pid !== t.bidder);
    if (!others.length) return p.id === t.bidder;
    if (this.cfg.judge === "vote") return p.id !== t.bidder;
    return p.id === this.licJudge();
  }

  // --- punkty
  titlePoints(t, el) {
    const step = t.step;
    if (t.mode === "kadry") {
      if (t.dur == null || !step) {
        const stage = Math.min(2, t.stage || 0);
        return [STAGE_POINTS[stage], stage];
      }
      const stage = Math.min(2, Math.floor(el / step));
      const within = (el - stage * step) / step;
      return [Math.trunc(STAGE_POINTS[stage] * (1 - 0.5 * Math.min(1, within))), stage];
    }
    if (t.mode === "aktorzy") {
      if (t.dur == null || !step) {
        const k = Math.min(t.cast.length, t.shown || 1);
        return [Math.max(250, 1000 - 150 * (k - 1)), k];
      }
      const k = Math.min(t.cast.length, Math.floor(el / step) + 1);
      return [Math.max(250, 1000 - 150 * (k - 1)), k];
    }
    const top = TITLE_MAX[t.mode] || 1000;
    if (!t.dur) return [top, 0];
    return [Math.trunc(top * (1 - 0.7 * Math.min(1, el / t.dur))), 0];
  }
  award(p, el) {
    const r = this.r;
    const order = Object.values(r.players).filter(q => q.got).length;
    let [pts, stage] = this.titlePoints(r.task, el);
    pts = (pts + (order === 0 ? FIRST_BONUS : 0)) * this.mult();
    p.got = { points: pts, stage, secs: r1(el), order: order + 1 };
    p.score += pts;
    this.event("guess", p.name, pts);
    return pts;
  }

  tick() {
    const r = this.r, n = now();
    if (r.phase === "round") {
      const el = n - r.t0, t = r.task, act = this.active();
      if (t.mode === "licytacja") {
        if (t.bidder === null) this.licTick(n);
        else if ((t.sub === "timed" || t.sub === "verdict") && this._licVerdictReady()) { this._licApplyVotes(); this.endRound(); }
        else if (this._licMatched() >= (t.bid || 0) && (t.bid || 0) > 0) {
          if (!t.done_at) { t.done_at = n; r.version++; }
          else if (n >= t.done_at + LIC_DONE_DELAY) { t.success = true; this.endRound(); }
        } else if (t.timer_started && t.type_end && n >= t.type_end && t.sub !== "verdict") this._licToVerdict();
      } else if (t.voice) {
        for (const c of t.claims) if (c.st === "wait") this.resolve(c);
        if (r.phase !== "round") return;
        const pend = t.claims.filter(c => c.st === "wait");
        const players = act.filter(p => this.plays(p));
        if (el >= this.duration() + JUDGE_GRACE) { for (const c of pend) c.st = "late"; this.endRound(); }
        else if (!pend.length && (el >= this.duration() || (players.length && players.every(p => p.got)))) this.endRound();
      } else if (t.mode === "top") {
        if (t.sub === "own") {
          if (this.hasTimer() && (el >= this.duration() || (act.length && act.every(p => p.id in t.own)))) this.topToGuess();
        } else if (this.hasTimer() && (el >= this.duration() || (act.length && act.every(p => p.id in t.guess)))) this.endRound();
      } else if (t.mode === "topmaker") {
        if (t.sub === "write") {
          const everyone = Object.keys(r.players);
          if ((this.hasTimer() && el >= this.duration()) || (everyone.length && everyone.every(pid => pid in t.tops))) this.tmToRate();
        } else if (this.tmAllRated()) this.endRound();
      } else if (t.mode === "most") {
        if (t.winner) this.endRound();
      } else if (t.mode === "bomba") {
        this.bombTick(n);
      } else if (t.mode === "hotbuzz") {
        this.buzzTick(n);
      } else if (this.hasTimer() && (el >= this.duration() || (act.length && act.every(p => p.ans !== null || p.got)))) this.endRound();
    } else if (r.phase === "reveal") {
      if (!this.revealManual() && n - r.t0 >= REVEAL_SECONDS + (["kolejnosc", "licytacja", "top", "most"].includes(this.mode) ? 6 : 0)) this.next();
    }
  }

  // kiedy stan zmieni się sam z siebie (granica etapu, koniec rundy, koniec tury) - pod alarm Durable Object
  nextWake() {
    const r = this.r;
    if (r.phase === "reveal") {
      if (this.revealManual()) return null;
      return r.t0 + REVEAL_SECONDS + (["kolejnosc", "licytacja", "top", "most"].includes(this.mode) ? 6 : 0);
    }
    if (r.phase !== "round") return null;
    const t = r.task, n = now();
    const marks = [];
    const own = t.mode === "bomba" || t.mode === "hotbuzz";
    if (t.mode === "licytacja") {
      if (t.bidder === null) marks.push(t.turn_end);
      else {
        if (t.timer_started && t.type_end && t.sub !== "verdict") marks.push(t.type_end);
        if (t.done_at && this._licMatched() >= (t.bid || 0) && (t.bid || 0) > 0) marks.push(t.done_at + LIC_DONE_DELAY);
      }
    } else if (t.mode === "bomba") {
      if (t.sub === "join") marks.push(t.join_end);
      if (t.sub === "live") marks.push(...(t.heat_at || []), t.fuse_end);
      if (t.gone_since != null) marks.push(t.gone_since + BOMB_LEAVE_GRACE);
    } else if (t.mode === "hotbuzz") {
      if (t.sub === "play" && t.play_start != null) marks.push(t.play_start + (t.clip_len - t.offset));
      else if (t.sub === "answer" && t.answer_end) marks.push(t.answer_end);
    } else if (this.hasTimer()) {
      const dur = this.duration();
      marks.push(r.t0 + dur);
      if (t.voice) marks.push(r.t0 + dur + JUDGE_GRACE);
      if (t.mode === "kadry" && t.step) marks.push(r.t0 + t.step, r.t0 + 2 * t.step);
      if (t.mode === "aktorzy" && t.step) for (let k = 1; k < t.cast.length; k++) marks.push(r.t0 + k * t.step);
    }
    const future = marks.filter(x => x > n + 0.001);
    if (future.length) return Math.min(...future);
    if (own) return marks.length ? n : null;
    if (!this.hasTimer() && t.mode !== "licytacja") return null;
    return (t.voice && t.mode !== "licytacja" ? null : n);
  }

  // --- Bomba: dwóch graczy z bombą (kto pierwszy kliknie Dołącz), trzeci to sędzia
  bombPickJudge(joined) {
    const r = this.r, cands = this.onlineIds().filter(pid => !joined.includes(pid));
    if (cands.includes(r.host)) return r.host;
    return cands.length ? cands[0] : null;
  }
  // sędzia rundy; gdy wyznaczony wyszedł: gospodarz (jeśli nie ma bomby), inaczej najwcześniejszy gracz bez bomby
  bombJudge() {
    const r = this.r, t = r.task;
    if (t.judge && this.isOnline(r.players[t.judge])) return t.judge;
    return this.bombPickJudge(t.joined || []);
  }
  bombHeat(n = now()) {
    const t = this.r.task;
    if (t.sub !== "live") return 0;
    return (t.heat_at || []).filter(x => n >= x).length;
  }
  bombOther(pid) {
    const j = this.r.task.joined || [];
    const o = j.find(x => x !== pid);
    return o === undefined ? pid : o;
  }
  // runda przerwana (ktoś wyszedł albo za mało graczy): zostają tylko zdobyte +100, bez bonusu za wybuch
  bombAbort(reason) {
    const t = this.r.task;
    if (t.aborted || t.exploded) return;
    Object.assign(t, { aborted: reason, sub: "done" });
    this.event("bombabort", "");
    this.endRound();
  }
  bombProblem() {
    const r = this.r, t = r.task;
    if (t.sub === "join") return this.onlineIds().length < BOMB_MIN_PLAYERS ? "players" : null;
    if (!(t.joined || []).every(x => this.isOnline(r.players[x]))) return "left";
    return this.bombJudge() === null ? "players" : null;
  }
  bombTick(n) {
    const r = this.r, t = r.task, sub = t.sub;
    if (sub !== "join" && sub !== "live" && sub !== "check") return;
    if (sub === "join") {
      const joined = t.joined.filter(x => this.isOnline(r.players[x]));
      if (joined.length !== t.joined.length) { t.joined = joined; r.version++; }
    }
    const bad = this.bombProblem();
    if (bad) {
      // chwilowy zanik (odświeżenie karty, utrata połączenia) nie przerywa rundy od razu
      if (t.gone_since == null) { t.gone_since = n; r.version++; }
      else if (n - t.gone_since >= BOMB_LEAVE_GRACE) return this.bombAbort(bad);
    } else if (t.gone_since != null) { t.gone_since = null; r.version++; }
    if (sub === "join") {
      if (n >= t.join_end) {
        // brakujących dolosowujemy spośród obecnych; zawsze zostaje ktoś do sędziowania
        const free = this.onlineIds().filter(x => !t.joined.includes(x)), pool = sample(free, free.length);
        for (const pid of pool.slice(0, Math.max(0, 2 - t.joined.length))) this.bombAdd(pid);
      }
    } else if (sub === "live" && t.fuse_end && n >= t.fuse_end) this.bombExplode();
    else if (sub === "live" && this.bombHeat(n) !== (t.heat_seen || 0)) { t.heat_seen = this.bombHeat(n); r.version++; }
  }
  bombAdd(pid) {
    const r = this.r, t = r.task;
    if (t.joined.includes(pid) || t.joined.length >= 2) return false;
    t.joined.push(pid);
    this.event("bombjoin", this.pname(pid) || "?");
    if (t.joined.length === 2) this.bombLight();
    r.version++;
    return true;
  }
  bombJoin(p) {
    const t = this.r.task;
    if (t.sub !== "join" || !this.isOnline(p)) return { ok: false, reason: "late" };
    if (t.joined.includes(p.id)) return { ok: true, already: true };
    if (!this.bombAdd(p.id)) return { ok: false, reason: "full" };
    return { ok: true, joined: true };
  }
  // dwóch graczy dołączyło: wyznaczamy sędziego, losujemy pierwszego trzymającego i zapalamy lont
  bombLight() {
    const r = this.r, t = r.task;
    const judge = this.bombPickJudge(t.joined);
    if (judge === null) return this.bombAbort("players");
    const n = now();
    const [lo, hi] = BOMB_FUSE[this.cfg.bomb_fuse] || BOMB_FUSE.normal;
    const fuse = r2(lo + rnd() * (hi - lo));
    const h1 = Math.min(10 + rnd() * 6, fuse * 0.6), h2 = Math.min(5 + rnd() * 3, h1 * 0.6), h3 = Math.min(2 + rnd() * 1.5, h2 * 0.6);
    const end = n + fuse;
    t.order = t.joined.slice();
    Object.assign(t, { judge, holder: choice(t.joined), sub: "live", lit_at: n, fuse, fuse_end: end, heat_at: [end - h1, end - h2, end - h3] });
    this.event("bomb", this.pname(t.holder) || "?");
    r.version++;
  }
  // trzymający powiedział odpowiedź i klika "Podaj bombę": lont staje, sędzia ocenia
  bombPass(p) {
    const r = this.r, t = r.task, n = now();
    if (t.sub !== "live" || p.id !== t.holder) return { ok: false };
    if (!t.fuse_end || n >= t.fuse_end) { this.bombExplode(); return { ok: false, late: true }; }
    t.fuse_left = t.fuse_end - n;
    t.heat_left = (t.heat_at || []).map(x => x - n);
    t.heat_seen = this.bombHeat(n);
    t.sub = "check";
    this.event("bombcheck", p.name);
    return { ok: true, paused: true };
  }
  // sędzia: Tak = bomba do drugiego gracza (+100 dla odpowiadającego), Nie = zostaje u tego samego; lont rusza dalej
  bombVerdict(p, yes) {
    const r = this.r, t = r.task, n = now();
    if (t.sub !== "check" || p.id !== this.bombJudge()) return { ok: false };
    if (t.fuse_left == null) return { ok: false };
    t.fuse_end = n + t.fuse_left;
    t.heat_at = (t.heat_left || []).map(x => n + x);
    t.fuse_left = t.heat_left = null;
    t.sub = "live";
    const holder = t.holder;
    t.last_at = n;
    if (yes) {
      t.answers[holder] = (t.answers[holder] || 0) + 1;
      t.passes++;
      t.holder = this.bombOther(holder);
      t.last = "ok";
      this.event("bombpass", this.pname(holder) || "?");
    } else {
      t.wrong[holder] = (t.wrong[holder] || 0) + 1;
      t.last = "bad";
      if (r.players[holder]) r.players[holder].wrong++;
      this.event("wrong", this.pname(holder) || "?");
    }
    t.heat_seen = this.bombHeat(n);
    r.version++;
    return { ok: true, holder: t.holder };
  }
  bombExplode() {
    const t = this.r.task;
    if (t.exploded || t.aborted) return;
    Object.assign(t, { exploded: true, sub: "boom", loser: t.holder });
    this.event("boom", this.pname(t.loser) || "?");
    this.endRound();
  }

  // --- Hot buzz
  buzzPos(n = now()) {
    const t = this.r.task;
    if (t.sub === "play" && t.play_start != null) return t.offset + (n - t.play_start);
    return t.offset || 0;
  }
  buzzTick(n) {
    const t = this.r.task;
    if (t.sub === "play" && this.buzzPos(n) >= t.clip_len) { t.offset = t.clip_len; t.sub = "done"; this.endRound(); }
    else if (t.sub === "answer" && t.answer_end && n >= t.answer_end) this.buzzMiss(t.buzzer, true);
  }
  buzzResume() {
    const r = this.r, t = r.task;
    const alive = this.onlineIds().filter(pid => !t.locked.includes(pid));
    t.buzzer = null; t.answer_end = null;
    if (!alive.length) { t.sub = "done"; return this.endRound(); }
    t.sub = "play"; t.play_start = now() + BUZZ_LEAD * 0.6;
    r.version++;
  }
  buzzMiss(pid, timeout = false, text = "") {
    const r = this.r, t = r.task;
    if (pid && !t.locked.includes(pid)) t.locked.push(pid);
    t.tries.push({ pid, ok: false, text: String(text).slice(0, 60), timeout: !!timeout });
    if (r.players[pid]) { r.players[pid].wrong++; this.event("wrong", r.players[pid].name); }
    this.buzzResume();
  }
  buzzAction(p, d, lang) {
    const r = this.r, t = r.task, n = now(), sub = t.sub;
    if (d.ready) {
      if (!t.ready.includes(p.id)) { t.ready.push(p.id); r.version++; }
      return { ok: true };
    }
    if (d.start) {
      if (p.id !== r.host || sub !== "ready") return { ok: false };
      Object.assign(t, { sub: "play", offset: 0, play_start: n + BUZZ_LEAD });
      r.version++;
      return { ok: true };
    }
    if (d.buzz) {
      if (sub !== "play" || t.locked.includes(p.id)) return { ok: false, locked: t.locked.includes(p.id) };
      const pos = this.buzzPos(n);
      if (pos < 0) return { ok: false, early: true };
      Object.assign(t, { sub: "answer", offset: Math.min(pos, t.clip_len), play_start: null, buzzer: p.id,
        answer_end: n + this.cfg.buzz_answer, buzz_pos: pos });
      this.event("buzz", p.name);
      return { ok: true, buzzer: true };
    }
    if ("text" in d) {
      if (sub !== "answer" || p.id !== t.buzzer) return { ok: false, reason: "late" };
      const text = String(d.text || "").slice(0, 120);
      const matchLang = (lang === "pl" || ["pl", "both"].includes(this.cfg.titles)) ? "pl" : lang;
      if (movieDistance(text, t.movie, matchLang) === null) { this.buzzMiss(p.id, false, text); return { ok: true, correct: false }; }
      t.win_pts = BUZZ_POINTS;
      t.winner = p.id;
      t.tries.push({ pid: p.id, ok: true, text: text.slice(0, 60), timeout: false });
      t.sub = "done";
      this.event("guess", p.name, t.win_pts * this.mult());
      this.endRound();
      return { ok: true, correct: true, points: t.win_pts * this.mult() };
    }
    return { ok: false };
  }

  // --- licytacja po kolei
  licTick(n) {
    const r = this.r, t = r.task;
    for (let guard = 0; guard <= t.order.length; guard++) {
      if (r.phase !== "round" || t.bidder !== null) return;
      const cur = t.order.length ? t.order[t.turn] : null;
      if (cur === null) return this.licClose();
      const p = r.players[cur];
      if (!p || !this.isOnline(p) || n >= t.turn_end) this.licAct(cur, null);
      else return;
    }
  }
  licAct(pid, bid) {
    const r = this.r, t = r.task;
    if (bid === null) t.passed.push(pid); else { t.bid = bid; t.leader = pid; }
    t.bids.push([pid, bid || 0]);
    this.event(bid === null ? "pass" : "bid", this.pname(pid) || "?", bid);
    const alive = t.order.filter(x => !t.passed.includes(x) && r.players[x]);
    if (!alive.length || (alive.length === 1 && alive[0] === t.leader) || (t.leader && t.bid >= licTotal(t.q))) return this.licClose();
    const n = t.order.length;
    for (let k = 1; k <= n; k++) { const j = (t.turn + k) % n; if (alive.includes(t.order[j])) { t.turn = j; break; } }
    t.turn_end = now() + t.step;
  }
  licClose() {
    const r = this.r, t = r.task;
    const b = r.players[t.leader] ? t.leader : null;
    if (!b) { t.bidder = ""; return this.endRound(); }
    t.bidder = b; t.type_end = null; t.timer_started = false; t.sub = "wait_timer"; t.verdicts = {}; t.success = null;
    this.event("bidwin", this.pname(b), t.bid);
    r.version++;
  }

  endRound() {
    const r = this.r, t = r.task, x = this.mult();
    const pts = {};
    for (const [pid, p] of Object.entries(r.players)) pts[pid] = (p.got || {}).points || 0;
    if (t.mode === "rok") {
      for (const [pid, p] of Object.entries(r.players)) if (p.ans !== null) {
        const d = Math.abs(parseInt(p.ans, 10) - t.movie.year);
        pts[pid] = (d > 8 ? 0 : Math.round(1000 * Math.pow(0.7, d))) * x;
      }
    } else if (t.mode === "kolejnosc") {
      const right = t.items.slice().sort((a, b) => a.year - b.year).map(m => m.id);
      for (const [pid, p] of Object.entries(r.players)) if (p.ans && p.ans.length)
        pts[pid] = 250 * p.ans.filter((a, i) => a === right[i]).length * x;
    } else if (t.mode === "licytacja" && t.bidder) {
      if (t.success == null) t.success = false;
      // punkty dostaje tylko odpowiadający: 200 x deklaracja za sukces, 0 za porażkę; reszta zawsze 0
      for (const pid of Object.keys(r.players)) pts[pid] = (t.success && pid === t.bidder) ? 200 * t.bid * x : 0;
    } else if (t.mode === "top") {
      this.topLockRemaining();
      for (const pid of Object.keys(r.players)) {
        const target = (t.targets || {})[pid], guess = (t.guess || {})[pid], truth = (t.own || {})[target];
        pts[pid] = (guess && truth) ? topScore(guess, truth) * x : 0;
      }
    } else if (t.mode === "topmaker") {
      if (t.sub === "write") this.tmLockTops();
      const res = this.tmResults();
      for (const pid of Object.keys(r.players)) pts[pid] = ((res[pid] || {}).points || 0) * x;
      t.result = Object.values(res).sort((a, b) =>
        (b.votes ? b.sum / b.votes : 0) - (a.votes ? a.sum / a.votes : 0) || b.sum - a.sum
        || (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : a.name.toLowerCase() > b.name.toLowerCase() ? 1 : 0));
    } else if (t.mode === "most") {
      const w = t.winner;
      for (const pid of Object.keys(r.players)) pts[pid] = pid === w ? 1000 * x : 0;
    } else if (t.mode === "bomba") {
      for (const pid of Object.keys(r.players)) {
        let v = BOMB_ANSWER * ((t.answers || {})[pid] || 0);
        if (t.exploded && pid !== t.loser && (t.joined || []).includes(pid)) v += BOMB_SURVIVE;
        pts[pid] = v * x;
      }
    } else if (t.mode === "hotbuzz") {
      if (t.sub === "play") t.offset = Math.min(t.clip_len, Math.max(0, this.buzzPos()));
      t.sub = "done";
      for (const pid of Object.keys(r.players)) pts[pid] = pid === t.winner ? (t.win_pts || 0) * x : 0;
    }
    for (const [pid, p] of Object.entries(r.players)) {
      if (!TITLE_MODES.has(t.mode)) { p.score += pts[pid]; p.got = pts[pid] ? { points: pts[pid] } : null; }
      p.history.push(pts[pid]);
    }
    r.phase = "reveal"; r.t0 = now();
    r.version++;
  }

  next() {
    const r = this.r;
    if (r.phase === "round") {
      if (r.task && r.task.mode === "topmaker" && r.task.sub === "write") return this.tmToRate();
      return this.endRound();
    }
    if (r.round + 1 >= r.plan.length) { r.phase = "final"; r.version++; }
    else { r.round++; this.beginRound(); }
  }

  advance(p) {
    const r = this.r, t = r.task;
    if (!p || p.id !== r.host || r.phase !== "round" || !t) return { ok: false };
    if (t.mode === "kadry" && t.dur == null) {
      t.stage = Math.min(2, (t.stage || 0) + 1);
      r.version++;
      return { ok: true, stage: t.stage };
    }
    if (t.mode === "aktorzy" && t.dur == null) {
      t.shown = Math.min(t.cast.length, (t.shown || 1) + 1);
      r.version++;
      return { ok: true, shown: t.shown };
    }
    if (t.mode === "top" && t.sub === "own") { this.topToGuess(); return { ok: true }; }
    if (t.mode === "topmaker" && t.sub === "write") { this.tmToRate(); return { ok: true }; }
    return { ok: false };
  }

  // --- Topmaker
  // koniec pisania: szkice graczy, którzy nie kliknęli "gotowe", stają się ich topkami (jeśli coś wpisali)
  tmLockTops() {
    const r = this.r, t = r.task;
    for (const pid of Object.keys(r.players)) {
      if (!(pid in t.tops)) {
        const items = tmClean(t.drafts[pid], t.n);
        if (items.length) t.tops[pid] = items;
      }
    }
    t.order = sample(Object.keys(r.players).filter(pid => pid in t.tops), Object.keys(r.players).filter(pid => pid in t.tops).length);
  }
  tmCanRate() {
    const t = this.r.task;
    return this.tmOrder().some(a => Object.keys(this.r.players).some(pid => pid !== a));
  }
  // autorzy topek, którzy nadal są w pokoju (wyjście gracza nie psuje oceniania)
  tmOrder() { return this.r.task.order.filter(a => a in this.r.players); }
  tmToRate() {
    const r = this.r, t = r.task;
    if (t.sub !== "write") return;
    this.tmLockTops();
    t.sub = "rate"; t.dur = null;
    r.t0 = now();
    r.version++;
    if (!t.order.length || !this.tmCanRate()) this.endRound();
  }
  tmRatedAll(pid) {
    const t = this.r.task, mine = t.votes[pid] || {};
    return this.tmOrder().every(a => a === pid || a in mine);
  }
  tmAllRated() {
    const pids = Object.keys(this.r.players);
    return pids.length > 0 && pids.every(pid => this.tmRatedAll(pid));
  }
  // suma i średnia gwiazdek od innych graczy; punkty = średnia x 100 (+300 dla najlepszych). Zaokrąglenie na liczbach całkowitych, jak w Pythonie
  tmResults() {
    const r = this.r, t = r.task, res = {};
    for (const a of this.tmOrder()) {
      const stars = Object.keys(t.votes).filter(v => v !== a && v in r.players && a in t.votes[v]).map(v => [v, t.votes[v][a]]);
      const n = stars.length, tot = stars.reduce((x, [, y]) => x + y, 0);
      const avg100 = n ? Math.floor((tot * 200 + n) / (2 * n)) : 0;
      res[a] = { pid: a, name: r.players[a].name, items: t.tops[a].slice(), sum: tot, votes: n, avg: avg100 / 100, avg100,
        winner: false, stars: stars.map(([v, y]) => [r.players[v].name, y]), points: 0 };
    }
    const rated = Object.values(res).filter(x => x.votes);
    for (const x of rated) {
      x.winner = rated.every(o => x.sum * o.votes >= o.sum * x.votes);
      x.points = x.avg100 + (x.winner ? TM_WIN_BONUS : 0);
    }
    return res;
  }
  // gospodarz zmienia zadanie (losowe inne, z listy albo własne), dopóki nikt nie wysłał topki
  tmSetTask(p, d) {
    const r = this.r, t = r.task;
    if (p.id !== r.host) throw new GameError(403, "Tylko gospodarz może to zrobić");
    if (t.sub !== "write" || Object.keys(t.tops).length) return { ok: false };
    let task;
    if (d.custom != null) {
      const text = String(d.custom || "").replace(/\s+/g, " ").trim().slice(0, 90);
      if (!text) return { ok: false };
      task = { id: "custom", cat: "custom", pl: text, en: text };
    } else if (d.pick) {
      task = TOPMAKER_TASKS.find(x => x.id === String(d.pick));
      if (!task) return { ok: false };
    } else {
      const used = new Set(r.plan.filter(x => x.task).map(x => x.task.id));
      const fresh = TOPMAKER_TASKS.filter(x => !used.has(x.id));
      task = choice(fresh.length ? fresh : TOPMAKER_TASKS);
    }
    Object.assign(t, { task, drafts: {}, tops: {}, votes: {}, order: [], rerolls: (t.rerolls || 0) + 1 });
    r.t0 = now();
    this.event("tmtask", p.name);
    r.version++;
    return { ok: true };
  }
  tmAnswer(p, d) {
    const r = this.r, t = r.task, pid = p.id;
    if (d.reroll || d.pick || d.custom != null) return this.tmSetTask(p, d);
    if (t.sub === "write") {
      if ("draft" in d) {
        // bez podbijania wersji: szkic zapisuje się tylko na serwerze, nie rozsyłamy go nikomu
        if (!(pid in t.tops)) t.drafts[pid] = tmClean(d.draft, t.n, true);
        return { ok: true };
      }
      if (d.edit) {
        if (pid in t.tops) { t.drafts[pid] = tmClean(t.tops[pid], t.n, true); delete t.tops[pid]; r.version++; }
        return { ok: true };
      }
      if ("submit" in d) {
        const items = tmClean(d.submit, t.n);
        if (!items.length) return { ok: false, reason: "empty" };
        t.tops[pid] = items;
        t.drafts[pid] = tmClean(items, t.n, true);
        this.event("answered", p.name);
        this.tick();
        return { ok: true };
      }
      return { ok: false };
    }
    if ("rate" in d) {
      const q = isObj(d.rate) ? d.rate : {};
      const i = parseInt(q.idx, 10), stars = parseInt(q.stars, 10);
      if (!Number.isInteger(i) || !Number.isInteger(stars) || i < 0 || i >= t.order.length || stars < 0 || stars > 5) throw new GameError(400, "rate");
      const author = t.order[i];
      if (author === pid) return { ok: false };
      if (stars) (t.votes[pid] = t.votes[pid] || {})[author] = stars;
      else if (t.votes[pid]) delete t.votes[pid][author];
      r.version++;
      this.tick();
      return { ok: true };
    }
    return { ok: false, reason: "late" };
  }

  again() {
    const r = this.r;
    r.phase = "lobby";
    for (const p of Object.values(r.players)) { p.score = 0; p.history = []; p.got = null; }
    r.version++;
  }

  topLockRemaining() {
    const r = this.r, t = r.task;
    const def = t.items.map(m => m.id);
    if (t.sub === "own" || !t.own) {
      for (const pid of Object.keys(r.players))
        if (!(pid in t.own)) t.own[pid] = (r.players[pid].ans && r.players[pid].ans.length) ? r.players[pid].ans.slice() : def.slice();
    }
    if (t.sub === "guess") {
      for (const [pid] of Object.entries(t.targets || {})) {
        if (!(pid in t.guess)) t.guess[pid] = (t.own[pid] || def).slice();
      }
    }
  }

  topToGuess() {
    const r = this.r, t = r.task;
    const def = t.items.map(m => m.id);
    for (const pid of Object.keys(r.players)) {
      if (!(pid in t.own)) t.own[pid] = (r.players[pid].ans && r.players[pid].ans.length) ? r.players[pid].ans.slice() : def.slice();
      r.players[pid].ans = null;
    }
    t.targets = topAssign(Object.keys(r.players));
    t.sub = "guess";
    t.dur = t.guess_dur !== undefined ? t.guess_dur : this.cfg.top_guess;
    r.t0 = now();
    r.version++;
    if (!Object.keys(t.targets).length) this.endRound();
  }


  licOthers() {
    const b = this.r.task.bidder;
    return this.onlineIds().filter(pid => pid !== b);
  }
  _licToVerdict() {
    const t = this.r.task;
    if (t.sub === "verdict") return;
    t.sub = "verdict";
    t.verdicts = t.verdicts || {};
    this.r.version++;
  }
  _licVerdictReady() {
    const t = this.r.task;
    const others = this.licOthers();
    const voters = others.length ? others : (t.bidder && this.r.players[t.bidder] ? [t.bidder] : []);
    const votes = t.verdicts || {};
    return voters.length > 0 && voters.every(v => v in votes);
  }
  _licApplyVotes() {
    const t = this.r.task;
    if (t.success != null) return;
    let others = this.licOthers();
    if (!others.length && t.bidder && this.r.players[t.bidder]) others = [t.bidder];
    const votes = others.filter(v => t.verdicts && v in t.verdicts).map(v => t.verdicts[v]);
    t.success = votes.length ? votes.filter(Boolean).length * 2 > votes.length : false;
  }
  _licMatched() {
    const t = this.r.task || {};
    return (t.found || []).filter(f => f.i != null).length;
  }
  licStartTimer(p) {
    const t = this.r.task;
    if (!t || t.mode !== "licytacja" || !t.bidder || t.timer_started) return { ok: false };
    if (t.sub && !["wait_timer", "type"].includes(t.sub)) return { ok: false };
    const others = this.licOthers();
    if (others.length && p.id === t.bidder) return { ok: false, not_opponent: true };
    if (others.length && !others.includes(p.id)) return { ok: false };
    t.timer_started = true;
    t.sub = "timed";
    t.type_end = now() + (t.dur || this.cfg.lic_answer);
    t.timer_by = p.id;
    this.r.version++;
    return { ok: true };
  }
  licVerdict(p, yes) {
    const t = this.r.task;
    if (!t || !["timed", "verdict"].includes(t.sub)) return { ok: false };
    let others = this.licOthers();
    if (!others.length && this.solo() && p.id === t.bidder) others = [t.bidder];
    if (!others.includes(p.id)) return { ok: false };
    t.verdicts = t.verdicts || {};
    t.verdicts[p.id] = !!yes;
    if (this._licVerdictReady()) {
      this._licApplyVotes();
      this.endRound();
    } else this.r.version++;
    return { ok: true };
  }
  // Topka i Ułóż po kolei: wyniki zawsze czekają na gospodarza; reszta tylko po rundzie bez limitu
  revealManual() {
    const t = this.r.task;
    if (!t) return false;
    if (MANUAL_REVEAL.includes(t.mode)) return true;
    return t.dur == null && !["most", "licytacja"].includes(t.mode);
  }

  // gospodarz losuje nową parę aktorów w trwającej rundzie Filmrun (para podana z zewnątrz)
  mostReroll(p, pair) {
    const r = this.r, t = r.task;
    if (!p || p.id !== r.host) throw new GameError(403, "Tylko gospodarz może to zrobić");
    if (r.phase !== "round" || !t || t.mode !== "most" || t.winner || !pair) return { ok: false };
    Object.assign(t, { start: pair.start, goal: pair.goal, started: {}, stopped: {}, winner: null,
      rerolls: (t.rerolls || 0) + 1 });
    r.t0 = now();
    this.event("reroll", p.name);
    r.version++;
    return { ok: true, start: pair.start, goal: pair.goal };
  }
  mostStart(p) {
    const t = this.r.task;
    if (!t || t.winner || (t.stopped || {})[p.id]) return { ok: false };
    t.started = t.started || {};
    t.started[p.id] = now();
    this.r.version++;
    return { ok: true, link: (t.start && t.start.link) || {} };
  }
  mostStop(p) {
    const t = this.r.task;
    if (t.winner) return { ok: false, late: true };
    if (!((t.started || {})[p.id])) return { ok: false, too_soon: true };
    t.stopped = t.stopped || {};
    t.stopped[p.id] = now();
    t.winner = p.id;
    this.event("guess", p.name, 1000);
    this.r.version++;
    this.endRound();
    return { ok: true, winner: true };
  }

  mostStepLocal(p, d) {
    const r = this.r, t = r.task;
    if ((t.done_at || {})[p.id]) return { ok: false };
    t.paths = t.paths || {};
    const path = t.paths[p.id] || (t.paths[p.id] = [{ ...t.start }]);
    if (d.undo) {
      if (path.length > 1) { path.pop(); r.version++; }
      return { ok: true, path };
    }
    const step = d.person || d.movie || d.step;
    if (!step) return { ok: false };
    const kind = (d.person || (step && step.kind === "person")) ? "person" : "movie";
    const nxt = typeof step === "object" ? { ...step, kind: step.kind || kind } : { kind, id: Number(step) };
    return { ok: "check", path, nxt };
  }

  applyMostStep(p, path, nxt, ok) {
    const r = this.r, t = r.task;
    if (!ok) return { ok: false, illegal: true };
    path.push(nxt);
    const reached = nxt.kind === "person" && Number(nxt.id) === Number(t.goal.id);
    if (reached) {
      t.done_at = t.done_at || {};
      t.done_at[p.id] = now();
      this.event("guess", p.name);
    }
    r.version++;
    this.tick();
    return { ok: true, reached, path };
  }

  // --- odpowiedzi
  answer(p, d, lang) {
    const r = this.r;
    if (r.phase !== "round") return { ok: false, reason: "late" };
    d = d || {};
    const t = r.task, el = now() - r.t0, mode = t.mode;
    if (TITLE_MODES.has(mode) && t.voice) {
      if (d.claim) {
        if (p.got || this.pending(p.id) || el >= this.duration() || !this.plays(p)) return { ok: false };
        t.claims.push({ pid: p.id, el: r2(el), st: "wait", votes: {} });
        this.event("claim", p.name);
        return { ok: true };
      }
      if (d.peek) {
        if (this.cfg.judge !== "vote" || p.got || this.pending(p.id)) return { ok: false };
        if (!t.peek.includes(p.id)) t.peek.push(p.id);
        r.version++; this.tick();
        return { ok: true };
      }
      if (d.judge) {
        const c = this.pending(String(d.judge));
        if (!c || !this.voters(c.pid).includes(p.id)) return { ok: false };
        c.votes[p.id] = !!d.verdict;
        this.resolve(c);
        r.version++; this.tick();
        return { ok: true, state: c.st };
      }
      return { ok: false };
    }
    if (TITLE_MODES.has(mode)) {
      // drugie wysłanie tej samej odpowiedzi (podwójny Enter, ponowienie po opóźnieniu): już przyjęta, bez błędu
      if (p.got) return { ok: true, correct: true, already: true };
      const text = String(d.text || "").slice(0, 120);
      if (movieDistance(text, t.movie, lang) === null) { p.wrong++; r.version++; return { ok: true, correct: false }; }
      const pts = this.award(p, el);
      this.tick();
      return { ok: true, correct: true, points: pts };
    }
    if (mode === "rok") {
      if (p.ans !== null) return { ok: true, already: true };
      const y = parseInt(d.year, 10);
      if (!(y >= 1880 && y <= 2100)) throw new GameError(400, "year");
      p.ans = y; this.event("answered", p.name); this.tick();
      return { ok: true };
    }
    if (mode === "kolejnosc") {
      if (p.ans !== null) return { ok: true, already: true };
      const ids = (d.order || []).map(x => parseInt(x, 10));
      const a = ids.slice().sort((x, y) => x - y).join(), b = t.items.map(m => m.id).sort((x, y) => x - y).join();
      if (a !== b) throw new GameError(400, "order");
      p.ans = ids; this.event("answered", p.name); this.tick();
      return { ok: true };
    }
    if (mode === "licytacja") {
      const ans = t.q.answers;
      if (d.start_timer) return this.licStartTimer(p);
      if ("verdict" in d || d.success != null) return this.licVerdict(p, d.verdict != null ? d.verdict : d.success);
      if (t.bidder === null) {
        this.tick();
        if (t.bidder !== null || r.phase !== "round") return { ok: false };
        if (t.order[t.turn] !== p.id) return { ok: false, turn: false };
        if (d.pass) { this.licAct(p.id, null); return { ok: true }; }
        const raw = toInt(d.bid, 1, licTotal(t.q), null);
        if (raw === null) throw new GameError(400, "bid");
        if (raw <= t.bid) return { ok: false, low: true };
        this.licAct(p.id, raw);
        return { ok: true };
      }
      if (t.voice) {
        if (!this.canCount(p) || !["timed", "verdict"].includes(t.sub)) return { ok: false };
        const f = t.found;
        if ("mark" in d) {
          const i = toInt(d.mark, 0, ans.length - 1, null);
          if (i === null) return { ok: false };
          const k = f.findIndex(x => x.i === i);
          if (k >= 0) f.splice(k, 1); else f.push({ i, text: ans[i].text, pl: ans[i].pl || "" });
        } else if (toInt(d.count, -1, 1, 0) > 0) f.push({ i: null, text: "", pl: "" });
        else if (toInt(d.count, -1, 1, 0) < 0 && f.length) f.pop();
        else return { ok: false };
        t.done_at = f.length >= t.bid ? (t.done_at || now()) : null;
        r.version++; this.tick();
        return { ok: true, count: f.length };
      }
      if (p.id !== t.bidder) return { ok: false, reason: "late" };
      if (!t.timer_started && !["timed", "type"].includes(t.sub)) return { ok: false, reason: "late" };
      const text = String(d.text || "").slice(0, 120);
      if (!text.trim()) return { ok: false };
      if (!ans || !ans.length) {
        t.found.push({ i: null, text, pl: "" });
        r.version++;
        return { ok: true, recorded: true, title: text };
      }
      const got = new Set(t.found.map(f => f.i));
      const i = bestAnswer(text, ans, ans.map((_, k) => k).filter(k => !got.has(k)));
      if (i === null) {
        const dup = bestAnswer(text, ans, [...got].filter(k => k !== null).sort((x, y) => x - y));
        t.misses = (t.misses || 0) + 1; r.version++;
        return { ok: true, correct: false, duplicate: dup !== null };
      }
      t.found.push({ i, text: ans[i].text, pl: ans[i].pl || "" });
      if (this._licMatched() >= (t.bid || 0) && (t.bid || 0) > 0 && !t.done_at) t.done_at = now();
      r.version++; this.tick();
      return { ok: true, correct: true, title: ans[i].text };
    }
    if (mode === "topmaker") return this.tmAnswer(p, d);
    if (mode === "top") {
      const ids = (d.order || []).map(x => parseInt(x, 10));
      const expect = t.items.map(m => m.id).slice().sort((a, b) => a - b);
      if (JSON.stringify(ids.slice().sort((a,b)=>a-b)) !== JSON.stringify(expect)) throw new GameError(400, "order");
      const bucket = t.sub === "own" ? "own" : "guess";
      if (p.id in t[bucket]) return { ok: true, already: true };
      t[bucket][p.id] = ids;
      p.ans = ids;
      this.event("answered", p.name);
      this.tick();
      return { ok: true };
    }
    if (mode === "most") {
      if (d.start || d.go) return this.mostStart(p);
      if (d.stop) return this.mostStop(p);
      return { ok: false };
    }
    if (mode === "bomba") {
      if (d.join) return this.bombJoin(p);
      if (d.pass) return this.bombPass(p);
      if ("verdict" in d) return this.bombVerdict(p, !!d.verdict);
      return { ok: false };
    }
    if (mode === "hotbuzz") return this.buzzAction(p, d, lang);
    return { ok: false };
  }

  // --- stan dla klienta (ten sam kształt co Room.state w rooms.py)
  static mview(m, lang, year = true) {
    const out = { id: m.id, title: m.title, pl_title: m.pl_title || "" };
    if (year) out.year = m.year;
    return out;
  }
  static prompt(q, lang) { return lang === "en" ? (q.prompt_en || q.prompt_pl) : (q.prompt_pl || q.prompt_en); }
  static fview(f, lang) { return { title: f.text, pl_title: f.pl ?? "" }; }
  static thumb(m) {
    if (m.frames) return `/frame/${m.frames[2]}.jpg`;
    if (m.poster) return `/poster/${m.id}.jpg`;
    return null;
  }

  sortedPlayers() {
    return Object.values(this.r.players).sort((a, b) => b.score - a.score || (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : a.name.toLowerCase() > b.name.toLowerCase() ? 1 : 0));
  }

  doneFlag(p) {
    const r = this.r, t = r.task;
    if (r.phase === "round" && t && t.mode === "topmaker") return t.sub === "write" ? p.id in t.tops : this.tmRatedAll(p.id);
    return p.ans !== null || !!p.got;
  }

  state(me, lang = "pl") {
    const r = this.r, n = now(), t = r.task;
    const players = this.sortedPlayers();
    const pk = r.pack;
    const out = {
      code: r.code, phase: r.phase, round: r.round + 1,
      rounds: r.phase !== "lobby" && r.plan.length ? r.plan.length : this.totalRounds(),
      pack: { id: pk.id, name: pk.name, name_en: pk.name_en, slug: pk.slug, color: pk.color, source_ids: pk.source_ids },
      kind: r.kind || "pack",
      host: r.host, me: me ? me.id : null, feed: r.feed.slice(-6),
      stage_seconds: STAGE_SECONDS, reveal_seconds: REVEAL_SECONDS,
      modes: this.effModes(), avail: this.liveAvail(), all_modes: STANDALONE.includes(r.kind) ? [r.kind] : MODES, min_top: topNeed(this.cfg),
      settings: this.cfg, max_rounds: MAX_ROUNDS,
      players: players.map(p => ({
        id: p.id, name: p.name, score: p.score, online: this.isOnline(p),
        got: (r.phase !== "round" || TITLE_MODES.has(this.mode)) ? p.got : null,
        done: this.doneFlag(p), wrong: p.wrong, history: p.history,
      })),
    };
    if (r.phase !== "round" && r.phase !== "reveal") return out;
    const el = n - r.t0, mode = t.mode;
    Object.assign(out, { mode, voice: !!t.voice, mult: this.mult() });
    if (r.phase === "round") {
      out.elapsed = r2(el);
      if (mode !== "licytacja") {
        if (this.hasTimer()) Object.assign(out, { duration: this.duration(), left: r1(this.duration() - el), untimed: false });
        else Object.assign(out, { duration: null, left: null, untimed: true });
      }
      if (mode === "kadry") {
        const stage = (t.dur == null || !t.step) ? Math.min(2, t.stage || 0) : Math.min(2, Math.floor(el / t.step));
        Object.assign(out, { stage, frames: t.movie.frames.slice(0, stage + 1), stage_seconds: (t.dur == null || !t.step) ? null : t.step });
      } else if (mode === "zoom") Object.assign(out, { img: `/frame/${t.frame}.jpg`, ox: t.ox, oy: t.oy });
      else if (mode === "plakat") Object.assign(out, { img: `/poster/${t.movie.id}.jpg`, style: t.style, seed: t.seed });
      else if (mode === "aktorzy") {
        const k = (t.dur == null || !t.step) ? Math.min(t.cast.length, t.shown || 1) : Math.min(t.cast.length, Math.floor(el / t.step) + 1);
        Object.assign(out, { cast: t.cast.slice(0, k), cast_total: t.cast.length, actor_seconds: (t.dur == null || !t.step) ? null : t.step });
      } else if (mode === "top") {
        const tags = remakeTags(t.items);
        const items = t.items.map(m => ({ ...Game.mview(m, lang), img: Game.thumb(m), ...(tags[m.id] ? { remake: tags[m.id] } : {}) }));
        const mine = me && (t[t.sub === "own" ? "own" : "guess"] || {})[me.id];
        const target = me && (t.targets || {})[me.id];
        Object.assign(out, { sub: t.sub || "own", items, mine,
          target: target ? { id: target, name: this.pname(target) } : null,
          top_n: t.items.length, score_hint: "n-d" });
      } else if (mode === "topmaker") {
        const mid = me ? me.id : null, task = t.task;
        Object.assign(out, { task: { id: task.id, cat: task.cat, text: lang === "en" ? task.en : task.pl }, sub: t.sub, n: t.n, rerolls: t.rerolls || 0 });
        if (t.sub === "write") {
          const sent = mid in t.tops;
          Object.assign(out, {
            mine: { draft: (t.drafts[mid] && t.drafts[mid].length) ? t.drafts[mid] : Array(t.n).fill(""), submitted: sent, top: sent ? t.tops[mid] : null },
            can_change: !!(me && mid === r.host && !Object.keys(t.tops).length),
            submitted: Object.keys(t.tops).filter(pid => pid in r.players).map(pid => this.pname(pid)),
            can_advance: !!(me && mid === r.host),
          });
        } else {
          const mv = t.votes[mid] || {};
          Object.assign(out, {
            tops: t.order.map((a, i) => ({ idx: i, a })).filter(x => x.a in r.players)
              .map(({ idx, a }) => ({ idx, items: t.tops[a], mine: a === mid, stars: a !== mid ? (mv[a] || 0) : null })),
            rated: Object.keys(r.players).filter(pid => this.tmRatedAll(pid)).map(pid => this.pname(pid)),
            my_done: !!(me && this.tmRatedAll(mid)),
          });
        }
      } else if (mode === "most") {
        const started = !!(me && (t.started || {})[me.id]);
        Object.assign(out, {
          start: t.start, goal: t.goal, started,
          can_reroll: !!(me && me.id === r.host && !t.winner),
          rerolls: t.rerolls || 0,
          can_start: !!(me && !started && !t.winner),
          can_stop: !!(me && started && !t.winner),
          winner: t.winner || null,
          winner_name: t.winner ? this.pname(t.winner) : null,
          returned: Object.keys(t.stopped || {}).map(pid => this.pname(pid)).filter(Boolean),
          started_names: Object.keys(t.started || {}).map(pid => this.pname(pid)).filter(Boolean),
          link: (t.start && t.start.link) || {},
        });
        out.duration = null;
        out.left = null;
      } else if (mode === "rok") {
        Object.assign(out, { movie: Game.mview(t.movie, lang, false), img: Game.thumb(t.movie), mine: me ? me.ans : null });
      } else if (mode === "kolejnosc") {
        const tags = remakeTags(t.items);
        Object.assign(out, {
          items: t.items.map(m => {
            const row = { ...Game.mview(m, lang, false), img: Game.thumb(m) };
            if (tags[m.id]) row.remake = tags[m.id];
            return row;
          }),
          mine: me ? me.ans : null,
        });
      }
      if (me && r.host === me.id) {
        out.can_end = true;
        if (mode === "kadry" && t.dur == null && (t.stage || 0) < 2) out.can_advance = true;
        else if (mode === "aktorzy" && t.dur == null && (t.shown || 1) < t.cast.length) out.can_advance = true;
        else if (mode === "top" && t.sub === "own") out.can_advance = true;
        else if (mode === "topmaker" && t.sub === "write") out.can_advance = true;
      }
      if (TITLE_MODES.has(mode) && t.voice) {
        const j = this.judge(), vote = this.cfg.judge === "vote";
        const mine = me && this.pending(me.id);
        Object.assign(out, {
          judge: vote ? null : j, judge_name: vote ? null : this.pname(j), judge_mode: this.cfg.judge, grace: JUDGE_GRACE,
          claims: t.claims.filter(c => ["wait", "ok", "no"].includes(c.st)).map(c => ({
            pid: c.pid, name: this.pname(c.pid) || "?", secs: r1(c.el), st: c.st,
            vote: me && me.id in c.votes ? c.votes[me.id] : null,
            can: !!(me && c.st === "wait" && this.voters(c.pid).includes(me.id)),
          })),
          can_claim: !!(me && !me.got && !mine && el < this.duration() && this.plays(me)),
          plays: !!(me && this.plays(me)),
          can_peek: !!(me && vote && !me.got && !mine && !t.peek.includes(me.id) && !this.solo()),
          solution: this.seesSolution(me) ? { title: t.movie.title, pl_title: t.movie.pl_title, year: t.movie.year } : null,
        });
      } else if (mode === "licytacja") {
        const ans = t.q.answers;
        Object.assign(out, {
          total: licTotal(t.q), prompt: Game.prompt(t.q, lang), faces: questionFaces(t.q, this.actors),
          bid_seconds: this.cfg.lic_bid, answer_seconds: t.dur, bid: t.bid,
          history: t.bids.map(([pid, b]) => ({ name: this.pname(pid) || "?", bid: b })).slice(-10),
        });
        if (t.bidder === null) {
          const cur = t.order.length ? t.order[t.turn] : null;
          Object.assign(out, {
            sub: "bid", turn: cur, turn_name: this.pname(cur), starter: t.order.length ? this.pname(t.order[0]) : null,
            leader: t.leader, leader_name: this.pname(t.leader),
            order: t.order.filter(pid => r.players[pid]).map(pid => ({ id: pid, name: r.players[pid].name, passed: t.passed.includes(pid), online: this.isOnline(r.players[pid]) })),
            duration: t.step, left: r1(t.turn_end - n), elapsed: r2(t.step - (t.turn_end - n)),
          });
        } else {
          const others = this.licOthers();
          const sub = t.sub || (t.timer_started ? "timed" : "wait_timer");
          const canTimer = !!(me && !t.timer_started && (others.includes(me.id) || (!others.length && me.id === t.bidder)));
          const canVerdict = !!(me && (sub === "timed" || sub === "verdict") && (others.includes(me.id) || (!others.length && me.id === t.bidder)));
          let left = null;
          if (t.timer_started && t.type_end && sub === "timed") left = r1(t.type_end - n);
          const hasList = !!(ans && ans.length);
          const canType = !!(me && me.id === t.bidder && sub === "timed" && !t.voice);
          const canCount = !!(me && (sub === "timed" || sub === "verdict") && this.canCount(me));
          const marked = new Set((t.found || []).filter(f => f.i != null).map(f => f.i));
          Object.assign(out, {
            sub, bidder: t.bidder, bidder_name: this.pname(t.bidder) || "?",
            duration: t.timer_started ? t.dur : null,
            left,
            elapsed: (t.timer_started && left != null) ? r2((t.dur || 0) - (left || 0)) : 0,
            can_start_timer: canTimer, can_verdict: canVerdict,
            my_verdict: me && (t.verdicts || {})[me.id],
            verdicts: others.map(pid => ({ id: pid, name: this.pname(pid), vote: (t.verdicts || {})[pid] })),
            timer_by: this.pname(t.timer_by),
            has_list: hasList, can_type: canType, input_mode: t.voice ? "voice" : "type", can_count: canCount,
            answers: canCount && t.voice ? (ans || []).map((a, k) => ({ ...Game.fview(a, lang), i: k, on: marked.has(k) })) : null,
            found: (t.found || []).map(f => Game.fview(f, lang)),
            count: (t.found || []).length,
          });
        }
      } else if (mode === "bomba") {
        const joined = t.joined, q = t.q;
        const judge = t.sub !== "join" ? this.bombJudge() : null;
        const isJudge = !!(me && judge && me.id === judge), mine = !!(me && joined.includes(me.id));
        const paused = t.sub === "check";
        const heat = paused ? (t.heat_seen || 0) : this.bombHeat(n);
        Object.assign(out, {
          sub: t.sub, prompt: Game.prompt(q, lang), faces: questionFaces(q, this.actors),
          holder: t.holder, holder_name: this.pname(t.holder),
          judge, judge_name: this.pname(judge), can_judge: isJudge, can_verdict: !!(isJudge && paused), paused,
          role: isJudge ? "judge" : mine ? "bomb" : (t.sub !== "join" ? "watch" : null),
          can_join: !!(t.sub === "join" && me && !mine && joined.length < 2),
          can_pass: !!(t.sub === "live" && me && me.id === t.holder),
          joined: joined.map(pid => ({ id: pid, name: this.pname(pid) })),
          join_left: t.sub === "join" ? Math.max(0, r1(t.join_end - n)) : null, join_seconds: BOMB_JOIN_SECONDS,
          heat, passes: t.passes,
          misses: Object.values(t.wrong || {}).reduce((a, b) => a + b, 0), last: t.last, last_at: t.last_at ? r2(n - t.last_at) : null, fuse_choice: this.cfg.bomb_fuse,
          order: t.order.filter(pid => r.players[pid]).map(pid => ({ id: pid, name: r.players[pid].name,
            online: this.isOnline(r.players[pid]), ok: t.answers[pid] || 0 })),
          duration: null, left: null, untimed: true,
        });
        if (isJudge) out.examples = (q.answers || []).map(exampleLabel).slice(0, 30);
      } else if (mode === "hotbuzz") {
        Object.assign(out, {
          sub: t.sub, clip: t.clip, clip_len: t.clip_len, music_pos: Math.round(this.buzzPos(n) * 1000) / 1000,
          playing: t.sub === "play", buzzer: t.buzzer, buzzer_name: this.pname(t.buzzer),
          answer_left: t.answer_end ? r1(t.answer_end - n) : null, answer_seconds: this.cfg.buzz_answer,
          locked: [...t.locked], ready: [...t.ready],
          tries: t.tries.map(x => ({ name: this.pname(x.pid) || "?", ok: x.ok, timeout: x.timeout })).slice(-8),
          duration: null, left: null, untimed: true,
        });
      }
      return out;
    }
    out.left = r1(REVEAL_SECONDS - el);
    out.untimed = this.revealManual();

    const ans = { mode };
    if (t.movie) {
      const m = t.movie;
      Object.assign(ans, Game.mview(m, lang), { frames: m.frames || [], poster: m.poster, img: Game.thumb(m) });
      if (mode === "aktorzy") ans.cast = t.cast;
      if (mode === "zoom") ans.img = `/frame/${t.frame}.jpg`;
      if (mode === "plakat") ans.img = `/poster/${m.id}.jpg`;
      if (mode === "rok") ans.guesses = players.filter(p => p.ans !== null).map(p => ({ name: p.name, year: p.ans, points: p.history.length ? p.history[p.history.length - 1] : 0 }));
    }
    if (mode === "kolejnosc") {
      const right = t.items.slice().sort((a, b) => a.year - b.year);
      const tags = remakeTags(right);
      const rowOf = ms => ms.map(m => {
        const item = { ...Game.mview(m, lang), img: Game.thumb(m) };
        if (tags[m.id]) item.remake = tags[m.id];
        return item;
      });
      const byId = Object.fromEntries(t.items.map(m => [m.id, m]));
      ans.items = rowOf(right);
      ans.correct = rowOf(right);
      if (me && me.ans && me.ans.length) {
        ans.order = rowOf(me.ans.map(i => byId[i]).filter(Boolean));
        ans.marks = placeMarks(me.ans, right.map(m => m.id));
      } else { ans.order = []; ans.marks = []; }
    }
    if (mode === "top") {
      const tags = remakeTags(t.items);
      const byId = Object.fromEntries(t.items.map(m => [m.id, { ...Game.mview(m, lang), img: Game.thumb(m), ...(tags[m.id] ? { remake: tags[m.id] } : {}) }]));
      const row = ids => (ids || []).map(i => byId[i]).filter(Boolean);
      ans.items = t.items.map(m => byId[m.id]);
      ans.tops = [];
      for (const p of players) {
        const guesser = Object.entries(t.targets || {}).find(([, tgt]) => tgt === p.id)?.[0];
        const guessed = guesser ? t.guess[guesser] : null;
        const gpts = guesser && r.players[guesser] && r.players[guesser].history.length ? r.players[guesser].history[r.players[guesser].history.length - 1] : 0;
        ans.tops.push({ id: p.id, name: p.name, own: row(t.own[p.id]), guessed_by: guesser ? this.pname(guesser) : null, guess: row(guessed), points: gpts });
      }
      if (me) {
        const tgt = (t.targets || {})[me.id];
        const guessIds = t.guess[me.id] || [], truthIds = t.own[tgt] || [];
        ans.mine = { own: row(t.own[me.id]), target: this.pname(tgt), guess: row(guessIds), truth: row(truthIds),
          marks: placeMarks(guessIds, truthIds), points: me.history.length ? me.history[me.history.length - 1] : 0 };
      }
    }
    if (mode === "topmaker") {
      const task = t.task, res = t.result || [];
      ans.task = { id: task.id, cat: task.cat, text: lang === "en" ? task.en : task.pl };
      ans.tops = res.map(x => ({ ...x, points: x.points * this.mult() }));
      ans.winners = res.filter(x => x.winner).map(x => x.name);
    }
    if (mode === "most") {
      ans.start = t.start; ans.goal = t.goal;
      ans.winner = t.winner || null;
      ans.winner_name = t.winner ? this.pname(t.winner) : null;
      ans.results = players.map(p => ({
        id: p.id, name: p.name,
        started: !!(t.started || {})[p.id],
        stopped: !!(t.stopped || {})[p.id],
        won: p.id === t.winner,
        points: p.history.length ? p.history[p.history.length - 1] : 0,
      }));
    }
    if (mode === "bomba") {
      Object.assign(ans, {
        prompt: Game.prompt(t.q, lang), faces: questionFaces(t.q, this.actors),
        exploded: !!t.exploded, aborted: t.aborted || null, judge_name: this.pname(t.judge), loser: t.loser, loser_name: this.pname(t.loser),
        passes: t.passes, examples: (t.q.answers || []).map(exampleLabel).slice(0, 30),
        results: players.map(p => ({ id: p.id, name: p.name, ok: (t.answers || {})[p.id] || 0, lost: p.id === t.loser,
          role: (t.joined || []).includes(p.id) ? "bomb" : p.id === t.judge ? "judge" : "watch",
          points: p.history.length ? p.history[p.history.length - 1] : 0 })),
      });
    }
    if (mode === "hotbuzz") {
      Object.assign(ans, {
        clip: t.clip, clip_len: t.clip_len, winner: t.winner, winner_name: this.pname(t.winner),
        points: (t.win_pts || 0) * this.mult(), buzz_at: t.winner ? r1(t.buzz_pos || 0) : null,
        tries: t.tries.map(x => ({ name: this.pname(x.pid) || "?", ok: x.ok, timeout: x.timeout, text: x.text })),
      });
    }
    if (mode === "licytacja") {
      const got = new Set(t.found.map(f => f.i));
      Object.assign(ans, {
        bidder_name: this.pname(t.bidder || ""), bid: t.bid, success: t.success || false,
        total: licTotal(t.q), prompt: Game.prompt(t.q, lang), faces: questionFaces(t.q, this.actors),
        answers: t.q.answers.map(a => Game.fview({ text: a.text, pl: a.pl || "" }, lang)),
        missed: t.q.answers.map((a, k) => [a, k]).filter(([, k]) => !got.has(k)).map(([a]) => Game.fview({ text: a.text, pl: a.pl || "" }, lang)).slice(0, 40),
        bids: t.bids.filter(([, b]) => b).map(([pid, b]) => ({ name: this.pname(pid) || "?", bid: b })),
        found: t.found.filter(f => f.i !== null).map(f => Game.fview(f, lang)), count: t.found.length,
      });
    }
    out.answer = ans;
    return out;
  }
}
