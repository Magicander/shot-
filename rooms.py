"""rooms.py - silnik gry: tryby rund, dopasowanie odpowiedzi, punktacja (tylko biblioteka standardowa)."""
import json
import random
import sqlite3
import re
import secrets
import time
import unicodedata

import db

STAGE_SECONDS = 15          # Kadry: trudny -> średni -> łatwy, co 15 s
REVEAL_SECONDS = 9
MANUAL_REVEAL = ("top", "kolejnosc", "licytacja", "bomba", "hotbuzz", "topmaker")   # wyniki tych trybów zawsze czekają na gospodarza
STAGE_POINTS = [1000, 600, 300]
FIRST_BONUS = 100
MAX_PLAYERS = 16
MAX_ROUNDS = 30
TOP_N = 5                   # domyślna długość topki
TOP_N_MIN, TOP_N_MAX = 3, 8
TOP_OWN = 45                # sekundy na własną topkę
TOP_GUESS = 45              # sekundy na odgadywanie cudzej
MOST_TIME = 90              # dawny limit rundy Mostu (Filmrun nie używa zegara)
LIC_BID_CAP = 30            # max deklaracja, gdy pytanie nie ma listy odpowiedzi
# Topmaker: ułóż topkę do zadania, potem oceń cudze gwiazdkami. Gra osobna (jak Filmrun), bez danych pakietów.
STANDALONE = ("most", "topmaker")
TM_N, TM_N_MIN, TM_N_MAX = 5, 3, 10
TM_TIME = 300               # domyślnie 5 minut na ułożenie topki
TM_STAR_POINTS = 100        # punkty za średnią gwiazdek: średnia x 100 (max 500)
TM_WIN_BONUS = 300          # premia dla topki z najwyższą średnią (remis: każda)
TM_ITEM_LEN = 60

MODES = ["kadry", "zoom", "licytacja", "rok", "kolejnosc", "plakat", "aktorzy", "top", "bomba", "hotbuzz"]
DURATION = {"kadry": 3 * STAGE_SECONDS, "zoom": 30, "plakat": 30, "top": TOP_OWN, "rok": 25, "kolejnosc": 40}
ACTOR_SECONDS = 6
MAX_ACTORS = 8
BID_SECONDS = 15
ORDER_N = 4
TITLE_MODES = {"kadry", "zoom", "plakat", "aktorzy"}

def example_label(a):
    """Przykładowa odpowiedź Bomby dla gospodarza: "The Conjuring (Obecność)"."""
    if isinstance(a, str):
        return a
    al = [x for x in (a.get("aliases") or []) + ([a["pl"]] if a.get("pl") else []) if x and x != a.get("text")]
    return (a.get("text") or "") + (f" ({', '.join(dict.fromkeys(al))})" if al else "")


# Bomba: ukryty, losowy lont (s) zależnie od ustawienia; punkty
BOMB_FUSE = {"short": (15, 30), "normal": (20, 45), "long": (35, 60)}
BOMB_SURVIVE = 500          # po wybuchu drugi gracz z bombą (nie trzymający, nie sędzia)
BOMB_ANSWER = 100           # za każdą odpowiedź zaliczoną przez sędziego
BOMB_MIN_PLAYERS = 3        # dwóch graczy z bombą + sędzia
BOMB_JOIN_SECONDS = 15      # tyle czas na "Dołącz"; potem brakujących dolosowujemy
BOMB_LEAVE_GRACE = 10       # tyle sekund brak gracza z bombą (albo sędziego) musi trwać, zanim runda zostanie przerwana
# Hot buzz: fragment muzyki, buzzer, czas na wpisanie tytułu
BUZZ_MIN_MUSIC = 5          # tryb dostępny od tylu filmów z muzyką
BUZZ_LEAD = 1.0             # muzyka startuje chwilę po kliknięciu, żeby wszyscy zaczęli równo
BUZZ_POINTS = 500           # stała nagroda za pierwszą dobrą odpowiedź, bez względu na moment buzzera
TITLE_MAX = {"zoom": 500, "plakat": 500}   # Zoom i Plakat: max punktów, liniowo do 30% (150) pod koniec
CLIP_DEFAULT = 25



def lic_total(q):
    """Górny pułap oferty: długość listy odpowiedzi, albo LIC_BID_CAP gdy listy nie ma."""
    n = len((q or {}).get("answers") or [])
    return n if n >= 2 else LIC_BID_CAP

def cast_view(members):
    """Lista {name, photo} do gry. photo to /actor/{id}.jpg albo None."""
    out = []
    for c in members or []:
        if isinstance(c, str):
            out.append({"name": c, "photo": None})
            continue
        pid = c.get("photo_id")
        name = c.get("name") or ""
        out.append({"name": name, "photo": f"/actor/{int(pid)}.jpg" if pid else None})
    return out

VOICE_MODES = TITLE_MODES | {"licytacja"}   # tryby, w których można odpowiadać na głos
JUDGE_GRACE = 15            # po końcu czasu sędzia ma jeszcze tyle sekund na rozstrzygnięcie zgłoszeń
LIC_DONE_DELAY = 3          # licytacja na głos: chwila na cofnięcie ostatniego "+1" po osiągnięciu deklaracji
DEFAULTS = {"time": 0, "mode_time": {}, "order": "mix", "per_mode": False, "mode_rounds": {},
            "answer": "type", "mode_answer": {}, "judge": "rotate", "lic_answer": 30, "lic_bid": 10, "lic_input": "type",
            "hints": True, "final_x": 1, "top_n": TOP_N, "top_own": TOP_OWN, "top_guess": TOP_GUESS,
            "most_time": MOST_TIME, "titles": "ui", "bomb_fuse": "normal", "buzz_answer": 8,
            "tm_time": TM_TIME, "tm_n": TM_N}


def _int(v, lo, hi, dflt):
    if isinstance(v, bool):
        return dflt
    try:
        v = int(float(v))
    except (TypeError, ValueError, OverflowError):
        return dflt
    return max(lo, min(v, hi))


def time_opt(v, dflt=0):
    """0 = domyślny czas trybu, -1 = bez limitu, 10-120 = sekundy."""
    if v in ("off", "none", "bez") or (isinstance(v, str) and v.strip().lower() in ("off", "none", "bez")):
        return -1
    n = _int(v, -1, 120, dflt)
    if n < 0:
        return -1
    if n == 0:
        return 0
    return max(10, n)


def phase_limit(v, lo, hi, dflt):
    """-1 = bez limitu, inaczej lo..hi (np. czas topki)."""
    if v in ("off", "none", "bez") or (isinstance(v, str) and v.strip().lower() in ("off", "none", "bez")):
        return -1
    if not isinstance(v, bool):
        raw = _int(v, -9999, 9999, dflt)
        if raw == -1:
            return -1
    return _int(v, lo, hi, dflt)


def place_marks(got, right):
    """Dla każdej pozycji układu gracza: 'ok' jeśli zgadza się z poprawną, inaczej 'bad'."""
    got, right = list(got or []), list(right or [])
    return ["ok" if i < len(right) and got[i] == right[i] else "bad" for i in range(len(got))]


def norm_settings(d):
    """Ustawienia gospodarza -> bezpieczny słownik (identycznie jak normSettings w cloudflare/src/game.js)."""
    d = d if isinstance(d, dict) else {}
    mt = d.get("mode_time") if isinstance(d.get("mode_time"), dict) else {}
    mr = d.get("mode_rounds") if isinstance(d.get("mode_rounds"), dict) else {}
    ma = d.get("mode_answer") if isinstance(d.get("mode_answer"), dict) else {}
    titles = d.get("titles") if d.get("titles") in ("ui", "pl", "en", "both") else "ui"
    mode_time = {}
    for k in MODES:
        if k in mt and k != "licytacja":
            mv = time_opt(mt[k], 0)
            if mv != 0:
                mode_time[k] = mv
    return {
        "time": time_opt(d.get("time"), 0),
        "mode_time": mode_time,
        "order": "fixed" if d.get("order") == "fixed" else "mix",
        "per_mode": bool(d.get("per_mode")),
        "mode_rounds": {k: _int(mr[k], 1, 10, 1) for k in MODES if k in mr},
        "answer": "voice" if d.get("answer") == "voice" else "type",
        "mode_answer": {k: ma[k] for k in MODES if k in VOICE_MODES and ma.get(k) in ("type", "voice")},
        "judge": d.get("judge") if d.get("judge") in ("rotate", "host", "vote") else "rotate",
        "lic_answer": _int(d.get("lic_answer"), 10, 120, 30),
        "lic_bid": _int(d.get("lic_bid"), 5, 60, 10),
        "lic_input": "voice" if d.get("lic_input") == "voice" else "type",     # Licytacja: odpowiadający wpisuje albo mówi na głos
        "hints": d.get("hints") is not False,
        "final_x": _int(d.get("final_x"), 1, 3, 1),
        "top_n": _int(d.get("top_n"), TOP_N_MIN, TOP_N_MAX, TOP_N),
        "top_own": phase_limit(d.get("top_own"), 15, 180, TOP_OWN),
        "top_guess": phase_limit(d.get("top_guess"), 15, 180, TOP_GUESS),
        "most_time": _int(d.get("most_time"), 30, 180, MOST_TIME),
        "titles": titles,
        "bomb_fuse": d.get("bomb_fuse") if d.get("bomb_fuse") in BOMB_FUSE else "normal",
        "buzz_answer": _int(d.get("buzz_answer"), 4, 20, 8),
        "tm_time": phase_limit(d.get("tm_time"), 60, 1800, TM_TIME),
        "tm_n": _int(d.get("tm_n"), TM_N_MIN, TM_N_MAX, TM_N),
    }


def tm_clean(raw, n, keep_empty=False):
    """Wpisy topki: teksty bez nadmiarowych spacji, max n sztuk. Pusty wpis i powtórka (ten sam tytuł) odpadają,
    chyba że keep_empty (szkic zachowuje puste miejsca, żeby wpisy zostały w swoich polach)."""
    items = [re.sub(r"\s+", " ", x if isinstance(x, str) else "").strip()[:TM_ITEM_LEN]
             for x in (raw if isinstance(raw, list) else [])[:50]]
    if keep_empty:
        return (items[:n] + [""] * n)[:n]
    out, seen = [], set()
    for x in items:
        key = norm_title(x)
        if x and key not in seen:
            seen.add(key)
            out.append(x)
    return out[:n]


# ------------------------------------------------------------ dopasowanie odpowiedzi
def norm_title(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").replace("ł", "l").replace("Ł", "L"))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"^(the|a|an) ", "", s)
    s = re.sub(r" (19|20)\d\d$", "", s)
    return s.replace(" ", "")


def lev(a, b, cap=3):
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def distance(guess, title):
    """0 = trafienie dokładne, >0 = literówka w granicach tolerancji, None = brak."""
    g, t = norm_title(guess), norm_title(title)
    if not g or not t:
        return None
    if g == t:
        return 0
    allowed = 0 if len(t) < 4 else 1 if len(t) < 9 else 2 if len(t) < 16 else 3
    d = lev(g, t, allowed)
    return d if d <= allowed else None


def is_match(guess, title):
    return distance(guess, title) is not None


def names(movie, lang):
    """Akceptowane odpowiedzi: oryginał + aliasy, a w wersji PL również polski tytuł."""
    out = [movie["title"]] + movie.get("aliases", [])
    if lang == "pl" and movie.get("pl_title"):
        pl = movie["pl_title"]
        out.append(pl)
        # "Obcy - 8. pasażer Nostromo", "Dziedzictwo. Hereditary": wystarczy człon główny
        head = re.split(r"\s+[-\u2013:]\s+|:\s+|\.\s+", pl, maxsplit=1)[0].strip()
        if head != pl and len(norm_title(head)) >= 3:
            out.append(head)
    return out


def movie_distance(guess, movie, lang):
    ds = [d for d in (distance(guess, n) for n in names(movie, lang)) if d is not None]
    return min(ds) if ds else None


def best_movie(guess, movies, lang):
    """Najlepiej pasujący film z listy (dokładne trafienie wygrywa z literówką; remis = brak)."""
    scored = sorted((d, m["id"]) for m in movies for d in [movie_distance(guess, m, lang)] if d is not None)
    if not scored:
        return None
    if len(scored) > 1 and scored[0][0] == scored[1][0] and scored[0][0] > 0:
        return None
    return next(m for m in movies if m["id"] == scored[0][1])


# --------------------------------------------------------------------- dane pakietu
def load_pack(con, pack_id):
    movies = []
    posters = {r[0] for r in con.execute(
        "SELECT p.movie_id FROM posters p JOIN movies m ON m.id=p.movie_id WHERE m.pack_id=?", (pack_id,))}
    try:
        music = {r[0]: r[1] for r in con.execute(
            "SELECT mu.movie_id, mu.dur FROM music mu JOIN movies m ON m.id=mu.movie_id WHERE m.pack_id=?", (pack_id,))}
    except sqlite3.OperationalError:     # baza sprzed migracji (bez tabeli music)
        music = {}
    quotes = {}
    for q in con.execute("SELECT q.id, q.movie_id, q.text, q.lang FROM quotes q JOIN movies m ON m.id=q.movie_id "
                         "WHERE m.pack_id=? ORDER BY q.id", (pack_id,)):
        quotes.setdefault(q["movie_id"], []).append({"id": q["id"], "text": q["text"], "lang": q["lang"] or ""})
    for m in con.execute("SELECT * FROM movies WHERE pack_id=? ORDER BY id", (pack_id,)).fetchall():
        fr = db.game_frames(con, m["id"]) if m["status"] == "ok" else None
        try:
            cast = json.loads(m["cast_json"] or "[]")
        except ValueError:
            cast = []
        zf = db.game_zoom_frame(con, m["id"]) if m["status"] == "ok" else None
        movies.append({"id": m["id"], "title": m["title"], "year": m["year"], "pl_title": m["pl_title"] or "",
                       "aliases": db.split_aliases(m["aliases"]), "quotes": quotes.get(m["id"], []),
                       "frames": fr, "zoom_frame": zf, "poster": m["id"] in posters, "cast": cast,
                       "music": m["id"] in music, "music_dur": round(float(music.get(m["id"]) or 0), 2) or None})
    return movies


def load_questions(con, pack_id, kind="licytacja"):
    """Pytania licytacji (kind='licytacja') albo kategorie Bomby (kind='bomba')."""
    out = []
    cols = {c[1] for c in con.execute("PRAGMA table_info(questions)")}
    if "kind" in cols:
        rows = con.execute("SELECT * FROM questions WHERE pack_id=? AND IFNULL(kind,'licytacja')=? ORDER BY id",
                           (pack_id, kind))
    else:   # baza sprzed migracji: same pytania licytacji
        rows = con.execute("SELECT * FROM questions WHERE pack_id=? ORDER BY id", (pack_id,)) if kind == "licytacja" else []
    for r in rows:
        try:
            ans = json.loads(r["answers"] or "[]")
        except ValueError:
            ans = []
        if r["prompt_pl"] or r["prompt_en"]:
            raw = r["actors"] if "actors" in r.keys() else None
            out.append({"id": r["id"], "prompt_pl": r["prompt_pl"], "prompt_en": r["prompt_en"],
                        "answers": ans, "actors": parse_actors(raw)})
    return out




# -------------------------------------------------------- zdjęcia aktorów przy pytaniu
# dopasowanie nazwisk z polskich odmian ("z Tomem Hanksem") i jawny wybór w panelu
_ACTOR_ENDINGS = ("owie", "ami", "ach", "ego", "emu", "owi", "iem", "ów", "om", "em", "im", "ym", "ie")


def parse_actors(raw):
    """None = wykrywaj automatycznie, lista id = jawny wybór (pusta = bez zdjęcia)."""
    if raw is None or raw == "" or raw == "auto":
        return None
    if isinstance(raw, (list, tuple)):
        vals = raw
    else:
        try:
            vals = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if vals is None or vals == "auto":
            return None
    if not isinstance(vals, list):
        return None
    out, seen = [], set()
    for x in vals:
        try:
            i = int(x)
        except (TypeError, ValueError):
            continue
        if i > 0 and i not in seen:
            seen.add(i)
            out.append(i)
        if len(out) >= 3:
            break
    return out


def fold_text(s):
    """Jak norm_title, ale zostawia spacje: do szukania imion w zdaniu pytania."""
    s = unicodedata.normalize("NFKD", (s or "").replace("ł", "l").replace("Ł", "L"))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def actor_stems(word):
    """Rdzeń imienia/nazwiska: Hanksem -> hanks, Angeliną -> angelina (po fold), Carpentera -> carpenter."""
    w = fold_text(word)
    if not w:
        return set()
    out = {w}
    for e in _ACTOR_ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 3:
            out.add(w[:-len(e)])
    if w.endswith("a") and len(w) >= 5:
        out.add(w[:-1])
    if w.endswith("u") and len(w) >= 5:
        out.add(w[:-1])
    return out


def _name_parts(name):
    return [t for t in fold_text(name).split() if len(t) >= 2]


def load_actor_catalog(con):
    """Aktorzy, dla których jest prawdziwe zdjęcie (id + nazwa). Brak tabeli -> pusta lista."""
    try:
        rows = con.execute("SELECT id, name FROM actor_photos WHERE length(image) >= 800 ORDER BY id").fetchall()
    except sqlite3.OperationalError:
        return []
    return [{"id": r["id"], "name": r["name"] or ""} for r in rows if r["name"]]


def actors_from_movies(movies, extra=None):
    """Uzupełnia katalog nazwami z obsady (photo_id), np. gdy nie ma globalnej listy."""
    by = {}
    for a in extra or []:
        if a and a.get("id") and a.get("name"):
            by[int(a["id"])] = {"id": int(a["id"]), "name": a["name"]}
    for m in movies or []:
        for c in m.get("cast") or []:
            if not isinstance(c, dict):
                continue
            try:
                i = int(c.get("photo_id") or 0)
            except (TypeError, ValueError):
                i = 0
            if i and i not in by and (c.get("name") or "").strip():
                by[i] = {"id": i, "name": (c.get("name") or "").strip()}
    return list(by.values())


def match_actor_photos(prompt_pl, prompt_en, catalog, limit=3):
    """Znajduje w treści pytania (PL i EN) aktorów, których mamy na zdjęciach. Max `limit`.

    Imię+nazwisko (także w odmianie: "z Tomem Hanksem") albo jednoznaczne samo nazwisko
    ("Filmy Almodóvara"). Wieloznaczne nazwiska bez imienia są pomijane.
    """
    catalog = [a for a in (catalog or []) if a.get("id") and (a.get("name") or "").strip()]
    if not catalog:
        return []
    hay = (fold_text(prompt_pl) + " " + fold_text(prompt_en)).strip()
    words = [w for w in hay.split() if w]
    if not words:
        return []
    stems = [actor_stems(w) for w in words]
    last_hits = {}
    parsed = []
    for a in catalog:
        parts = _name_parts(a["name"])
        if not parts:
            continue
        last, firsts = parts[-1], parts[:-1]
        lst = actor_stems(last)
        parsed.append((a, firsts, lst))
        for st in lst:
            if len(st) >= 4:
                last_hits[st] = last_hits.get(st, 0) + 1

    def unique_last(lst, mononym=False):
        need = 4 if mononym else 5
        return any(len(st) >= need and last_hits.get(st, 0) == 1 for st in lst)

    found, seen = [], set()
    for a, firsts, last_st in parsed:
        idxs = [i for i, st in enumerate(stems) if st & last_st]
        if not idxs:
            continue
        close = False
        if firsts:
            for i in idxs:
                window = stems[max(0, i - 3):i + 1]  # imię tuż przed albo w tym samym oknie
                # tylko słowa przed nazwiskiem, nie samo nazwisko
                window = stems[max(0, i - 3):i]
                for f in firsts:
                    fs = actor_stems(f)
                    if any(st & fs for st in window):
                        close = True
                        break
                if close:
                    break
        if not close and not unique_last(last_st, mononym=not firsts):
            continue
        if a["id"] in seen:
            continue
        seen.add(a["id"])
        found.append((min(idxs), a))
        if len(found) >= limit * 2:
            break
    found.sort(key=lambda x: x[0])
    return [a for _, a in found[:limit]]


def question_faces(q, catalog, limit=3):
    """Zdjęcia do karty pytania. Jawna lista w q['actors'] nadpisuje lub wyłącza wykrywanie."""
    catalog = catalog or []
    by_id = {int(a["id"]): a for a in catalog if a.get("id")}
    explicit = q.get("actors") if isinstance(q, dict) else None
    if explicit is not None:
        ids = parse_actors(explicit) or []
    else:
        ids = [a["id"] for a in match_actor_photos(
            (q or {}).get("prompt_pl") or "", (q or {}).get("prompt_en") or "", catalog, limit=limit)]
    out = []
    for i in ids[:limit]:
        a = by_id.get(int(i))
        if a:
            out.append({"id": int(a["id"]), "name": a.get("name") or "", "photo": f"/actor/{int(a['id'])}.jpg"})
    return out


def remake_close(a, b):
    """Dwa znormalizowane tytuły to ta sama franczyza w różnych wydaniach: identyczne albo różnią się o jedną literę
    (Sematary/Cemetery odpada, ale 'saw'/'chain saw' normalizacja już sklei). Dopisek na końcu lub na początku
    ('Halloween' vs 'Halloween II', 'Scream' vs 'Scream 2') to NIE remake, więc przedrostek i przyrostek odpadają."""
    if a == b:
        return True
    if min(len(a), len(b)) < 10 or abs(len(a) - len(b)) > 1:
        return False
    if a.startswith(b) or b.startswith(a) or a.endswith(b) or b.endswith(a):
        return False
    return lev(a, b, 1) <= 1


def remake_tags(items):
    """Etykiety dla remake'ów w jednej liście (Ułóż po kolei).

    Dwie wersje tego samego tytułu (po normalizacji oryginału albo polskiego tytułu)
    dostają 'starszy' / 'nowszy'. Trzy i więcej: rok jako napis, bo dwa 'nowszy'
    nic by nie rozróżniły.
    """
    rows = list(items or [])
    n = len(rows)
    keys = []
    for m in rows:
        ks = set()
        t = norm_title(m.get("title") or "")
        if t:
            ks.add(t)
        pl = norm_title(m.get("pl_title") or "")
        if pl:
            ks.add(pl)
        keys.append(ks)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        for j in range(i + 1, n):
            if keys[i] and keys[j] and (keys[i] & keys[j] or any(remake_close(x, y) for x in keys[i] for y in keys[j])):
                union(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    tags = {}
    for g in groups.values():
        dated = [i for i in g if rows[i].get("year") is not None]
        years = {int(rows[i]["year"]) for i in dated}
        if len(dated) < 2 or len(years) < 2:
            continue
        dated.sort(key=lambda i: (int(rows[i]["year"]), rows[i].get("id") or 0))
        if len(dated) == 2:
            tags[rows[dated[0]]["id"]] = "starszy"
            tags[rows[dated[1]]["id"]] = "nowszy"
        else:
            for i in dated:
                tags[rows[i]["id"]] = str(int(rows[i]["year"]))
    return tags


def pack_data(con, pack):
    d = dict(pack)
    d["questions"] = load_questions(con, d["id"])
    d["bombs"] = load_questions(con, d["id"], "bomba")
    d["actors"] = load_actor_catalog(con)
    return d


def fallback_question(movies):
    """Bez własnych pytań: "Ile filmów z tego pakietu wymienisz?" - odpowiedzi to filmy pakietu."""
    return {"id": 0, "prompt_pl": "Ile filmów z tego pakietu wymienisz?",
            "prompt_en": "How many films from this pack can you name?",
            "answers": [{"text": m["title"], "aliases": ([m["pl_title"]] if m["pl_title"] else []) + m["aliases"],
                         "pl": m["pl_title"]} for m in movies]}


def answer_names(a):
    """Wszystkie akceptowane brzmienia: oryginał, polski tytuł, aliasy i człon główny
    (np. "Lśnienie" z "Lśnienie - The Shining"). Język UI / ustawienie tytułów nie zawęża listy —
    to samo dopasowanie jest używane na żywo i przy ocenie rundy."""
    out, seen = [], set()
    def add(s):
        s = (s or "").strip()
        if not s:
            return
        k = norm_title(s)
        if not k or k in seen:
            return
        seen.add(k)
        out.append(s)
        head = re.split(r"\s+[-\u2013:]\s+|:\s+|\.\s+", s, maxsplit=1)[0].strip()
        hk = norm_title(head)
        if head != s and len(hk) >= 3 and hk not in seen:
            seen.add(hk)
            out.append(head)
    if isinstance(a, dict):
        add(a.get("text"))
        for x in a.get("aliases") or []:
            add(x)
        add(a.get("pl"))
    return out


def answer_distance(guess, a):
    ds = [d for d in (distance(guess, n) for n in answer_names(a)) if d is not None]
    return min(ds) if ds else None


def best_answer(guess, answers, idxs):
    scored = sorted((d, i) for i in idxs for d in [answer_distance(guess, answers[i])] if d is not None)
    if not scored:
        return None
    if len(scored) > 1 and scored[0][0] == scored[1][0] and scored[0][0] > 0:
        return None
    return scored[0][1]


def top_need(cfg=None):
    if not cfg:
        return TOP_N
    return _int(cfg.get("top_n"), TOP_N_MIN, TOP_N_MAX, TOP_N)


def top_score(guess, truth):
    """Za każdy film: N pkt za dokładne miejsce, -1 za każde miejsce odchyłki (min. 0). Maks. N*N."""
    n = len(truth)
    pos = {mid: i for i, mid in enumerate(truth)}
    return sum(max(0, n - abs(i - pos[mid])) for i, mid in enumerate(guess) if mid in pos)


def top_assign(pids, rng=None):
    """Cykl: każdy zgaduje dokładnie jednego innego. Przy 2 osobach — siebie nawzajem. Przy 1 — pusty."""
    ids = list(pids)
    if len(ids) < 2:
        return {}
    (rng or random).shuffle(ids)
    return {ids[i]: ids[(i + 1) % len(ids)] for i in range(len(ids))}


def merge_packs(con, pack_ids):
    """Składa multi-pakiet Custom z wybranych pakietów. Duplikaty tytułów (norm+rok) odpadają (zostaje pierwszy, z bogatszymi danymi jeśli się da)."""
    ids, seen_id = [], set()
    for x in pack_ids or []:
        try:
            i = int(x)
        except (TypeError, ValueError):
            continue
        if i > 0 and i not in seen_id:
            seen_id.add(i)
            ids.append(i)
    packs = []
    for i in ids:
        row = con.execute("SELECT * FROM packs WHERE id=?", (i,)).fetchone()
        if row:
            packs.append(dict(row))
    if not packs:
        raise ValueError("no packs")
    movies, questions, bombs, seen, qseen = [], [], [], {}, set()
    for p in packs:
        for m in load_pack(con, p["id"]):
            key = (db.norm_title(m["title"]), m.get("year") or -1)
            old = seen.get(key)
            if old is None:
                seen[key] = m
                movies.append(m)
            else:
                # zachowaj wersję z większą liczbą danych (kadry/obsada/plakat)
                score = lambda x: (1 if x.get("frames") else 0) + (1 if x.get("poster") else 0) + (1 if len(x.get("cast") or []) >= 3 else 0) + (1 if x.get("zoom_frame") else 0)
                if score(m) > score(old):
                    movies[movies.index(old)] = m
                    seen[key] = m
        for q in load_questions(con, p["id"]):
            if q["id"] not in qseen:
                qseen.add(q["id"])
                questions.append(q)
        for q in load_questions(con, p["id"], "bomba"):
            if q["id"] not in qseen:
                qseen.add(q["id"])
                bombs.append(q)
    names = [p["name"] for p in packs]
    pack = {
        "id": "custom", "slug": "custom", "name": "Custom", "name_en": "Custom",
        "description": " + ".join(names),
        "description_en": " + ".join(p.get("name_en") or p["name"] for p in packs),
        "color": packs[0]["color"] if packs else "#1B1712",
        "modes_off": "", "questions": questions, "bombs": bombs, "source_ids": [p["id"] for p in packs],
        "actors": load_actor_catalog(con),
    }
    return pack, movies


def custom_list_entry(con):
    """Wirtualny pakiet na końcu listy (nie jest wierszem w packs)."""
    n = con.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
    thumbs = [r[0] for r in con.execute(
        "SELECT f.id FROM frames f JOIN movies m ON m.id=f.movie_id "
        "WHERE IFNULL(f.kind,'kadry')!='zoom' ORDER BY m.pack_id, f.id LIMIT 6")]
    return {
        "id": "custom", "slug": "custom", "name": "Custom", "name_en": "Custom",
        "description": "Złóż własne multi-pakiet z kilku istniejących.",
        "description_en": "Build a multi-pack from the packs you already have.",
        "color": "#1B1712", "playable": n, "total": n, "thumbs": thumbs[:3],
        "modes": [k for k in MODES], "custom": True,
    }


def availability(pack, movies, has_key, cfg=None):
    off = set(filter(None, (pack.get("modes_off") or "").split(",")))
    framed = sum(1 for m in movies if m["frames"])
    zoomed = sum(1 for m in movies if m.get("zoom_frame") or m["frames"])
    years = {m["year"] for m in movies if m["year"]}
    tn = top_need(cfg)
    info = {
        "kadry": (framed, 1, "frames"),
        "zoom": (zoomed, 1, "frames"),
        "licytacja": (len(pack.get("questions") or []) or (1 if len(movies) >= 5 else 0), 1, "questions"),
        "rok": (sum(1 for m in movies if m["year"]), 3, "years"),
        "kolejnosc": (len(years), ORDER_N, "years"),
        "plakat": (sum(1 for m in movies if m["poster"]), 3, "posters"),
        "aktorzy": (sum(1 for m in movies if len(m["cast"]) >= 3), 3, "cast"),
        "top": (len(movies), tn, "movies"),
        "bomba": (len(pack.get("bombs") or []), 1, "bombs"),
        "hotbuzz": (sum(1 for m in movies if m.get("music")), BUZZ_MIN_MUSIC, "music"),
    }
    out = {}
    for k in MODES:
        have, need, what = info[k]
        ok = have >= need and k not in off
        reason = None if ok else "disabled" if k in off else what
        out[k] = {"ok": ok, "have": have, "need": need, "reason": reason}
    return out


# --------------------------------------------------------------------- pokój
class Room:
    def __init__(self, code, pack, movies, rounds, avail, kind="pack"):
        self.code, self.pack, self.movies, self.avail = code, pack, movies, avail
        self.actors = actors_from_movies(movies, pack.get("actors") if isinstance(pack, dict) else None)
        if kind in ("filmrun", "bridge"):
            kind = "most"
        self.kind = kind
        self.modes = [kind] if kind in STANDALONE else [k for k in MODES if avail.get(k, {}).get("ok")]
        self.rounds = max(1, min(int(rounds or 10), MAX_ROUNDS))
        self.cfg = norm_settings({})
        self.players = {}
        self.host = None
        self.phase = "lobby"
        self.round = 0
        self.plan = []
        self.task = None
        self.t0 = 0
        self.feed = []
        self.created = self.touched = time.time()
        self.version = 0

    # --- gracze
    def add_player(self, name):
        name = re.sub(r"\s+", " ", name or "").strip()[:18] or "Gracz"
        taken = {p["name"].lower() for p in self.players.values()}
        base, n = name, 2
        while name.lower() in taken:
            name, n = f"{base} {n}", n + 1
        pid = secrets.token_hex(4)
        self.players[pid] = {"id": pid, "name": name, "score": 0, "token": secrets.token_urlsafe(12),
                             "seen": time.time(), "got": None, "ans": None, "wrong": 0, "history": []}
        if not self.host:
            self.host = pid
        self.event("join", name)
        return self.players[pid]

    def event(self, kind, name, pts=None):
        self.feed.append({"t": time.time(), "k": kind, "name": name, "pts": pts})
        del self.feed[:-12]
        self.version += 1

    def active(self):
        now = time.time()
        return [p for p in self.players.values() if now - p["seen"] < 20]

    def on(self, p):
        return p is not None and time.time() - p["seen"] < 20

    # --- ustawienia
    def configure(self, modes=None, rounds=None, settings=None):
        if self.phase not in ("lobby", "final"):
            return
        if modes is not None:
            live = self.live_avail()
            chosen = list(dict.fromkeys(k for k in modes if k in MODES and live.get(k, {}).get("ok")))
            if chosen:
                self.modes = chosen          # kolejność gospodarza (ważna przy order="fixed")
        if rounds is not None:
            self.rounds = _int(rounds, 1, MAX_ROUNDS, self.rounds)
        if settings is not None:
            self.cfg = norm_settings(settings)
            if not self.standalone():
                self.avail = availability(self.pack, self.movies, False, self.cfg)
                if self.modes:
                    self.modes = [k for k in self.modes if self.avail.get(k, {}).get("ok")] or                                  [k for k in MODES if self.avail.get(k, {}).get("ok")]
        self.version += 1

    def live_avail(self):
        """Dostępność trybów z uwzględnieniem liczby graczy: Bomba wymaga trzech (dwóch z bombą i sędziego)."""
        av = dict(self.avail)
        if "bomba" in av and not self.standalone():
            n = len(self.online_ids())
            if av["bomba"].get("ok") and n < BOMB_MIN_PLAYERS:
                av["bomba"] = {"ok": False, "have": n, "need": BOMB_MIN_PLAYERS, "reason": "players"}
        return av

    def eff_modes(self):
        if self.standalone():
            return list(self.modes)
        av = self.live_avail()
        return [k for k in self.modes if av.get(k, {}).get("ok")]

    def standalone(self):
        """Gry osobne (Filmrun, Topmaker): nie używają trybów pakietu."""
        return self.kind in STANDALONE

    def total_rounds(self):
        c = self.cfg
        if c["per_mode"]:
            return min(MAX_ROUNDS, sum(c["mode_rounds"].get(k, 1) for k in self.eff_modes()))
        return self.rounds

    def plan_modes(self):
        c, ms = self.cfg, self.eff_modes()
        if c["per_mode"]:
            seq = [k for k in ms for _ in range(c["mode_rounds"].get(k, 1))][:MAX_ROUNDS]
            return random.sample(seq, len(seq)) if c["order"] == "mix" else seq
        order = random.sample(ms, len(ms)) if c["order"] == "mix" else ms
        return [order[i % len(order)] for i in range(self.rounds)]

    def timing(self, t):
        """(czas rundy, krok): krok = czas etapu kadru / jednego aktora / tury licytacji."""
        mode, c = t["mode"], self.cfg
        if mode == "licytacja":
            return c["lic_answer"], c["lic_bid"]
        if mode == "topmaker":
            return (None if c["tm_time"] == -1 else c["tm_time"]), None
        if mode in ("most", "bomba", "hotbuzz"):
            return None, None
        if mode == "top":
            own, guess = c["top_own"], c["top_guess"]
            return (None if own == -1 else own), (None if guess == -1 else guess)
        s = c["mode_time"][mode] if mode in c["mode_time"] else c["time"]
        if s == -1:
            return None, None
        if mode == "aktorzy":
            dur = s or ACTOR_SECONDS * len(t["cast"])
            return dur, round(dur / len(t["cast"]), 2)
        dur = s or DURATION.get(mode, 30)
        return dur, (round(dur / 3, 2) if mode == "kadry" else None)

    def is_voice(self, mode):
        # Odpowiedzi na głos przy zgadywaniu tytułów zostały usunięte.
        # Licytacja: ustawienie lic_input. "voice" = odpowiadający tylko mówi, a pozostali oceniają
        # (timer od przeciwnika + werdykt, sędzia może odhaczać odpowiedzi z listy).
        return mode == "licytacja" and self.cfg.get("lic_input") == "voice"

    # --- przebieg
    def start(self):
        if not self.standalone() and not self.eff_modes():
            raise ValueError("players" if "bomba" in self.modes else "no modes")
        used, self.plan = set(), []
        modes = [self.kind] * self.rounds if self.standalone() else self.plan_modes()
        for mode in modes:
            t = self.make_task(mode, used)
            if t:
                t["dur"], t["step"] = self.timing(t)
                if mode == "top":
                    t["own_dur"], t["guess_dur"] = t["dur"], t["step"]
                    t["dur"] = t["own_dur"]
                elif mode == "topmaker":
                    t["write_dur"] = t["dur"]
                self.plan.append(t)
        for p in self.players.values():
            p.update(score=0, history=[])
        self.round = 0
        self.feed = []
        self.begin_round()

    def pick(self, pool, used):
        fresh = [m for m in pool if m["id"] not in used] or pool
        m = random.choice(fresh)
        used.add(m["id"])
        return m

    def make_task(self, mode, used):
        ms = self.movies
        if mode == "kadry":
            m = self.pick([x for x in ms if x["frames"]], used)
            return {"mode": mode, "movie": m}
        if mode == "zoom":
            m = self.pick([x for x in ms if x.get("zoom_frame") or x["frames"]], used)
            frame = m.get("zoom_frame") or (m["frames"][1] if m.get("frames") else None)
            return {"mode": mode, "movie": m, "frame": frame,
                    "ox": round(random.uniform(.3, .7), 3), "oy": round(random.uniform(.3, .7), 3)}
        if mode == "plakat":
            m = self.pick([x for x in ms if x["poster"]], used)
            return {"mode": mode, "movie": m, "style": random.choice(["pix", "tiles"]), "seed": random.randint(1, 10**6)}
        if mode == "aktorzy":
            m = self.pick([x for x in ms if len(x["cast"]) >= 3], used)
            raw = m["cast"][-MAX_ACTORS:]      # w bazie już w kolejności odsłaniania (gwiazda na końcu)
            return {"mode": mode, "movie": m, "cast": cast_view(raw)}
        if mode == "top":
            n = top_need(self.cfg)
            if len(ms) < n:
                return None
            items = random.sample(ms, n)
            return {"mode": mode, "items": items, "sub": "own", "own": {}, "guess": {}, "targets": {}}
        if mode == "topmaker":
            import topmaker_tasks
            pool = topmaker_tasks.TASKS
            fresh = [x for x in pool if ("tm", x["id"]) not in used] or pool
            task = random.choice(fresh)
            used.add(("tm", task["id"]))
            return {"mode": mode, "task": task, "n": self.cfg["tm_n"], "sub": "write", "drafts": {}, "tops": {},
                    "order": [], "votes": {}, "result": None}
        if mode == "most":
            import most
            pair = most.pick_filmrun_pair(db.connect(), ms, lang="pl")
            return {"mode": mode, "start": pair["start"], "goal": pair["goal"],
                    "started": {}, "stopped": {}, "winner": None}
        if mode == "rok":
            m = self.pick([x for x in ms if x["year"]], used)
            return {"mode": mode, "movie": m}
        if mode == "kolejnosc":
            by_year = {}
            for x in random.sample(ms, len(ms)):
                if x["year"] and x["year"] not in by_year:
                    by_year[x["year"]] = x
            items = random.sample(list(by_year.values()), ORDER_N)
            return {"mode": mode, "items": items}
        if mode == "licytacja":
            qs = self.pack.get("questions") or []
            fresh = [q for q in qs if ("q", q["id"]) not in used] or qs
            q = random.choice(fresh) if fresh else fallback_question(ms)
            used.add(("q", q["id"]))
            return {"mode": mode, "q": q, "bids": [], "bidder": None, "bid": 0, "found": [], "type_end": None}
        if mode == "bomba":
            qs = self.pack.get("bombs") or []
            if not qs:
                return None
            fresh = [q for q in qs if ("b", q["id"]) not in used] or qs
            q = random.choice(fresh)
            used.add(("b", q["id"]))
            return {"mode": mode, "q": q}
        if mode == "hotbuzz":
            pool = [x for x in ms if x.get("music")]
            if not pool:
                return None
            m = self.pick(pool, used)
            return {"mode": mode, "movie": m, "clip": f"/music/{m['id']}.mp3",
                    "clip_len": float(m.get("music_dur") or CLIP_DEFAULT)}
        return None

    @property
    def mode(self):
        return self.task["mode"] if self.task else None

    def duration(self):
        d = self.task.get("dur") if self.task else None
        return d if d is not None else 0

    def has_timer(self):
        """Czy ta faza rundy ma odliczanie (False = gospodarz kończy rundę)."""
        d = self.task.get("dur") if self.task else None
        return d is not None and d > 0

    def reveal_manual(self):
        """Czy ekran wyników czeka na gospodarza (bez automatycznego przejścia).
        Topka i Ułóż po kolei zawsze: dwie kolumny wyników trzeba spokojnie przeczytać.
        Pozostałe tryby: gdy runda była bez limitu czasu (Filmrun ma własny rytm)."""
        if not self.task:
            return False
        if self.mode in MANUAL_REVEAL:
            return True
        return self.task.get("dur") is None and self.mode not in ("most", "licytacja")

    def mult(self):
        return self.cfg["final_x"] if self.plan and self.round == len(self.plan) - 1 else 1

    def begin_round(self):
        t = self.task = self.plan[self.round]
        self.phase, self.t0 = "round", time.time()
        for p in self.players.values():
            p["got"], p["ans"], p["wrong"] = None, None, 0
        pl = list(self.players)
        t["voice"] = self.is_voice(t["mode"])
        t["judge0"] = pl[self.round % len(pl)] if pl else None     # sędzia rotuje co rundę
        if t["mode"] == "licytacja":
            s = random.randrange(len(pl)) if pl else 0
            t.update(order=pl[s:] + pl[:s], turn=0, passed=[], leader=None, bids=[], bid=0, bidder=None,
                     found=[], type_end=None, done_at=None, turn_end=self.t0 + t["step"])
        elif t["mode"] == "top":
            t.update(sub="own", own={}, guess={}, targets={})
            t["dur"] = t["own_dur"] if "own_dur" in t else self.cfg["top_own"]
        elif t["mode"] == "topmaker":
            t.update(sub="write", drafts={}, tops={}, order=[], votes={}, result=None, n=self.cfg["tm_n"],
                     dur=t.get("write_dur", self.cfg["tm_time"] if self.cfg["tm_time"] != -1 else None))
        elif t["mode"] == "most":
            t.setdefault("started", {})
            t.setdefault("stopped", {})
            t["winner"] = None
        elif t["mode"] == "bomba":
            t.update(sub="join", joined=[], judge=None, order=[], holder=None, join_end=self.t0 + BOMB_JOIN_SECONDS,
                     passes=0, answers={}, wrong={}, lit_at=None, fuse=None, fuse_end=None, heat_at=[], last=None,
                     last_at=0.0, loser=None, exploded=False, aborted=None, gone_since=None, fuse_left=None, heat_left=None)
        elif t["mode"] == "hotbuzz":
            t.update(sub="ready", ready=[], offset=0.0, play_start=None, buzzer=None, answer_end=None,
                     locked=[], tries=[], winner=None, win_pts=0, buzz_pos=0.0)
        elif t["voice"]:
            t.update(claims=[], peek=[])
        if t.get("dur") is None:
            if t["mode"] == "kadry":
                t["stage"] = 0
            elif t["mode"] == "aktorzy":
                t["shown"] = 1
        self.version += 1

    # --- sędziowanie (tryb "na głos")
    def online_ids(self):
        return [pid for pid, p in self.players.items() if self.on(p)]

    def judge(self):
        """Sędzia rundy (None = głosowanie). Rozłączony sędzia -> gospodarz -> pierwszy obecny."""
        if self.cfg["judge"] == "vote":
            return None
        j = self.host if self.cfg["judge"] == "host" else self.task.get("judge0")
        if not self.on(self.players.get(j)):
            j = self.host if self.on(self.players.get(self.host)) else next(iter(self.online_ids()), None)
        return j

    def voters(self, claimant):
        others = [pid for pid in self.online_ids() if pid != claimant]
        if not others:
            return [claimant]                  # gra solo: oceniasz się sam
        if self.cfg["judge"] == "vote":
            return others
        j = self.judge()
        return [j] if j and j != claimant else others

    def solo(self):
        return len(self.online_ids()) <= 1

    def plays(self, p):
        """Czy gracz zgaduje w tej rundzie na głos (sędzia nie zgaduje)."""
        t = self.task
        if p["id"] in t.get("peek", []):
            return False
        return self.cfg["judge"] == "vote" or self.solo() or p["id"] != self.judge()

    def pending(self, pid):
        return next((c for c in self.task.get("claims", []) if c["pid"] == pid and c["st"] == "wait"), None)

    def resolve(self, c):
        if c["pid"] not in self.players:
            c["st"] = "gone"
            return
        vs = self.voters(c["pid"])
        yes = sum(1 for v in vs if c["votes"].get(v) is True)
        no = sum(1 for v in vs if c["votes"].get(v) is False)
        if yes * 2 > len(vs):
            c["st"] = "ok"
            self.award(self.players[c["pid"]], c["el"])
        elif no * 2 >= len(vs) and no:
            c["st"] = "no"
            self.players[c["pid"]]["wrong"] += 1
            self.event("wrong", self.players[c["pid"]]["name"])

    def sees_solution(self, p):
        t = self.task
        if not p or not t.get("voice") or t["mode"] not in TITLE_MODES:
            return False
        if p["got"] or p["id"] in t["peek"]:
            return True
        if self.solo():
            return bool(self.pending(p["id"]))
        return self.cfg["judge"] != "vote" and p["id"] == self.judge()

    def lic_judge(self):
        t, b = self.task, self.task["bidder"]
        j = self.judge()
        if j is None or j == b:
            j = self.host if self.host != b and self.on(self.players.get(self.host)) else \
                next((pid for pid in self.online_ids() if pid != b), None)
        return j

    def can_count(self, p):
        t = self.task
        if not p or not t.get("voice") or not t["bidder"]:
            return False
        others = [pid for pid in self.online_ids() if pid != t["bidder"]]
        if not others:
            return p["id"] == t["bidder"]
        if self.cfg["judge"] == "vote":
            return p["id"] != t["bidder"]
        return p["id"] == self.lic_judge()

    # --- punkty
    def title_points(self, t, el):
        mode, step = t["mode"], t["step"]
        if mode == "kadry":
            if t.get("dur") is None or not step:
                stage = min(2, int(t.get("stage") or 0))
                return STAGE_POINTS[stage], stage
            stage = min(2, int(el // step))
            within = (el - stage * step) / step
            return int(STAGE_POINTS[stage] * (1 - 0.5 * min(1, within))), stage
        if mode == "aktorzy":
            if t.get("dur") is None or not step:
                k = min(len(t["cast"]), int(t.get("shown") or 1))
                return max(250, 1000 - 150 * (k - 1)), k
            k = min(len(t["cast"]), int(el // step) + 1)
            return max(250, 1000 - 150 * (k - 1)), k
        top = TITLE_MAX.get(mode, 1000)
        if not t.get("dur"):
            return top, 0
        return int(top * (1 - 0.7 * min(1, el / t["dur"]))), 0

    def award(self, p, el):
        order = sum(1 for q in self.players.values() if q["got"])
        pts, stage = self.title_points(self.task, el)
        pts = (pts + (FIRST_BONUS if order == 0 else 0)) * self.mult()
        p["got"] = {"points": pts, "stage": stage, "secs": round(el, 1), "order": order + 1}
        p["score"] += pts
        self.event("guess", p["name"], pts)
        return pts

    def tick(self):
        now = time.time()
        if self.phase == "round":
            el, t, act = now - self.t0, self.task, self.active()
            if t["mode"] == "licytacja":
                if t["bidder"] is None:
                    self.lic_tick(now)
                elif t.get("sub") in ("timed", "verdict") and self._lic_verdict_ready():
                    self._lic_apply_votes()
                    self.end_round()
                elif self._lic_matched() >= (t.get("bid") or 0) > 0:
                    if not t.get("done_at"):
                        t["done_at"] = now
                        self.version += 1
                    elif now >= t["done_at"] + LIC_DONE_DELAY:
                        t["success"] = True
                        self.end_round()
                elif t.get("timer_started") and t.get("type_end") and now >= t["type_end"] and t.get("sub") != "verdict":
                    self._lic_to_verdict()
            elif t["voice"]:
                for c in t["claims"]:
                    if c["st"] == "wait":
                        self.resolve(c)
                if self.phase != "round":
                    return
                pend = [c for c in t["claims"] if c["st"] == "wait"]
                players = [p for p in act if self.plays(p)]
                if el >= self.duration() + JUDGE_GRACE:
                    for c in pend:
                        c["st"] = "late"
                    self.end_round()
                elif not pend and (el >= self.duration() or (players and all(p["got"] for p in players))):
                    self.end_round()
            elif t["mode"] == "top":
                if t.get("sub") == "own":
                    if self.has_timer() and (el >= self.duration() or (act and all(p["id"] in t["own"] for p in act))):
                        self.top_to_guess()
                elif self.has_timer() and (el >= self.duration() or (act and all(p["id"] in t["guess"] for p in act))):
                    self.end_round()
            elif t["mode"] == "topmaker":
                if t.get("sub") == "write":
                    everyone = list(self.players)
                    if (self.has_timer() and el >= self.duration()) or (everyone and all(pid in t["tops"] for pid in everyone)):
                        self.tm_to_rate()
                elif self.tm_all_rated():
                    self.end_round()
            elif t["mode"] == "most":
                if t.get("winner"):
                    self.end_round()
            elif t["mode"] == "bomba":
                self.bomb_tick(now)
            elif t["mode"] == "hotbuzz":
                self.buzz_tick(now)
            elif self.has_timer() and (el >= self.duration() or (act and all(p["ans"] is not None or p["got"] for p in act))):
                self.end_round()
        elif self.phase == "reveal":
            if not self.reveal_manual() and now - self.t0 >= REVEAL_SECONDS + (6 if self.mode in ("kolejnosc", "licytacja", "top", "most") else 0):
                self.next()

    # --- Bomba: dwóch graczy z bombą (kto pierwszy kliknie Dołącz), trzeci to sędzia
    def bomb_judge(self):
        """Sędzia rundy. Gdy wyznaczony wyszedł: gospodarz (jeśli nie ma bomby), inaczej najwcześniej dołączony gracz bez bomby."""
        t = self.task
        j = t.get("judge")
        if j and self.on(self.players.get(j)):
            return j
        return self.bomb_pick_judge(t.get("joined") or [])

    def bomb_pick_judge(self, joined):
        cands = [pid for pid in self.online_ids() if pid not in joined]
        if self.host in cands:
            return self.host
        return cands[0] if cands else None

    def bomb_heat(self, now=None):
        """0..3: jak szybko tyka. Progi losowe w każdej rundzie, więc nie da się wyliczyć dokładnego czasu."""
        t = self.task
        if t.get("sub") != "live":
            return 0
        now = time.time() if now is None else now
        return sum(1 for x in t.get("heat_at") or [] if now >= x)

    def bomb_other(self, pid):
        j = self.task.get("joined") or []
        return next((x for x in j if x != pid), pid)

    def bomb_abort(self, reason):
        """Runda przerwana (ktoś wyszedł albo za mało graczy): zostają tylko wcześniej zdobyte +100, bez bonusu za wybuch."""
        t = self.task
        if t.get("aborted") or t.get("exploded"):
            return
        t.update(aborted=reason, sub="done")
        self.event("bombabort", "")
        self.end_round()

    def bomb_problem(self):
        """Powód przerwania rundy (None = wszystko gra): za mało graczy w dołączaniu, wyszedł gracz z bombą albo nie ma sędziego."""
        t = self.task
        if t.get("sub") == "join":
            return "players" if len(self.online_ids()) < BOMB_MIN_PLAYERS else None
        if not all(self.on(self.players.get(x)) for x in t.get("joined") or []):
            return "left"
        return "players" if self.bomb_judge() is None else None

    def bomb_tick(self, now):
        t = self.task
        sub = t.get("sub")
        if sub not in ("join", "live", "check"):
            return
        if sub == "join":
            joined = [x for x in t["joined"] if self.on(self.players.get(x))]
            if joined != t["joined"]:
                t["joined"] = joined
                self.version += 1
        bad = self.bomb_problem()
        if bad:
            # chwilowy zanik (odświeżenie karty, utrata połączenia) nie przerywa rundy od razu
            if t.get("gone_since") is None:
                t["gone_since"] = now
                self.version += 1
            elif now - t["gone_since"] >= BOMB_LEAVE_GRACE:
                return self.bomb_abort(bad)
        elif t.get("gone_since") is not None:
            t["gone_since"] = None
            self.version += 1
        if sub == "join":
            if now >= t["join_end"]:
                # brakujących dolosowujemy spośród obecnych; zawsze zostaje ktoś do sędziowania
                pool = [x for x in self.online_ids() if x not in t["joined"]]
                random.shuffle(pool)
                for pid in pool[:max(0, 2 - len(t["joined"]))]:
                    self.bomb_add(pid, auto=True)
        elif sub == "live" and t.get("fuse_end") and now >= t["fuse_end"]:
            self.bomb_explode()
        elif sub == "live" and self.bomb_heat(now) != t.get("heat_seen", 0):
            t["heat_seen"] = self.bomb_heat(now)
            self.version += 1

    def bomb_add(self, pid, auto=False):
        t = self.task
        if pid in t["joined"] or len(t["joined"]) >= 2:
            return False
        t["joined"].append(pid)
        self.event("bombjoin", self.pname(pid) or "?")
        if len(t["joined"]) == 2:
            self.bomb_light()
        self.version += 1
        return True

    def bomb_join(self, p):
        t = self.task
        if t.get("sub") != "join" or not self.on(p):
            return {"ok": False, "reason": "late"}
        if p["id"] in t["joined"]:
            return {"ok": True, "already": True}
        if not self.bomb_add(p["id"]):
            return {"ok": False, "reason": "full"}
        return {"ok": True, "joined": True}

    def bomb_light(self):
        """Dwóch graczy dołączyło: wyznaczamy sędziego, losujemy pierwszego trzymającego i zapalamy lont."""
        t = self.task
        judge = self.bomb_pick_judge(t["joined"])
        if judge is None:
            return self.bomb_abort("players")
        now = time.time()
        lo, hi = BOMB_FUSE.get(self.cfg.get("bomb_fuse"), BOMB_FUSE["normal"])
        fuse = round(random.uniform(lo, hi), 2)
        r1 = min(random.uniform(10, 16), fuse * 0.6)
        r2 = min(random.uniform(5, 8), r1 * 0.6)
        r3 = min(random.uniform(2, 3.5), r2 * 0.6)
        end = now + fuse
        t["order"] = list(t["joined"])
        t.update(judge=judge, holder=random.choice(t["joined"]), sub="live", lit_at=now, fuse=fuse, fuse_end=end,
                 heat_at=[end - r1, end - r2, end - r3])
        self.event("bomb", self.pname(t["holder"]) or "?")
        self.version += 1

    def bomb_pass(self, p):
        """Trzymający powiedział odpowiedź i klika "Podaj bombę": lont staje, sędzia ocenia."""
        t = self.task
        if t.get("sub") != "live" or p["id"] != t.get("holder"):
            return {"ok": False}
        now = time.time()
        if not t.get("fuse_end") or now >= t["fuse_end"]:
            self.bomb_explode()
            return {"ok": False, "late": True}
        t["fuse_left"] = t["fuse_end"] - now
        t["heat_left"] = [x - now for x in (t.get("heat_at") or [])]
        t["heat_seen"] = self.bomb_heat(now)
        t["sub"] = "check"
        self.event("bombcheck", p["name"])
        self.version += 1
        return {"ok": True, "paused": True}

    def bomb_verdict(self, p, yes):
        """Sędzia: Tak = bomba do drugiego gracza (+100 dla odpowiadającego), Nie = zostaje u tego samego. Lont rusza dalej."""
        t = self.task
        if t.get("sub") != "check" or p["id"] != self.bomb_judge():
            return {"ok": False}
        now = time.time()
        left = t.get("fuse_left")
        if left is None:
            return {"ok": False}
        t["fuse_end"] = now + left
        t["heat_at"] = [now + x for x in (t.get("heat_left") or [])]
        t["fuse_left"] = t["heat_left"] = None
        t["sub"] = "live"
        holder = t["holder"]
        t["last_at"] = now
        if yes:
            t["answers"][holder] = t["answers"].get(holder, 0) + 1
            t["passes"] += 1
            t["holder"] = self.bomb_other(holder)
            t["last"] = "ok"
            self.event("bombpass", self.pname(holder) or "?")
        else:
            t["wrong"][holder] = t["wrong"].get(holder, 0) + 1
            t["last"] = "bad"
            if holder in self.players:
                self.players[holder]["wrong"] += 1
            self.event("wrong", self.pname(holder) or "?")
        t["heat_seen"] = self.bomb_heat(now)
        self.version += 1
        return {"ok": True, "holder": t["holder"]}

    def bomb_explode(self):
        t = self.task
        if t.get("exploded") or t.get("aborted"):
            return
        t.update(exploded=True, sub="boom", loser=t.get("holder"))
        self.event("boom", self.pname(t["loser"]) or "?")
        self.end_round()

    # --- Hot buzz
    def buzz_pos(self, now=None):
        """Pozycja w klipie (s). Ujemna tuż po starcie: muzyka rusza za chwilę u wszystkich równo."""
        t = self.task
        now = time.time() if now is None else now
        if t.get("sub") == "play" and t.get("play_start") is not None:
            return t["offset"] + (now - t["play_start"])
        return t.get("offset") or 0.0

    def buzz_tick(self, now):
        t = self.task
        if t.get("sub") == "play" and self.buzz_pos(now) >= t["clip_len"]:
            t["offset"] = t["clip_len"]
            t["sub"] = "done"
            self.end_round()
        elif t.get("sub") == "answer" and t.get("answer_end") and now >= t["answer_end"]:
            self.buzz_miss(t["buzzer"], timeout=True)

    def buzz_resume(self):
        t = self.task
        alive = [pid for pid in self.online_ids() if pid not in t["locked"]]
        t.update(buzzer=None, answer_end=None)
        if not alive:
            t["sub"] = "done"
            return self.end_round()
        t.update(sub="play", play_start=time.time() + BUZZ_LEAD * 0.6)
        self.version += 1

    def buzz_miss(self, pid, timeout=False, text=""):
        t = self.task
        if pid and pid not in t["locked"]:
            t["locked"].append(pid)
        t["tries"].append({"pid": pid, "ok": False, "text": str(text)[:60], "timeout": bool(timeout)})
        if pid in self.players:
            self.players[pid]["wrong"] += 1
            self.event("wrong", self.players[pid]["name"])
        self.buzz_resume()

    def buzz_action(self, p, d, lang):
        t = self.task
        now = time.time()
        sub = t.get("sub")
        if d.get("ready"):
            if p["id"] not in t["ready"]:
                t["ready"].append(p["id"])
                self.version += 1
            return {"ok": True}
        if d.get("start"):
            if p["id"] != self.host or sub != "ready":
                return {"ok": False}
            t.update(sub="play", offset=0.0, play_start=now + BUZZ_LEAD)
            self.version += 1
            return {"ok": True}
        if d.get("buzz"):
            if sub != "play" or p["id"] in t["locked"]:
                return {"ok": False, "locked": p["id"] in t["locked"]}
            pos = self.buzz_pos(now)
            if pos < 0:
                return {"ok": False, "early": True}
            t.update(sub="answer", offset=min(pos, t["clip_len"]), play_start=None, buzzer=p["id"],
                     answer_end=now + self.cfg["buzz_answer"], buzz_pos=pos)
            self.event("buzz", p["name"])
            return {"ok": True, "buzzer": True}
        if "text" in d:
            if sub != "answer" or p["id"] != t["buzzer"]:
                return {"ok": False, "reason": "late"}
            text = str(d.get("text") or "")[:120]
            match_lang = "pl" if (lang == "pl" or self.cfg.get("titles") in ("pl", "both")) else lang
            if movie_distance(text, t["movie"], match_lang) is None:
                self.buzz_miss(p["id"], text=text)
                return {"ok": True, "correct": False}
            t["win_pts"] = BUZZ_POINTS
            t["winner"] = p["id"]
            t["tries"].append({"pid": p["id"], "ok": True, "text": text[:60], "timeout": False})
            t["sub"] = "done"
            self.event("guess", p["name"], t["win_pts"] * self.mult())
            self.end_round()
            return {"ok": True, "correct": True, "points": t["win_pts"] * self.mult()}
        return {"ok": False}

    # --- licytacja po kolei
    def lic_tick(self, now):
        t = self.task
        for _ in range(len(t["order"]) + 1):
            if self.phase != "round" or t["bidder"] is not None:
                return
            cur = t["order"][t["turn"]] if t["order"] else None
            p = self.players.get(cur)
            if cur is None:
                return self.lic_close()
            if p is None or not self.on(p) or now >= t["turn_end"]:
                self.lic_act(cur, None)            # czas minął / gracz wyszedł -> pas
            else:
                return

    def lic_act(self, pid, bid):
        t = self.task
        if bid is None:
            t["passed"].append(pid)
        else:
            t["bid"], t["leader"] = bid, pid
        t["bids"].append([pid, bid or 0])
        name = self.players[pid]["name"] if pid in self.players else "?"
        self.event("pass" if bid is None else "bid", name, bid)
        alive = [x for x in t["order"] if x not in t["passed"] and x in self.players]
        if not alive or alive == [t["leader"]] or (t["leader"] and t["bid"] >= lic_total(t["q"])):
            return self.lic_close()
        n = len(t["order"])
        for k in range(1, n + 1):
            j = (t["turn"] + k) % n
            if t["order"][j] in alive:
                t["turn"] = j
                break
        t["turn_end"] = time.time() + t["step"]

    def lic_close(self):
        t = self.task
        b = t["leader"] if t["leader"] in self.players else None
        if not b:
            t["bidder"] = ""
            return self.end_round()
        t.update(bidder=b, type_end=None, timer_started=False, sub="wait_timer", verdicts={}, success=None)
        self.event("bidwin", self.players[b]["name"], t["bid"])
        self.version += 1

    def end_round(self):
        t = self.task
        pts = {pid: (p["got"] or {}).get("points", 0) for pid, p in self.players.items()}
        x = self.mult()
        if t["mode"] == "rok":
            for pid, p in self.players.items():
                if p["ans"] is not None:
                    d = abs(int(p["ans"]) - t["movie"]["year"])
                    pts[pid] = (0 if d > 8 else int(round(1000 * 0.7 ** d))) * x
        elif t["mode"] == "kolejnosc":
            right = [m["id"] for m in sorted(t["items"], key=lambda m: m["year"])]
            for pid, p in self.players.items():
                if p["ans"]:
                    pts[pid] = 250 * sum(1 for a, b in zip(p["ans"], right) if a == b) * x
        elif t["mode"] == "licytacja" and t["bidder"]:
            if t.get("success") is None:
                t["success"] = False
            # punkty dostaje tylko odpowiadający: 200 x deklaracja za sukces, 0 za porażkę; reszta zawsze 0
            for pid in self.players:
                pts[pid] = 200 * t["bid"] * x if (t["success"] and pid == t["bidder"]) else 0
        elif t["mode"] == "top":
            self.top_lock_remaining()
            for pid, p in self.players.items():
                target = t["targets"].get(pid)
                guess, truth = t["guess"].get(pid), t["own"].get(target)
                pts[pid] = (top_score(guess, truth) * x) if guess and truth else 0
        elif t["mode"] == "topmaker":
            if t.get("sub") == "write":
                self.tm_lock_tops()
            res = self.tm_results()
            for pid in self.players:
                pts[pid] = res.get(pid, {}).get("points", 0) * x
            t["result"] = sorted(res.values(), key=lambda r: (-(r["sum"] / r["votes"] if r["votes"] else 0), -r["sum"], r["name"].lower()))
        elif t["mode"] == "most":
            w = t.get("winner")
            for pid in self.players:
                pts[pid] = (1000 * x) if pid == w else 0
        elif t["mode"] == "bomba":
            for pid in self.players:
                n = BOMB_ANSWER * int(t.get("answers", {}).get(pid, 0))
                if t.get("exploded") and pid != t.get("loser") and pid in (t.get("joined") or []):
                    n += BOMB_SURVIVE
                pts[pid] = n * x
        elif t["mode"] == "hotbuzz":
            if t.get("sub") == "play":
                t["offset"] = min(t["clip_len"], max(0.0, self.buzz_pos()))
            t["sub"] = "done"
            for pid in self.players:
                pts[pid] = (t.get("win_pts", 0) * x) if pid == t.get("winner") else 0
        for pid, p in self.players.items():
            if t["mode"] not in TITLE_MODES:
                p["score"] += pts[pid]
                p["got"] = {"points": pts[pid]} if pts[pid] else None
            p["history"].append(pts[pid])
        self.phase, self.t0 = "reveal", time.time()
        self.version += 1

    def next(self):
        if self.phase == "round":
            if self.task and self.task["mode"] == "topmaker" and self.task.get("sub") == "write":
                return self.tm_to_rate()
            return self.end_round()
        if self.round + 1 >= len(self.plan):
            self.phase = "final"
            self.version += 1
        else:
            self.round += 1
            self.begin_round()

    def advance(self, p):
        """Gospodarz: kolejny kadr/aktor albo przejście topki do zgadywania."""
        if not p or p["id"] != self.host or self.phase != "round" or not self.task:
            return {"ok": False}
        t = self.task
        if t["mode"] == "kadry" and t.get("dur") is None:
            t["stage"] = min(2, int(t.get("stage") or 0) + 1)
            self.version += 1
            return {"ok": True, "stage": t["stage"]}
        if t["mode"] == "aktorzy" and t.get("dur") is None:
            t["shown"] = min(len(t["cast"]), int(t.get("shown") or 1) + 1)
            self.version += 1
            return {"ok": True, "shown": t["shown"]}
        if t["mode"] == "top" and t.get("sub") == "own":
            self.top_to_guess()
            return {"ok": True}
        if t["mode"] == "topmaker" and t.get("sub") == "write":
            self.tm_to_rate()
            return {"ok": True}
        return {"ok": False}

    # --- Topmaker
    def tm_lock_tops(self):
        """Koniec pisania: szkice graczy, którzy nie kliknęli "gotowe", stają się ich topkami (jeśli coś wpisali)."""
        t = self.task
        for pid in self.players:
            if pid not in t["tops"]:
                items = tm_clean(t["drafts"].get(pid), t["n"])
                if items:
                    t["tops"][pid] = items
        order = [pid for pid in self.players if pid in t["tops"]]
        random.shuffle(order)
        t["order"] = order

    def tm_can_rate(self):
        """Czy ktoś ma kogo oceniać (są co najmniej dwie topki albo ktoś bez własnej topki ocenia jedyną)."""
        t = self.task
        return any(a != pid for a in self.tm_order() for pid in self.players)

    def tm_order(self):
        """Autorzy topek, którzy nadal są w pokoju (wyjście gracza nie psuje oceniania)."""
        return [a for a in self.task["order"] if a in self.players]

    def tm_to_rate(self):
        t = self.task
        if t.get("sub") != "write":
            return
        self.tm_lock_tops()
        t["sub"], t["dur"] = "rate", None
        self.t0 = time.time()
        self.version += 1
        if not t["order"] or not self.tm_can_rate():
            self.end_round()

    def tm_rated_all(self, pid):
        t = self.task
        mine = t["votes"].get(pid, {})
        return all(a in mine for a in self.tm_order() if a != pid)

    def tm_all_rated(self):
        t = self.task
        return bool(self.players) and all(self.tm_rated_all(pid) for pid in self.players)

    def tm_results(self):
        """Wynik każdej topki: suma i średnia gwiazdek od innych graczy. Punkty = średnia x 100 (+300 dla najlepszych).
        Średnia zaokrąglana w górę na sztywno na liczbach całkowitych (to samo w JS), bez floatów."""
        t, res = self.task, {}
        for a in self.tm_order():
            stars = [(v, t["votes"][v][a]) for v in t["votes"] if v != a and v in self.players and a in t["votes"][v]]
            n, tot = len(stars), sum(s for _, s in stars)
            avg100 = (tot * 200 + n) // (2 * n) if n else 0
            res[a] = {"pid": a, "name": self.players[a]["name"], "items": list(t["tops"][a]), "sum": tot, "votes": n,
                      "avg": avg100 / 100, "avg100": avg100, "winner": False,
                      "stars": [[self.players[v]["name"], s] for v, s in stars], "points": 0}
        rated = [r for r in res.values() if r["votes"]]
        for r in rated:
            # najwyższa średnia (porównanie ułamków bez zaokrągleń); remis: wygrywają wszyscy
            r["winner"] = all(r["sum"] * o["votes"] >= o["sum"] * r["votes"] for o in rated)
            r["points"] = r["avg100"] + (TM_WIN_BONUS if r["winner"] else 0)
        return res

    def tm_set_task(self, p, d):
        """Gospodarz zmienia zadanie (losowe inne, z listy albo własne), dopóki nikt nie wysłał topki."""
        t = self.task
        if p["id"] != self.host:
            raise PermissionError("host")
        if t.get("sub") != "write" or t["tops"]:
            return {"ok": False}
        import topmaker_tasks
        if d.get("custom") is not None:
            text = re.sub(r"\s+", " ", str(d.get("custom") or "")).strip()[:90]
            if not text:
                return {"ok": False}
            task = {"id": "custom", "cat": "custom", "pl": text, "en": text}
        elif d.get("pick"):
            task = topmaker_tasks.BY_ID.get(str(d["pick"]))
            if not task:
                return {"ok": False}
        else:
            used = {x["task"]["id"] for x in self.plan if x.get("task")}
            pool = [x for x in topmaker_tasks.TASKS if x["id"] not in used] or topmaker_tasks.TASKS
            task = random.choice(pool)
        t.update(task=task, drafts={}, tops={}, votes={}, order=[], rerolls=int(t.get("rerolls") or 0) + 1)
        self.t0 = time.time()
        self.event("tmtask", p["name"])
        self.version += 1
        return {"ok": True}

    def tm_answer(self, p, d):
        t, pid = self.task, p["id"]
        if d.get("reroll") or d.get("pick") or d.get("custom") is not None:
            return self.tm_set_task(p, d)
        if t["sub"] == "write":
            if "draft" in d:
                if pid not in t["tops"]:
                    t["drafts"][pid] = tm_clean(d["draft"], t["n"], keep_empty=True)   # bez podbijania wersji: zapis tylko na serwerze
                return {"ok": True}
            if d.get("edit"):
                if pid in t["tops"]:
                    t["drafts"][pid] = tm_clean(t["tops"].pop(pid), t["n"], keep_empty=True)
                    self.version += 1
                return {"ok": True}
            if "submit" in d:
                items = tm_clean(d["submit"], t["n"])
                if not items:
                    return {"ok": False, "reason": "empty"}
                t["tops"][pid] = items
                t["drafts"][pid] = tm_clean(items, t["n"], keep_empty=True)
                self.event("answered", p["name"])
                self.tick()
                return {"ok": True}
            return {"ok": False}
        if "rate" in d:
            r = d["rate"] if isinstance(d["rate"], dict) else {}
            try:
                i, stars = int(r.get("idx")), int(r.get("stars"))
            except (TypeError, ValueError):
                raise ValueError("rate")
            if not 0 <= i < len(t["order"]) or not 0 <= stars <= 5:
                raise ValueError("rate")
            author = t["order"][i]
            if author == pid:
                return {"ok": False}
            if stars:
                t["votes"].setdefault(pid, {})[author] = stars
            else:
                t["votes"].get(pid, {}).pop(author, None)
            self.version += 1
            self.tick()
            return {"ok": True}
        return {"ok": False, "reason": "late"}

    def top_lock_remaining(self):
        t = self.task
        default = [m["id"] for m in t["items"]]
        if t.get("sub") == "own" or not t.get("own"):
            for pid in self.players:
                t["own"].setdefault(pid, list(p["ans"] if (p := self.players.get(pid)) and p.get("ans") else default))
        if t.get("sub") == "guess":
            for pid, target in t.get("targets", {}).items():
                if pid not in t["guess"]:
                    t["guess"][pid] = list(t["own"].get(pid) or default)

    def top_to_guess(self):
        t = self.task
        default = [m["id"] for m in t["items"]]
        for pid in list(self.players):
            t["own"].setdefault(pid, list(self.players[pid]["ans"] or default))
            self.players[pid]["ans"] = None
        t["targets"] = top_assign(list(self.players))
        t["sub"] = "guess"
        t["dur"] = t["guess_dur"] if "guess_dur" in t else self.cfg["top_guess"]
        self.t0 = time.time()
        self.version += 1
        if not t["targets"]:
            self.end_round()

    def lic_others(self):
        """Gracze inni niż zwycięzca licytacji (online, do startu timera i werdyktu)."""
        b = self.task.get("bidder")
        return [pid for pid in self.online_ids() if pid != b]

    def _lic_to_verdict(self):
        t = self.task
        if t.get("sub") == "verdict":
            return
        t["sub"] = "verdict"
        t["verdicts"] = t.get("verdicts") or {}
        self.version += 1

    def _lic_verdict_ready(self):
        t = self.task
        others = self.lic_others()
        voters = others or ([t["bidder"]] if t.get("bidder") in self.players else [])
        votes = t.get("verdicts") or {}
        return bool(voters) and all(v in votes for v in voters)

    def _lic_apply_votes(self):
        t = self.task
        if t.get("success") is not None:
            return
        others = self.lic_others() or ([t["bidder"]] if t.get("bidder") in self.players else [])
        votes = [t.get("verdicts", {}).get(v) for v in others if v in (t.get("verdicts") or {})]
        t["success"] = (sum(1 for x in votes if x) * 2) > len(votes) if votes else False

    def _lic_matched(self):
        t = self.task or {}
        return sum(1 for f in t.get("found") or [] if f.get("i") is not None)

    def lic_start_timer(self, p):
        t = self.task
        if not t or t["mode"] != "licytacja" or not t.get("bidder") or t.get("timer_started"):
            return {"ok": False}
        if t.get("sub") not in (None, "wait_timer", "type"):
            return {"ok": False}
        others = self.lic_others()
        if others and p["id"] == t["bidder"]:
            return {"ok": False, "not_opponent": True}
        if others and p["id"] not in others:
            return {"ok": False}
        t["timer_started"] = True
        t["sub"] = "timed"
        t["type_end"] = time.time() + (t.get("dur") or self.cfg["lic_answer"])
        t["timer_by"] = p["id"]
        self.version += 1
        return {"ok": True}

    def lic_verdict(self, p, yes):
        """Werdykt sędziego: dostępny od razu, gdy lont/timer odpowiedzi już leci, nie dopiero po sygnale."""
        t = self.task
        if not t or t.get("sub") not in ("timed", "verdict"):
            return {"ok": False}
        others = self.lic_others()
        if not others and self.solo() and p["id"] == t.get("bidder"):
            others = [t["bidder"]]
        if p["id"] not in others:
            return {"ok": False}
        t.setdefault("verdicts", {})[p["id"]] = bool(yes)
        if self._lic_verdict_ready():
            self._lic_apply_votes()
            self.end_round()
        else:
            self.version += 1
        return {"ok": True}

    def most_start(self, p):
        t = self.task
        if not t or t.get("winner") or p["id"] in t.get("stopped", {}):
            return {"ok": False}
        t.setdefault("started", {})[p["id"]] = time.time()
        self.version += 1
        link = (t.get("start") or {}).get("link") or {}
        return {"ok": True, "link": link}

    def most_stop(self, p):
        t = self.task
        if t.get("winner"):
            return {"ok": False, "late": True}
        if p["id"] not in (t.get("started") or {}):
            return {"ok": False, "too_soon": True}
        t.setdefault("stopped", {})[p["id"]] = time.time()
        t["winner"] = p["id"]
        self.event("guess", p["name"], 1000)
        self.version += 1
        self.end_round()
        return {"ok": True, "winner": True}

    def most_reroll(self, p, lang="pl"):
        """Gospodarz losuje nową parę aktorów w trwającej rundzie Filmrun (inną niż obecna)."""
        t = self.task
        if not p or p["id"] != self.host:
            raise PermissionError("host")
        if self.phase != "round" or not t or t.get("mode") != "most" or t.get("winner"):
            return {"ok": False}
        import filmrun_pool
        skip = [x.get("imdb_id") or x.get("id") for x in (t.get("start") or {}, t.get("goal") or {})]
        pair = filmrun_pool.pick_pair(lang=lang, exclude=[x for x in skip if x])
        t.update(start=pair["start"], goal=pair["goal"], started={}, stopped={}, winner=None,
                 rerolls=int(t.get("rerolls") or 0) + 1)
        self.t0 = time.time()
        self.event("reroll", p["name"])
        self.version += 1
        return {"ok": True, "start": pair["start"], "goal": pair["goal"]}

    def most_answer(self, p, d):
        if d.get("start") or d.get("go"):
            return self.most_start(p)
        if d.get("stop"):
            return self.most_stop(p)
        return {"ok": False}

    # --- odpowiedzi
    def answer(self, p, d, lang):
        if self.phase != "round":
            return {"ok": False, "reason": "late"}
        t, el = self.task, time.time() - self.t0
        mode = t["mode"]
        if mode in TITLE_MODES and t["voice"]:
            if d.get("claim"):
                if p["got"] or self.pending(p["id"]) or el >= self.duration() or not self.plays(p):
                    return {"ok": False}
                t["claims"].append({"pid": p["id"], "el": round(el, 2), "st": "wait", "votes": {}})
                self.event("claim", p["name"])
                return {"ok": True}
            if d.get("peek"):
                if self.cfg["judge"] != "vote" or p["got"] or self.pending(p["id"]):
                    return {"ok": False}
                if p["id"] not in t["peek"]:
                    t["peek"].append(p["id"])
                self.version += 1
                self.tick()
                return {"ok": True}
            if d.get("judge"):
                c = self.pending(str(d.get("judge")))
                if not c or p["id"] not in self.voters(c["pid"]):
                    return {"ok": False}
                c["votes"][p["id"]] = bool(d.get("verdict"))
                self.resolve(c)
                self.version += 1
                self.tick()
                return {"ok": True, "state": c["st"]}
            return {"ok": False}
        if mode in TITLE_MODES:
            if p["got"]:
                # drugie wysłanie tej samej odpowiedzi (podwójny Enter, ponowienie po opóźnieniu): już przyjęta, bez błędu
                return {"ok": True, "correct": True, "already": True}
            text = str(d.get("text") or "")[:120]
            if movie_distance(text, t["movie"], lang) is None:
                p["wrong"] += 1
                self.version += 1
                return {"ok": True, "correct": False}
            pts = self.award(p, el)
            self.tick()
            return {"ok": True, "correct": True, "points": pts}
        if mode == "rok":
            if p["ans"] is not None:
                return {"ok": True, "already": True}
            y = int(d.get("year"))
            if not 1880 <= y <= 2100:
                raise ValueError("year")
            p["ans"] = y
            self.event("answered", p["name"])
            self.tick()
            return {"ok": True}
        if mode == "kolejnosc":
            if p["ans"] is not None:
                return {"ok": True, "already": True}
            ids = [int(x) for x in d.get("order") or []]
            if sorted(ids) != sorted(m["id"] for m in t["items"]):
                raise ValueError("order")
            p["ans"] = ids
            self.event("answered", p["name"])
            self.tick()
            return {"ok": True}
        if mode == "licytacja":
            ans = t["q"]["answers"]
            if d.get("start_timer"):
                return self.lic_start_timer(p)
            if "verdict" in d or d.get("success") is not None:
                return self.lic_verdict(p, d.get("verdict", d.get("success")))
            if t["bidder"] is None:
                self.tick()
                if t["bidder"] is not None or self.phase != "round":
                    return {"ok": False}
                if t["order"][t["turn"]] != p["id"]:
                    return {"ok": False, "turn": False}
                if d.get("pass"):
                    self.lic_act(p["id"], None)
                    return {"ok": True}
                raw = _int(d.get("bid"), 1, lic_total(t["q"]), None)
                if raw is None:
                    raise ValueError("bid")
                if raw <= t["bid"]:
                    return {"ok": False, "low": True}
                self.lic_act(p["id"], raw)
                return {"ok": True}
            if t["voice"]:
                if not self.can_count(p) or t.get("sub") not in ("timed", "verdict"):
                    return {"ok": False}
                f = t["found"]
                if "mark" in d:
                    i = _int(d.get("mark"), 0, len(ans) - 1, None)
                    if i is None:
                        return {"ok": False}
                    have = [k for k, x in enumerate(f) if x["i"] == i]
                    if have:
                        f.pop(have[0])
                    else:
                        f.append({"i": i, "text": ans[i]["text"], "pl": ans[i].get("pl") or ""})
                elif _int(d.get("count"), -1, 1, 0) > 0:
                    f.append({"i": None, "text": "", "pl": ""})
                elif _int(d.get("count"), -1, 1, 0) < 0 and f:
                    f.pop()
                else:
                    return {"ok": False}
                t["done_at"] = (t["done_at"] or time.time()) if len(f) >= t["bid"] else None
                self.version += 1
                self.tick()
                return {"ok": True, "count": len(f)}
            if p["id"] != t["bidder"]:
                return {"ok": False, "reason": "late"}
            if not t.get("timer_started") and t.get("sub") not in ("timed", "type"):
                return {"ok": False, "reason": "late"}
            text = str(d.get("text") or "")[:120]
            if not text.strip():
                return {"ok": False}
            if not ans:
                # brak listy: nie oceniamy na żywo (to zrobi sędzia). Zapisujemy tylko podgląd.
                t["found"].append({"i": None, "text": text, "pl": ""})
                self.version += 1
                return {"ok": True, "recorded": True, "title": text}
            got = {f["i"] for f in t["found"]}
            i = best_answer(text, ans, [k for k in range(len(ans)) if k not in got])
            if i is None:
                dup = best_answer(text, ans, sorted(k for k in got if k is not None))
                t.setdefault("misses", 0)
                t["misses"] += 1
                self.version += 1
                return {"ok": True, "correct": False, "duplicate": dup is not None}
            t["found"].append({"i": i, "text": ans[i]["text"], "pl": ans[i].get("pl") or ""})
            if self._lic_matched() >= (t.get("bid") or 0) > 0 and not t.get("done_at"):
                t["done_at"] = time.time()
            self.version += 1
            self.tick()
            return {"ok": True, "correct": True, "title": ans[i]["text"]}
        if mode == "top":
            ids = [int(x) for x in d.get("order") or []]
            expect = sorted(m["id"] for m in t["items"])
            if sorted(ids) != expect:
                raise ValueError("order")
            bucket = "own" if t.get("sub") == "own" else "guess"
            if p["id"] in t[bucket]:
                return {"ok": True, "already": True}
            t[bucket][p["id"]] = ids
            p["ans"] = ids
            self.event("answered", p["name"])
            self.tick()
            return {"ok": True}
        if mode == "most":
            return self.most_answer(p, d)
        if mode == "topmaker":
            return self.tm_answer(p, d)
        if mode == "bomba":
            if d.get("join"):
                return self.bomb_join(p)
            if d.get("pass"):
                return self.bomb_pass(p)
            if "verdict" in d:
                return self.bomb_verdict(p, bool(d.get("verdict")))
            return {"ok": False}
        if mode == "hotbuzz":
            return self.buzz_action(p, d, lang)
        return {"ok": False}

    # --- stan dla klienta
    @staticmethod
    def mview(m, lang, year=True):
        out = {"id": m["id"], "title": m["title"], "pl_title": m.get("pl_title") or ""}
        if year:
            out["year"] = m["year"]
        return out

    @staticmethod
    def prompt(q, lang):
        return (q["prompt_en"] or q["prompt_pl"]) if lang == "en" else (q["prompt_pl"] or q["prompt_en"])

    @staticmethod
    def fview(f, lang):
        return {"title": f["text"], "pl_title": f.get("pl") or ""}

    @staticmethod
    def thumb(m):
        if m.get("frames"):
            return f"/frame/{m['frames'][2]}.jpg"
        if m.get("poster"):
            return f"/poster/{m['id']}.jpg"
        return None

    def pname(self, pid):
        return self.players[pid]["name"] if pid in self.players else None

    def done_flag(self, p):
        t = self.task
        if self.phase == "round" and t and t["mode"] == "topmaker":
            return p["id"] in t["tops"] if t["sub"] == "write" else self.tm_rated_all(p["id"])
        return p["ans"] is not None or bool(p["got"])

    def state(self, me, lang="pl"):
        self.tick()
        now = time.time()
        players = sorted(self.players.values(), key=lambda p: (-p["score"], p["name"].lower()))
        t = self.task
        out = {
            "code": self.code, "phase": self.phase, "round": self.round + 1,
            "rounds": len(self.plan) if self.phase != "lobby" and self.plan else self.total_rounds(),
            "pack": {k: self.pack.get(k) for k in ("id", "name", "name_en", "slug", "color", "source_ids")
                     if k in self.pack or k in ("id", "name", "name_en", "slug", "color")},
            "kind": self.kind, "host": self.host, "me": me["id"] if me else None, "feed": self.feed[-6:],
            "stage_seconds": STAGE_SECONDS, "reveal_seconds": REVEAL_SECONDS,
            "modes": self.eff_modes(), "avail": self.live_avail(), "all_modes": [self.kind] if self.standalone() else MODES,
            "min_top": top_need(self.cfg),
            "settings": self.cfg, "max_rounds": MAX_ROUNDS,
            "players": [{"id": p["id"], "name": p["name"], "score": p["score"],
                         "online": now - p["seen"] < 20,
                         "got": p["got"] if (self.phase != "round" or self.mode in TITLE_MODES) else None,
                         "done": self.done_flag(p),
                         "wrong": p["wrong"], "history": p["history"]} for p in players],
        }
        if self.phase not in ("round", "reveal"):
            return out
        el = now - self.t0
        mode = t["mode"]
        out.update(mode=mode, voice=t["voice"], mult=self.mult())
        if self.phase == "round":
            out.update(elapsed=round(el, 2))
            if mode != "licytacja":
                if self.has_timer():
                    out.update(duration=self.duration(), left=round(self.duration() - el, 1), untimed=False)
                else:
                    out.update(duration=None, left=None, untimed=True)
            if mode == "kadry":
                if t.get("dur") is None or not t.get("step"):
                    stage = min(2, int(t.get("stage") or 0))
                    out.update(stage=stage, frames=t["movie"]["frames"][:stage + 1], stage_seconds=None)
                else:
                    stage = min(2, int(el // t["step"]))
                    out.update(stage=stage, frames=t["movie"]["frames"][:stage + 1], stage_seconds=t["step"])
            elif mode == "zoom":
                out.update(img=f"/frame/{t['frame']}.jpg", ox=t["ox"], oy=t["oy"])
            elif mode == "plakat":
                out.update(img=f"/poster/{t['movie']['id']}.jpg", style=t["style"], seed=t["seed"])
            elif mode == "aktorzy":
                if t.get("dur") is None or not t.get("step"):
                    k = min(len(t["cast"]), int(t.get("shown") or 1))
                    out.update(cast=t["cast"][:k], cast_total=len(t["cast"]), actor_seconds=None)
                else:
                    k = min(len(t["cast"]), int(el // t["step"]) + 1)
                    out.update(cast=t["cast"][:k], cast_total=len(t["cast"]), actor_seconds=t["step"])
            elif mode == "top":
                tags = remake_tags(t["items"])
                items = [dict(self.mview(m, lang), img=self.thumb(m), **({"remake": tags[m["id"]]} if m["id"] in tags else {}))
                         for m in t["items"]]
                mine = (me and t.get("own" if t.get("sub") == "own" else "guess", {}).get(me["id"]))
                target = (me and t.get("targets", {}).get(me["id"]))
                out.update(sub=t.get("sub") or "own", items=items, mine=mine,
                           target={"id": target, "name": self.pname(target)} if target else None,
                           top_n=len(t["items"]),
                           score_hint="n-d")
            elif mode == "topmaker":
                mid = me["id"] if me else None
                task = t["task"]
                out.update(task={"id": task["id"], "cat": task["cat"], "text": task["en"] if lang == "en" else task["pl"]},
                           sub=t["sub"], n=t["n"], rerolls=int(t.get("rerolls") or 0))
                if t["sub"] == "write":
                    sent = mid in t["tops"]
                    out.update(mine={"draft": t["drafts"].get(mid) or [""] * t["n"], "submitted": sent,
                                     "top": t["tops"].get(mid) if sent else None},
                               can_change=bool(me and mid == self.host and not t["tops"]),
                               submitted=[self.pname(pid) for pid in t["tops"] if pid in self.players],
                               can_advance=bool(me and mid == self.host))
                else:
                    mine_votes = t["votes"].get(mid, {})
                    out.update(tops=[{"idx": i, "items": t["tops"][a], "mine": a == mid,
                                      "stars": mine_votes.get(a, 0) if a != mid else None}
                                     for i, a in enumerate(t["order"]) if a in self.players],
                               rated=[self.pname(pid) for pid in self.players if self.tm_rated_all(pid)],
                               my_done=bool(me and self.tm_rated_all(mid)))
            elif mode == "most":
                started = bool(me and me["id"] in (t.get("started") or {}))
                out.update(start=t["start"], goal=t["goal"],
                           started=started,
                           can_reroll=bool(me and me["id"] == self.host and not t.get("winner")),
                           rerolls=int(t.get("rerolls") or 0),
                           can_start=bool(me and not started and not t.get("winner")),
                           can_stop=bool(me and started and not t.get("winner")),
                           winner=t.get("winner"),
                           winner_name=self.pname(t["winner"]) if t.get("winner") else None,
                           returned=[self.pname(pid) for pid in (t.get("stopped") or {}) if pid in self.players],
                           started_names=[self.pname(pid) for pid in (t.get("started") or {}) if pid in self.players],
                           link=(t.get("start") or {}).get("link") or {})
                out["duration"] = None
                out["left"] = None
            elif mode == "rok":
                out.update(movie=self.mview(t["movie"], lang, year=False), img=self.thumb(t["movie"]),
                           mine=me and me["ans"])
            elif mode == "kolejnosc":
                tags = remake_tags(t["items"])
                out.update(items=[dict(self.mview(m, lang, year=False), img=self.thumb(m),
                                       **({"remake": tags[m["id"]]} if m["id"] in tags else {}))
                                  for m in t["items"]],
                           mine=me and me["ans"])
            if me and self.host == me["id"]:
                out["can_end"] = True
                if mode == "kadry" and t.get("dur") is None and int(t.get("stage") or 0) < 2:
                    out["can_advance"] = True
                elif mode == "aktorzy" and t.get("dur") is None and int(t.get("shown") or 1) < len(t["cast"]):
                    out["can_advance"] = True
                elif mode == "top" and t.get("sub") == "own":
                    out["can_advance"] = True
                elif mode == "topmaker" and t.get("sub") == "write":
                    out["can_advance"] = True
            if mode in TITLE_MODES and t["voice"]:
                j = self.judge()
                vote = self.cfg["judge"] == "vote"
                mine = me and self.pending(me["id"])
                out.update(judge=None if vote else j, judge_name=None if vote else self.pname(j),
                           judge_mode=self.cfg["judge"], grace=JUDGE_GRACE,
                           claims=[{"pid": c["pid"], "name": self.pname(c["pid"]) or "?", "secs": round(c["el"], 1),
                                    "st": c["st"], "vote": c["votes"].get(me["id"]) if me else None,
                                    "can": bool(me and c["st"] == "wait" and me["id"] in self.voters(c["pid"]))}
                                   for c in t["claims"] if c["st"] in ("wait", "ok", "no")],
                           can_claim=bool(me and not me["got"] and not mine and el < self.duration() and self.plays(me)),
                           plays=bool(me and self.plays(me)),
                           can_peek=bool(me and vote and not me["got"] and not mine and me["id"] not in t["peek"]
                                         and not self.solo()),
                           solution={"title": t["movie"]["title"], "pl_title": t["movie"]["pl_title"],
                                     "year": t["movie"]["year"]} if self.sees_solution(me) else None)
            elif mode == "licytacja":
                ans = t["q"]["answers"]
                out.update(total=lic_total(t["q"]), prompt=self.prompt(t["q"], lang),
                           faces=question_faces(t["q"], self.actors),
                           bid_seconds=self.cfg["lic_bid"],
                           answer_seconds=t["dur"], bid=t["bid"],
                           history=[{"name": self.pname(pid) or "?", "bid": b} for pid, b in t["bids"]][-10:])
                if t["bidder"] is None:
                    cur = t["order"][t["turn"]] if t["order"] else None
                    out.update(sub="bid", turn=cur, turn_name=self.pname(cur),
                               starter=self.pname(t["order"][0]) if t["order"] else None,
                               leader=t["leader"], leader_name=self.pname(t["leader"]),
                               order=[{"id": pid, "name": self.players[pid]["name"], "passed": pid in t["passed"],
                                       "online": self.on(self.players[pid])} for pid in t["order"] if pid in self.players],
                               duration=t["step"], left=round(t["turn_end"] - now, 1),
                               elapsed=round(t["step"] - (t["turn_end"] - now), 2))
                else:
                    others = self.lic_others()
                    sub = t.get("sub") or ("wait_timer" if not t.get("timer_started") else "timed")
                    can_timer = bool(me and not t.get("timer_started") and (me["id"] in others or (not others and me["id"] == t["bidder"])))
                    can_verdict = bool(me and sub in ("timed", "verdict") and (me["id"] in others or (not others and me["id"] == t["bidder"])))
                    left = None
                    if t.get("timer_started") and t.get("type_end") and sub == "timed":
                        left = round(t["type_end"] - now, 1)
                    has_list = bool(ans)
                    can_type = bool(me and me["id"] == t["bidder"] and sub == "timed" and not t.get("voice"))
                    can_count = bool(me and sub in ("timed", "verdict") and self.can_count(me))
                    marked = {f.get("i") for f in t.get("found") or [] if f.get("i") is not None}
                    out.update(sub=sub, bidder=t["bidder"], bidder_name=self.pname(t["bidder"]) or "?",
                               duration=t["dur"] if t.get("timer_started") else None,
                               left=left,
                               elapsed=round((t["dur"] or 0) - (left or 0), 2) if t.get("timer_started") and left is not None else 0,
                               can_start_timer=can_timer, can_verdict=can_verdict,
                               my_verdict=(t.get("verdicts") or {}).get(me["id"]) if me else None,
                               verdicts=[{"id": pid, "name": self.pname(pid), "vote": (t.get("verdicts") or {}).get(pid)}
                                         for pid in (others or [])],
                               timer_by=self.pname(t.get("timer_by")),
                               has_list=has_list, can_type=can_type, input_mode="voice" if t.get("voice") else "type",
                               can_count=can_count,
                               answers=[dict(self.fview(a, lang), i=k, on=k in marked) for k, a in enumerate(ans)] if can_count and t.get("voice") else None,
                               found=[self.fview(f, lang) for f in t.get("found") or []],
                               count=len(t.get("found") or []))
            elif mode == "bomba":
                joined = t["joined"]
                judge = self.bomb_judge() if t["sub"] != "join" else None
                is_judge = bool(me and judge and me["id"] == judge)
                mine = bool(me and me["id"] in joined)
                q = t["q"]
                paused = t["sub"] == "check"
                heat = t.get("heat_seen", 0) if paused else self.bomb_heat(now)
                role = "judge" if is_judge else "bomb" if mine else ("watch" if t["sub"] != "join" else None)
                out.update(sub=t["sub"], prompt=self.prompt(q, lang), faces=question_faces(q, self.actors),
                           holder=t["holder"], holder_name=self.pname(t["holder"]), judge=judge, judge_name=self.pname(judge),
                           can_judge=is_judge, can_verdict=bool(is_judge and paused), paused=paused, role=role,
                           can_join=bool(t["sub"] == "join" and me and not mine and len(joined) < 2),
                           can_pass=bool(t["sub"] == "live" and me and me["id"] == t["holder"]),
                           joined=[{"id": x, "name": self.pname(x)} for x in joined],
                           join_left=max(0.0, round(t["join_end"] - now, 1)) if t["sub"] == "join" else None,
                           join_seconds=BOMB_JOIN_SECONDS,
                           heat=heat, passes=t["passes"], misses=sum(t["wrong"].values()),
                           last=t.get("last"), last_at=round(now - (t.get("last_at") or 0), 2) if t.get("last_at") else None,
                           fuse_choice=self.cfg["bomb_fuse"],
                           order=[{"id": pid, "name": self.players[pid]["name"], "online": self.on(self.players[pid]),
                                   "ok": t["answers"].get(pid, 0)} for pid in t["order"] if pid in self.players],
                           duration=None, left=None, untimed=True)
                if is_judge:
                    # podpowiedzi tylko dla sędziego, nigdy dla graczy z bombą
                    out["examples"] = [example_label(a) for a in q.get("answers") or []][:30]
            elif mode == "hotbuzz":
                pos = self.buzz_pos(now)
                out.update(sub=t["sub"], clip=t["clip"], clip_len=t["clip_len"], music_pos=round(pos, 3),
                           playing=t["sub"] == "play", buzzer=t.get("buzzer"), buzzer_name=self.pname(t.get("buzzer")),
                           answer_left=round(t["answer_end"] - now, 1) if t.get("answer_end") else None,
                           answer_seconds=self.cfg["buzz_answer"],
                           locked=list(t["locked"]), ready=list(t["ready"]),
                           tries=[{"name": self.pname(x["pid"]) or "?", "ok": x["ok"], "timeout": x["timeout"]}
                                  for x in t["tries"]][-8:],
                           duration=None, left=None, untimed=True)
            return out
        # reveal
        out["left"] = round(REVEAL_SECONDS - el, 1)
        out["untimed"] = self.reveal_manual()
        ans = {"mode": mode}
        if "movie" in t:
            m = t["movie"]
            ans.update(self.mview(m, lang), frames=m["frames"] or [], poster=m["poster"],
                       img=self.thumb(m))
            if mode == "aktorzy":
                ans["cast"] = t["cast"]
            if mode == "zoom":
                ans["img"] = f"/frame/{t['frame']}.jpg"
            if mode == "plakat":
                ans["img"] = f"/poster/{m['id']}.jpg"
            if mode == "rok":
                ans["guesses"] = [{"name": p["name"], "year": p["ans"], "points": p["history"][-1] if p["history"] else 0}
                                  for p in players if p["ans"] is not None]
        if mode == "kolejnosc":
            right = sorted(t["items"], key=lambda m: m["year"])
            tags = remake_tags(right)
            def row(ms):
                return [dict(self.mview(m, lang), img=self.thumb(m),
                             **({"remake": tags[m["id"]]} if m["id"] in tags else {}))
                        for m in ms]
            by_id = {m["id"]: m for m in t["items"]}
            ans["items"] = row(right)
            ans["correct"] = row(right)
            if me and me.get("ans"):
                mine_ms = [by_id[i] for i in me["ans"] if i in by_id]
                ans["order"] = row(mine_ms)
                ans["marks"] = place_marks(me["ans"], [m["id"] for m in right])
            else:
                ans["order"] = []
                ans["marks"] = []
        if mode == "top":
            tags = remake_tags(t["items"])
            by_id = {m["id"]: dict(self.mview(m, lang), img=self.thumb(m), **({"remake": tags[m["id"]]} if m["id"] in tags else {}))
                     for m in t["items"]}
            def row(ids):
                return [by_id[i] for i in ids if i in by_id]
            ans["items"] = [by_id[m["id"]] for m in t["items"]]
            ans["tops"] = []
            for p in players:
                own = t["own"].get(p["id"])
                # kto zgadywał tę osobę
                guesser = next((g for g, tgt in t.get("targets", {}).items() if tgt == p["id"]), None)
                guessed = t["guess"].get(guesser) if guesser else None
                gname = self.pname(guesser) if guesser else None
                gpts = 0
                if guesser and guesser in self.players:
                    hist = self.players[guesser]["history"]
                    gpts = hist[-1] if hist else 0
                ans["tops"].append({
                    "id": p["id"], "name": p["name"], "own": row(own or []),
                    "guessed_by": gname, "guess": row(guessed or []),
                    "points": gpts,
                })
            if me:
                tgt = t.get("targets", {}).get(me["id"])
                guess_ids = t["guess"].get(me["id"]) or []
                truth_ids = t["own"].get(tgt) or []
                ans["mine"] = {
                    "own": row(t["own"].get(me["id"]) or []),
                    "target": self.pname(tgt),
                    "guess": row(guess_ids),
                    "truth": row(truth_ids),
                    "marks": place_marks(guess_ids, truth_ids),
                    "own_marks": [],
                    "points": (me["history"][-1] if me["history"] else 0),
                }
        if mode == "topmaker":
            task = t["task"]
            ans.update(task={"id": task["id"], "cat": task["cat"], "text": task["en"] if lang == "en" else task["pl"]},
                       tops=[dict(r, points=r["points"] * self.mult()) for r in (t.get("result") or [])],
                       winners=[r["name"] for r in (t.get("result") or []) if r["winner"]])
        if mode == "most":
            ans.update(start=t["start"], goal=t["goal"],
                       winner=t.get("winner"), winner_name=self.pname(t["winner"]) if t.get("winner") else None)
            ans["results"] = [{"id": p["id"], "name": p["name"],
                               "started": p["id"] in (t.get("started") or {}),
                               "stopped": p["id"] in (t.get("stopped") or {}),
                               "won": p["id"] == t.get("winner"),
                               "points": p["history"][-1] if p["history"] else 0} for p in players]
        if mode == "bomba":
            ans.update(prompt=self.prompt(t["q"], lang), faces=question_faces(t["q"], self.actors),
                       exploded=bool(t.get("exploded")), aborted=t.get("aborted"),
                       judge_name=self.pname(t.get("judge")),
                       loser=t.get("loser"), loser_name=self.pname(t.get("loser")), passes=t["passes"],
                       examples=[example_label(a) for a in t["q"].get("answers") or []][:30])
            ans["results"] = [{"id": p["id"], "name": p["name"], "ok": t["answers"].get(p["id"], 0),
                               "lost": p["id"] == t.get("loser"),
                               "role": "bomb" if p["id"] in (t.get("joined") or []) else "judge" if p["id"] == t.get("judge") else "watch",
                               "points": p["history"][-1] if p["history"] else 0} for p in players]
        if mode == "hotbuzz":
            ans.update(clip=t["clip"], clip_len=t["clip_len"], winner=t.get("winner"),
                       winner_name=self.pname(t.get("winner")), points=t.get("win_pts", 0) * self.mult(),
                       buzz_at=round(t.get("buzz_pos") or 0, 1) if t.get("winner") else None,
                       tries=[{"name": self.pname(x["pid"]) or "?", "ok": x["ok"], "timeout": x["timeout"],
                               "text": x["text"]} for x in t["tries"]])
        if mode == "licytacja":
            got = {f["i"] for f in t["found"]}
            answers = [self.fview({"text": a["text"], "pl": a.get("pl") or ""}, lang) for a in t["q"]["answers"]]
            ans.update(bidder_name=self.pname(t["bidder"] or ""), bid=t["bid"],
                       success=t.get("success", False), total=lic_total(t["q"]), prompt=self.prompt(t["q"], lang),
                       faces=question_faces(t["q"], self.actors),
                       answers=answers,
                       missed=[x for k, x in enumerate(answers) if k not in got][:40],
                       bids=[{"name": self.pname(pid) or "?", "bid": b} for pid, b in t["bids"] if b],
                       found=[self.fview(f, lang) for f in t["found"] if f["i"] is not None], count=len(t["found"]))
        out["answer"] = ans
        return out
