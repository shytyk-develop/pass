"""Whether the site is found by its name.

Google says so, if it was asked. The agent that does the research has a search of its own, which may know nothing of a site
that Google shows first: so what it says about the name counts only as long as nobody has asked Google. What it has written
in its summary is taken for wrong only if the sentence says the opposite in plain words. One that Pass is not sure about stays:
what Google shows stands next to it.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, NamedTuple

from app.geo.claims import NO, SENTENCE, plain

GOOGLE = "google"


class InGoogle(NamedTuple):
    found: bool
    certain: bool  # not if a result had no address, or if it was another country’s Google
    note: str  # without a full stop
    url: str | None

    @property
    def shown(self) -> dict[str, Any]:
        """In the place of what the agent has said."""
        return {"status": "found" if self.found else "not_found", "note": self.note, "url": self.url, "source": GOOGLE}


def in_google(google: dict[str, Any] | None, who: dict[str, Any]) -> InGoogle | None:
    """`google`: as it is shown. `who`: the customers that it is about, by `country` and `language`. None: nobody has asked for the name."""
    if google is None or any(google[key] != who[key] for key in ("country", "language")):
        return None
    search = next((s for s in google["searches"] if s["by_name"] and s["state"] != "failed"), None)
    if search is None:
        return None
    query, looked, hidden, place = f"“{search['query']}”", search["looked"] or 0, search["hidden"] or 0, search["place"]
    if place:
        note = f"Google shows the site at place {place['position']} for {query}"
    elif looked:
        note = f"The site is not among the first {looked} results of Google for {query}"
        note += f". {hidden} more had no address, and one of them could be the site" if hidden else ""
    elif hidden:
        note = f"Google’s results for {query} came without addresses, so the site could be among them"
    else:
        note = f"Google has no results for {query}"
    if search["approximate"]:
        note += ". This is approximate: Olostep could not search from the country of the customers"
    return InGoogle(bool(place), bool(place) or not (hidden or search["approximate"]), note, place and place["url"])


# --- What the agent has written -----------------------------------------------------------


class _Words(NamedTuple):
    """In one of the languages that a report can be written in."""

    name: str  # the name as a thing: “names no price” is not about it
    found: str
    never: str  # after a verb: “verschijnt niet”
    others: str
    site: str
    but: str  # what comes after it is another statement
    aside: str  # then the sentence is about something else, or not certain itself
    search: str  # it is about a search, and not about where the name is written


_WORDS = {
    "en": _Words(
        r"(?:the|its|this|by|for|your|his|her|their|site[’']?s)\W+(?:(?:own|exact|full|brand|company|business|site[’']?s)\W+)?name",
        r"found|finds?|finding|appears?|appeared|comes? up|came up|shows? up|showed up|shows?|showed|turns? up|turned up|returns?|returned|leads?|led|brings?|brought|results?",
        r"nothing|nowhere", r"others?|somebody else|someone else|different|unrelated|namesakes?", r"site|website|homepage|pages?", r"but|though|although|while|whereas|yet|however",
        r"questions?|quer(?:y|ies)|competitors?|rivals?|except|besides|apart|unless|hard|hardly|difficult|rarely|may|might|could|should|would|if|whether|titles?|headings?|h1|meta|descriptions?|schema|json|structured|footers?|headers?|logo|menu",
        r"search\w*|google|looking|look(?:ed|s)?|typed|typing|ranks?|ranked|(?:by|for|under) (?:the|its|their|his|her|your) (?:own |exact |full |brand |company |business )?name",
    ),
    "nl": _Words(
        r"(?:bedrijfs|merk|site|eigen)?naam", r"vindt|vinden|gevonden|vindbaar|verschijn\w*|verscheen|verschenen|resulta\w+|levert|leverde|leidt|leidde|toont|toonde",
        r"niet|niets|nergens|nooit", r"ander\w*|naamgeno\w+", r"site|website|pagina\w*", r"maar|hoewel|terwijl|echter",
        r"vraag|vragen|zoekopdrachten|concurrent\w*|behalve|tenzij|moeilijk|nauwelijks|kan|kunnen|zou|zouden|moet|als|titels?|kop|koppen|h1|meta|json|voettekst|logo|menu",
        r"zoek\w*|gezocht|google|op (?:de |zijn |haar |hun |eigen )*(?:bedrijfs|merk)?naam",
    ),
    "de": _Words(
        r"(?:firmen|marken|eigen)?namens?", r"find\w+|gefunden|fand\w*|auffindbar|erschein\w*|erschien\w*|ergebnis\w*|ergab\w*|führt\w*|liefert\w*|zeigt\w*",
        r"nicht|nichts|nirgend\w*|nie", r"ander\w*|fremd\w*|namensvetter\w*", r"site|seiten?|website|webseiten?|homepage", r"aber|obwohl|während|jedoch|doch",
        r"fragen?|suchanfragen|wettbewerb\w*|konkurren\w*|außer|ausser|schwer|kaum|kann|können|könnte\w*|sollte\w*|würde\w*|wenn|falls|ob|titel\w*|überschrift\w*|h1|meta|json|fußzeile|logo|menü",
        r"such\w*|gesucht|google|(?:nach|unter|über|mit) (?:dem |seinem |ihrem |eigenen )*(?:firmen|marken)?namen",
    ),
    "fr": _Words(
        r"nom", r"trouv\w+|appara\w+|résultats?|mène\w*|renvo\w+|remont\w+|affich\w+", r"pas|rien|jamais|nulle part", r"autres?|homonymes?", r"site|pages?", r"mais|tandis que|alors que|cependant",
        r"questions?|requêtes|concurrent\w*|sauf|excepté|hormis|difficile\w*|peut|peuvent|pourrait|devrait|si|titres?|h1|meta|json|pied|logo|menu",
        r"cherch\w*|recherch\w*|google|(?:par|sous|avec) (?:son |le |leur |propre )*nom",
    ),
    "es": _Words(
        r"nombre", r"encuentr\w+|encontr\w+|aparec\w+|resultados?|lleva\w*|muestra\w*|devuelv\w+|devolv\w+", r"nada|nunca", r"otr[oa]s?|homónim\w*", r"sitio|web|páginas?", r"pero|aunque|mientras|sino",
        r"preguntas?|consultas|competidor\w*|salvo|excepto|difícil\w*|puede\w*|podría\w*|debería\w*|si|títulos?|encabezados?|h1|meta|json|logo|menú",
        r"busc\w*|búsqued\w*|google|(?:por|con|bajo) (?:su |el |propio )*nombre",
    ),
    "it": _Words(
        r"nome", r"trov\w+|appar\w+|compar\w+|risultat\w+|porta|mostra\w*|restitu\w+", r"niente|nulla|mai", r"altr[oiae]|omonim\w*", r"sito|pagin[ae]", r"ma|anche se|mentre|però",
        r"domand\w+|ricerche|concorrent\w*|tranne|eccetto|salvo|difficil\w*|può|possono|potrebbe\w*|dovrebbe\w*|se|titol\w*|intestazion\w*|h1|meta|json|logo|menu",
        r"cerc\w*|ricerc\w*|google|(?:per|con|col|sotto) (?:il |suo |proprio )*nome",
    ),
    "pt": _Words(
        r"nome", r"encontr\w+|aparec\w+|resultados?|leva\w*|mostra\w*|devolv\w+", r"nada|nunca", r"outr[oa]s?|hom[óô]nim\w*", r"site|páginas?", r"mas|embora|enquanto|porém",
        r"perguntas?|consultas|concorrent\w*|exceto|salvo|difícil\w*|pode\w*|deveria\w*|se|títulos?|cabeçalhos?|h1|meta|json|logo|menu",
        r"busc\w*|pesquis\w*|procur\w*|google|(?:pelo|por|com o|sob o) (?:seu |próprio )*nome",
    ),
    "pl": _Words(
        r"nazw(?:a|ę|y|ie|ą)|nazwisk\w*", r"znalaz\w*|znajd\w*|znalez\w*|pojawi\w*|wynik\w*|prowadzi\w*|pokaz\w*|zwraca\w*", r"nic|nigdzie|nigdy", r"inn\w*|cudz\w*|imiennik\w*", r"stron\w*|witryn\w*|serwis\w*",
        r"ale|choć|chociaż|natomiast|lecz", r"pyta\w*|zapyta\w*|konkuren\w*|oprócz|poza|trudn\w*|może|mogą|mógłby|powin\w*|jeśli|czy|tytu\w*|nagłów\w*|h1|meta|json|logo|menu",
        r"szuka\w*|wyszuk\w*|wpis\w*|google|(?:po|pod) (?:swojej |swoją |własnej |własną )*nazw\w+",
    ),
    "uk": _Words(
        r"ім[’'ʼ]?я\w*|імен\w*|назв(?:а|у|и|і|ою)", r"знайш\w*|знаход\w*|знайд\w*|з[’'ʼ]?явля\w*|результат\w*|показ\w*|веде|вед[уе]ть", r"нічого|ніде|ніколи", r"інш\w*|чуж\w*|тезк\w*", r"сайт\w*|сторінк\w*",
        r"але|хоча|проте|однак|тоді як", r"питан\w*|запитан\w*|конкурент\w*|крім|окрім|важко|може|можуть|міг|мав би|якщо|чи|заголов\w*|h1|meta|json|логотип\w*|меню",
        r"пошук\w*|шука\w*|google|(?:за|під) (?:своєю |власною |своїм |власним )*(?:назвою|ім[’'ʼ]?ям|іменем)|на (?:своє |власне )*ім[’'ʼ]?я",
    ),
    "ru": _Words(
        r"имя|имени|именем|названи\w+", r"найд\w*|наш[её]л\w*|нашл\w*|наход\w*|появля\w*|появи\w*|результат\w*|показ\w*|выда\w*|вед[её]т|ведут", r"ничего|нигде|никогда", r"друг\w*|чуж\w*|т[её]з\w*|однофамил\w*",
        r"сайт\w*|страниц\w*", r"но|хотя|однако|тогда как|зато", r"вопрос\w*|конкурент\w*|кроме|трудно|сложно|может|могут|мог|должен|если|ли|заголов\w*|h1|meta|json|логотип\w*|меню",
        r"поиск\w*|ищ\w*|искать|google|гугл\w*|(?:по|под) (?:своему |своим |собственному |собственным )*(?:имени|именем|названи\w+)|на (?:своё |свое )?имя",
    ),
}  # fmt: skip
_FEW, _TWO = r"(?:\W+\w+){0,4}?\W+", r"(?:\W+\w+){0,2}?\W+"


def _in_one(sentence: str, words: _Words, no: str, rivals: set[str]) -> bool | None:
    """Whether the sentence says that the site is found by its name. None: it does not say, or not so that it is certain."""

    def has(pattern: str, text: str) -> re.Match[str] | None:
        return re.search(rf"\b(?:{pattern})\b", text, re.I)

    parts = [part for part in re.split(rf"[,;:()–—]|\b(?:{words.but})\b", sentence, flags=re.I) if part.strip()]
    said = set()
    for part, after in zip(parts, [*parts[1:], ""], strict=True):
        if not has(words.name, part) or not has(words.found, part):
            continue
        if not has(words.search, part) or has(rf"(?:{words.found})\W+(?:{words.name})", part):
            return None  # “the name does not appear in the title”, “shows its name”
        if has(words.aside, part) or any(f" {rival} " in f" {plain(part)} " for rival in rivals):
            return None
        # “The site’s name” is the name, and not the site.
        others, site = has(words.others, part), has(words.site, re.sub(rf"\b(?:{words.name})\b", " ", part, flags=re.I))
        no_site = re.search(rf"\b(?:{words.found})\b{_FEW}(?:{no})\b(?P<gap>{_TWO})(?:{words.site})\b", part, re.I)
        if (
            re.search(rf"\b(?:{no})\b{_FEW}(?:{words.found})\b", part, re.I)  # is not found
            or re.search(rf"\b(?:{words.found})\b{_TWO}(?:{words.never})\b", part, re.I)  # verschijnt niet
            or re.search(rf"\b(?:{words.found})\b.*\b(?:{words.never})\W*$", part, re.I)  # erscheint bei der Suche nach dem Namen nicht
            or (others and not site and re.search(rf"\b(?:{words.found})\b{_FEW}(?:{words.others})\b", part, re.I))  # found other people
            or (no_site and not has(words.others, no_site["gap"]))  # found no page of this site
            or re.match(rf"\W*(?:\w+\W+)?(?:{no})\b{_TWO}(?:{words.site})\b", after, re.I)  # …, not this site
        ):
            said.add(False)
        elif site and not others and not has(no, part):
            said.add(True)
        else:
            return None
    return said.pop() if len(said) == 1 else None


def says_found(sentence: str, language: str, rivals: Iterable[str] = ()) -> bool | None:
    """`rivals`: names of others. A sentence with one of them is not about the name of this site."""
    sentence, names = re.sub(r"n[’']t\b", " not", sentence), {name for rival in rivals if (name := plain(rival))}
    for code in dict.fromkeys((language, "en")):
        if code in _WORDS and (said := _in_one(sentence, _WORDS[code], NO[code], names)) is not None:
            return said
    return None


def honest(text: str, known: InGoogle | None, language: str, rivals: Iterable[str] = ()) -> str:
    """Without the sentences that say the opposite of what Google shows."""
    if known is None or not known.certain:
        return text
    rivals = list(rivals)
    return " ".join(s for s in SENTENCE.split(text) if s and says_found(s, language, rivals) is not (not known.found))
