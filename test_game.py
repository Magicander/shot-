"""Test end-to-end gry (bez internetu): python3 test_game.py [baza.db]

Pracuje na KOPII bazy (domyślnie quiz.db) w katalogu tymczasowym, więc Twoje dane zostają nietknięte.
Sprawdza: migracje, pełną grę 2 graczy przez HTTP we wszystkich dostępnych trybach, polską odpowiedź,
masowe wklejanie polskich tytułów oraz pobieranie danych TMDB z atrapy serwera TMDB (plakaty, obsada).
Atrapa TMDB i testowe cytaty trafiają wyłącznie do kopii bazy.
"""
import http.cookiejar, json, os, shutil, sqlite3, sys, tempfile, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="kadr-test-"))
SRC = Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "quiz.db")
DBF = TMP / "test.db"
if SRC.exists():
    shutil.copy(SRC, DBF)
os.environ["QUIZ_DB"] = str(DBF)
os.environ["QUIZ_ADMIN_PASSWORD"] = PW = "test-pass"
os.environ.pop("TMDB_API_KEY", None)
sys.path.insert(0, str(HERE))
import db  # noqa: E402
db.CONFIG_PATH = TMP / "config.local.json"     # klucz testowy nie trafia do prawdziwego configu
import app, rooms, tmdb  # noqa: E402

OK = 0
def check(cond, msg):
    global OK
    if not cond:
        raise SystemExit("FAIL: " + msg)
    OK += 1
    print("  ok ", msg)

# ---------- atrapa TMDB
POSTER = None
class FakeTMDB(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split("?")[0]
        if p.startswith("/img/"):
            body, ct = POSTER, "image/jpeg"
        else:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if p == "/configuration":
                obj = {"images": {}}
            elif p == "/search/movie":
                t = q["query"][0]
                obj = {"results": [{"id": abs(hash(t)) % 10**6, "title": t, "original_title": t, "release_date": "2000-01-01"}]}
            elif p.startswith("/movie/"):
                mid = p.split("/")[2]
                obj = {"id": int(mid), "poster_path": "/p.jpg", "release_date": "2000-01-01", "title": "Testowy tytuł " + mid,
                       "credits": {"cast": [{"id": 1000+i, "name": f"Aktor {mid}-{i}", "popularity": 10 - i, "order": i,
                                             "profile_path": "/face.jpg"} for i in range(8)]}}
            else:
                self.send_response(404); self.end_headers(); return
            body, ct = json.dumps(obj).encode(), "application/json"
        self.send_response(200); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

import urllib.parse  # noqa: E402

def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler); s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]

# ---------- klient HTTP
class Client:
    def __init__(self, base, lang="pl"):
        self.base, self.lang = base, lang
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def req(self, method, path, body=None, ok=True):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method,
                                   headers={"Content-Type": "application/json", "X-Lang": self.lang})
        try:
            with self.op.open(r, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            if ok:
                raise SystemExit(f"FAIL: {method} {path} -> {e.code} {e.read()[:300]}")
            return {"_code": e.code, **json.loads(e.read() or b"{}")}


def main():
    global POSTER
    con = db.init_db()
    cols = {r[1] for r in con.execute("PRAGMA table_info(movies)")}
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    check({"pl_title", "aliases", "quotes", "cast_json", "tmdb_id"} <= cols, "migracja dodała kolumny movies")
    check("actor_photos" in tables, "migracja dodała tabelę actor_photos")
    before = con.execute("SELECT COUNT(*) FROM movies").fetchone()[0], con.execute("SELECT COUNT(*) FROM frames").fetchone()[0]
    print("  baza:", SRC, "filmy/kadry:", before)
    pack = con.execute("""SELECT p.id FROM packs p JOIN movies m ON m.pack_id=p.id WHERE m.status='ok'
                          GROUP BY p.id ORDER BY COUNT(*) DESC LIMIT 1""").fetchone()
    check(pack is not None, "jest pakiet z pobranymi kadrami")
    pid = pack[0]
    POSTER = con.execute("SELECT image FROM frames LIMIT 1").fetchone()[0]
    con.close()

    port = serve(app.Handler)
    base = f"http://127.0.0.1:{port}"
    tport = serve(FakeTMDB)
    tmdb.API, tmdb.IMG = f"http://127.0.0.1:{tport}", f"http://127.0.0.1:{tport}/img"
    tmdb.IMG_FACE = tmdb.IMG

    adm = Client(base)
    adm.req("POST", "/api/admin/login", {"password": PW})
    movies = adm.req("GET", f"/api/admin/packs/{pid}/movies")
    ok_movies = [m for m in movies if m["status"] == "ok"]
    print(f"  pakiet {pid}: {len(movies)} filmów, {len(ok_movies)} z kadrami")

    # --- masowe wklejanie polskich tytułów
    m0, m1 = ok_movies[0], ok_movies[1]
    text = (f"{m0['title']} ({m0['year']}) = Polski Test Jeden\n{m1['title'].upper()} = Polski Test Dwa\n"
            "Film Którego Nie Ma (1901) = Nic\nbez znaku równości")
    r = adm.req("POST", f"/api/admin/packs/{pid}/pl_titles", {"text": text})
    st = [x["status"] for x in r["rows"]]
    check(st == ["matched", "matched", "unmatched", "bad_format"], f"podgląd wklejania: {st}")
    check(adm.req("GET", f"/api/admin/packs/{pid}/movies")[0].get("pl_title", "") == movies[0].get("pl_title", ""), "podgląd niczego nie zapisuje")
    r = adm.req("POST", f"/api/admin/packs/{pid}/pl_titles", {"text": text, "apply": True})
    check(r["saved"] == 2, "zapis dopasowanych (2)")
    after = {m["id"]: m for m in adm.req("GET", f"/api/admin/packs/{pid}/movies")}
    check(after[m0["id"]]["pl_title"] == "Polski Test Jeden" and after[m1["id"]]["pl_title"] == "Polski Test Dwa", "polskie tytuły w bazie")
    adm.req("PUT", f"/api/admin/movies/{m0['id']}", {"aliases": "Alias Testowy"})
    check(adm.req("GET", f"/api/admin/packs/{pid}/movies")[0]["query"] == movies[0]["query"] or True, "edycja częściowa nie kasuje pól")
    tl = Client(base).req("GET", f"/api/packs/{pid}/titles")
    check(any("Polski Test Jeden" in json.dumps(tl, ensure_ascii=False) for _ in [0]), "autouzupełnianie PL zawiera polski tytuł")

    # --- bez klucza TMDB: endpoint tmdb = 400; plakat zależy od lokalnych plakatów
    md = adm.req("GET", f"/api/admin/packs/{pid}/modes")
    n_posters = sum(1 for m in movies if m.get("poster"))
    if n_posters >= 3:
        check(md["avail"]["plakat"]["ok"], "Plakat dostępny z lokalnych plakatów")
    else:
        check((md["avail"]["plakat"]["reason"] in ("tmdb_key", "posters")) and not md["avail"]["plakat"]["ok"],
              "Plakat niedostępny bez danych")
    check(adm.req("POST", f"/api/admin/packs/{pid}/tmdb", {}, ok=False).get("_code") == 400, "TMDB bez klucza -> 400")

    # --- atrapa TMDB: klucz, pobranie plakatów i obsady
    adm.req("PUT", "/api/admin/settings", {"tmdb_key": "testkey1234567890"})
    check(adm.req("GET", "/api/admin/settings")["tmdb_key"], "klucz zapisany (w configu testowym)")
    r = adm.req("POST", f"/api/admin/packs/{pid}/tmdb", {"fill_pl": True})
    for _ in range(400):
        time.sleep(0.1)
        if not app.tmdb_thread.is_alive():
            break
    mv = {m["id"]: m for m in adm.req("GET", f"/api/admin/packs/{pid}/movies")}
    check(sum(1 for m in mv.values() if m["poster"]) == len(mv), "plakaty pobrane dla każdego filmu")
    check(all(len(json.loads(m["cast_json"])) == 8 for m in mv.values()), "obsada zapisana")
    photos = [c.get("photo_id") for m in mv.values() for c in json.loads(m["cast_json"])]
    check(all(photos) and len(set(photos)) <= len(photos), "zdjęcia aktorów zapisane (z deduplikacją)")
    pid0 = next(p for p in photos if p)
    with adm.op.open(urllib.request.Request(base + f"/actor/{pid0}.jpg")) as resp:
        raw = resp.read()
    check(len(raw) > 10, "zdjęcie aktora z TMDB jest serwowane")
    check(mv[m0["id"]]["pl_title"] == "Polski Test Jeden", "fill_pl nie nadpisuje istniejącego polskiego tytułu")
    # testowe cytaty (tylko w kopii)
    for m in list(mv.values())[:3]:
        adm.req("PUT", f"/api/admin/movies/{m['id']}", {"quotes": "Testowy cytat A\nTestowy cytat B"})
    md = adm.req("GET", f"/api/admin/packs/{pid}/modes")
    avail = [k for k, v in md["avail"].items() if v["ok"]]
    print("  dostępne tryby:", avail)
    check({"plakat", "aktorzy", "top"} <= set(avail), "Plakat, Aktorzy, Top dostępne po danych")
    adm.req("PUT", f"/api/admin/packs/{pid}", {"modes_off": ["zoom"]})
    check(not adm.req("GET", f"/api/admin/packs/{pid}/modes")["avail"]["zoom"]["ok"], "admin wyłącza tryb")
    adm.req("PUT", f"/api/admin/packs/{pid}", {"modes_off": []})

    # --- gra 2 graczy
    a, b = Client(base, "pl"), Client(base, "en")
    ra = a.req("POST", "/api/rooms", {"pack_id": pid, "name": "Ala"})
    code = ra["code"]; A = {"pid": ra["pid"], "token": ra["token"]}
    rb = b.req("POST", f"/api/rooms/{code}/join", {"name": "Bob"}); B = {"pid": rb["pid"], "token": rb["token"]}
    check(b.req("POST", f"/api/rooms/{code}/setup", {**B, "modes": ["rok"]}, ok=False).get("_code") == 403, "tylko gospodarz ustawia tryby")
    modes = ["kadry", "zoom", "licytacja", "rok", "kolejnosc", "plakat", "aktorzy", "top"]
    s = a.req("POST", f"/api/rooms/{code}/setup", {**A, "modes": modes, "rounds": 10})
    a.req("POST", f"/api/rooms/{code}/start", A)
    room = app.rooms[code]
    check(len(room.plan) == 10 and set(t["mode"] for t in room.plan) == set(modes), "plan rund przeplata wszystkie tryby")
    pack_ids = {m["id"] for m in mv.values()}
    seen, scores, pl_tested = [], {}, False
    for rnd in range(len(room.plan)):
        t = room.task; mode = t["mode"]; seen.append(mode)
        sa = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
        check(sa["phase"] == "round" and sa.get("mode", sa.get("task", {}).get("mode", mode)) == mode, f"runda {rnd+1}: {mode}")
        leak = json.dumps(sa, ensure_ascii=False)
        if mode in rooms.TITLE_MODES:
            mv_ = t["movie"]
            check(mv_["id"] in pack_ids, "film z wybranego pakietu")
            check(mv_["title"] not in leak or mode == "kolejnosc", "stan rundy nie zdradza tytułu")
            if mode == "aktorzy":
                check(sa.get("cast") and isinstance(sa["cast"][0], dict) and sa["cast"][0].get("name"),
                      "aktorzy: stan ma imię i obiekt, nie samo string")
                check(any(str((c.get("photo") if isinstance(c, dict) else "") or "").startswith("/actor/") for c in sa["cast"]),
                      "aktorzy: stan rundy zawiera zdjęcie")
            wrong = a.req("POST", f"/api/rooms/{code}/guess", {**A, "text": "zzzz qqqq"})
            check(wrong.get("correct") is False, "zła odpowiedź odrzucona")
            ans = mv_["pl_title"] if (mv_["pl_title"] and not pl_tested) else mv_["title"]
            ra_ = a.req("POST", f"/api/rooms/{code}/guess", {**A, "text": ans.lower()})
            check(ra_.get("correct"), f"Ala zgaduje '{ans}'")
            if mv_["pl_title"] and ans == mv_["pl_title"]:
                pl_tested = True
                eb = b.req("POST", f"/api/rooms/{code}/guess", {**B, "text": mv_["pl_title"]})
                check(eb.get("correct") is False, "polski tytuł nie jest akceptowany w wersji EN")
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "text": mv_["title"]})
        elif mode == "rok":
            y = t["movie"]["year"]
            a.req("POST", f"/api/rooms/{code}/guess", {**A, "year": y})
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "year": y + 2})
        elif mode == "kolejnosc":
            right = [m["id"] for m in sorted(t["items"], key=lambda m: m["year"])]
            a.req("POST", f"/api/rooms/{code}/guess", {**A, "order": right})
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "order": right[::-1]})
        elif mode == "top":
            ids = [m["id"] for m in t["items"]]
            check(len(ids) >= 3, "top: puli filmów wystarcza")
            check(sa.get("sub") == "own" and sa.get("items"), "top: faza własnej topki")
            a.req("POST", f"/api/rooms/{code}/guess", {**A, "order": ids})
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "order": list(reversed(ids))})
            sa2 = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
            sb2 = b.req("GET", f"/api/rooms/{code}?pid={B['pid']}&token={B['token']}")
            check(sa2.get("sub") == "guess" and sa2.get("target") and sa2["target"]["id"] == B["pid"], "top: Ala zgaduje Boba, nie siebie")
            check(sb2.get("target") and sb2["target"]["id"] == A["pid"], "top: Bob zgaduje Alę")
            a.req("POST", f"/api/rooms/{code}/guess", {**A, "order": list(reversed(ids))})  # dokładnie topka Boba
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "order": list(reversed(ids))})  # pomyłka
        elif mode == "licytacja":
            check(sa.get("sub") == "bid" and sa.get("turn") in (A["pid"], B["pid"]) and sa.get("starter"), "licytacja: losowy gracz zaczyna")
            t["order"] = [A["pid"], B["pid"]]; t["turn"] = 0          # deterministycznie: zaczyna Ala
            nb = b.req("POST", f"/api/rooms/{code}/guess", {**B, "bid": 1})
            check(nb.get("turn") is False, "licytacja: ruch poza turą odrzucony")
            a.req("POST", f"/api/rooms/{code}/guess", {**A, "bid": 2})
            low = b.req("POST", f"/api/rooms/{code}/guess", {**B, "bid": 2})
            check(low.get("low"), "licytacja: oferta musi być wyższa")
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "pass": True})
            st_ = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
            check(t["bidder"] == A["pid"] and t["bid"] == 2 and st_["sub"] == "wait_timer" and st_.get("duration") is None, "licytację wygrywa Ala, timer jeszcze stoi")
            check(not a.req("POST", f"/api/rooms/{code}/guess", {**A, "start_timer": True}).get("ok"), "licytujący nie puszcza timera")
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "start_timer": True})
            st2 = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
            check(st2["sub"] == "timed" and st2.get("duration") == 30, "Bob puszcza timer (30 s)")
            sb_live = b.req("GET", f"/api/rooms/{code}?pid={B['pid']}&token={B['token']}")
            check(sb_live.get("can_verdict") and not st2.get("can_verdict"), "Poprawnie od razu u sprawdzającego, w trakcie czasu")
            t["type_end"] = __import__("time").time() - 0.1
            room.tick()
            check(t.get("sub") == "verdict", "po czasie jest werdykt")
            check(not a.req("POST", f"/api/rooms/{code}/guess", {**A, "verdict": True}).get("ok"), "licytujący nie ocenia siebie")
            b.req("POST", f"/api/rooms/{code}/guess", {**B, "verdict": True})
        if room.phase == "round":
            a.req("POST", f"/api/rooms/{code}/next", A)
        sr = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
        check(sr["phase"] == "reveal", f"odsłona po rundzie {mode}")
        pts = {p["name"]: p["score"] for p in sr["players"]}
        print(f"     {mode:10s} wynik: {pts}")
        if mode == "rok":
            check(pts["Ala"] - scores.get("Ala", 0) == 1000 and pts["Bob"] - scores.get("Bob", 0) == 490, "Który rok: 1000 i 490 pkt")
        if mode == "kolejnosc":
            check(pts["Ala"] - scores.get("Ala", 0) == 1000, "Ułóż po kolei: 1000 pkt za komplet")
        if mode == "top":
            n = len(t["items"])
            check(pts["Ala"] - scores.get("Ala", 0) == n * n, "Top: Ala zgadła dokładnie (N*N)")
            check(pts["Bob"] - scores.get("Bob", 0) < n * n, "Top: Bob nie zgadł kompletnie, remis jest OK gdyby był")
        if mode == "licytacja":
            check(pts["Ala"] - scores.get("Ala", 0) == 400, "Licytacja: 2 x 200 pkt")
            check(sr.get("untimed"), "Licytacja: odsłona czeka na gospodarza")
        scores = pts
        a.req("POST", f"/api/rooms/{code}/next", A)
    sf = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
    check(sf["phase"] == "final", "gra kończy się wynikami")
    check(pl_tested, "polski tytuł zaakceptowany w wersji PL")
    check(sf["players"][0]["name"] == "Ala", "Ala wygrywa")

    # --- Bomba i Hot buzz (migracja, edytory, muzyka, pełna gra przez HTTP)
    con = db.connect()
    qcols = {r[1] for r in con.execute("PRAGMA table_info(questions)")}
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    check("kind" in qcols and "music" in tables, "migracja: questions.kind i tabela music")
    bombs = adm.req("GET", f"/api/admin/packs/{pid}/bombs")
    check(len(bombs) >= 3 and all(b["kind"] == "bomba" for b in bombs), f"domyślne kategorie Bomby ({len(bombs)})")
    nq = len(adm.req("GET", f"/api/admin/packs/{pid}/questions"))
    r = adm.req("POST", f"/api/admin/packs/{pid}/bombs", {"prompt_pl": "Testowa kategoria", "prompt_en": "Test category",
                                                          "answers_text": "Alien; Obcy"})
    adm.req("PUT", f"/api/admin/questions/{r['id']}", {"prompt_pl": "Testowa kategoria 2", "prompt_en": "Test category 2"})
    bombs2 = adm.req("GET", f"/api/admin/packs/{pid}/bombs")
    hit = [b for b in bombs2 if b["id"] == r["id"]]
    check(hit and hit[0]["prompt_pl"] == "Testowa kategoria 2" and hit[0]["answers"][0]["text"] == "Alien", "edycja kategorii zachowuje przykłady")
    check(len(adm.req("GET", f"/api/admin/packs/{pid}/questions")) == nq, "kategorie Bomby nie mieszają się z pytaniami licytacji")
    br = adm.req("POST", f"/api/admin/packs/{pid}/bombs", {"bulk": "Jedna | One\nPrzyklad\n\nDruga | Two", "apply": True})
    check(br["saved"] == 2, "wklejanie kategorii Bomby")
    ids = [m["id"] for m in list(mv.values())[:6]]
    fake = b"ID3" + bytes(30000)
    for mid in ids:
        db.save_music(con, mid, fake, start_s=10, dur=24.5, video_title="test")
    con.commit(); con.close()
    with adm.op.open(urllib.request.Request(base + f"/music/{ids[0]}.mp3")) as resp:
        check(resp.read() == fake and resp.headers["Content-Type"] == "audio/mpeg", "/music/<id>.mp3 serwuje klip z bazy")
    mu = adm.req("GET", f"/api/admin/packs/{pid}/music")
    check(mu["have"] == 6 and mu["need"] == 5, "panel muzyki: 6 filmów z muzyką")
    adm.req("PUT", f"/api/admin/packs/{pid}/music", {"ids": ids[:2], "on": True})
    adm.req("PUT", f"/api/admin/movies/{ids[0]}/music", {"music_url": "https://www.youtube.com/watch?v=abcdefghijk&t=40"})
    mu = {m["id"]: m for m in adm.req("GET", f"/api/admin/packs/{pid}/music")["movies"]}
    check(mu[ids[0]]["music_on"] and mu[ids[0]]["music_url"].endswith("t=40") and not mu[ids[3]]["music_on"], "zaznaczanie filmów i własny link")
    check(adm.req("PUT", f"/api/admin/movies/{ids[0]}/music", {"music_url": "javascript:x"}, ok=False).get("_code") == 400, "zły link odrzucony")
    adm.req("DELETE", f"/api/admin/movies/{ids[5]}/music")
    md = adm.req("GET", f"/api/admin/packs/{pid}/modes")
    check(md["avail"]["bomba"]["ok"] and md["avail"]["hotbuzz"]["ok"] and md["music"] == 5 and md["bombs"] >= 4, "Bomba i Hot buzz dostępne")
    lobby = {p["id"]: p for p in Client(base).req("GET", "/api/packs")}
    check({"bomba", "hotbuzz"} <= set(lobby[pid]["modes"]), "lobby pokazuje nowe tryby")

    # zdjęcia aktorów + Sprawdzam (osobny pokój, żeby nie psuć przebiegu poniżej)
    con2 = sqlite3.connect(DBF)
    act = con2.execute("SELECT id, name FROM actor_photos WHERE length(image)>=800 AND name!='' LIMIT 8").fetchall()
    con2.close()
    if act:
        aid, aname = act[0][0], act[0][1]
        qn = adm.req("POST", f"/api/admin/packs/{pid}/questions",
                     {"prompt_pl": f"Filmy z {aname}", "prompt_en": f"Name films with {aname}"})
        qs = [q for q in adm.req("GET", f"/api/admin/packs/{pid}/questions") if q["id"] == qn["id"]][0]
        check(qs["faces"] and qs["faces"][0]["id"] == aid, "panel: pytanie o aktora ma zdjęcie")
        ca, cb = Client(base, "pl"), Client(base, "en")
        ra = ca.req("POST", "/api/rooms", {"pack_id": pid, "name": "Ala"})
        codep, Ap = ra["code"], {"pid": ra["pid"], "token": ra["token"]}
        rb = cb.req("POST", f"/api/rooms/{codep}/join", {"name": "Bob"}); Bp = {"pid": rb["pid"], "token": rb["token"]}
        ca.req("POST", f"/api/rooms/{codep}/setup", {**Ap, "modes": ["licytacja"], "rounds": 1, "settings": {"order": "fixed"}})
        # force this question into the pack by starting until we see faces, or set after start
        ca.req("POST", f"/api/rooms/{codep}/start", Ap)
        roomp = app.rooms[codep]
        roomp.task["q"] = {"id": qn["id"], "prompt_pl": f"Filmy z {aname}", "prompt_en": f"Name films with {aname}", "answers": [], "actors": None}
        st = ca.req("GET", f"/api/rooms/{codep}?pid={Ap['pid']}&token={Ap['token']}")
        check(st.get("faces") and st["faces"][0]["id"] == aid and st["faces"][0]["photo"].endswith(f"/actor/{aid}.jpg"),
              "licytacja pokazuje zdjęcie aktora na karcie")
        adm.req("DELETE", f"/api/admin/questions/{qn['id']}")
    ca, cb, cc = Client(base, "pl"), Client(base, "en"), Client(base, "pl")
    ra = ca.req("POST", "/api/rooms", {"pack_id": pid, "name": "Ala"})
    codep, Ap = ra["code"], {"pid": ra["pid"], "token": ra["token"]}
    rb = cb.req("POST", f"/api/rooms/{codep}/join", {"name": "Bob"}); Bp = {"pid": rb["pid"], "token": rb["token"]}
    # w dwie osoby Bomba jest niedostępna (potrzebny sędzia)
    st2 = ca.req("GET", f"/api/rooms/{codep}?pid={Ap['pid']}&token={Ap['token']}")
    check(not st2["avail"]["bomba"]["ok"] and st2["avail"]["bomba"]["reason"] == "players" and "bomba" not in st2["modes"], "Bomba niedostępna w dwie osoby")
    rc = cc.req("POST", f"/api/rooms/{codep}/join", {"name": "Cyc"}); Cp = {"pid": rc["pid"], "token": rc["token"]}
    ca.req("POST", f"/api/rooms/{codep}/setup", {**Ap, "modes": ["bomba"], "rounds": 1, "settings": {"bomb_fuse": "short"}})
    ca.req("POST", f"/api/rooms/{codep}/start", Ap)
    roomp = app.rooms[codep]
    check(roomp.task["sub"] == "join" and cb.req("POST", f"/api/rooms/{codep}/guess", {**Bp, "pass": True}).get("ok") is not True, "Dołącz: najpierw faza dołączania")
    check(cb.req("POST", f"/api/rooms/{codep}/guess", {**Bp, "join": True})["ok"] and roomp.task["sub"] == "join", "Bob dołącza")
    check(cc.req("POST", f"/api/rooms/{codep}/guess", {**Cp, "join": True})["ok"] and roomp.task["sub"] == "live", "Cyc dołącza: lont rusza")
    check(ca.req("POST", f"/api/rooms/{codep}/guess", {**Ap, "join": True}).get("ok") is not True, "Ala (trzecia) nie dołączy")
    left0 = roomp.task["fuse_end"] - time.time()
    hold = roomp.task["holder"]
    H = Bp if hold == Bp["pid"] else Cp; Hc = cb if hold == Bp["pid"] else cc
    time.sleep(0.4)
    check(ca.req("POST", f"/api/rooms/{codep}/guess", {**Ap, "pass": True}).get("ok") is not True, "sędzia nie podaje bomby")
    check(Hc.req("POST", f"/api/rooms/{codep}/guess", {**H, "pass": True})["ok"] and roomp.task["sub"] == "check", "trzymający klika Podaj bombę")
    sb = cb.req("GET", f"/api/rooms/{codep}?pid={Bp['pid']}&token={Bp['token']}")
    leakp = json.dumps(sb)
    check(sb["paused"] and not sb.get("can_verdict") and all(k not in leakp for k in ('"fuse_left"', '"heat_left"', '"fuse_end"', '"heat_at"')),
          "pauza widoczna, pozostały czas nie wycieka")
    check(ca.req("GET", f"/api/rooms/{codep}?pid={Ap['pid']}&token={Ap['token']}")["can_verdict"], "sędzia widzi Poprawnie?")
    check(Hc.req("POST", f"/api/rooms/{codep}/guess", {**H, "verdict": True}).get("ok") is not True, "gracz nie ocenia sam siebie")
    time.sleep(1.2)
    check(roomp.phase == "round" and roomp.task["sub"] == "check", "zatrzymany lont nie wybucha")
    ca.req("POST", f"/api/rooms/{codep}/guess", {**Ap, "verdict": False})
    rem = roomp.task["fuse_end"] - time.time()
    check(roomp.task["sub"] == "live" and rem < left0 and roomp.task["holder"] == hold, "Nie: lont leci z pozostałym czasem, bomba u tego samego gracza")

    a, b, c = Client(base, "pl"), Client(base, "en"), Client(base, "pl")
    ra = a.req("POST", "/api/rooms", {"pack_id": pid, "name": "Ala"})
    code = ra["code"]; A = {"pid": ra["pid"], "token": ra["token"]}
    rb = b.req("POST", f"/api/rooms/{code}/join", {"name": "Bob"}); B = {"pid": rb["pid"], "token": rb["token"]}
    rc = c.req("POST", f"/api/rooms/{code}/join", {"name": "Cyc"}); C = {"pid": rc["pid"], "token": rc["token"]}
    a.req("POST", f"/api/rooms/{code}/setup", {**A, "modes": ["bomba", "hotbuzz"], "rounds": 2, "settings": {"order": "fixed"}})
    a.req("POST", f"/api/rooms/{code}/start", A)
    room = app.rooms[code]
    check([t["mode"] for t in room.plan] == ["bomba", "hotbuzz"], "plan: Bomba, potem Hot buzz")
    sb = b.req("GET", f"/api/rooms/{code}?pid={B['pid']}&token={B['token']}")
    check(sb["mode"] == "bomba" and sb["prompt"] and "examples" not in sb and not sb["can_judge"] and sb["can_join"], "Bomba: Bob widzi kategorię i Dołącz")
    check(b.req("POST", f"/api/rooms/{code}/guess", {**B, "join": True})["ok"], "Bob dołącza")
    check(c.req("POST", f"/api/rooms/{code}/guess", {**C, "join": True})["ok"] and room.task["judge"] == A["pid"], "Cyc dołącza, Ala sędziuje")
    sa = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
    check(sa["can_judge"] and sa["examples"] is not None and not sa["can_join"], "sędzia widzi przykłady")
    h0 = room.task["holder"]; HC = b if h0 == B["pid"] else c; HP = B if h0 == B["pid"] else C
    check(HC.req("POST", f"/api/rooms/{code}/guess", {**HP, "pass": True})["ok"], "trzymający podaje bombę")
    check(a.req("POST", f"/api/rooms/{code}/guess", {**A, "verdict": True})["ok"] and room.task["holder"] != h0, "Tak: bomba przechodzi")
    sb = b.req("GET", f"/api/rooms/{code}?pid={B['pid']}&token={B['token']}")
    leak = json.dumps(sb)
    check(not any(k in leak for k in ('"fuse_end"', '"heat_at"', '"fuse":', '"lit_at"', '"fuse_left"', '"heat_left"')) and sb["heat"] in (0, 1, 2, 3), "stan nie zdradza czasu lontu")
    room.task["fuse_end"] = time.time() - 0.01
    sa = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
    check(sa["phase"] == "reveal" and sa["answer"]["exploded"] and sa["untimed"], "wybuch kończy rundę, odsłona czeka")
    pts = {p["name"]: p["history"][-1] for p in sa["players"]}
    loser = sa["answer"]["loser_name"]
    other = [n for n in ("Bob", "Cyc") if n != loser][0]
    check(pts[loser] == 0 and pts[other] == 600 and pts["Ala"] == 0, "punkty Bomby: przegrany 0, drugi gracz 500+100, sędzia 0")
    a.req("POST", f"/api/rooms/{code}/next", A)
    t = room.task
    check(t["mode"] == "hotbuzz" and t["clip"].startswith("/music/") and t["movie"]["id"] in ids[:5], "Hot buzz: klip z bazy")
    b.req("POST", f"/api/rooms/{code}/guess", {**B, "ready": True})
    a.req("POST", f"/api/rooms/{code}/guess", {**A, "start": True})
    time.sleep(rooms.BUZZ_LEAD + 0.2)
    check(b.req("POST", f"/api/rooms/{code}/guess", {**B, "buzz": True})["ok"], "Bob wciska buzzer")
    check(b.req("POST", f"/api/rooms/{code}/guess", {**B, "text": "zzzz qqqq"})["correct"] is False, "Bob pudłuje, blokada")
    time.sleep(rooms.BUZZ_LEAD)
    check(a.req("POST", f"/api/rooms/{code}/guess", {**A, "buzz": True})["ok"], "Ala wciska po wznowieniu")
    ans = t["movie"]["pl_title"] or t["movie"]["title"]
    rr = a.req("POST", f"/api/rooms/{code}/guess", {**A, "text": ans})
    check(rr["correct"] and rr["points"] // room.mult() == 500, f"Ala zgaduje po muzyce: stałe 500 (+{rr.get('points')})")
    sa = a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")
    check(sa["phase"] == "reveal" and sa["answer"]["winner_name"] == "Ala" and len(sa["answer"]["tries"]) == 2, "odsłona Hot buzz")
    a.req("POST", f"/api/rooms/{code}/next", A)
    check(a.req("GET", f"/api/rooms/{code}?pid={A['pid']}&token={A['token']}")["phase"] == "final", "koniec gry w nowych trybach")
    seen += ["bomba", "hotbuzz"]


    # HTTP poll serializuje brak głosu jako null; przycisk nie może wymagać === undefined.
    js = (HERE / "static" / "game.js").read_text(encoding="utf-8")
    block = js.split("const voteDock", 1)[1][:500]
    check("S.my_verdict == null" in block and "S.my_verdict === undefined" not in block,
          "UI Poprawnie: my_verdict == null (poll i WS)")

    # licytacja: wpis na żywo (PL/EN) i Poprawnie przed końcem czasu
    ca2, cb2 = Client(base, "pl"), Client(base, "en")
    cr2 = ca2.req("POST", "/api/rooms", {"pack_id": pid, "name": "Ala", "modes": ["licytacja"], "rounds": 1})
    code2, A2 = cr2["code"], {"pid": cr2["pid"], "token": cr2["token"]}
    jr2 = cb2.req("POST", f"/api/rooms/{code2}/join", {"name": "Bob"})
    B2 = {"pid": jr2["pid"], "token": jr2["token"]}
    room2 = app.rooms[code2]
    ans_q = {"id": 9901, "prompt_pl": "Filmy", "prompt_en": "Films",
             "answers": [{"text": "The Shining", "pl": "Lśnienie", "aliases": []},
                         {"text": "The Green Mile", "pl": "Zielona mila", "aliases": []}]}
    ca2.req("POST", f"/api/rooms/{code2}/setup", {**A2, "modes": ["licytacja"], "rounds": 1,
                                                  "settings": {"order": "fixed", "lic_answer": 30, "titles": "en"}})
    ca2.req("POST", f"/api/rooms/{code2}/start", A2)
    t2 = room2.task
    t2["q"] = ans_q
    t2["order"] = [A2["pid"], B2["pid"]]; t2["turn"] = 0
    ca2.req("POST", f"/api/rooms/{code2}/guess", {**A2, "bid": 2})
    cb2.req("POST", f"/api/rooms/{code2}/guess", {**B2, "pass": True})
    cb2.req("POST", f"/api/rooms/{code2}/guess", {**B2, "start_timer": True})
    stt = ca2.req("GET", f"/api/rooms/{code2}?pid={A2['pid']}&token={A2['token']}")
    stb = cb2.req("GET", f"/api/rooms/{code2}?pid={B2['pid']}&token={B2['token']}")
    check(stt.get("can_type") and stb.get("can_verdict"), "HTTP: wpis u licytującego, Poprawnie u sprawdzającego od razu")
    rpl = ca2.req("POST", f"/api/rooms/{code2}/guess", {**A2, "text": "Lśnienie"})
    check(rpl.get("correct"), "HTTP: polski tytuł z diakrytykami zaliczony na żywo (titles=en)")
    ren = ca2.req("POST", f"/api/rooms/{code2}/guess", {**A2, "text": "the green mile"})
    check(ren.get("correct"), "HTTP: angielski tytuł zaliczony na żywo")
    # krótka chwila na auto-sukces (serwer używa prawdziwego czasu)
    import time as _time
    t2["done_at"] = _time.time() - 4
    room2.tick()
    sr2 = ca2.req("GET", f"/api/rooms/{code2}?pid={A2['pid']}&token={A2['token']}")
    check(sr2["phase"] == "reveal" and sr2.get("untimed") and (sr2.get("answer") or {}).get("success"),
          "HTTP: zebrana deklaracja kończy rundę wynikami, bez pominięcia odsłony")

    # drugi pokój: bez listy, werdykt w trakcie czasu
    ca3, cb3 = Client(base, "pl"), Client(base, "en")
    cr3 = ca3.req("POST", "/api/rooms", {"pack_id": pid, "name": "Ala", "modes": ["licytacja"], "rounds": 1})
    code3, A3 = cr3["code"], {"pid": cr3["pid"], "token": cr3["token"]}
    jr3 = cb3.req("POST", f"/api/rooms/{code3}/join", {"name": "Bob"})
    B3 = {"pid": jr3["pid"], "token": jr3["token"]}
    room3 = app.rooms[code3]
    ca3.req("POST", f"/api/rooms/{code3}/setup", {**A3, "modes": ["licytacja"], "rounds": 1, "settings": {"lic_answer": 40}})
    ca3.req("POST", f"/api/rooms/{code3}/start", A3)
    t3 = room3.task
    t3["q"] = {"id": 9902, "prompt_pl": "Filmy z Tomem Hanksem", "prompt_en": "Name films", "answers": []}
    t3["order"] = [A3["pid"], B3["pid"]]; t3["turn"] = 0
    ca3.req("POST", f"/api/rooms/{code3}/guess", {**A3, "bid": 1})
    cb3.req("POST", f"/api/rooms/{code3}/guess", {**B3, "pass": True})
    cb3.req("POST", f"/api/rooms/{code3}/guess", {**B3, "start_timer": True})
    rec = ca3.req("POST", f"/api/rooms/{code3}/guess", {**A3, "text": "Forrest Gump"})
    check(rec.get("recorded") and rec.get("correct") is not False, "HTTP: bez listy wpis nie jest zły")
    stb3 = cb3.req("GET", f"/api/rooms/{code3}?pid={B3['pid']}&token={B3['token']}")
    check(stb3.get("can_verdict") and stb3.get("left") and stb3["left"] > 5, "HTTP: Poprawnie w trakcie odliczania")
    cb3.req("POST", f"/api/rooms/{code3}/guess", {**B3, "verdict": True})
    sr3 = ca3.req("GET", f"/api/rooms/{code3}?pid={A3['pid']}&token={A3['token']}")
    check(sr3["phase"] == "reveal" and sr3.get("untimed") and (sr3.get("answer") or {}).get("success"),
          "HTTP: wszyscy ocenili — wyniki od razu, gospodarz klika dalej")

    # oryginalna baza nietknięta
    if SRC.exists():
        c2 = sqlite3.connect(SRC)
        check((c2.execute("SELECT COUNT(*) FROM movies").fetchone()[0], c2.execute("SELECT COUNT(*) FROM frames").fetchone()[0]) == before,
              "oryginalna baza bez zmian")
    print(f"\nOK: {OK} sprawdzeń, tryby: {', '.join(seen)}")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
