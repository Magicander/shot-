// Komunikaty błędów po angielsku (klucze jak w app.py EN_ERRORS)
const EN = {
  "Nie ma takiej strony": "Page not found",
  "Nie ma takiego pakietu": "No such pack",
  "Ten pakiet nie ma jeszcze gotowych filmów": "This pack has no ready movies yet",
  "Nie ma takiego adresu": "No such address",
  "Nie ma pokoju o tym kodzie": "No room with this code",
  "Pokój jest pełny": "The room is full",
  "Nie jesteś w tym pokoju": "You are not in this room",
  "Tylko gospodarz może to zrobić": "Only the host can do that",
  "Złe hasło": "Wrong password",
  "Zaloguj się": "Please log in",
  "Panel admina w chmurze jest wyłączony (brak sekretu ADMIN_PASSWORD)": "The cloud admin is disabled (no ADMIN_PASSWORD secret)",
  "Za duże żądanie": "Request too large",
  "Zły format danych": "Bad data format",
  "Wybierz przynajmniej jeden pakiet": "Pick at least one pack",
  "Nie udało się dobrać pary aktorów": "Could not pick an actor pair",
  "Bomba potrzebuje co najmniej 3 graczy": "Bomb needs at least 3 players",
  "Nie udało się dobrać pary aktorów w Filmrun": "Filmrun needs a TMDB key, or local actors who already have a photo and a Filmweb/IMDb profile",
  "Za mało filmów w wybranych pakietach": "Not enough movies in the selected packs",
};
export const errText = (key, lang) => (lang === "en" ? EN[key] || key : key);
