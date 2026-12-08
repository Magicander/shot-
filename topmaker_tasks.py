"""topmaker_tasks.py - lista zadań gry Topmaker (ułóż topkę i oceń cudze).

Jedno źródło: ten plik. Serwer Cloudflare dostaje to samo jako cloudflare/src/topmaker_tasks.js.
Po zmianie listy: python3 topmaker_tasks.py --write   (test_rules.py pilnuje, żeby plik JS był aktualny).
Zadania nie zależą od pakietów ani od bazy: to czysty tekst, więc wystarczy wdrożenie samego kodu.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
JS_PATH = HERE / "cloudflare" / "src" / "topmaker_tasks.js"

# (pl, en) dla każdego zadania; id powstaje z kategorii i kolejnego numeru
_YEARS = range(2000, 2027)
_DECADES = [("60.", "1960s"), ("70.", "1970s"), ("80.", "1980s"), ("90.", "1990s"), ("2010-2019", "2010s")]
_RANGES = [("2020-2026", "2020-2026"), ("ostatnich 5 lat (2022-2026)", "the last 5 years (2022-2026)"),
           ("2015-2019", "2015-2019")]

_ANIMATED = [
    ("Najlepsze filmy animowane", "Best animated movies"),
    ("Najlepsze filmy animowane 2020-2026", "Best animated movies 2020-2026"),
    ("Najlepsze filmy animowane 2010-2019", "Best animated movies 2010-2019"),
    ("Najlepsze filmy Pixara", "Best Pixar movies"),
    ("Najlepsze animacje Disneya", "Best Disney animated movies"),
    ("Najlepsze filmy Studia Ghibli i anime", "Best Studio Ghibli and anime movies"),
]
_HORROR = [
    ("Najlepsze horrory", "Best horror movies"),
    ("Najlepsze horrory 2020-2026", "Best horror movies 2020-2026"),
    ("Najlepsze horrory 2010-2019", "Best horror movies 2010-2019"),
    ("Najlepsze klasyczne horrory lat 70. i 80.", "Best classic horror movies of the 70s and 80s"),
    ("Najlepsze slashery", "Best slasher movies"),
]
_GENRES = [
    ("Najlepsze filmy science fiction", "Best sci-fi movies"),
    ("Najlepsze komedie", "Best comedies"),
    ("Najlepsze komedie romantyczne", "Best romantic comedies"),
    ("Najlepsze thrillery", "Best thrillers"),
    ("Najlepsze filmy wojenne", "Best war movies"),
    ("Najlepsze westerny", "Best westerns"),
    ("Najlepsze filmy kryminalne i gangsterskie", "Best crime and gangster movies"),
    ("Najlepsze filmy fantasy", "Best fantasy movies"),
    ("Najlepsze musicale", "Best musicals"),
    ("Najlepsze filmy superbohaterskie", "Best superhero movies"),
    ("Najlepsze filmy akcji", "Best action movies"),
    ("Najlepsze dramaty", "Best dramas"),
    ("Najlepsze filmy o napadach", "Best heist movies"),
    ("Najlepsze filmy sportowe", "Best sports movies"),
]
# (polski dopełniacz/narzędnik w gotowym zdaniu, angielskie nazwisko)
_ACTORS = [
    ("Najlepsze filmy z Bradem Pittem", "Best Brad Pitt movies"),
    ("Najlepsze filmy z Tomem Hanksem", "Best Tom Hanks movies"),
    ("Najlepsze filmy z Leonardo DiCaprio", "Best Leonardo DiCaprio movies"),
    ("Najlepsze filmy z Tomem Cruise'em", "Best Tom Cruise movies"),
    ("Najlepsze filmy z Johnnym Deppem", "Best Johnny Depp movies"),
    ("Najlepsze filmy z Robertem De Niro", "Best Robert De Niro movies"),
    ("Najlepsze filmy z Alem Pacino", "Best Al Pacino movies"),
    ("Najlepsze filmy z Meryl Streep", "Best Meryl Streep movies"),
    ("Najlepsze filmy z Keanu Reevesem", "Best Keanu Reeves movies"),
    ("Najlepsze filmy z Willem Smithem", "Best Will Smith movies"),
    ("Najlepsze filmy z Morganem Freemanem", "Best Morgan Freeman movies"),
    ("Najlepsze filmy z Denzelem Washingtonem", "Best Denzel Washington movies"),
    ("Najlepsze filmy z Jackiem Nicholsonem", "Best Jack Nicholson movies"),
    ("Najlepsze filmy z Harrisonem Fordem", "Best Harrison Ford movies"),
    ("Najlepsze filmy z Ryanem Goslingiem", "Best Ryan Gosling movies"),
    ("Najlepsze filmy z Margot Robbie", "Best Margot Robbie movies"),
]
_DIRECTORS = [
    ("Najlepsze filmy Christophera Nolana", "Best Christopher Nolan movies"),
    ("Najlepsze filmy Quentina Tarantino", "Best Quentin Tarantino movies"),
    ("Najlepsze filmy Stevena Spielberga", "Best Steven Spielberg movies"),
    ("Najlepsze filmy Martina Scorsesego", "Best Martin Scorsese movies"),
    ("Najlepsze filmy Stanleya Kubricka", "Best Stanley Kubrick movies"),
    ("Najlepsze filmy Davida Finchera", "Best David Fincher movies"),
    ("Najlepsze filmy Denisa Villeneuve'a", "Best Denis Villeneuve movies"),
    ("Najlepsze filmy Alfreda Hitchcocka", "Best Alfred Hitchcock movies"),
]
_MISC = [
    ("Najlepsze polskie filmy", "Best Polish movies"),
    ("Najlepsze filmy na podstawie książek", "Best movies based on books"),
    ("Najlepsze filmy na faktach", "Best movies based on true stories"),
    ("Najlepsze filmy z zaskakującym zakończeniem", "Best movies with a twist ending"),
    ("Najlepsze filmy, których akcja dzieje się w kosmosie", "Best movies set in space"),
    ("Najlepsze filmy na święta", "Best Christmas movies"),
    ("Najlepsze filmy krótsze niż 90 minut", "Best movies shorter than 90 minutes"),
    ("Najlepsze sequele, które biją pierwszą część", "Best sequels that beat the original"),
    ("Najlepsze filmy na wieczór ze znajomymi", "Best movies for a night in with friends"),
]


def build():
    out = []

    def add(cat, key, pl, en):
        out.append({"id": f"{cat}-{key}", "cat": cat, "pl": pl, "en": en})

    for y in _YEARS:
        add("year", y, f"Najlepsze filmy {y} roku", f"Best movies of {y}")
    for pl, en in _DECADES:
        add("decade", en.lower(), f"Najlepsze filmy lat {pl}" if pl.endswith(".") else f"Najlepsze filmy z lat {pl}",
            f"Best movies of the {en}")
    for i, (pl, en) in enumerate(_RANGES, 1):
        add("range", i, f"Najlepsze filmy {pl}", f"Best movies of {en}")
    for cat, rows in (("animated", _ANIMATED), ("horror", _HORROR), ("genre", _GENRES), ("actor", _ACTORS),
                      ("director", _DIRECTORS), ("misc", _MISC)):
        for i, (pl, en) in enumerate(rows, 1):
            add(cat, i, pl, en)
    return out


TASKS = build()
BY_ID = {t["id"]: t for t in TASKS}


def js_source():
    return ("/** Wygenerowane przez topmaker_tasks.py --write. Nie edytuj ręcznie. */\n"
            "export const TOPMAKER_TASKS = " + json.dumps(TASKS, ensure_ascii=False, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    if "--write" in sys.argv:
        JS_PATH.write_text(js_source(), encoding="utf-8")
        print("zapisano", JS_PATH, len(TASKS), "zadań")
    else:
        print(len(TASKS), "zadań")
        for t in TASKS:
            print(t["id"], "|", t["pl"], "|", t["en"])
