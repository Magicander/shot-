"""Testy zasad gry (bez serwera): python3 test_rules.py
Ustawienia, nadpisanie czasu, sędziowanie na głos (rotacja, głosowanie, rozłączony sędzia),
licytacja po kolei (podbicie, pas, timeout, 30 s na odpowiedź) i mnożnik finału.
Te same scenariusze sprawdza cloudflare/test/rules.mjs dla portu na Workers.
"""
import json, sys, types
from pathlib import Path
import rooms

HERE = Path(__file__).resolve().parent
FX = json.loads((HERE / "cloudflare/test/fixture.json").read_text())
T = [1000.0]
rooms.time = types.SimpleNamespace(time=lambda: T[0])
OK = 0


def check(cond, msg):
    global OK
    if not cond:
        raise SystemExit("FAIL: " + msg)
    OK += 1
    print("  ok ", msg)


def room(n=3, settings=None, modes=None):
    r = rooms.Room("TEST", json.loads(json.dumps(FX["pack"])), json.loads(json.dumps(FX["movies"])), 10, FX["avail"])
    ps = [r.add_player(x) for x in "ABCDEFG"[:n]]
    r.configure(modes=modes, settings=settings or {})
    return r, ps


def adv(r, s, off=()):
    T[0] += s
    for p in r.players.values():
        if p["name"] not in off:
            p["seen"] = T[0]
    r.tick()


print("ustawienia")
d = rooms.norm_settings({})
check(d == rooms.DEFAULTS, "domyślne ustawienia")
d = rooms.norm_settings({"time": 5, "mode_time": {"kadry": 500, "licytacja": 40, "xx": 3}, "order": "fixed",
                         "answer": "voice", "mode_answer": {"rok": "voice", "zoom": "type"}, "judge": "vote",
                         "lic_answer": 999, "lic_bid": 1, "final_x": 7, "hints": False, "mode_rounds": {"rok": 50}})
check(d["time"] == 10 and d["mode_time"] == {"kadry": 120}, "czas przycięty do 10..120, licytacja bez nadpisania")
check(d["mode_answer"] == {"zoom": "type"}, "rok nie może być na głos")
check((d["lic_answer"], d["lic_bid"], d["final_x"], d["hints"], d["judge"]) == (120, 5, 3, False, "vote"), "zakresy licytacji, mnożnik, podpowiedzi")
check(rooms.norm_settings({"time": "abc", "lic_answer": None, "final_x": True})["time"] == 0, "śmieci -> domyślne")

print("czas i plan")
r, ps = room(1, {"time": 20, "mode_time": {"zoom": 45}, "order": "fixed", "per_mode": True,
                 "mode_rounds": {"kadry": 2, "zoom": 1, "aktorzy": 1, "licytacja": 1}, "lic_answer": 30},
             modes=["zoom", "kadry", "aktorzy", "licytacja"])
check(r.total_rounds() == 5, "rundy per tryb sumują się")
r.start()
check([t["mode"] for t in r.plan] == ["zoom", "kadry", "kadry", "aktorzy", "licytacja"], "kolejność gospodarza")
check(r.plan[0]["dur"] == 45, "nadpisanie czasu trybu")
check(r.plan[1]["dur"] == 20 and abs(r.plan[1]["step"] - 6.67) < .01, "kadry: czas globalny / 3 etapy")
check(r.plan[3]["dur"] == 20 and r.plan[3]["step"] == 4, "aktorzy: czas dzielony na aktorów")
check(r.plan[4]["dur"] == 30, "licytacja: 30 s na odpowiedź")
s = r.state(ps[0])
check(s["duration"] == 45 and s["settings"]["time"] == 20, "stan pokazuje czas rundy i ustawienia")
r2, _ = room(1, {}, modes=["kadry"]); r2.start()
check(r2.plan[0]["dur"] == 45 and r2.plan[0]["step"] == 15, "bez nadpisania: domyślne 3x15 s")

print("zgadywanie tytułów: bez sędziego, gra sprawdza wpis")
r, (A, B) = room(2, {"answer": "voice", "judge": "rotate"}, modes=["zoom"])
r.start()
s = r.state(A)
check(not s["voice"] and not r.is_voice("zoom") and not r.is_voice("kadry"), "tryby tytułów nie są na głos")
check(s.get("can_claim") in (None, False), "brak zgłoszeń Mam!")
check(not r.answer(A, {"claim": True}, "pl").get("correct") and not A.get("got"), "zgłoszenie głosowe nie zalicza tytułu")
ok = r.answer(A, {"text": "Movie " + str(r.task["movie"]["id"])}, "pl")
check(ok.get("correct") and A["got"]["points"] > 0, "wpisany tytuł jest sprawdzany przez grę")

print("podpowiedzi tytułów (jak we Framed)")
import hints as titlehints
pool = ["Alien", "Aliens", "Aladdin", "Alexander", "The Alienist", "Obcy", "Obcy - 8. pasażer Nostromo"]
got = titlehints.title_hints(pool, "Al")
check("Alien" in got and "Aladdin" in got and "Alexander" in got and "Aliens" in got, "prefiks Al.. podpowiada Alien, Aladdin, Alexander, Aliens")
check(titlehints.title_matches("The Alienist", "Al"), "prefiks po odrzuceniu the")
check(titlehints.title_hints(pool, "Ob"), "Obcy też od pierwszej litery (PL)")
check(not titlehints.title_hints(pool, ""), "puste zapytanie nie pokazuje listy")

print("licytacja po kolei")
r, (A, B, C) = room(3, {"lic_bid": 10, "lic_answer": 30}, modes=["licytacja"])
r.start()
t = r.task
t["order"] = [B["id"], C["id"], A["id"]]
s = r.state(A)
check(s["sub"] == "bid" and s["turn"] == B["id"] and s["starter"] == "B", "losowy gracz zaczyna i jest pokazany")
check(s["answer_seconds"] == 30 and s["bid_seconds"] == 10, "zasady: 30 s na odpowiedź, 10 s na turę")
check(r.answer(A, {"bid": 3}, "pl") == {"ok": False, "turn": False}, "nie twoja kolej")
r.answer(B, {"bid": 2}, "pl")
check(r.state(A)["turn"] == C["id"] and r.task["leader"] == B["id"], "B: 2, kolej C")
check(r.answer(C, {"bid": 2}, "pl").get("low"), "trzeba podbić")
r.answer(C, {"bid": 3}, "pl")
adv(r, 11)
check(A["id"] in t["passed"] and r.state(A)["turn"] == B["id"], "timeout A = pas")
r.answer(B, {"pass": True}, "pl")
check(t["bidder"] == C["id"] and t["bid"] == 3, "zostaje jeden: wygrywa C z 3")
s = r.state(C)
check(s["sub"] == "wait_timer" and not s.get("timer_started") and s["duration"] is None, "timer nie startuje sam")
check(not r.answer(C, {"start_timer": True}, "pl")["ok"], "licytujący nie puszcza timera")
check(r.state(A)["can_start_timer"] and r.state(B)["can_start_timer"], "przeciwnicy mogą puścić timer")
check(r.answer(A, {"start_timer": True}, "pl")["ok"], "A puszcza timer")
s = r.state(C)
check(s["sub"] == "timed" and s["duration"] == 30 and 29 <= s["left"] <= 30, "po puszczeniu jest 30 s")
check(not r.answer(B, {"start_timer": True}, "pl")["ok"], "drugi raz nie startuje")
adv(r, 31)
check(r.phase == "round" and r.task.get("sub") == "verdict", "po czasie werdykt, runda jeszcze trwa")
check(r.state(A)["can_verdict"] and r.state(B)["can_verdict"] and not r.state(C)["can_verdict"], "oceniają pozostali, nie licytujący")
r.answer(A, {"verdict": False}, "pl")
check(r.phase == "round", "jeden głos jeszcze nie kończy")
r.answer(B, {"verdict": False}, "pl")
check(r.phase == "reveal" and not t["success"] and A["history"][-1] == 0 and B["history"][-1] == 0 and all(p["history"][-1] == 0 for p in r.players.values()), "werdykt nie: nikt nie dostaje punktów (licytujący 0, reszta 0)")

r, (A, B) = room(2, {}, modes=["licytacja"]); r.start()
cur = r.task["order"][0]
r.answer(r.players[cur], {"bid": 6}, "pl")
check(r.task["bidder"] == cur, "deklaracja = wszystkie odpowiedzi kończy licytację")
r, (A, B) = room(2, {}, modes=["licytacja"]); r.start()
r.answer(r.players[r.task["order"][0]], {"pass": True}, "pl")
r.answer(r.players[r.task["order"][1]], {"pass": True}, "pl")
check(r.phase == "reveal" and r.task["bidder"] == "", "wszyscy spasowali: brak licytującego")

print("licytacja: werdykt sukcesu")
r, (A, B, C) = room(3, {"lic_bid": 10, "lic_answer": 10}, modes=["licytacja"])
r.start(); t = r.task
t["order"] = [A["id"], B["id"], C["id"]]
r.answer(A, {"bid": 2}, "pl"); r.answer(B, {"pass": True}, "pl"); r.answer(C, {"pass": True}, "pl")
check(t["bidder"] == A["id"] and r.state(A)["sub"] == "wait_timer", "A licytuje, czeka na timer")
r.answer(B, {"start_timer": True}, "pl")
adv(r, 11)
r.answer(B, {"verdict": True}, "pl"); r.answer(C, {"verdict": True}, "pl")
check(r.phase == "reveal" and t["success"] and A["history"][-1] == 400, "werdykt tak: 200 x deklaracja")
check(B["history"][-1] == 0 and C["history"][-1] == 0 and B["score"] == 0 and C["score"] == 0, "sukces: pozostali dostają 0 pkt (tylko licytujący punktuje)")


print("licytacja: dopasowanie na żywo = ocena końcowa")
ANS = [
    {"text": "The Shining", "pl": "Lśnienie", "aliases": []},
    {"text": "The Green Mile", "pl": "Zielona mila", "aliases": ["Zielona Mila"]},
    {"text": "Forrest Gump", "pl": "", "aliases": []},
]
check(rooms.best_answer("Lśnienie", ANS, [0, 1, 2]) == 0, "dopasowanie: PL z diakrytykami")
check(rooms.best_answer("Lsnienie", ANS, [0, 1, 2]) == 0, "dopasowanie: PL bez znaków diakrytycznych")
check(rooms.best_answer("the shining", ANS, [0, 1, 2]) == 0, "dopasowanie: EN niezależnie od wielkości liter")
check(rooms.best_answer("Zielona mila", ANS, [0, 1, 2]) == 1, "dopasowanie: pole pl i alias")
check(rooms.best_answer("Obcy", [{"text": "Alien", "pl": "Obcy - 8. pasażer Nostromo", "aliases": []}], [0]) == 0,
      "dopasowanie: człon główny polskiego tytułu")
check(rooms.best_answer("Alien", [{"text": "Alien", "pl": "Obcy - 8. pasażer Nostromo", "aliases": []}], [0]) == 0,
      "dopasowanie: oryginał EN przy polskim pl")

r, (A, B) = room(2, {"lic_answer": 30, "answer": "type", "titles": "en"}, modes=["licytacja"])
r.pack["questions"] = [{"id": 99, "prompt_pl": "Filmy", "prompt_en": "Films", "answers": ANS}]
r.start(); t = r.task
t["order"] = [A["id"], B["id"]]; t["turn"] = 0
r.answer(A, {"bid": 2}, "pl"); r.answer(B, {"pass": True}, "pl")
check(not r.answer(A, {"text": "the shining"}, "en").get("correct"), "przed timerem wpis nie wchodzi")
r.answer(B, {"start_timer": True}, "pl")
check(r.state(A)["can_type"] and r.state(A)["has_list"] and not r.state(B)["can_type"], "wpisuje licytujący, ma listę")
check(r.state(B)["can_verdict"] and not r.state(A)["can_verdict"], "Poprawnie od razu u sprawdzającego, nie po czasie")
check(r.answer(A, {"text": "the shining"}, "en").get("correct"), "żywe EN w lang=en")
check(r.answer(A, {"text": "Zielona mila"}, "en").get("correct"), "żywe PL przy titles=en i lang=en")
check(r.phase == "round", "po zebraniu deklaracji jeszcze krótka chwila")
adv(r, rooms.LIC_DONE_DELAY + 1)
check(r.phase == "reveal" and t["success"] and r.state(A).get("untimed"),
      "deklaracja z listy: te same dopasowania dają sukces i wyniki")
check(r.reveal_manual(), "odsłona licytacji czeka na gospodarza")
adv(r, 30)
check(r.phase == "reveal", "wyniki nie znikają same")
r.next()
check(r.phase in ("final", "round", "lobby"), "gospodarz klika dalej")

r, (A, B) = room(2, {"lic_answer": 30, "titles": "pl"}, modes=["licytacja"])
r.pack["questions"] = [{"id": 99, "prompt_pl": "Filmy", "prompt_en": "Films", "answers": ANS}]
r.start(); t = r.task
t["order"] = [A["id"], B["id"]]; t["turn"] = 0
r.answer(A, {"bid": 1}, "pl"); r.answer(B, {"pass": True}, "pl")
r.answer(B, {"start_timer": True}, "pl")
check(r.answer(A, {"text": "Lśnienie"}, "pl").get("correct"), "żywe Lśnienie w PL")
check(r.answer(A, {"text": "zzzz nie ma"}, "pl").get("correct") is False, "brak na liście: źle na żywo")

print("licytacja: Poprawnie w trakcie czasu, wyniki bez czekania")
r, (A, B) = room(2, {"lic_answer": 40}, modes=["licytacja"])
r.pack["questions"] = [{"id": 99, "prompt_pl": "Filmy z Tomem Hanksem", "prompt_en": "Name films", "answers": []}]
r.start(); t = r.task
t["order"] = [A["id"], B["id"]]; t["turn"] = 0
r.answer(A, {"bid": 1}, "pl"); r.answer(B, {"pass": True}, "pl")
r.answer(B, {"start_timer": True}, "pl")
res = r.answer(A, {"text": "Forrest Gump"}, "pl")
check(res.get("recorded") and res.get("correct") is not False, "bez listy: wpis nie jest oznaczany jako zły")
check(r.state(B)["can_verdict"] and r.state(B)["left"] > 30, "Poprawnie dostępne, czas jeszcze leci")
r.answer(B, {"verdict": True}, "pl")
check(r.phase == "reveal" and t["success"] and r.state(A).get("untimed"),
      "wszyscy ocenili w trakcie czasu: wyniki bez czekania na timer")
adv(r, 30)
check(r.phase == "reveal", "wyniki zostają, gospodarz klika dalej")


print("mnożnik finału")
r, (A,) = room(1, {"final_x": 2, "order": "fixed"}, modes=["zoom"])
r.configure(rounds=2); r.start(); r.next(); r.next()
check(r.state(A)["mult"] == 2, "ostatnia runda x2")
r.answer(A, {"text": "Movie " + str(r.task["movie"]["id"])}, "pl")
check(A["got"]["points"] == 2 * 600, "punkty podwojone")
print("top, custom, zoom, most")
check(rooms.top_score([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 25, "Top: komplet = N*N")
check(rooms.top_score([2, 1, 3, 4, 5], [1, 2, 3, 4, 5]) == 23, "Top: pomyłka o 1 na dwóch miejscach = 4+4+5+5+5")
check(rooms.top_score([5, 4, 3, 2, 1], [1, 2, 3, 4, 5]) == 13, "Top: odwrotna kolejność = 13")
asg = rooms.top_assign(["A", "B"])
check(asg == {"A": "B", "B": "A"}, "Top: przy 2 osobach zgadują siebie nawzajem")
asg = rooms.top_assign(["A", "B", "C", "D"])
check(len(asg) == 4 and all(asg[k] != k for k in asg) and set(asg.values()) == set(asg), "Top: cykl bez zgadywania siebie, każdy raz")
check(rooms.top_assign(["A"]) == {}, "Top: jedna osoba — brak celów")

# zoom_frame niezależny od kadry
ms = json.loads(json.dumps(FX["movies"]))
ms[0]["zoom_frame"] = 999
r = rooms.Room("TEST", json.loads(json.dumps(FX["pack"])), ms, 1, FX["avail"])
r.add_player("A")
r.configure(modes=["zoom"])
# deterministycznie: tylko pierwszy film w puli zoom (wszystkie mają frames, pierwszy ma zoom_frame)
# podmieniamy pick przez ograniczenie puli
r.movies = [ms[0]]
r.start()
check(r.task["frame"] == 999, "Zoom: osobny kadr, nie frames[1]")
r2 = rooms.Room("TEST", json.loads(json.dumps(FX["pack"])), json.loads(json.dumps(FX["movies"])), 1, FX["avail"])
r2.add_player("A")
r2.configure(modes=["zoom"])
r2.movies = [json.loads(json.dumps(FX["movies"][0]))]  # bez zoom_frame
r2.start()
check(r2.task["frame"] == FX["movies"][0]["frames"][1], "Zoom: zapas to środkowy kadr z Kadry")

# merge custom
import types as _types
class Fake:
    pass

# merge_packs wymaga sqlite — testujemy czystą deduplikację przez ręczny typ
# (funkcja jest przy kon; tu sprawdzamy klucz tytułu+rok na liście filmów z rooms.load patrząc na logikę poza DB)
from rooms import merge_packs, availability, top_need, norm_settings
# availability top
av = rooms.availability(FX["pack"], FX["movies"][:3], False, {"top_n": 5})
check(not av["top"]["ok"] and av["top"]["need"] == 5 and av["top"]["reason"] == "movies", "Top niedostępny, gdy za mało filmów")
av = rooms.availability(FX["pack"], FX["movies"], False, {"top_n": 5})
check(av["top"]["ok"], "Top dostępny przy 8 filmach")

# Most: punktacja, ścieżka, graf lokalny
import most
check(most.most_score(3, True, first=True) == 1100, "Most: 3 filmy i premia za pierwsze miejsce")
check(most.most_score(3, True, first=False) == 1000, "Most: 3 filmy bez premii")
check(most.most_score(8, True) == 100, "Most: 8 filmów = minimum 100")
check(most.most_score(10, True) == 100, "Most: dłuższa niż cap i tak 100, jeśli doszedł")
check(most.most_score(2, False) == 0, "Most: brak dojścia = 0")

# graf z wspólnymi aktorami: A-film1-B-film2-C-film3-D  (3 filmy, dystans OK)
chain_movies = []
names = ["Ada", "Ben", "Cora", "Dan"]
for i in range(3):
    chain_movies.append({
        "id": 100 + i, "title": f"Link {i}", "year": 2000 + i, "poster": False,
        "frames": None, "cast": [{"name": names[i], "source_id": str(10 + i)},
                                 {"name": names[i+1], "source_id": str(11 + i)}],
    })
g = most.local_graph(chain_movies)
pair = most.pick_pair_from_graph(g, rng=__import__("random").Random(0))
check(pair is not None, "Most: istnieje ścieżka w grafie lokalnym")
start, goal, path = pair
check(start["kind"] == "person" and goal["kind"] == "person" and start["id"] != goal["id"], "Most: para to dwaj różni aktorzy")
nmov = most.path_movies(path)
check(3 <= nmov <= 4, f"Most: dobrana ścieżka ma 3–4 filmy (jest {nmov})")
check(most.is_adjacent is not None, "Most: is_adjacent istnieje")


print("Filmrun: lobby bez czasu, Start/Stop")
r = rooms.Room("FR01", {"id": "most", "name": "Filmrun", "name_en": "Filmrun", "slug": "filmrun", "color": "#F26B1D", "questions": [], "modes_off": ""},
               FX["movies"], 2, {"most": {"ok": True, "have": 1, "need": 1, "reason": None}}, kind="filmrun")
check(r.kind == "most", "kind filmrun aliasuje most")
A = r.add_player("A"); B = r.add_player("B")
pair = {"start": {"name": "Ada", "photo": "/actor/1.jpg", "link": {"label": "Filmweb", "url": "https://www.filmweb.pl/person/x-1"}},
        "goal": {"name": "Ben", "photo": "/actor/2.jpg", "link": {"label": "Filmweb", "url": "https://www.filmweb.pl/person/x-2"}}}
r.plan = [{"mode": "most", "start": pair["start"], "goal": pair["goal"], "started": {}, "stopped": {}, "winner": None, "dur": None, "step": None} for _ in range(2)]
r.round = 0
r.begin_round()
s = r.state(A)
check(s["duration"] is None and s["left"] is None, "Filmrun: brak limitu czasu")
check(s["can_start"] and not s["can_stop"] and s["start"]["name"] == "Ada", "przed Startem można tylko wystartować")
check(not r.answer(A, {"stop": True}, "pl")["ok"], "Stop przed Startem odrzucony")
st = r.answer(A, {"start": True}, "pl")
check(st["ok"] and "filmweb.pl/person/x-1" in (st.get("link") or {}).get("url", ""), "Start zwraca link profilu")
check(r.state(A)["can_stop"] and not r.state(B)["can_stop"], "tylko ten, kto wystartował, może Stop")
# B nie wystartował — nie wygrywa
check(not r.answer(B, {"stop": True}, "pl")["ok"], "B bez Startu nie wygrywa")
check(r.answer(A, {"stop": True}, "pl")["ok"] and r.task["winner"] == A["id"], "pierwszy Stop po Starcie wygrywa")
check(r.phase == "reveal" and A["history"][-1] == 1000 and B["history"][-1] == 0, "zwycięzca rundy: 1000 pkt")

print("Custom i zdjęcia: placeholder nie jest fotką")
js = open("static/game.js", encoding="utf-8").read()
check("qmark" in js and "isCustom" in js, "karta Custom ma znak zapytania, nie kolaż kadrów")
check("titleHints" in js and "titleMatches" in js, "podpowiedzi tytułów jak we Framed")
check("filmrun-home" in js and "filmrun-box" in js, "Filmrun ma osobny box na stronie głównej")
check("renderMostEntry(box)" not in js, "Filmrun nie jest doklejany do siatki pakietów")
css = open("static/style.css", encoding="utf-8").read()
cssn = css.replace(" ", "").replace("\n", "")
check("grid-template-columns:autominmax(0,1fr)auto" in cssn, "wyniki: siatka zostawia miejsce na punkty")
check("toplist li::before" in css and "content:none" in css, "Top: bez podwójnych numerów")
check(".stage.textstage.lvl{position:static" in cssn, "nagłówek rundy w textstage nie nachodzi na pytanie")
check(".stage:not(.textstage)img{" in cssn, "kadry: pełny kadr nie psuje zdjęć w Filmrun/textstage")
check("flex-wrap:nowrap" in cssn and ".fr-pair{" in css, "Filmrun: para aktorów w jednym rzędzie na pulpicie")
html = open("static/index.html", encoding="utf-8").read()
check('id="filmrun-home"' in html and html.find('id="packs"') < html.find('id="filmrun-home"'),
      "Filmrun jest pod listą pakietów w HTML")
import rooms as roomsmod
check(roomsmod.lic_total({"answers": []}) == roomsmod.LIC_BID_CAP, "licytacja bez listy: pułap deklaracji")
check(roomsmod.lic_total({"answers": [{"text": "A"}, {"text": "B"}, {"text": "C"}]}) == 3,
      "licytacja z listą: pułap to liczba odpowiedzi")
import filmrun_pool
pool = filmrun_pool.load_people()
check(90 <= len(pool) <= 110, f"pula Filmrun ma ok. 100 household names (jest {len(pool)})")
names = {p["name"] for p in pool}
for n in ("Chris Evans", "Samuel L. Jackson", "Michael B. Jordan"):
    check(n in names, f"pula zawiera {n}")
for n in ("Joanna Kulig", "Awkwafina", "Kinga Preis"):
    check(n not in names, f"pula bez średnio znanego nazwiska: {n}")
pair = filmrun_pool.pick_pair(lang="pl", rng=__import__("random").Random(1))
check(pair["start"]["name"] != pair["goal"]["name"], "pula: para to dwie różne osoby")
check(pair["start"]["imdb_id"].startswith("nm") and int(pair["start"]["filmweb_id"]) > 0, "pula: prawdziwe ID IMDb i Filmweb")
check("/static/filmrun/photos/" in pair["start"]["photo"] and "search" not in pair["start"]["link"]["url"],
      "pula: zdjęcie z assetów i profil, nie wyszukiwarka")
check(most.pick_filmrun_pair(None, [], lang="pl", rng=__import__("random").Random(2))["start"]["name"],
      "Filmrun dobiera parę bez TMDB i bez obsady z bazy")
import webscrape
check(webscrape.is_placeholder_url("https://fwcdn.pl/front/assets/images/t.gif"), "Filmweb t.gif to placeholder")
check(not webscrape.is_real_headshot(b"GIF89a" + b"x" * 2000), "GIF (t.gif) nie jest prawdziwym zdjęciem")
check(not webscrape.is_real_headshot(b"\xff\xd8\xff" + b"x" * 20), "za mały JPEG nie przechodzi")
# save_actor_photo nie ustawia id dla śmieci
import tempfile, os, db as dbmod
here = tempfile.mkdtemp()
old_db = os.environ.get("QUIZ_DB")
# db.connect uses quiz.db path; use isolated file via monkey if possible
# sprawdzamy tylko wyjątek na złym blobie bez ruszania quiz.db
try:
    webscrape.is_real_headshot(b"not-an-image")
    check(True, "is_real_headshot odrzuca nie-obrazek")
except Exception:
    check(False, "is_real_headshot nie powinien rzucać")
check(not webscrape.is_real_headshot(b"not-an-image"), "nie-obrazek odrzucony")

print("remake: etykiety w Ułóż po kolei")
pair = rooms.remake_tags([
    {"id": 1, "title": "A Nightmare on Elm Street", "pl_title": "Koszmar z ulicy Wiązów", "year": 1984},
    {"id": 2, "title": "Jaws", "pl_title": "Szczęki", "year": 1975},
    {"id": 3, "title": "The Nightmare on Elm Street", "pl_title": "Koszmar z ulicy Wiązów", "year": 2010},
    {"id": 4, "title": "Alien", "pl_title": "Obcy", "year": 1979},
])
check(pair == {1: "starszy", 3: "nowszy"}, "para remake: (starszy)/(nowszy), kinds articles znormalizowane")
triple = rooms.remake_tags([
    {"id": 1, "title": "Halloween", "pl_title": "Halloween", "year": 1978},
    {"id": 2, "title": "Halloween", "pl_title": "Halloween", "year": 2007},
    {"id": 3, "title": "Halloween", "pl_title": "Halloween", "year": 2018},
    {"id": 4, "title": "Jaws", "pl_title": "Szczęki", "year": 1975},
])
check(triple == {1: "1978", 2: "2007", 3: "2018"}, "3+ wersje: rok w nawiasie, nie dwa 'nowszy'")
pl_only = rooms.remake_tags([
    {"id": 1, "title": "Completely Different EN", "pl_title": "Koszmar z ulicy Wiązów", "year": 1984},
    {"id": 2, "title": "Other English Title", "pl_title": "Koszmar z ulicy Wiązów", "year": 2010},
])
check(pl_only == {1: "starszy", 2: "nowszy"}, "sparowanie po polskim tytule, gdy oryginały się różnią")
check(rooms.remake_tags([
    {"id": 1, "title": "Halloween", "year": 1978},
    {"id": 2, "title": "Halloween", "year": 1978},
]) == {}, "ten sam tytuł i rok: bez etykiety")
r, (A,) = room(1, modes=["kolejnosc"])
r.start()
blank = {"aliases": [], "frames": [], "poster": None, "cast": [], "quotes": []}
r.task["items"] = [
    {**blank, "id": 11, "title": "A Nightmare on Elm Street", "pl_title": "Koszmar z ulicy Wiązów", "year": 1984},
    {**blank, "id": 12, "title": "Halloween", "pl_title": "Halloween", "year": 1978},
    {**blank, "id": 13, "title": "A Nightmare on Elm Street", "pl_title": "Koszmar z ulicy Wiązów", "year": 2010},
    {**blank, "id": 14, "title": "Jaws", "pl_title": "Szczęki", "year": 1975},
]
st = r.state(A, "pl")
by = {m["id"]: m for m in st["items"]}
check(all(m.get("year") in (None, False) or "year" not in m for m in st["items"]), "w rundzie rok jest ukryty")
check(by[11].get("remake") == "starszy" and by[13].get("remake") == "nowszy", "stan rundy ma etykiety remake")
check(not by[12].get("remake") and not by[14].get("remake"), "inne tytuły bez etykiety")
r.end_round()
rev = r.state(A, "pl")["answer"]["items"]
byr = {m["id"]: m for m in rev}
check(byr[11].get("remake") == "starszy" and byr[11].get("year") == 1984, "odsłona: etykieta i rok")

print("licytacja: pula pytań bez listy odpowiedzi")
import sqlite3, tempfile, os
fd, qpath = tempfile.mkstemp(suffix=".db")
os.close(fd)
qcon = sqlite3.connect(qpath)
qcon.row_factory = sqlite3.Row
qcon.execute("CREATE TABLE questions (id INTEGER PRIMARY KEY, pack_id INTEGER, prompt_pl TEXT, prompt_en TEXT, answers TEXT, created REAL)")
qcon.executemany("INSERT INTO questions VALUES (?,?,?,?,?,1)", [
    (1, 1, "Pytanie 1", "Q 1", "[]"),
    (2, 1, "Pytanie 2", "Q 2", "[]"),
    (3, 1, "", "", "[]"),
    (4, 1, "Pytanie 4", "Q 4", '[{"text":"A"},{"text":"B"}]'),
    (5, 2, "Inny pakiet", "Other", "[]"),
])
qcon.commit()
loaded = rooms.load_questions(qcon, 1)
qcon.close(); os.remove(qpath)
check([q["id"] for q in loaded] == [1, 2, 4], "load_questions: pytania z treścią, też bez odpowiedzi; puste odrzucone")
check(loaded[0]["answers"] == [] and len(loaded[2]["answers"]) == 2, "pusta lista odpowiedzi zostaje, stare odpowiedzi też")

r, (A, B) = room(2, {"order": "fixed", "per_mode": True, "mode_rounds": {"licytacja": 5}}, modes=["licytacja"])
r.pack["questions"] = [
    {"id": 101 + i, "prompt_pl": f"Horror {i+1}", "prompt_en": f"Horror EN {i+1}", "answers": []}
    for i in range(13)
]
r.start()
seen = []
for i in range(5):
    check(r.mode == "licytacja", f"runda {i+1} to licytacja")
    seen.append(r.task["q"]["id"])
    check(r.state(A, "pl")["prompt"] == f"Horror {seen[-1]-100}", "prompt z puli pytań bez odpowiedzi")
    r.end_round()
    r.next()
check(len(seen) == len(set(seen)) == 5, f"5 rund, 5 różnych pytań z puli 13 ({seen})")

print("czas wyłączony i język tytułów")
check(rooms.DEFAULTS["titles"] == "ui", "domyślny język tytułów: ui")
check(rooms.norm_settings({})["titles"] == "ui", "puste ustawienia: titles=ui")
check(rooms.norm_settings({"titles": "pl"})["titles"] == "pl", "tytuły: tylko pl")
check(rooms.norm_settings({"titles": "en"})["titles"] == "en", "tytuły: tylko en")
check(rooms.norm_settings({"titles": "both"})["titles"] == "both", "tytuły: oba")
check(rooms.norm_settings({"titles": "xx"})["titles"] == "ui", "zły język tytułów -> ui")
check(rooms.norm_settings({"time": -1})["time"] == -1, "czas: -1 = bez limitu")
check(rooms.norm_settings({"time": "off"})["time"] == -1, "czas: off = bez limitu")
check(rooms.norm_settings({"mode_time": {"zoom": -1, "rok": 40}})["mode_time"] == {"zoom": -1, "rok": 40}, "nadpisanie trybu: -1 zostaje")
check(rooms.norm_settings({"top_own": -1, "top_guess": "bez"})["top_own"] == -1 and rooms.norm_settings({"top_own": -1, "top_guess": "bez"})["top_guess"] == -1, "top: bez limitu")

r, (A, B) = room(2, {"time": -1}, modes=["zoom"])
r.start()
check(r.plan[0]["dur"] is None and not r.has_timer(), "zoom bez limitu: dur=None")
s = r.state(A)
check(s.get("untimed") and s.get("duration") is None and s.get("can_end") and s.get("settings", {}).get("titles") == "ui", "stan: untimed, can_end, titles w ustawieniach")
title = "Movie " + str(r.task["movie"]["id"])
check(r.answer(A, {"text": title}, "pl").get("correct"), "A zgaduje bez zegara")
check(r.answer(B, {"text": title}, "pl").get("correct"), "B też zgaduje")
adv(r, 5)
check(r.phase == "round", "wszyscy odpowiedzieli, runda bez czasu nie kończy się sama")
check(r.next() is None or r.phase == "reveal", "host kończy rundę")
check(r.phase == "reveal" and r.state(A).get("untimed"), "odsłona czeka na gospodarza")
adv(r, rooms.REVEAL_SECONDS + 20)
check(r.phase == "reveal", "odsłona bez czasu nie przechodzi sama")
r.next()
check(r.phase == "round" and r.round == 1, "host puszcza następną rundę")

r, (A,) = room(1, {"time": 30, "mode_time": {"rok": -1}}, modes=["rok", "zoom"])
r.start()
# plan may mix; find modes
durs = {t["mode"]: t["dur"] for t in r.plan}
check(durs.get("rok") is None and durs.get("zoom") == 30, "limit tylko w wybranym trybie, rok bez czasu, zoom 30 s")

r, (A,) = room(1, {"time": -1}, modes=["licytacja"])
r.start()
check(r.plan[0]["dur"] == 30 and r.task.get("step") == 10, "globalny brak czasu nie psuje zegara licytacji")

r, (A,) = room(1, {"time": -1}, modes=["kadry"])
r.start()
check(r.task.get("dur") is None and r.task.get("stage") == 0, "kadry bez czasu startują od etapu 0")
s = r.state(A)
check(s.get("can_advance") and s.get("stage") == 0, "host może podać kolejny kadr")
r.advance(A)
check(r.task["stage"] == 1 and r.state(A)["stage"] == 1, "advance: kolejny kadr")
r.advance(A)
check(r.task["stage"] == 2 and not r.state(A).get("can_advance"), "ostatni kadr, brak dalszego advance")

print("porównanie wyników Top i Ułóż po kolei")
check(rooms.place_marks([1, 2, 3, 4], [1, 2, 3, 4]) == ["ok", "ok", "ok", "ok"], "identyczny układ: wszystko zielone")
check(rooms.place_marks([1, 3, 2, 4], [1, 2, 3, 4]) == ["ok", "bad", "bad", "ok"], "złe miejsca: czerwone, dobre: zielone")
check(rooms.place_marks([4, 3, 2, 1], [1, 2, 3, 4]) == ["bad", "bad", "bad", "bad"], "odwrotny układ: wszystko czerwone")
check(rooms.place_marks([1, 2], [1, 2, 3]) == ["ok", "ok"], "krótszy układ gracza")
check(rooms.place_marks([], [1, 2]) == [], "brak układu: puste oznaczenia")

r, (A,) = room(1, {"time": -1}, modes=["kolejnosc"])
r.start()
items = r.task["items"]
right = [m["id"] for m in sorted(items, key=lambda m: m["year"])]
wrong = list(reversed(right)) if right != list(reversed(right)) else right[1:] + right[:1]
r.answer(A, {"order": wrong}, "pl")
r.next()
ans = r.state(A, "pl")["answer"]
check(ans["order"] and ans["correct"] and ans["marks"], "odsłona układu: lewa (order) i prawa (correct) plus marks")
check([m["id"] for m in ans["order"]] == wrong, "lewa kolumna to układ gracza")
check([m["id"] for m in ans["correct"]] == right, "prawa kolumna to poprawna kolejność")
check(ans["marks"] == rooms.place_marks(wrong, right), "marks ok/bad po pozycjach")
check(all(m in ("ok", "bad") for m in ans["marks"]), "oznaczenia tylko ok albo bad")

r, (A, B) = room(2, {"time": -1, "top_n": 3, "top_own": -1, "top_guess": -1}, modes=["top"])
r.start()
ids = [m["id"] for m in r.task["items"]]
own_a, own_b = ids[:], list(reversed(ids))
check(r.answer(A, {"order": own_a}, "pl").get("ok") is not False, "A zapisuje topkę")
check(r.answer(B, {"order": own_b}, "pl").get("ok") is not False, "B zapisuje topkę")
adv(r, 2)
check(r.task.get("sub") == "own" and r.phase == "round", "top bez czasu: own nie przechodzi samo do zgadywania")
r.advance(A)
check(r.task.get("sub") == "guess", "host przechodzi do zgadywania")
# A zgaduje topkę celu
tgt = r.task["targets"][A["id"]]
truth = r.task["own"][tgt]
guess = list(reversed(truth)) if truth != list(reversed(truth)) else truth[1:] + truth[:1]
r.answer(A, {"order": guess}, "pl")
r.answer(B, {"order": r.task["own"][r.task["targets"][B["id"]]]}, "pl")
adv(r, 2)
check(r.phase == "round", "top guess bez czasu nie kończy się sam po odpowiedziach")
r.next()
mine = r.state(A, "pl")["answer"]["mine"]
check(mine["guess"] and mine["truth"] and mine["marks"], "odsłona top: twój układ, poprawna topka, marks")
check([m["id"] for m in mine["guess"]] == guess, "lewa: układ gracza")
check([m["id"] for m in mine["truth"]] == truth, "prawa: poprawna topka")
check(mine["marks"] == rooms.place_marks(guess, truth), "top marks ok/bad")

print("wyniki Top i Ułóż po kolei czekają na gospodarza")
for cfg in ({"time": -1}, {"time": 30}, {"time": -1, "top_own": 30, "top_guess": 30}):
    r, (A, B) = room(2, dict(cfg, top_n=3), modes=["top"])
    r.start()
    ids = [m["id"] for m in r.task["items"]]
    r.answer(A, {"order": ids}, "pl"); r.answer(B, {"order": list(reversed(ids))}, "pl")
    adv(r, 1)
    if r.task.get("sub") == "own":
        r.advance(A)
    for P in (A, B):
        r.answer(P, {"order": ids}, "pl")
    adv(r, 1)
    if r.phase == "round":
        r.next()
    check(r.phase == "reveal" and r.state(A).get("untimed"), f"Top {cfg}: odsłona oznaczona jako ręczna")
    adv(r, rooms.REVEAL_SECONDS + 60)
    check(r.phase == "reveal" and r.round == 0, f"Top {cfg}: wyniki nie przeskakują same")
for cfg in ({"time": -1}, {"time": 30}):
    r, (A,) = room(1, cfg, modes=["kolejnosc"])
    r.configure(rounds=2); r.start()
    r.answer(A, {"order": [m["id"] for m in r.task["items"]]}, "pl")
    adv(r, 1)
    if r.phase == "round":
        r.next()
    adv(r, rooms.REVEAL_SECONDS + 60)
    check(r.phase == "reveal" and r.round == 0, f"Ułóż po kolei {cfg}: wyniki czekają na gospodarza")
    r.next()
    check(r.phase == "round" and r.round == 1, "gospodarz puszcza kolejną rundę")
r, (A,) = room(1, {"time": 20}, modes=["zoom"])
r.start(); r.next()
check(r.phase == "reveal" and not r.state(A).get("untimed"), "Zoom z czasem: odsłona dalej automatyczna")
adv(r, rooms.REVEAL_SECONDS + 1)
check(r.phase != "reveal" or r.round == 1, "Zoom z czasem: po odsłonie sam przechodzi dalej")

print("Filmrun: Wylosuj jeszcze raz")
import filmrun_pool as _fp
r = rooms.Room("FR02", {"id": "most", "name": "Filmrun", "name_en": "Filmrun", "slug": "filmrun", "color": "#F26B1D", "questions": [], "modes_off": ""},
               FX["movies"], 1, {"most": {"ok": True, "have": 1, "need": 1, "reason": None}}, kind="filmrun")
A = r.add_player("A"); B = r.add_player("B")
p0 = _fp.pick_pair(lang="pl")
r.plan = [{"mode": "most", "start": p0["start"], "goal": p0["goal"], "started": {}, "stopped": {}, "winner": None, "dur": None, "step": None}]
r.round = 0; r.begin_round()
check(r.state(A)["can_reroll"] and not r.state(B)["can_reroll"], "przycisk losowania tylko u gospodarza")
r.answer(B, {"start": True}, "pl")
try:
    r.most_reroll(B, "pl"); check(False, "nie-gospodarz nie może losować")
except PermissionError:
    check(True, "nie-gospodarz nie może losować (odrzucone)")
check(r.task["start"]["id"] == p0["start"]["id"], "po odrzuconym losowaniu para bez zmian")
old = {p0["start"]["id"], p0["goal"]["id"]}
for i in range(15):
    prev = {r.task["start"]["id"], r.task["goal"]["id"]}
    out = r.most_reroll(A, "pl")
    now_ids = {r.task["start"]["id"], r.task["goal"]["id"]}
    if not (out["ok"] and not (now_ids & prev) and len(now_ids) == 2):
        check(False, "losowanie daje dwie nowe osoby, różne od obecnej pary")
check(True, "15 losowań: zawsze dwie nowe osoby, różne od poprzedniej pary")
s = r.state(B)
check(s["start"]["id"] == r.task["start"]["id"] and s["rerolls"] == 15, "wszyscy gracze widzą nową parę")
check(not s["started_names"] and s["can_start"], "losowanie zeruje Start graczy")
r.answer(A, {"start": True}, "pl"); r.answer(A, {"stop": True}, "pl")
check(not r.most_reroll(A, "pl")["ok"], "po zwycięstwie nie da się losować")

print("Bomba: trzech graczy, Dołącz, sędzia ocenia, ukryty lont, wybuch")
r, (A, B, C) = room(3, {"bomb_fuse": "normal"}, modes=["bomba"])
r.configure(rounds=2)
r.start()
check(r.task["mode"] == "bomba" and r.task["sub"] == "join" and r.task["joined"] == [], "runda zaczyna się od ekranu Dołącz")
s = r.state(B)
check(s["can_join"] and s["prompt"] and s["holder"] is None and s["judge"] is None and "examples" not in s, "wszyscy widzą temat i Dołącz, sędziego jeszcze nie ma")
check(0 < s["join_left"] <= rooms.BOMB_JOIN_SECONDS, "odliczanie dołączania")
check(r.answer(B, {"join": True}, "pl")["ok"] and r.task["joined"] == [B["id"]] and r.task["sub"] == "join", "pierwszy dołącza, lont jeszcze nie rusza")
check(r.answer(B, {"join": True}, "pl").get("already") and r.task["joined"] == [B["id"]], "drugie kliknięcie tego samego gracza nic nie zmienia")
check(not r.state(B)["can_join"] and r.state(C)["can_join"], "dołączony nie widzi już przycisku")
check(r.answer(C, {"join": True}, "pl")["ok"] and r.task["sub"] == "live", "drugi dołącza: lont rusza")
check(r.task["joined"] == [B["id"], C["id"]] and r.task["judge"] == A["id"], "sędzią jest trzeci gracz (gospodarz)")
check(not r.answer(A, {"join": True}, "pl")["ok"] and not r.state(A)["can_join"], "trzeci nie może już dołączyć")
check(20 <= r.task["fuse"] <= 45, "lont normalny 20-45 s")
sA, sB = r.state(A), r.state(B)
check(sA["can_judge"] and sA["role"] == "judge" and "examples" in sA and sA["prompt"], "sędzia widzi przykładowe odpowiedzi")
check(not sB["can_judge"] and sB["role"] == "bomb" and "examples" not in sB, "gracze z bombą nie widzą przykładów")
check("fuse_end" not in json.dumps(sB) and sB["left"] is None and sB["duration"] is None, "dokładny czas wybuchu nie trafia do graczy")
h0 = r.task["holder"]; o0 = r.task["order"][0] if r.task["order"][0] != h0 else r.task["order"][1]
check(h0 in (B["id"], C["id"]) and r.state(r.players[h0])["can_pass"] and not sA["can_pass"], "bombę ma jeden z dwóch graczy, sędzia jej nie podaje")
check(not r.answer(A, {"pass": True}, "pl")["ok"] and not r.answer(r.players[o0], {"pass": True}, "pl")["ok"], "podać może tylko trzymający")
check(not r.answer(r.players[h0], {"verdict": True}, "pl")["ok"], "trzymający nie ocenia sam siebie")
adv(r, 2)
check(r.answer(r.players[h0], {"pass": True}, "pl")["ok"] and r.task["sub"] == "check", "Podaj bombę zatrzymuje lont")
check(not r.answer(r.players[h0], {"verdict": True}, "pl")["ok"] and not r.answer(r.players[o0], {"verdict": True}, "pl")["ok"], "wyniku nie zalicza gracz z bombą")
check(r.state(A)["can_verdict"] and not r.state(r.players[h0])["can_verdict"], "pytanie Poprawnie? tylko u sędziego")
check(r.answer(A, {"verdict": True}, "pl")["ok"] and r.task["holder"] == o0 and r.task["sub"] == "live", "Tak: bomba do drugiego gracza i tyka dalej")
check(not r.answer(A, {"verdict": True}, "pl")["ok"], "podwójne kliknięcie nie przerzuca bomby drugi raz")
check(r.task["answers"] == {h0: 1} and r.task["passes"] == 1, "+1 dla odpowiadającego")
adv(r, 1)
r.answer(r.players[o0], {"pass": True}, "pl")
check(r.answer(A, {"verdict": False}, "pl")["ok"] and r.task["holder"] == o0 and r.task["sub"] == "live" and r.task["wrong"] == {o0: 1}, "Nie: bomba wraca do tego samego gracza, lont tyka")
heats = []
while r.phase == "round":
    heats.append(r.state(B)["heat"]); adv(r, 0.5)
check(heats == sorted(heats) and heats[-1] == 3, "tykanie przyspiesza (heat 0..3)")
check(r.phase == "reveal" and r.task["exploded"] and r.task["loser"] == o0, "wybuch: przegrywa trzymający bombę")
pts = {p["id"]: p["history"][-1] for p in r.players.values()}
check(pts[o0] == 0, "trzymający bombę bez zaliczonych odpowiedzi dostaje 0")
check(pts[h0] == 100 + 500, "drugi gracz z bombą: +500 za przeżycie i +100 za zaliczoną odpowiedź")
check(pts[A["id"]] == 0, "sędzia dostaje 0")
st = r.state(A)
check(st["untimed"] and st["answer"]["exploded"] and st["answer"]["judge_name"] == "A" and st["answer"]["loser_name"] == r.players[o0]["name"], "odsłona czeka na gospodarza")
check({x["id"]: x["role"] for x in st["answer"]["results"]} == {A["id"]: "judge", h0: "bomb", o0: "bomb"}, "odsłona: role graczy")
adv(r, 60)
check(r.phase == "reveal", "bez automatycznego przejścia")
r.next()
check(r.phase == "round" and r.round == 1 and r.task["sub"] == "join", "gospodarz przechodzi do kolejnej rundy, znowu Dołącz")
check(r.mult() == r.cfg["final_x"], "ostatnia runda z mnożnikiem")

print("Bomba: kto wybiera, limit czasu, więcej niż trzech graczy")
r, (A, B, C) = room(3, {"bomb_fuse": "short"}, modes=["bomba"]); r.start()
adv(r, 14)
check(r.task["sub"] == "join", "przed upływem czasu nikt nie jest dolosowany")
adv(r, 2)
check(r.task["sub"] == "live" and len(set(r.task["joined"])) == 2 and r.task["judge"] not in r.task["joined"], "po czasie brakujący są dolosowani, trzeci sędziuje")
check(15 <= r.task["fuse"] <= 30, "krótki lont 15-30 s")
r, (A, B, C) = room(3, {}, modes=["bomba"]); r.start(); r.answer(C, {"join": True}, "pl")
adv(r, 16)
check(r.task["sub"] == "live" and r.task["joined"][0] == C["id"] and len(r.task["joined"]) == 2, "jeden chętny: drugiego losujemy, pierwszy zostaje")
r, (A, B, C, D, E) = room(5, {}, modes=["bomba"]); r.start()
r.answer(C, {"join": True}, "pl"); r.answer(D, {"join": True}, "pl")
check(r.task["judge"] == A["id"], "powyżej trzech: sędzią gospodarz, jeśli nie dołączył")
check(not r.answer(E, {"join": True}, "pl")["ok"] and r.state(E)["role"] == "watch" and not r.state(E)["can_judge"], "pozostali tylko patrzą")
r, (A, B, C, D) = room(4, {"bomb_fuse": "long"}, modes=["bomba"]); r.start()
r.answer(A, {"join": True}, "pl"); r.answer(D, {"join": True}, "pl")
check(r.task["judge"] == B["id"], "gospodarz dołączył: sędzią najwcześniejszy gracz bez bomby")
adv(r, 3, off=("B",)); adv(r, 22, off=("B",))
check(r.phase == "round" and r.bomb_judge() == C["id"] and r.state(C)["can_judge"], "sędzia wyszedł: zastępuje go następny gracz bez bomby")
r.answer(r.players[r.task["holder"]], {"pass": True}, "pl")
check(r.answer(C, {"verdict": True}, "pl")["ok"], "zastępca może ocenić")
r, (A, B, C) = room(3, {"bomb_fuse": "long"}, modes=["bomba"]); r.start(); r.answer(B, {"join": True}, "pl"); r.answer(C, {"join": True}, "pl")
r.answer(r.players[r.task["holder"]], {"pass": True}, "pl")
adv(r, 22, off=("A",))
check(r.phase == "round" and r.task["gone_since"] is not None, "brak sędziego: runda czeka chwilę, zanim się przerwie")
adv(r, rooms.BOMB_LEAVE_GRACE + 1, off=("A",))
check(r.phase == "reveal" and r.task["aborted"] == "players" and not r.task["exploded"], "brak sędziego i zastępcy: runda przerwana")
r, (A, B, C) = room(3, {"bomb_fuse": "long"}, modes=["bomba"]); r.start(); r.answer(A, {"join": True}, "pl"); r.answer(B, {"join": True}, "pl")
adv(r, 1); r.answer(r.players[r.task["holder"]], {"pass": True}, "pl"); r.answer(C, {"verdict": True}, "pl")
adv(r, 22, off=("B",))
check(r.phase == "round", "gracz z bombą zniknął: chwila na powrót")
adv(r, rooms.BOMB_LEAVE_GRACE + 1, off=("B",))
check(r.phase == "reveal" and r.task["aborted"] == "left" and not r.task["exploded"], "gracz z bombą wyszedł: koniec rundy")
pp = {p["name"]: p["history"][-1] for p in r.players.values()}
check(sum(pp.values()) == 100 and r.state(A)["answer"]["aborted"] == "left", "przerwana runda: zostają tylko zaliczone +100, bez bonusu za wybuch")
r, (A, B, C) = room(3, {}, modes=["bomba"]); r.start(); r.answer(A, {"join": True}, "pl")
adv(r, 22, off=("B",)); adv(r, rooms.BOMB_LEAVE_GRACE + 1, off=("B",))
check(r.phase == "reveal" and r.task["aborted"] == "players", "w trakcie dołączania zostało mniej niż trzech graczy: runda przerwana")

r, (A, B, C) = room(3, {"bomb_fuse": "long"}, modes=["bomba"]); r.start(); r.answer(B, {"join": True}, "pl"); r.answer(C, {"join": True}, "pl")
adv(r, 22, off=("B",)); adv(r, 5)
check(r.phase == "round" and r.task["gone_since"] is None and r.task["aborted"] is None, "gracz wrócił w czasie karencji: runda trwa")

print("Bomba: wymaga co najmniej trzech graczy")
r, (A, B) = room(2, {}, modes=["bomba"])
av = r.state(A)["avail"]["bomba"]
check(not av["ok"] and av["reason"] == "players" and av["need"] == 3 and av["have"] == 2, "z dwójką Bomba niedostępna, komunikat o graczach")
check("bomba" not in r.state(A)["modes"], "Bomba nie jest zaznaczona przy dwóch graczach")
r.configure(modes=["bomba", "kadry"])
check(r.state(A)["modes"] == ["kadry"], "nie da się wybrać Bomby w dwie osoby")
r.configure(modes=["bomba"])
check("bomba" not in r.state(A)["modes"], "samej Bomby też nie")
r.configure(rounds=30); r.start()
check(all(t["mode"] != "bomba" for t in r.plan), "start w dwie osoby nigdy nie losuje Bomby")
r = rooms.Room("TEST", json.loads(json.dumps(FX["pack"])), json.loads(json.dumps(FX["movies"])), 10, FX["avail"])
r.add_player("A"); r.add_player("B"); r.configure(modes=["bomba"])
r.modes = ["bomba"]
try:
    r.start(); check(False, "sama Bomba w dwie osoby: start odrzucony")
except ValueError as e:
    check(str(e) == "players", "sama Bomba w dwie osoby: start odrzucony")
r.add_player("C")
check(r.state(r.players[r.host])["avail"]["bomba"]["ok"] and r.state(r.players[r.host])["modes"] == ["bomba"], "trzeci gracz odblokowuje Bombę")
r.start()
check(r.task["mode"] == "bomba", "z trzema graczami Bomba startuje")
pk = json.loads(json.dumps(FX["pack"])); pk["bombs"] = []
av = rooms.availability(pk, FX["movies"], False)
check(not av["bomba"]["ok"] and av["hotbuzz"]["ok"], "Bomba wymaga kategorii, Hot buzz 5 filmów z muzyką")
ms = json.loads(json.dumps(FX["movies"]))
for m in ms[4:]:
    m["music"] = False
check(not rooms.availability(FX["pack"], ms, False)["hotbuzz"]["ok"], "mniej niż 5 filmów z muzyką: Hot buzz niedostępny")


print("Zdjęcia aktorów przy pytaniu licytacji i Bomby")
CAT = [
    {"id": 1, "name": "Tom Hanks"}, {"id": 2, "name": "Samuel L. Jackson"},
    {"id": 3, "name": "Meg Ryan"}, {"id": 4, "name": "Pedro Almodóvar"},
    {"id": 5, "name": "John Carpenter"}, {"id": 6, "name": "Brad Pitt"},
    {"id": 7, "name": "Angelina Jolie"}, {"id": 8, "name": "Robert De Niro"},
    {"id": 9, "name": "Michael Jackson"}, {"id": 10, "name": "Cher"},
]
def _ids(pl, en=""):
    return [a["id"] for a in rooms.match_actor_photos(pl, en, CAT)]
check(_ids("Filmy z Tomem Hanksem") == [1], "odmiana: z Tomem Hanksem")
check(_ids("Name films with Samuel L. Jackson") == [2], "EN: Samuel L. Jackson")
check(_ids("Filmy z Tomem Hanksem i Meg Ryan") == [1, 3], "dwóch aktorów w jednym pytaniu")
check(_ids("Filmy Almodóvara") == [4], "samo nazwisko w dopełniaczu, jednoznaczne")
check(_ids("Wymień filmy Johna Carpentera") == [5], "Johna Carpentera")
check(_ids("Filmy z Bradem Pittem") == [6] and _ids("Filmy z Angeliną Jolie") == [7], "Pitt i Jolie")
check(_ids("Filmy z Robertem De Niro") == [8] and _ids("z De Niro") == [8], "De Niro")
check(_ids("Filmy Cher") == [10], "mononim")
check(_ids("filmy Jacksona") == [] and _ids("Horrory z duchami", "Horror films with ghosts") == [], "wieloznaczne nazwisko i pytanie bez aktora")
q = {"prompt_pl": "Filmy z Tomem Hanksem", "prompt_en": "", "actors": []}
check(rooms.question_faces(q, CAT) == [], "pusta lista wyłącza wykrywanie")
q = {"prompt_pl": "Horrory z duchami", "actors": [1]}
check(rooms.question_faces(q, CAT)[0]["photo"] == "/actor/1.jpg", "jawny wybór nadpisuje treść")
r, (A, B, _C) = room(3, {}, modes=["bomba"])
r.actors = CAT
r.pack["bombs"] = [{"id": 99, "prompt_pl": "Filmy z Tomem Hanksem", "prompt_en": "Name films with Tom Hanks", "answers": [], "actors": None}]
r.start()
faces = r.state(B)["faces"]
check(len(faces) == 1 and faces[0]["id"] == 1 and faces[0]["photo"] == "/actor/1.jpg", "stan rundy ma zdjęcie aktora")
check("fuse_left" not in json.dumps(r.state(B)), "brak wycieku pól lontu przy zdjęciach")

print("Bomba: Podaj bombę zatrzymuje lont na serwerze")
r, (A, B, C) = room(3, {"bomb_fuse": "short"}, modes=["bomba"])
r.start(); r.answer(B, {"join": True}, "pl"); r.answer(C, {"join": True}, "pl")
left0 = r.task["fuse_end"] - T[0]
adv(r, 3)
h = r.task["holder"]
check(r.answer(r.players[h], {"pass": True}, "pl")["ok"] and r.task["sub"] == "check", "trzymający pauzuje lont")
sB = r.state(B); raw = json.dumps(sB)
check(sB["paused"] and r.state(A)["can_verdict"] and sB["holder_name"] == r.players[h]["name"], "pauza widoczna dla wszystkich, pytanie u sędziego")
check(all(k not in raw for k in ('"fuse_left"', '"heat_left"', '"fuse_end"', '"heat_at"', '"lit_at"', '"fuse":')), "pozostały czas lontu nie wycieka")
adv(r, 40)
check(r.phase == "round" and r.task["sub"] == "check" and not r.task.get("exploded"), "zatrzymany lont nie wybucha mimo upływu czasu")
check(not r.answer(r.players[h], {"pass": True}, "pl")["ok"], "w pauzie nie da się podać drugi raz")
check(r.answer(A, {"verdict": False}, "pl")["ok"] and r.task["sub"] == "live" and r.task["holder"] == h, "werdykt wznawia lont")
rem = r.task["fuse_end"] - T[0]
check(abs(rem - (left0 - 3)) < 0.05, "wznawia z tym samym ukrytym pozostałym czasem")
check(r.state(A)["last"] == "bad", "po Nie stan zawiera błąd do mignięcia")
adv(r, rem + 0.1)
check(r.phase == "reveal" and r.task["exploded"] and r.task["loser"] == h, "po wznowieniu lont wybucha u tego samego gracza")
r, (A, B, C) = room(3, {"bomb_fuse": "short"}, modes=["bomba"]); r.start(); r.answer(B, {"join": True}, "pl"); r.answer(C, {"join": True}, "pl")
adv(r, 10); h = r.task["holder"]
adv(r, 100)
check(r.task["exploded"] and not r.answer(r.players[h], {"pass": True}, "pl")["ok"], "po wybuchu Podaj bombę nie działa")
check("bomb_check" not in rooms.norm_settings({}) and "bomb_check" not in rooms.DEFAULTS, "ustawienie Sprawdzam usunięte")

print("Punkty: Zoom i Plakat do 500, Hot buzz stałe 500")
for mode in ("zoom", "plakat"):
    r, (A, B) = room(2, {"time": 20}, modes=[mode]); r.start()
    check(r.task["dur"] == 20 and r.title_points(r.task, 0)[0] == 500, f"{mode}: start 500")
    check(r.title_points(r.task, 10)[0] == 500 * (1 - 0.35) // 1 or r.title_points(r.task, 10)[0] == int(500 * 0.65), f"{mode}: w połowie 325")
    check(r.title_points(r.task, 20)[0] == 150 and r.title_points(r.task, 99)[0] == 150, f"{mode}: koniec rundy 150")
    r.award(A, 0); check(A["got"]["points"] == 600 and A["score"] == 600, f"{mode}: pierwszy +100, razem 600")
    r.award(B, 20); check(B["got"]["points"] == 150, f"{mode}: kolejny bez premii: 150")
    r, (A,) = room(1, {"time": -1}, modes=[mode]); r.start()
    check(r.title_points(r.task, 5)[0] == 500, f"{mode}: bez limitu czasu 500")
r, (A,) = room(1, {"time": 20}, modes=["kadry"]); r.start()
check(r.title_points(r.task, 0)[0] == 1000 and rooms.STAGE_POINTS == [1000, 600, 300], "kadry bez zmian (1000/600/300)")
r, (A,) = room(1, {"time": 20}, modes=["aktorzy"]); r.start()
check(r.title_points(r.task, 0)[0] == 1000, "aktorzy bez zmian")

print("Hot buzz: muzyka, buzzer, blokada po pudle")
r, (A, B, C) = room(3, {"buzz_answer": 8}, modes=["hotbuzz"])
r.start()
t = r.task
check(t["movie"]["music"] and t["clip"] == "/music/%d.mp3" % t["movie"]["id"] and t["sub"] == "ready", "runda z klipem, czeka na start")
check(r.answer(B, {"ready": True}, "pl")["ok"] and B["id"] in r.state(A)["ready"], "gracz zgłasza gotowość (odblokowanie dźwięku)")
check(not r.answer(B, {"start": True}, "pl")["ok"], "tylko gospodarz startuje muzykę")
r.answer(A, {"start": True}, "pl")
s = r.state(B)
check(s["playing"] and s["music_pos"] < 0, "muzyka rusza u wszystkich po krótkim wyprzedzeniu")
check(not r.answer(B, {"buzz": True}, "pl")["ok"], "buzzer przed startem muzyki nie działa")
adv(r, 5)
check(abs(r.state(B)["music_pos"] - 4.0) < 0.01, "pozycja muzyki liczona przez serwer")
check(r.answer(B, {"buzz": True}, "pl")["ok"] and r.task["sub"] == "answer", "pierwszy buzzer przejmuje odpowiedź")
check(not r.answer(C, {"buzz": True}, "pl")["ok"], "drugi buzzer w tym czasie nie działa")
s = r.state(C)
check(not s["playing"] and s["buzzer_name"] == "B" and s["answer_left"] == 8, "muzyka pauzuje, 8 s na wpisanie")
check(not r.answer(C, {"text": "Movie 1"}, "pl")["ok"], "wpisać może tylko ten, kto wcisnął")
check(r.answer(B, {"text": "zupełnie nie to"}, "pl")["correct"] is False, "zły tytuł")
check(B["id"] in r.task["locked"] and r.task["sub"] == "play", "pudło: gracz zablokowany, muzyka gra dalej")
check(not r.answer(B, {"buzz": True}, "pl")["ok"], "zablokowany nie może wcisnąć ponownie")
adv(r, 2)
check(r.answer(C, {"buzz": True}, "pl")["ok"], "inni mogą wcisnąć po wznowieniu")
adv(r, 9)
check(C["id"] in r.task["locked"] and r.task["sub"] == "play", "brak odpowiedzi w czasie = pudło")
adv(r, 1)
pos = r.buzz_pos()
r.answer(A, {"buzz": True}, "pl")
title = r.task["movie"]["pl_title"]
res = r.answer(A, {"text": title}, "pl")
want = 500
check(res["correct"] and res["points"] == want * r.mult(), "dobry tytuł (polski): stałe 500 bez względu na moment buzzera")
check(r.phase == "reveal" and A["history"][-1] == want * r.mult() and B["history"][-1] == 0, "punkty tylko dla zgadującego")
st = r.state(B)["answer"]
check(st["winner_name"] == "A" and st["title"] and len(st["tries"]) == 3, "odsłona: tytuł, zwycięzca, próby")
r, (A, B) = room(2, {}, modes=["hotbuzz"]); r.start(); r.answer(A, {"start": True}, "pl")
adv(r, 2); r.answer(A, {"buzz": True}, "pl"); r.answer(A, {"text": "nope"}, "pl")
adv(r, 1); r.answer(B, {"buzz": True}, "pl"); r.answer(B, {"text": "nope"}, "pl")
check(r.phase == "reveal" and not r.task["winner"], "wszyscy zablokowani: koniec rundy bez punktów")
r, (A, B) = room(2, {}, modes=["hotbuzz"]); r.start(); r.answer(A, {"start": True}, "pl")
adv(r, 30)
check(r.phase == "reveal" and r.state(A)["untimed"], "koniec klipu: koniec rundy, gospodarz przechodzi dalej")
r, (A, B) = room(2, {"titles": "en"}, modes=["hotbuzz"]); r.start(); r.answer(A, {"start": True}, "pl"); adv(r, 2)
r.answer(B, {"buzz": True}, "en")
check(r.answer(B, {"text": r.task["movie"]["title"]}, "en")["correct"], "angielski tytuł zaliczony w EN")
check(rooms.norm_settings({"buzz_answer": 99, "bomb_fuse": "x"})["buzz_answer"] == 20 and rooms.norm_settings({"bomb_fuse": "x"})["bomb_fuse"] == "normal", "zakresy ustawień nowych trybów")

print("migracja faza 7: addytywna, jednorazowe kategorie Bomby")
import shutil as _sh, tempfile as _tf, sqlite3 as _sq
_src = HERE / "quiz.db"
if _src.exists():
    _d = Path(_tf.mkdtemp(prefix="kadr-mig-")); _f = _d / "copy.db"; _sh.copy(_src, _f)
    _c0 = _sq.connect(_f); _before = _c0.execute("SELECT COUNT(*) FROM movies").fetchone()[0]; _c0.close()
    import db as _db
    _c = _db.init_db(_f, seed=False)
    _n1 = _c.execute("SELECT COUNT(*) FROM questions WHERE kind='bomba'").fetchone()[0]
    _packs = _c.execute("SELECT COUNT(*) FROM packs").fetchone()[0]
    check(_n1 >= _packs and _c.execute("SELECT COUNT(*) FROM movies").fetchone()[0] == _before, "kategorie Bomby dla każdego pakietu, filmy bez zmian")
    check(_c.execute("SELECT COUNT(*) FROM questions WHERE kind='licytacja'").fetchone()[0] >= 0 and
          {"music_on", "music_url", "music_error"} <= {r[1] for r in _c.execute("PRAGMA table_info(movies)")}, "nowe kolumny movies")
    _c.close()
    _c = _db.init_db(_f, seed=False)
    check(_c.execute("SELECT COUNT(*) FROM questions WHERE kind='bomba'").fetchone()[0] == _n1, "druga migracja nic nie dubluje")
    _c.execute("DELETE FROM questions WHERE kind='bomba'"); _c.commit(); _c.close()
    _c = _db.init_db(_f, seed=False)
    check(_c.execute("SELECT COUNT(*) FROM questions WHERE kind='bomba'").fetchone()[0] == 0, "usunięte przez admina kategorie nie wracają")
    _c.close(); _sh.rmtree(_d, ignore_errors=True)
import music as _music
check(_music.score_entry({"title": "Halloween (1978) Main Theme", "duration": 180}, "Halloween", 1978) is not None, "muzyka: motyw przyjęty")
check(_music.score_entry({"title": "Halloween Theme REACTION", "duration": 180}, "Halloween", 1978) is None
      and _music.score_entry({"title": "Halloween Theme 10 hours", "duration": 36000}, "Halloween", 1978) is None, "muzyka: reakcje i 10-godzinne pętle odrzucone")
_rms = [100.0] * 20 + [3000.0] * 30 + [200.0] * 60
check(18 <= _music.pick_window(_rms) <= 25, "muzyka: okno 25 s w najgłośniejszym fragmencie")
check(_music.url_start("https://youtu.be/abc?t=1m13s") == 73, "muzyka: start z linku")

print("odpowiedzi: duplikat i spóźnienie bez fałszywego błędu")
r, (A, B) = room(2, {}, modes=["kadry"]); r.start(); t = r.task
_title = t["movie"]["title"]
_r1 = r.answer(A, {"text": _title}, "en"); _sc = A["score"]
_r2 = r.answer(A, {"text": _title}, "en")
check(_r1.get("correct") and _r1.get("points", 0) > 0 and _sc > 0, "kadry: pierwsza odpowiedź przyjęta z punktami")
check(_r2.get("ok") is True and _r2.get("correct") is True and _r2.get("already") and A["score"] == _sc,
      "kadry: ten sam gracz wysyła drugi raz: ok + already, bez drugich punktów i bez błędu")
check(r.answer(B, {"text": "zzzz nie ma takiego"}, "en").get("correct") is False, "kadry: zła odpowiedź to nadal correct=false")
r.next()
_late = r.answer(B, {"text": _title}, "en")
check(_late.get("ok") is False and _late.get("reason") == "late", "po końcu rundy odpowiedź dostaje reason=late (klient pokazuje komunikat)")

r, (A, B) = room(2, {}, modes=["rok"]); r.start(); t = r.task
_y = t["movie"]["year"]
check(r.answer(A, {"year": _y}, "pl").get("ok") is True and A["ans"] == _y, "rok: odpowiedź przyjęta")
_d = r.answer(A, {"year": _y + 3}, "pl")
check(_d.get("ok") is True and _d.get("already") and A["ans"] == _y, "rok: drugie wysłanie to ok + already, wartość się nie zmienia")

r, (A, B) = room(2, {"lic_answer": 30}, modes=["licytacja"])
r.pack["questions"] = [{"id": 99, "prompt_pl": "Filmy", "prompt_en": "Films", "answers": ANS}]
r.start(); t = r.task
t["order"] = [A["id"], B["id"]]; t["turn"] = 0
r.answer(A, {"bid": 2}, "pl"); r.answer(B, {"pass": True}, "pl")
_pre = r.answer(A, {"text": "Lśnienie"}, "pl")
check(_pre.get("ok") is False and _pre.get("reason") == "late", "licytacja: wpis przed timerem dostaje reason, nie ogólny błąd")
r.answer(B, {"start_timer": True}, "pl")
_nb = r.answer(B, {"text": "Lśnienie"}, "pl")
check(_nb.get("ok") is False and _nb.get("reason") == "late", "licytacja: wpis od nie-licytującego dostaje reason")

print("licytacja: punkty dostaje tylko odpowiadający")
r, (A, B, C) = room(3, {"lic_answer": 30}, modes=["licytacja"])
r.pack["questions"] = [{"id": 99, "prompt_pl": "Filmy", "prompt_en": "Films", "answers": ANS}]
r.start(); t = r.task
t["order"] = [A["id"], B["id"], C["id"]]; t["turn"] = 0
r.answer(A, {"bid": 2}, "pl"); r.answer(B, {"pass": True}, "pl"); r.answer(C, {"pass": True}, "pl")
r.answer(B, {"start_timer": True}, "pl")
r.answer(A, {"text": "Lśnienie"}, "pl"); r.answer(A, {"text": "Zielona mila"}, "pl")
adv(r, rooms.LIC_DONE_DELAY + 1)
check(r.phase == "reveal" and t["success"], "sukces z listy")
check((A["score"], B["score"], C["score"]) == (400, 0, 0), f"sukces: tylko odpowiadający 200 x deklaracja, reszta 0 ({A['score']}, {B['score']}, {C['score']})")

r, (A, B, C) = room(3, {"lic_answer": 30}, modes=["licytacja"])
r.pack["questions"] = [{"id": 99, "prompt_pl": "Filmy", "prompt_en": "Films", "answers": ANS}]
r.start(); t = r.task
t["order"] = [A["id"], B["id"], C["id"]]; t["turn"] = 0
r.answer(A, {"bid": 3}, "pl"); r.answer(B, {"pass": True}, "pl"); r.answer(C, {"pass": True}, "pl")
r.answer(B, {"start_timer": True}, "pl")
r.answer(A, {"text": "Lśnienie"}, "pl")
adv(r, 31)
r.answer(B, {"verdict": False}, "pl"); r.answer(C, {"verdict": False}, "pl")
check(r.phase == "reveal" and not t["success"], "porażka po czasie (1 z 3 odpowiedzi)")
check((A["score"], B["score"], C["score"]) == (0, 0, 0) and all(p["history"][-1] == 0 for p in (A, B, C)),
      "porażka: nikt nie dostaje punktów (odpowiadający 0, pozostali 0)")

print("Topmaker: lista zadań")
import topmaker_tasks
tk = topmaker_tasks.TASKS
check(len(tk) >= 80 and len({x["id"] for x in tk}) == len(tk), f"zadań: {len(tk)}, identyfikatory unikalne")
check(all(x["pl"] and x["en"] and x["cat"] for x in tk), "każde zadanie ma tekst PL i EN oraz kategorię")
check(sorted(int(x["id"].split("-")[1]) for x in tk if x["cat"] == "year") == list(range(2000, 2027)), "27 zadań: każdy rok 2000-2026")
check({"animated", "horror", "genre", "actor", "director", "decade", "range", "misc"} <= {x["cat"] for x in tk}, "są animacje, horrory, gatunki, aktorzy, reżyserzy, dekady, zakresy i inne")
check(topmaker_tasks.js_source() == (HERE / "cloudflare/src/topmaker_tasks.js").read_text(encoding="utf-8"), "cloudflare/src/topmaker_tasks.js jest aktualny (python3 topmaker_tasks.py --write)")

print("Topmaker: ustawienia i plan")
TMPACK = {"id": "topmaker", "slug": "topmaker", "name": "Topmaker", "name_en": "Topmaker", "color": "#7A4DFF", "questions": [], "modes_off": ""}
def tmroom(n=3, settings=None, rounds=2):
    r = rooms.Room("TEST", dict(TMPACK), [], rounds, {"topmaker": {"ok": True}}, kind="topmaker")
    ps = [r.add_player(x) for x in ["A", "B", "C", "D", "E", "F", "G", "H", "I"][:n]]
    r.configure(settings=settings or {})
    return r, ps
d = rooms.norm_settings({"tm_time": 5, "tm_n": 1})
check((d["tm_time"], d["tm_n"]) == (60, 3), "czas topki min. 60 s, miejsc min. 3")
d = rooms.norm_settings({"tm_time": 99999, "tm_n": 99})
check((d["tm_time"], d["tm_n"]) == (1800, 10), "czas topki max. 1800 s, miejsc max. 10")
check(rooms.norm_settings({"tm_time": -1})["tm_time"] == -1 and rooms.norm_settings({"tm_time": "off"})["tm_time"] == -1, "bez limitu czasu")
check((rooms.DEFAULTS["tm_time"], rooms.DEFAULTS["tm_n"]) == (300, 5), "domyślnie 5 minut i 5 miejsc")
r, (A, B, C) = tmroom(3, {"tm_n": 4}, rounds=3)
check(r.modes == ["topmaker"] and r.standalone(), "gra osobna: jeden tryb, bez trybów pakietu")
r.start()
ids = [x["task"]["id"] for x in r.plan]
check(len(r.plan) == 3 and len(set(ids)) == 3 and all(x["mode"] == "topmaker" for x in r.plan), "3 rundy, różne zadania")
check(r.plan[0]["dur"] == 300 and r.plan[0]["n"] == 4, "5 minut i 4 pola")
s = r.state(A, "pl")
check(s["mode"] == "topmaker" and s["sub"] == "write" and s["n"] == 4 and s["duration"] == 300 and not s["untimed"], "stan: pisanie z zegarem")
check(s["task"]["text"] == r.plan[0]["task"]["pl"] and r.state(A, "en")["task"]["text"] == r.plan[0]["task"]["en"], "zadanie po polsku i angielsku")
check(s["can_change"] and not r.state(B, "pl")["can_change"], "zmiana zadania tylko dla gospodarza")
r2, _ = tmroom(2, {"tm_time": -1}); r2.start()
check(r2.plan[0]["dur"] is None and r2.state(r2.players[r2.host], "pl")["untimed"], "bez limitu: gospodarz kończy pisanie")

print("Topmaker: szkic, wysyłanie, zmiana zadania")
r, (A, B, C) = tmroom(3, {"tm_n": 5})
r.start(); t = r.task
v0 = r.version
check(r.answer(A, {"draft": ["  Heat ", "", "Se7en", "x" * 200]}, "pl") == {"ok": True}, "szkic zapisany")
check(r.version == v0, "szkic nie podbija wersji (nic nie jest rozsyłane)")
dr = r.state(A, "pl")["mine"]["draft"]
check(dr == ["Heat", "", "Se7en", "x" * rooms.TM_ITEM_LEN, ""], "szkic przycięty i uzupełniony do 5 pól (puste miejsca zostają)")
check(r.state(B, "pl")["mine"]["draft"] == [""] * 5, "cudzego szkicu nie widać")
check(r.answer(A, {"submit": ["", "  "]}, "pl").get("reason") == "empty", "pusta topka nie przechodzi")
check(r.answer(A, {"submit": ["Heat", "se7en", "Heat", "The Heat", "Alien", "Aliens", "Sześć"]}, "pl")["ok"], "wysłanie topki")
check(len(t["tops"][A["id"]]) == 5, "powtórki odpadają, max 5 wpisów")
check(t["tops"][A["id"]] == ["Heat", "se7en", "Alien", "Aliens", "Sześć"], "kolejność wpisów zachowana, bez powtórki")
s = r.state(B, "pl")
check(s["submitted"] == ["A"] and next(p for p in s["players"] if p["id"] == A["id"])["done"], "widać kto już wysłał")
check(r.state(A, "pl")["mine"]["submitted"] and r.state(A, "pl")["mine"]["top"][0] == "Heat", "autor widzi swoją wysłaną topkę")
r.answer(A, {"draft": ["zmiana"]}, "pl")
check(t["tops"][A["id"]][0] == "Heat", "szkic po wysłaniu nic nie zmienia")
check(not r.state(r.players[r.host], "pl")["can_change"] and r.answer(A, {"reroll": True}, "pl") == {"ok": False}, "po wysłaniu pierwszej topki zadania nie da się zmienić")
r.answer(A, {"edit": True}, "pl")
check(A["id"] not in t["tops"] and r.state(A, "pl")["mine"]["draft"][0] == "Heat", "popraw: topka wraca do szkicu")
try:
    r.answer(B, {"reroll": True}, "pl"); check(False, "gracz nie zmienia zadania")
except PermissionError:
    check(True, "gracz nie zmienia zadania")
old = t["task"]["id"]; T[0] += 20
check(r.answer(A, {"reroll": True}, "pl")["ok"] and t["task"]["id"] != old and abs(r.t0 - T[0]) < 1e-6 and t["drafts"] == {}, "losowanie innego zadania: nowe zadanie, czas od nowa, szkice czyste")
check(r.answer(A, {"pick": "year-2020"}, "pl")["ok"] and t["task"]["id"] == "year-2020", "wybór z listy")
check(r.answer(A, {"pick": "nie-ma"}, "pl") == {"ok": False} and t["task"]["id"] == "year-2020", "nieznane zadanie ignorowane")
check(r.answer(A, {"custom": "  Najlepsze   filmy o psach "}, "pl")["ok"] and t["task"]["pl"] == "Najlepsze filmy o psach", "własne zadanie")

print("Topmaker: koniec pisania, ocenianie, wyniki")
r, (A, B, C) = tmroom(3, {"tm_time": 180, "tm_n": 5, "final_x": 2}, rounds=2)
r.start(); t = r.task
r.answer(A, {"submit": ["Heat", "Se7en"]}, "pl")
r.answer(B, {"draft": ["Alien", "Aliens", ""]}, "pl")
adv(r, 100, off=["C"])
check(r.state(A, "pl")["sub"] == "write", "przed końcem czasu nadal pisanie")
adv(r, 90)
s = r.state(A, "pl")
check(s["sub"] == "rate" and s["untimed"], "po czasie ocenianie, bez zegara")
check(set(t["tops"]) == {A["id"], B["id"]} and t["tops"][B["id"]] == ["Alien", "Aliens"], "szkic gracza, który nie kliknął gotowe, staje się topką; pusty gracz bez topki")
check(sorted(t["order"]) == sorted([A["id"], B["id"]]), "do oceny tylko dwie topki")
check(all(set(x) == {"idx", "items", "mine", "stars"} for x in s["tops"]) and sum(1 for x in s["tops"] if x["mine"]) == 1, "topki anonimowe, jedna oznaczona jako moja")
mine_idx = next(x["idx"] for x in s["tops"] if x["mine"])
check(r.answer(A, {"rate": {"idx": mine_idx, "stars": 5}}, "pl") == {"ok": False}, "własnej topki nie oceniasz")
try:
    r.answer(A, {"rate": {"idx": 0, "stars": 9}}, "pl"); check(False, "gwiazdki 1-5")
except ValueError:
    check(True, "gwiazdki 1-5")
try:
    r.answer(A, {"rate": {"idx": 7, "stars": 3}}, "pl"); check(False, "zły indeks")
except ValueError:
    check(True, "zły indeks")
check(r.answer(A, {"submit": ["spóźnione"]}, "pl").get("reason") == "late", "wysłanie po końcu pisania: reason late")
def idx_of(pid): return t["order"].index(pid)
sa, sb, sc = [r.state(p, "pl") for p in (A, B, C)]
check(next(p for p in sc["players"] if p["id"] == C["id"])["done"] is False and sc["my_done"] is False, "C musi ocenić dwie cudze topki")
r.answer(A, {"rate": {"idx": idx_of(B["id"]), "stars": 2}}, "pl")
check(r.state(A, "pl")["my_done"], "A ocenił jedyną cudzą topkę")
r.answer(B, {"rate": {"idx": idx_of(A["id"]), "stars": 5}}, "pl")
r.answer(C, {"rate": {"idx": idx_of(A["id"]), "stars": 4}}, "pl")
check(r.phase == "round", "ocenianie trwa, dopóki C nie oceni obu")
r.answer(C, {"rate": {"idx": idx_of(B["id"]), "stars": 3}}, "pl")
check(r.phase == "reveal", "wszyscy ocenili: koniec rundy")
a = r.state(A, "pl")["answer"]
ra = next(x for x in a["tops"] if x["name"] == "A"); rb = next(x for x in a["tops"] if x["name"] == "B")
check((ra["sum"], ra["votes"], ra["avg"], ra["winner"]) == (9, 2, 4.5, True), "A: 5+4 = 9, średnia 4.5, wygrywa")
check((rb["sum"], rb["votes"], rb["avg"], rb["winner"]) == (5, 2, 2.5, False), "B: 2+3 = 5, średnia 2.5")
check(a["winners"] == ["A"] and a["tops"][0]["name"] == "A", "zwycięzca na pierwszym miejscu")
check((ra["points"], rb["points"]) == (750, 250), "punkty: średnia x 100, +300 dla zwycięzcy")
check([p["score"] for p in (A, B, C)] == [750, 250, 0] and [p["history"][-1] for p in (A, B, C)] == [750, 250, 0], "punkty trafiają na konta")
check(sorted(map(tuple, ra["stars"])) == [("B", 5), ("C", 4)], "w wynikach widać, kto ile dał")
check(r.reveal_manual(), "wyniki czekają na gospodarza")
adv(r, 500)
check(r.phase == "reveal", "bez automatycznego przejścia")
r.next()
check(r.phase == "round" and r.round == 1 and r.task["sub"] == "write" and r.task["tops"] == {}, "dalej: nowa runda z nowym zadaniem")
r.answer(A, {"submit": ["Heat"]}, "pl"); r.answer(B, {"submit": ["Alien"]}, "pl"); r.answer(C, {"submit": ["Tenet"]}, "pl")
check(r.task["sub"] == "rate", "wszyscy wysłali: od razu ocenianie")
for p in (A, B, C):
    for x in r.state(p, "pl")["tops"]:
        if not x["mine"]:
            r.answer(p, {"rate": {"idx": x["idx"], "stars": 4}}, "pl")
check(r.phase == "reveal" and [p["history"][-1] for p in (A, B, C)] == [(400 + 300) * 2] * 3, "remis: wszyscy wygrywają, finał x2")
r.next()
check(r.phase == "final" and A["score"] == 750 + 1400, "po ostatniej rundzie wyniki końcowe")

print("Topmaker: gospodarz kończy, zaokrąglanie, gracz offline, jeden gracz")
r, (A, B, C) = tmroom(3, {"tm_time": -1})
r.start(); t = r.task
r.answer(A, {"submit": ["Heat"]}, "pl")
adv(r, 9999, off=["B", "C"])
check(r.task["sub"] == "write", "bez limitu i nie wszyscy wysłali: pisanie czeka (offline nie liczy się jako gotowy)")
r.answer(B, {"submit": ["Alien"]}, "pl")
r.advance(r.players[r.host])
check(t["sub"] == "rate", "gospodarz przechodzi do oceniania")
r.answer(A, {"rate": {"idx": t["order"].index(B["id"]), "stars": 5}}, "pl")
r.next()
check(r.phase == "reveal", "gospodarz kończy ocenianie przed czasem")
ra = next(x for x in r.state(A, "pl")["answer"]["tops"] if x["name"] == "B")
check((ra["votes"], ra["avg"], ra["winner"]) == (1, 5.0, True), "liczą się tylko oddane głosy")
r.next()
r, ps9 = tmroom(9)
r.start(); t = r.task
r.answer(ps9[0], {"submit": ["Heat"]}, "pl")
r.next()
for i, p in enumerate(ps9[1:]):
    r.answer(p, {"rate": {"idx": 0, "stars": 2 if i == 0 else 1}}, "pl")
r1 = r.state(ps9[0], "pl")["answer"]["tops"][0]
check((r1["sum"], r1["votes"], r1["avg"], r1["points"]) == (9, 8, 1.13, 113 + 300), "9/8 = 1.125 zaokrąglone w górę do 1.13 (113 pkt, bez zaokrąglenia bankierskiego)")
r, (A,) = tmroom(1)
r.start()
r.answer(A, {"submit": ["Heat"]}, "pl")
check(r.phase == "reveal" and A["score"] == 0, "jeden gracz: nie ma kogo oceniać, od razu wyniki (0 pkt)")
r, (A, B) = tmroom(2)
r.start()
r.next()
check(r.phase == "reveal" and r.state(A, "pl")["answer"]["tops"] == [], "nikt nic nie wpisał: runda bez topek")
r, (A, B, C) = tmroom(3)
r.start(); t = r.task
r.answer(A, {"submit": ["Heat"]}, "pl"); r.answer(B, {"submit": ["Alien"]}, "pl"); r.answer(C, {"submit": ["Tenet"]}, "pl")
r.answer(A, {"rate": {"idx": t["order"].index(B["id"]), "stars": 5}}, "pl")
r.answer(C, {"rate": {"idx": t["order"].index(B["id"]), "stars": 1}}, "pl")
r.players.pop(C["id"])
r.next()
rb = next(x for x in r.state(A, "pl")["answer"]["tops"] if x["name"] == "B")
check((rb["votes"], rb["sum"]) == (1, 5), "głosy gracza, który wyszedł, nie liczą się")

print("remake: różne zapisy tego samego tytułu, Top i kolejność")
tex = rooms.remake_tags([
    {"id": 1, "title": "The Texas Chain Saw Massacre", "pl_title": "Teksańska masakra piłą mechaniczną", "year": 1974},
    {"id": 2, "title": "The Texas Chainsaw Massacre", "pl_title": "", "year": 2003},
    {"id": 3, "title": "Alien", "pl_title": "Obcy", "year": 1979},
])
check(tex == {1: "starszy", 2: "nowszy"}, "Teksańska masakra 1974/2003: starszy/nowszy mimo innej pisowni oryginału")
check(rooms.remake_tags([
    {"id": 1, "title": "Pet Sematary", "year": 1989}, {"id": 2, "title": "Pet Semetary", "year": 2019},
]) == {1: "starszy", 2: "nowszy"}, "pisownia różniąca się o jedną literę też się paruje")
check(rooms.remake_tags([
    {"id": 1, "title": "Halloween", "year": 1978}, {"id": 2, "title": "Halloween II", "year": 1981},
    {"id": 3, "title": "Scream", "year": 1996}, {"id": 4, "title": "Scream 2", "year": 1997},
    {"id": 5, "title": "Ghostbusters", "year": 1984}, {"id": 6, "title": "Ghostbusters Afterlife", "year": 2021},
]) == {}, "kontynuacje (dopisek na końcu) to nie remake")
r, (A,) = room(1, modes=["top"])
r.start()
blank = {"aliases": [], "frames": [], "poster": None, "cast": [], "quotes": []}
r.task["items"] = [
    {**blank, "id": 21, "title": "The Fly", "pl_title": "Mucha", "year": 1958},
    {**blank, "id": 22, "title": "Jaws", "pl_title": "Szczęki", "year": 1975},
    {**blank, "id": 23, "title": "The Fly", "pl_title": "Mucha", "year": 1986},
    {**blank, "id": 24, "title": "Alien", "pl_title": "Obcy", "year": 1979},
    {**blank, "id": 25, "title": "Heat", "pl_title": "Gorączka", "year": 1995},
]
byt = {m["id"]: m for m in r.state(A, "pl")["items"]}
check(byt[21].get("remake") == "starszy" and byt[23].get("remake") == "nowszy" and not byt[22].get("remake"), "Top: remake'i też mają starszy/nowszy")
r.end_round()
byr = {m["id"]: m for m in r.state(A, "pl")["answer"]["items"]}
check(byr[21].get("remake") == "starszy" and byr[23].get("remake") == "nowszy", "Top, wyniki: starszy/nowszy")

print("licytacja: odpowiadający wpisuje albo mówi na głos")
check(rooms.norm_settings({})["lic_input"] == "type" and rooms.norm_settings({"lic_input": "x"})["lic_input"] == "type"
      and rooms.norm_settings({"lic_input": "voice"})["lic_input"] == "voice", "ustawienie lic_input: domyślnie wpisuje")
def lic_ready(settings):
    r, (A, B, C) = room(3, {"lic_bid": 10, "lic_answer": 30, **settings}, modes=["licytacja"])
    r.start(); t = r.task
    t["order"] = [A["id"], B["id"], C["id"]]
    r.answer(A, {"bid": 2}, "pl"); r.answer(B, {"pass": True}, "pl"); r.answer(C, {"pass": True}, "pl")
    r.answer(B, {"start_timer": True}, "pl")
    return r, (A, B, C)
r, (A, B, C) = lic_ready({})
sa = r.state(A, "pl")
check(sa["sub"] == "timed" and sa["can_type"] and sa["input_mode"] == "type" and not any(r.state(p, "pl")["can_count"] for p in (A, B, C)) and sa["answers"] is None,
      "domyślnie: odpowiadający wpisuje, nikt nie dostaje listy do odhaczania")
r, (A, B, C) = lic_ready({"lic_input": "voice"})
sa, sb, sc = r.state(A, "pl"), r.state(B, "pl"), r.state(C, "pl")
check(sa["input_mode"] == "voice" and not sa["can_type"] and not sa["can_count"] and sa["answers"] is None, "na głos: odpowiadający nie wpisuje i nie widzi listy")
judges = [x for x in (sb, sc) if x["can_count"]]
check(len(judges) == 1 and len(judges[0]["answers"]) == 6 and not any(a["on"] for a in judges[0]["answers"]), "na głos: sędzia widzi listę odpowiedzi do odhaczania")
check(not r.answer(A, {"text": "Answer 0"}, "pl")["ok"], "na głos: wpisana odpowiedź jest odrzucona")
J = B if sb["can_count"] else C
check(r.answer(J, {"mark": 0}, "pl")["ok"] and r.state(J, "pl")["answers"][0]["on"] and r.state(A, "pl")["count"] == 1, "sędzia odhacza odpowiedź, licznik rośnie")
check(r.answer(J, {"mark": 0}, "pl")["ok"] and not r.state(J, "pl")["answers"][0]["on"], "ponowne kliknięcie cofa odhaczenie")
other = C if J is B else B
check(not r.answer(A, {"mark": 1}, "pl")["ok"], "odpowiadający sam sobie nie odhacza")
r.answer(J, {"mark": 0}, "pl"); r.answer(J, {"mark": 1}, "pl")
adv(r, 4)
check(r.phase == "reveal" and r.task["success"] and A["history"][-1] == 400 and B["history"][-1] == 0 and C["history"][-1] == 0,
      "na głos: deklaracja odhaczona = sukces, 200 x 2 tylko dla odpowiadającego")
r, (A, B, C) = lic_ready({"lic_input": "voice"})
adv(r, 31)
r.answer(B, {"verdict": False}, "pl"); r.answer(C, {"verdict": False}, "pl")
check(r.phase == "reveal" and not r.task["success"] and all(p["history"][-1] == 0 for p in r.players.values()), "na głos: werdykt nie = 0 dla wszystkich")
r, (A, B, C) = lic_ready({"lic_input": "voice"})
r.answer(B, {"verdict": True}, "pl"); r.answer(C, {"verdict": True}, "pl")
check(r.phase == "reveal" and r.task["success"] and A["history"][-1] == 400 and B["history"][-1] == 0, "na głos: werdykt tak = 200 x deklaracja tylko dla odpowiadającego")
r, (A, B) = room(2, {"lic_input": "voice"}, modes=["licytacja"])
check(r.cfg["lic_input"] == "voice", "ustawienie przechodzi przez configure")

# składnia frontendu — zepsuty i18n.js wyłącza całą stronę
import subprocess, pathlib
for name in ("static/i18n.js", "static/game.js", "static/admin.js", "static/rt.js"):
    r = subprocess.run(["node", "--check", str(pathlib.Path(__file__).parent / name)], capture_output=True, text=True)
    check(r.returncode == 0, f"składnia {name}" + (f": {r.stderr.strip()}" if r.returncode else ""))

print(f"\nOK: {OK} sprawdzeń")
