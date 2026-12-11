"""Test interfejsu w prawdziwej przeglądarce: python3 test_ui.py [katalog_na_zrzuty]
Odpala lokalny serwer na KOPII quiz.db (oryginał tylko do odczytu, sprawdzamy jego sumę) i steruje Chrome przez playwright.
Sprawdza: (1) zoom jest płynny (pętla rAF, brak skoków wstecz, także gdy nowy stan przychodzi z opóźnieniem sieci),
(2) przerysowanie nie podmienia obrazu zoomu, (3) podwójny Enter wysyła jedną odpowiedź, a w trakcie czeka "Wysyłam...",
(4) w licytacji punkty ma tylko odpowiadający. Bez playwright/Chrome test się pomija (SKIP).
"""
import hashlib, json, os, re, shutil, socket, sqlite3, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
OK = 0


def check(cond, msg):
    global OK
    if not cond:
        raise SystemExit("FAIL: " + msg)
    OK += 1
    print("  ok ", msg)


try:
    from playwright.sync_api import sync_playwright
except Exception:
    print("SKIP: brak playwright"); sys.exit(0)

orig = HERE / "quiz.db"
sha0 = hashlib.sha256(orig.read_bytes()).hexdigest()
tmp = Path(tempfile.mkdtemp(prefix="kadr-ui-"))
dbcopy = tmp / "quiz.db"
shutil.copy(orig, dbcopy)
_c = sqlite3.connect(dbcopy)
_c.execute("INSERT INTO packs(id, slug, name, description, color, sort, name_en, description_en) VALUES (9, 'remaki', 'Remaki', 'test', '#7A4DFF', 9, 'Remakes', 'test')")
for _t, _pl, _y in (("The Texas Chain Saw Massacre", "Teksańska masakra piłą mechaniczną", 1974), ("The Texas Chainsaw Massacre", "", 2003),
                    ("Alien", "Obcy", 1979), ("Jaws", "Szczęki", 1975)):
    _c.execute("INSERT INTO movies(pack_id, title, year, status, pl_title) VALUES (9, ?, ?, 'ok', ?)", (_t, _y, _pl))
_c.commit(); _c.close()
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BASE = f"http://127.0.0.1:{PORT}"
srv = subprocess.Popen([sys.executable, str(HERE / "app.py"), "--port", str(PORT), "--no-browser"],
                       env={**os.environ, "QUIZ_DB": str(dbcopy)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def api(path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


WSBASE = os.environ.get("WS_BASE", "http://127.0.0.1:8788")


def api_at(base, path, body=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def ws_up():
    try:
        api_at(WSBASE, "/api/packs"); return True
    except Exception:
        return False


def mkroom(modes, name="Ala", players=("Bob",), **extra):
    r = api("/api/rooms", {"pack_id": 1, "rounds": 2, "modes": modes, "name": name, **extra})
    others = [api(f"/api/rooms/{r['code']}/join", {"name": n}) for n in players]
    return r, others


def call(code, who, action, **kw):
    return api(f"/api/rooms/{code}/{action}", {"pid": who["pid"], "token": who["token"], **kw})


def get_modes(code, who):
    return api(f"/api/rooms/{code}?pid={who['pid']}&token={who['token']}")["modes"]


def shot(page, name, full=False):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / name), full_page=full)


SAMPLER = """() => new Promise(res => {
  const z = document.querySelector('#zimg'); const out = []; const t0 = performance.now();
  const f = () => { const m = new DOMMatrix(getComputedStyle(z).transform); out.push([performance.now() - t0, m.a]);
    if (performance.now() - t0 < 2600) requestAnimationFrame(f); else res(out); };
  requestAnimationFrame(f); })"""


def open_player(browser, ctxargs, code, who):
    ctx = browser.new_context(locale="pl-PL", **ctxargs)
    ctx.add_init_script(f"localStorage.setItem('kadr_room_{code}', JSON.stringify({json.dumps({'pid': who['pid'], 'token': who['token']})}));"
                        "localStorage.setItem('kadr_name','Ala');")
    page = ctx.new_page()
    page.goto(f"{BASE}/r/{code}")
    return ctx, page


try:
    t0 = time.time()
    while time.time() - t0 < 10:
        try:
            api("/api/packs"); break
        except Exception:
            time.sleep(0.2)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for label, ctxargs in (("desktop", {"viewport": {"width": 1280, "height": 800}}),
                               ("mobile", {"viewport": {"width": 390, "height": 780}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True})):
            print(f"zoom: {label}")
            host, (bob,) = mkroom(["zoom"], settings={"time": 30})
            ctx, page = open_player(browser, ctxargs, host["code"], host)
            call(host["code"], host, "start")
            page.wait_for_selector("#zimg", timeout=8000)
            samples = page.evaluate(SAMPLER)
            sc = [a for _, a in samples]
            ups = [b - a for a, b in zip(sc, sc[1:]) if b - a > 1e-6]
            step = max((abs(b - a) for a, b in zip(sc, sc[1:])), default=0)
            check(len(samples) > 60, f"{label}: zoom rysowany co klatkę ({len(samples)} próbek w 2,6 s, nie co 200 ms)")
            check(not ups, f"{label}: skala tylko maleje, brak skoków wstecz")
            check(step < 0.03, f"{label}: największy krok między klatkami {step:.4f} < 0.03")
            check(sc[0] > sc[-1] > 1, f"{label}: kadr się oddala ({sc[0]:.2f} -> {sc[-1]:.2f})")
            anim = page.evaluate("getComputedStyle(document.querySelector('#zimg')).animationName")
            check(anim in ("fadeop", "none"), f"{label}: wejście obrazu tylko opacity albo bez animacji ({anim}), bez ruszania transform")
            shot(page, f"zoom-{label}-1.png")
            # nowy stan z opóźnieniem sieci (elapsed o 0,4 s starszy) nie cofa zoomu
            before = page.evaluate("new DOMMatrix(getComputedStyle(document.querySelector('#zimg')).transform).a")
            after = page.evaluate("""async () => { const s = JSON.parse(JSON.stringify(S)); s.elapsed = elapsedNow() - 0.4;
              await gotState(s); await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              return new DOMMatrix(getComputedStyle(document.querySelector('#zimg')).transform).a; }""")
            check(after <= before + 1e-3, f"{label}: spóźniony stan nie cofa zoomu ({before:.3f} -> {after:.3f})")
            # przerysowanie widoku zostawia ten sam węzeł obrazu
            same = page.evaluate("""() => { const z = document.querySelector('#zimg'); z.__mark = 1; lastKey = ''; render();
              return document.querySelector('#zimg').__mark === 1; }""")
            check(same, f"{label}: przerysowanie nie podmienia obrazu (bez przeładowania i ponownego fade-in)")
            page.wait_for_timeout(400)
            shot(page, f"zoom-{label}-2.png")
            ctx.close()

        print("odpowiedź: podwójny Enter, stan oczekiwania")
        host, (bob,) = mkroom(["kadry"])
        ctx, page = open_player(browser, {"viewport": {"width": 1280, "height": 800}}, host["code"], host)
        # opóźniamy odpowiedzi na /guess po stronie przeglądarki (symulacja wolnej sieci / zimnego Durable Object)
        page.evaluate("""() => { window.__posts = []; const f = window.fetch;
          window.fetch = async (u, o) => { if (String(u).endsWith('/guess') && o && o.method === 'POST') { window.__posts.push(o.body); await new Promise(r => setTimeout(r, 900)); } return f(u, o); }; }""")
        call(host["code"], host, "start")
        page.wait_for_selector("#g", timeout=8000)
        frame = api(f"/api/rooms/{host['code']}?pid={host['pid']}&token={host['token']}")["frames"][0]
        title = sqlite3.connect(f"file:{dbcopy}?mode=ro", uri=True).execute(
            "SELECT m.title FROM frames f JOIN movies m ON m.id=f.movie_id WHERE f.id=?", (frame,)).fetchone()[0]
        page.fill("#g", "zzzz to na pewno nie film")
        page.press("#g", "Enter"); page.press("#g", "Enter"); page.press("#g", "Enter")
        page.wait_for_timeout(500)
        check((page.text_content("#fb") or "").strip() == "Wysyłam...", "w trakcie czekania widać 'Wysyłam...'")
        check(page.is_disabled("#gf button"), "przycisk zgaduję zablokowany na czas wysyłki")
        shot(page, "odpowiedz-wysylam.png")
        page.wait_for_timeout(1200)
        posts = page.evaluate('window.__posts')
        check(len(posts) == 1, f"trzy Entery = jedno żądanie ({len(posts)})")
        check("Nie, to nie" in (page.text_content("#fb") or ""), "zła odpowiedź: normalny komunikat, nie błąd wysyłki")
        check(not page.query_selector(".toast"), "brak czerwonego błędu po podwójnym Enterze")
        page.fill("#g", title)
        page.press("#g", "Enter"); page.press("#g", "Enter")
        page.wait_for_selector(".gotit", timeout=8000)
        posts = page.evaluate('window.__posts')
        check(len(posts) == 2, f"druga (poprawna) odpowiedź to jedno żądanie ({len(posts)})")
        check(not page.query_selector(".toast"), "poprawna odpowiedź bez komunikatu o błędzie")
        shot(page, "odpowiedz-przyjeta.png")
        ctx.close()

        print("kadry: poprawna odpowiedź od razu pokazuje pasek Brawo, bez fałszywego błędu")
        con_ro = sqlite3.connect(f"file:{dbcopy}?mode=ro", uri=True)
        title_of = lambda fid: con_ro.execute("SELECT m.title FROM frames f JOIN movies m ON m.id=f.movie_id WHERE f.id=?", (fid,)).fetchone()[0]
        VIEWS = (("desktop", {"viewport": {"width": 1280, "height": 800}}),
                 ("mobile", {"viewport": {"width": 390, "height": 780}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True}))

        def sign(ctx, code, who, name):
            ctx.add_init_script(f"localStorage.setItem('kadr_room_{code}', JSON.stringify({json.dumps({'pid': who['pid'], 'token': who['token']})}));"
                                f"localStorage.setItem('kadr_name','{name}');")

        def answer_flow(label, base, mode, ctxargs, lose_reply=False):
            """Ala odpowiada poprawnie, Bob (otwarty w drugiej przeglądarce) jeszcze nie: runda trwa dalej."""
            a = api_at(base, "/api/rooms", {"pack_id": 1, "rounds": 2, "modes": [mode], "name": "Ala"})
            b = api_at(base, f"/api/rooms/{a['code']}/join", {"name": "Bob"})
            code = a["code"]
            ctx = browser.new_context(locale="pl-PL", **ctxargs); sign(ctx, code, a, "Ala")
            bctx = browser.new_context(locale="pl-PL", viewport={"width": 800, "height": 600}); sign(bctx, code, b, "Bob")
            bpage = bctx.new_page(); bpage.goto(f"{base}/r/{code}")
            page = ctx.new_page(); page.goto(f"{base}/r/{code}")
            page.wait_for_selector("#start", timeout=8000); bpage.wait_for_selector("#view", timeout=8000)
            page.wait_for_function("S && S.players && S.players.length === 2 && S.players.every(p => p.online)", timeout=8000)
            page.click("#start")
            page.wait_for_selector("#g", timeout=8000)
            fid = page.evaluate("S.frames ? S.frames[S.stage] : +S.img.match(/frame\\/(\\d+)/)[1]")
            title = title_of(fid)
            if lose_reply:
                # odpowiedź serwera ginie po drodze (zerwane gniazdo, spóźniona odpowiedź), a stan i tak dochodzi
                page.evaluate("""() => { const o = window.rpc; window.rpc = async (a, b) => { const r = await o(a, b);
                  if (a === 'guess') throw new Error('Coś poszło nie tak'); return r; }; }""")
            t0 = time.time()
            page.fill("#g", title); page.press("#g", "Enter")
            page.wait_for_selector(".gotit", timeout=3000)
            dt = time.time() - t0
            page.wait_for_timeout(1700 if lose_reply else 400)
            fb = (page.text_content("#fb") or "") if page.query_selector("#fb") else ""
            check(page.query_selector(".gotit b") and "Brawo" in page.text_content(".gotit b"), f"{label}: pasek Brawo, zgadłeś ({dt:.2f} s)")
            check(not page.query_selector(".toast") and "nie" not in fb.lower(), f"{label}: pod polem nie ma błędu ({fb or 'pusto'})")
            check(page.evaluate("S.players.find(p => p.id === S.me).got.points") > 0, f"{label}: punkty na tablicy")
            check(page.evaluate("S.phase") == "round", f"{label}: Bob jeszcze gra, runda trwa")
            if SHOTS:
                shot(page, f"kadr-brawo-{label}.png")
            ctx.close(); bctx.close()

        for label, ctxargs in VIEWS:
            answer_flow(f"HTTP {label}", BASE, "kadry", ctxargs)
        if ws_up():
            for label, ctxargs in VIEWS:
                answer_flow(f"WS {label} kadry", WSBASE, "kadry", ctxargs)
            answer_flow("WS mobile kadry, odpowiedź RPC zgubiona", WSBASE, "kadry", VIEWS[1][1], lose_reply=True)
        else:
            print("  SKIP: brak wrangler dev na " + WSBASE + " (tryb WebSocket nie sprawdzony; uruchom `npx wrangler dev --port 8788` w cloudflare/)")
        # to samo dla trybów z polem na tytuł: klucz widoku musi zawierać moją zaliczoną odpowiedź
        keys = page_keys = None
        ctx = browser.new_context(locale="pl-PL", viewport={"width": 800, "height": 600}); pg = ctx.new_page(); pg.goto(BASE + "/")
        pg.wait_for_function("typeof roundKey === 'function'")
        res = pg.evaluate("""() => { const out = {}; const base = {phase: 'round', round: 1, me: 'a', players: [{id: 'a', got: null}], pack: {id: 1}};
          for (const mode of ['kadry', 'zoom', 'plakat', 'aktorzy']) {
            S = {...base, mode, stage: 0}; const k1 = roundKey();
            S = {...base, mode, stage: 0, players: [{id: 'a', got: {points: 500, stage: 0}}]}; out[mode] = k1 !== roundKey(); }
          return out; }""")
        check(all(res.values()), f"klucz widoku zmienia się po zaliczeniu we wszystkich trybach z polem na tytuł ({res})")
        ctx.close()

        print("Ułóż po kolei: starszy / nowszy przy tym samym tytule")
        for label, ctxargs in VIEWS:
            r = api("/api/rooms", {"pack_id": 9, "rounds": 1, "modes": ["kolejnosc"], "name": "Ala"})
            ctx, page = open_player(browser, ctxargs, r["code"], r)
            call(r["code"], r, "start")
            page.wait_for_selector(".orderlist .ot", timeout=8000)
            labs = page.evaluate("[...document.querySelectorAll('.orderlist .ot')].map(e => [e.innerText.replace(/\\s+/g, ' ').trim(), e.querySelector('.remake') && e.querySelector('.remake').innerText])")
            tex = [l for l in labs if "Texas" in l[0] or "Teksa" in l[0]]
            check(len(tex) == 2 and sorted(l[1] for l in tex) == ["nowszy", "starszy"], f"{label}: w trakcie układania oba Teksasy mają etykietę ({tex})")
            check(all(l[1] is None for l in labs if l not in tex), f"{label}: inne filmy bez etykiety")
            check(page.evaluate("[...document.querySelectorAll('.orderlist .remake')].every(e => { const r = e.getBoundingClientRect(); return r.right <= window.innerWidth && r.width > 20; })"), f"{label}: etykiety mieszczą się na ekranie")
            shot(page, f"starszy-nowszy-{label}.png")
            page.click("#osend")
            page.wait_for_selector(".cmp-list", timeout=8000)
            rev = page.evaluate("[...document.querySelectorAll('.cmp-list .ot')].map(e => e.querySelector('.remake') && e.querySelector('.remake').innerText).filter(Boolean)")
            check(sorted(rev) == ["nowszy", "nowszy", "starszy", "starszy"], f"{label}: wyniki: etykiety w obu kolumnach ({rev})")
            shot(page, f"starszy-nowszy-wyniki-{label}.png")
            ctx.close()
        # po angielsku
        r = api("/api/rooms?lang=en", {"pack_id": 9, "rounds": 1, "modes": ["kolejnosc"], "name": "Ala"})
        ctx = browser.new_context(locale="en-US", viewport={"width": 1280, "height": 800}); sign(ctx, r["code"], r, "Ala")
        page = ctx.new_page(); page.goto(f"{BASE}/r/{r['code']}?lang=en")
        call(r["code"], r, "start")
        page.wait_for_selector(".orderlist .ot", timeout=8000)
        en = page.evaluate("[...document.querySelectorAll('.orderlist .remake')].map(e => e.innerText).sort()")
        check(en == ["newer", "older"], f"EN: older / newer ({en})")
        ctx.close()

        print("licytacja: ustawienie wpisuje / mówi na głos")
        for label, ctxargs in VIEWS:
            host, (bob, cat) = mkroom(["licytacja"], players=("Bob", "Cyp"))
            code = host["code"]
            ctx, page = open_player(browser, ctxargs, code, host)
            page.wait_for_selector("[data-set=lic_input]", timeout=8000)
            check(page.get_attribute("[data-set=lic_input][data-v=type]", "aria-pressed") == "true", f"{label}: domyślnie odpowiadający wpisuje")
            shot(page, f"licytacja-ustawienie-wpisuje-{label}.png")
            page.click("[data-set=lic_input][data-v=voice]")
            page.wait_for_function("S.settings.lic_input === 'voice'", timeout=5000)
            check(page.get_attribute("[data-set=lic_input][data-v=voice]", "aria-pressed") == "true", f"{label}: wybrano mówi na głos")
            shot(page, f"licytacja-ustawienie-glos-{label}.png")
            page.reload(); page.wait_for_selector("[data-set=lic_input]", timeout=8000)
            check(page.get_attribute("[data-set=lic_input][data-v=voice]", "aria-pressed") == "true", f"{label}: ustawienie zostaje po odświeżeniu")
            check(api(f"/api/rooms/{code}?pid={host['pid']}&token={host['token']}")["settings"]["lic_input"] == "voice", f"{label}: ustawienie zapisane na serwerze")
            call(code, host, "start")
            people = {host["pid"]: host, bob["pid"]: bob, cat["pid"]: cat}
            get = lambda who=host: api(f"/api/rooms/{code}?pid={who['pid']}&token={who['token']}")
            act = lambda pid, **kw: api(f"/api/rooms/{code}/guess", {"pid": pid, "token": people[pid]["token"], **kw})
            st = get()
            act(st["turn"], bid=2)
            for _ in range(2):
                st = get()
                if st.get("sub") != "bid":
                    break
                act(st["turn"], **{"pass": True})
            st = get(); bidder = st["bidder"]
            others = [p for p in people if p != bidder]
            act(others[0], start_timer=True)
            judge = next(p for p in others if get(people[p])["can_count"])
            # widok odpowiadającego: bez pola do wpisywania
            bctx, bpage = open_player(browser, ctxargs, code, people[bidder])
            bpage.wait_for_selector(".gotit.wait-box", timeout=8000)
            check(bpage.query_selector("#g") is None and "głos" in bpage.text_content(".gotit"), f"{label}: odpowiadający nie ma pola do wpisywania, tylko 'Mów odpowiedzi na głos'")
            shot(bpage, f"licytacja-glos-odpowiadajacy-{label}.png")
            jctx, jpage = open_player(browser, ctxargs, code, people[judge])
            jpage.wait_for_selector(".checklist button", timeout=8000)
            n = jpage.locator(".checklist button").count()
            check(n >= 2 and jpage.query_selector("#vyes") is not None, f"{label}: sędzia widzi listę ({n}) i przyciski Poprawnie / Źle")
            jpage.click(".checklist button >> nth=0")
            jpage.wait_for_function("document.querySelector('.checklist button.on')", timeout=5000)
            check(get(people[judge])["count"] == 1, f"{label}: odhaczenie liczy się na serwerze")
            shot(jpage, f"licytacja-glos-sedzia-{label}.png")
            jpage.click("#vyes")
            for o in others:
                if o != judge:
                    act(o, verdict=True)
            st = get()
            check(st["phase"] == "reveal" and {p["id"]: p["score"] for p in st["players"]}[bidder] == 400, f"{label}: sukces na głos: 200 x 2 dla odpowiadającego")
            for c in (ctx, bctx, jctx):
                c.close()

        print("licytacja: punkty tylko dla odpowiadającego")
        for verdict in (False, True):
            host, (bob, cat) = mkroom(["licytacja"], players=("Bob", "Cyp"))
            code = host["code"]
            call(code, host, "start")
            people = {host["pid"]: host, bob["pid"]: bob, cat["pid"]: cat}
            get = lambda: api(f"/api/rooms/{code}?pid={host['pid']}&token={host['token']}")
            act = lambda pid, **kw: api(f"/api/rooms/{code}/guess", {"pid": pid, "token": people[pid]["token"], **kw})
            st = get()
            act(st["turn"], bid=1)
            for _ in range(2):
                st = get()
                if st.get("sub") != "bid":
                    break
                act(st["turn"], **{"pass": True})
            st = get()
            bidder = st["bidder"]
            others = [p for p in people if p != bidder]
            act(others[0], start_timer=True)
            for o in others:
                act(o, verdict=verdict)
            st = get()
            scores = {p["id"]: p["score"] for p in st["players"]}
            check(st["phase"] == "reveal", f"werdykt {verdict}: runda w wynikach")
            if verdict:
                check(scores[bidder] == 200 and all(v == 0 for k, v in scores.items() if k != bidder), f"sukces: tylko odpowiadający +200 ({scores})")
            else:
                check(all(v == 0 for v in scores.values()), f"porażka: wszyscy 0 ({scores})")
            ctx, page = open_player(browser, {"viewport": {"width": 1280, "height": 800}}, code, host)
            page.wait_for_selector(".reveal, .board, #board", timeout=8000)
            page.wait_for_timeout(500)
            shot(page, f"licytacja-{'sukces' if verdict else 'porazka'}.png")
            ctx.close()
        EMOJI_RE = "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B06\u2705\u274C]"
        print("Bomba: trzech graczy, Dołącz, Podaj bombę, sędzia Tak/Nie, wybuch")
        host, (bob, cyc) = mkroom(["bomba"], players=("Bob", "Cyc"))
        code = host["code"]
        call(code, host, "setup", modes=["bomba"], rounds=1, settings={"bomb_fuse": "short"})   # tryb wybieramy dopiero w trzy osoby
        check(get_modes(code, host) == ["bomba"], "Bomba: w trzy osoby tryb da się wybrać")
        people = {host["pid"]: host, bob["pid"]: bob, cyc["pid"]: cyc}
        get = lambda who=host: api(f"/api/rooms/{code}?pid={who['pid']}&token={who['token']}")
        # w dwie osoby tryb jest wyszarzony z komunikatem (inny pokój)
        h2, (b2,) = mkroom(["bomba"])
        ctx2, pg2 = open_player(browser, {"viewport": {"width": 1280, "height": 800}}, h2["code"], h2)
        pg2.wait_for_selector(".modecard", timeout=8000)
        bomb_card = pg2.locator(".modecard", has_text="Bomba")
        check("off" in (bomb_card.get_attribute("class") or "") and "co najmniej 3 graczy" in bomb_card.text_content(), "w dwie osoby Bomba jest wyszarzona z komunikatem o 3 graczach")
        check(bomb_card.locator("input").is_disabled(), "w dwie osoby Bomby nie da się zaznaczyć")
        bomb_card.scroll_into_view_if_needed()
        shot(pg2, "00-bomba-dwie-osoby-wyszarzona.png")
        ctx2.close()
        call(code, host, "start")
        desk = {"viewport": {"width": 1280, "height": 800}}
        mob = {"viewport": {"width": 390, "height": 780}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True}
        cA, pA = open_player(browser, desk, code, host)       # Ala: nie dołączy, zostanie sędzią
        cB, pB = open_player(browser, mob, code, bob)        # Bob: telefon
        cC, pC = open_player(browser, desk, code, cyc)       # Cyc: komputer
        for pg in (pA, pB, pC):
            pg.wait_for_selector("#bjoin", timeout=8000)
        check(all(pg.is_visible("#bjoin") for pg in (pA, pB, pC)), "Bomba: wszyscy trzej widzą temat i przycisk Dołącz")
        check(bool(pB.text_content(".qprompt")) and re.search(r"\d+ s", pB.text_content("#bjleft") or "") is not None, "Bomba: temat i odliczanie na ekranie dołączania")
        check(pB.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "Bomba: ekran dołączania bez poziomego przewijania na telefonie")
        shot(pB, "01-dolacz-ekran-telefon.png", full=True)
        shot(pC, "01-dolacz-ekran-komputer.png", full=True)
        pB.click("#bjoin")
        pB.wait_for_selector("#bjoin", state="detached", timeout=8000)
        try:
            pC.wait_for_function("document.querySelector('.bholder') && document.querySelector('.bholder').textContent.includes('Bob')", timeout=8000)
        except Exception:
            print("DBG", {k: get().get(k) for k in ("sub", "joined", "join_left")}, pC.text_content(".bholder"), pC.text_content("#dock"))
            raise
        check(pC.is_visible("#bjoin") and get()["sub"] == "join", "Bomba: po jednym dołączeniu drugi nadal widzi Dołącz, lont nie rusza")
        shot(pB, "01b-dolaczyl-czeka.png", full=True)
        pC.click("#bjoin")
        pA.wait_for_selector("#bjoin", state="detached", timeout=8000)
        st = get()
        check(st["sub"] == "live" and st["judge"] == host["pid"] and sorted(j["id"] for j in st["joined"]) == sorted([bob["pid"], cyc["pid"]]), "Bomba: dwóch dołączyło, Ala jest sędzią")
        pA.wait_for_selector("text=Jesteś sędzią", timeout=8000)
        exs = get(host).get("examples")
        check(exs is not None and "examples" not in get(bob) and "examples" not in get(cyc), "Bomba: przykładowe odpowiedzi dostaje tylko sędzia")
        check(pA.locator("details.rules").count() == (1 if exs else 0) and pB.locator("details.rules").count() == 0 and pC.locator("details.rules").count() == 0, "Bomba: przykłady widać tylko u sędziego")
        hold = get()["holder"]
        hpage, hwho, opage = (pB, bob, pC) if hold == bob["pid"] else (pC, cyc, pB)
        hpage.wait_for_selector("#bpass", timeout=8000)
        check(not opage.is_visible("#bpass") and not pA.is_visible("#bpass"), "Bomba: Podaj bombę widzi tylko trzymający")
        shot(hpage, "02-trzymajacy-podaj-bombe.png", full=True)
        shot(pA, "02b-sedzia-czeka.png", full=True)
        hpage.click("#bpass")
        pA.wait_for_selector("#bok", timeout=8000)
        check(pA.is_visible("#bbad") and not hpage.is_visible("#bok") and get()["paused"], "Bomba: sędzia ma Tak/Nie, lont stoi")
        check("Poprawnie" in pA.text_content("#dock"), "Bomba: sędzia widzi pytanie Poprawnie?")
        shot(pA, "03-sedzia-tak-nie.png", full=True)
        shot(hpage, "03b-trzymajacy-czeka-na-sedziego.png", full=True)
        pA.click("#bok")
        opage.wait_for_selector("#bpass", timeout=8000)
        st = get()
        check(st["holder"] != hwho["pid"] and st["passes"] == 1 and not st["paused"], "Bomba: Tak - bomba u drugiego gracza, lont tyka")
        opage.click("#bpass")
        pA.wait_for_selector("#bbad", timeout=8000)
        pA.click("#bbad")
        opage.wait_for_selector("#bpass", timeout=8000)
        st = get()
        check(st["holder"] != hwho["pid"] and st["misses"] == 1 and st["sub"] == "live", "Bomba: Nie - bomba zostaje u tego samego gracza")
        loser_id = st["holder"]
        pA.wait_for_selector(".bombrev", timeout=45000)
        st = get()
        check(st["phase"] == "reveal" and st["answer"]["exploded"] and st["answer"]["loser"] == loser_id, "Bomba: wybuch u trzymającego")
        pts = {p["id"]: p["score"] for p in st["players"]}
        other_id = hwho["pid"]
        check(pts[loser_id] == 0 and pts[other_id] == 600 and pts[host["pid"]] == 0, f"Bomba: przegrany 0, drugi gracz 600, sędzia 0 ({pts})")
        opage.wait_for_selector(".bombrev", timeout=8000)
        check(re.search(EMOJI_RE, pA.text_content("body") or "") is None and re.search(EMOJI_RE, pB.text_content("body") or "") is None, "Bomba: w interfejsie nie ma emoji")
        check(pA.locator(".bombrev li").count() == 3 and "sędzia" in pA.locator(".bombrev").text_content(), "Bomba: wyniki z rolą sędziego")
        shot(pA, "04-wybuch-wyniki-sedzia.png", full=True)
        shot(opage, "04b-wybuch-wyniki-gracz.png", full=True)
        for c in (cA, cB, cC):
            c.close()
        EMOJI = "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B06\u2705\u274C]"
        for label, ctxargs in (("desktop", {"viewport": {"width": 1280, "height": 800}}),
                               ("mobile", {"viewport": {"width": 390, "height": 780}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True})):
            print(f"Topmaker: {label}")
            ctx = browser.new_context(locale="pl-PL", **ctxargs)
            home = ctx.new_page()
            home.goto(BASE + "/")
            home.wait_for_selector("#topmaker .filmrun-copy h2", timeout=8000)
            check("Topmaker" in home.text_content("#topmaker") and home.query_selector("#filmrun-home #most") is not None, f"{label}: pod pakietami są dwa osobne boksy: Filmrun i Topmaker")
            check(home.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{label}: strona główna bez poziomego przewijania")
            home.locator("#topmaker").scroll_into_view_if_needed()
            shot(home, f"strona-glowna-{label}.png")
            ctx.close()
            hostd = api("/api/rooms", {"kind": "topmaker", "pack_id": "topmaker", "rounds": 2, "name": "Ala"})
            code = hostd["code"]
            people = {hostd["pid"]: hostd}
            bob = api(f"/api/rooms/{code}/join", {"name": "Bob"}); people[bob["pid"]] = bob
            cat = api(f"/api/rooms/{code}/join", {"name": "Cyp"}); people[cat["pid"]] = cat
            get = lambda who=hostd: api(f"/api/rooms/{code}?pid={who['pid']}&token={who['token']}")
            act = lambda who, **kw: api(f"/api/rooms/{code}/guess", {"pid": who["pid"], "token": who["token"], **kw})
            call(code, hostd, "setup", settings={"tm_time": 300, "tm_n": 5}, rounds=2)
            ctx, page = open_player(browser, ctxargs, code, hostd)
            page.wait_for_selector("#setup .fr-rules", timeout=8000)
            check("Topmaker" in page.text_content("#setup") and page.query_selector("[data-set=tm_time]") is not None, f"{label}: lobby Topmaker z ustawieniami czasu i miejsc")
            page.click("[data-set=tm_n][data-v='5']")
            shot(page, f"lobby-{label}.png")
            call(code, hostd, "start")
            page.wait_for_selector(".tmslot", timeout=8000)
            check(page.locator(".tmslot").count() == 5, f"{label}: pięć pól na tytuły")
            task = page.text_content(".tmtask")
            import topmaker_tasks
            check(bool(task) and task == topmaker_tasks.BY_ID[get()["task"]["id"]]["pl"], f"{label}: wszyscy widzą to samo zadanie: {task}")
            titles = ["Heat", "Se7en", "Zodiac", "Fight Club", "Gone Girl"]
            for i, ttl in enumerate(titles[:3]):
                page.fill(f".tmslot[data-i='{i}']", ttl)
            page.wait_for_timeout(1200)
            check(get()["mine"]["draft"][:3] == titles[:3], f"{label}: szkic sam zapisuje się na serwerze (bez klikania)")
            page.reload(); page.wait_for_selector(".tmslot", timeout=8000)
            check([page.input_value(f".tmslot[data-i='{i}']") for i in range(3)] == titles[:3], f"{label}: po wyjściu z aplikacji i powrocie wpisy zostają")
            page.evaluate("Object.keys(localStorage).filter(k => k.startsWith('kadr_tm_')).forEach(k => localStorage.removeItem(k))")
            page.reload(); page.wait_for_selector(".tmslot", timeout=8000)
            check([page.input_value(f".tmslot[data-i='{i}']") for i in range(3)] == titles[:3], f"{label}: bez localStorage szkic wraca z serwera")
            page.fill(".tmslot[data-i='3']", titles[3]); page.fill(".tmslot[data-i='4']", titles[4])
            # cudze wysłanie nie przerysowuje widoku pod palcami (wpisany tekst i fokus zostają)
            page.focus(".tmslot[data-i='4']")
            page.evaluate("window.__m = document.querySelectorAll('.tmslot')[4]")
            av0 = page.evaluate("document.activeElement.tagName + ':' + document.activeElement.dataset.i")
            act(bob, submit=["Alien", "Aliens", "Prometheus"])
            page.wait_for_timeout(1500)
            same = page.evaluate("window.__m === document.querySelectorAll('.tmslot')[4]")
            av = page.evaluate("document.activeElement.tagName + ':' + document.activeElement.dataset.i")
            check(page.input_value(".tmslot[data-i='4']") == titles[4] and same and av.endswith(":4"), f"{label}: wysłanie przez innego gracza nie wyrzuca wpisu ani fokusu ({av0} -> {av})")
            check("Bob" in page.text_content("#tmstatus"), f"{label}: widać, kto już wysłał ({page.text_content('#tmstatus')})")
            check(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{label}: pisanie bez poziomego przewijania")
            check(page.evaluate("[...document.querySelectorAll('.tmslot')].every(i => { const r = i.getBoundingClientRect(); return r.right <= window.innerWidth && r.width > 150; })"), f"{label}: wszystkie pola mieszczą się w szerokości ekranu")
            shot(page, f"pisanie-{label}.png")
            page.click("#tmsend")
            page.wait_for_selector("#tmedit", timeout=8000)
            check(get()["mine"]["submitted"] and get()["mine"]["top"] == titles, f"{label}: topka wysłana przyciskiem")
            act(cat, submit=["Tenet", "Memento"])
            page.wait_for_selector(".tmstar", timeout=8000)
            st = get()
            check(st["sub"] == "rate" and len(st["tops"]) == 3, f"{label}: wszyscy wysłali: od razu ocenianie, 3 anonimowe topki")
            cards = page.evaluate("[...document.querySelectorAll('.tmcard')].map(c => { const r = c.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)]; })")
            check(len(cards) == 3 and (len({c[1] for c in cards}) == 1 if label == "desktop" else len({c[0] for c in cards}) == 1 and len({c[1] for c in cards}) == 3),
                  f"{label}: topki " + ("obok siebie" if label == "desktop" else "jedna pod drugą"))
            check(page.locator(".tmcard.mine .tmstar").count() == 0 and page.locator(".tmcard.mine").count() == 1, f"{label}: własnej topki nie da się ocenić")
            check(not any(a in page.text_content("#view") for a in ("Bob", "Cyp")) or "Wysłali" not in page.text_content("#view"), f"{label}: autorzy ukryci w ocenianiu")
            check(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{label}: ocenianie bez poziomego przewijania")
            others = page.locator(".tmcard:not(.mine)")
            others.nth(0).locator(".tmstar").nth(4).click()
            others.nth(1).locator(".tmstar").nth(2).click()
            page.wait_for_timeout(600)
            mine_stars = sorted(x["stars"] for x in get()["tops"] if not x["mine"])
            check(mine_stars == [3, 5] and get()["my_done"], f"{label}: gwiazdki zapisane na serwerze ({mine_stars})")
            check(page.locator(".tmcard:not(.mine) .tmstar.on").count() == 8, f"{label}: zapalone gwiazdki zgadzają się (5 + 3)")
            shot(page, f"ocenianie-{label}.png")
            for who in (bob, cat):
                for x in get(who)["tops"]:
                    if not x["mine"]:
                        act(who, rate={"idx": x["idx"], "stars": 4})
            page.wait_for_selector(".tmresults", timeout=8000)
            st = get()
            check(st["phase"] == "reveal" and st["untimed"], f"{label}: wszyscy ocenili: wyniki czekają na gospodarza")
            check(page.locator(".tmresults .tmcard").count() == 3 and page.locator(".tmresults .tmcard.win").count() >= 1, f"{label}: wyniki: trzy topki z autorami i zwycięzcą")
            check(page.is_visible("#nx"), f"{label}: gospodarz ma przycisk dalej")
            shot(page, f"wyniki-{label}.png")
            check(re.search(EMOJI, page.text_content("body") or "") is None, f"{label}: w interfejsie nie ma emoji")
            ctx.close()
        browser.close()
    sha1 = hashlib.sha256(orig.read_bytes()).hexdigest()
    check(sha0 == sha1, "oryginalna baza nietknięta")
finally:
    srv.terminate()
    shutil.rmtree(tmp, ignore_errors=True)
print(f"\nOK: {OK} sprawdzeń")
