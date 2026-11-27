"""Test interfejsu w prawdziwej przeglądarce: python3 test_ui.py [katalog_na_zrzuty]
Odpala lokalny serwer na KOPII quiz.db (oryginał tylko do odczytu, sprawdzamy jego sumę) i steruje Chrome przez playwright.
Sprawdza: (1) zoom jest płynny (pętla rAF, brak skoków wstecz, także gdy nowy stan przychodzi z opóźnieniem sieci),
(2) przerysowanie nie podmienia obrazu zoomu, (3) podwójny Enter wysyła jedną odpowiedź, a w trakcie czeka "Wysyłam...",
(4) w licytacji punkty ma tylko odpowiadający. Bez playwright/Chrome test się pomija (SKIP).
"""
import hashlib, json, os, shutil, socket, sqlite3, subprocess, sys, tempfile, time, urllib.request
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


def mkroom(modes, name="Ala", players=("Bob",), **extra):
    r = api("/api/rooms", {"pack_id": 1, "rounds": 2, "modes": modes, "name": name, **extra})
    others = [api(f"/api/rooms/{r['code']}/join", {"name": n}) for n in players]
    return r, others


def call(code, who, action, **kw):
    return api(f"/api/rooms/{code}/{action}", {"pid": who["pid"], "token": who["token"], **kw})


def shot(page, name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / name))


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
        browser.close()
    sha1 = hashlib.sha256(orig.read_bytes()).hexdigest()
    check(sha0 == sha1, "oryginalna baza nietknięta")
finally:
    srv.terminate()
    shutil.rmtree(tmp, ignore_errors=True)
print(f"\nOK: {OK} sprawdzeń")
