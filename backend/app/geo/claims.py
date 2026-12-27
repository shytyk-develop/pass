"""What the live site says in all of its text, and whether an agent is right that something is missing there.

An agent gets only so much of each page, and the one that reads the code sees no page at all. So both may say that the
site names no town when it does. Pass has the whole text and looks: what is wrong is not shown. A sentence is taken for
such a claim by its words, in the languages that a report can be written in. What Pass can't tell stays as it was said.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any
from urllib.parse import urlsplit

from app.geo.addresses import LEGAL

# The languages of a report: the code → the name that the agents are told.
REPORT_LANGUAGES = {
    "en": "English", "nl": "Dutch", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian",
    "pt": "Portuguese", "pl": "Polish", "uk": "Ukrainian", "ru": "Russian",
}  # fmt: skip

_NO = {
    "en": r"no|not|never|none|nowhere|without|lacks?|missing|nor|neither|omits?",
    "nl": r"geen|niet|nooit|nergens|zonder|ontbre\w+|mist",
    "de": r"kein\w*|nicht|nie|nirgend\w*|ohne|fehl\w+|weder",
    "fr": r"aucun\w*|pas|jamais|sans|nulle|manqu\w+|ni",
    "es": r"ning\w+|no|nunca|sin|falta\w*|ni",
    "it": r"nessun\w*|non|mai|senza|manca\w*|né",
    "pt": r"nenhum\w*|não|nunca|sem|falta\w*|nem",
    "pl": r"nie|żadn\w*|brak\w*|bez|nigdzie|ani",
    "uk": r"не|немає|жодн\w*|без|ніде|бракує|відсутн\w*|ні",
    "ru": r"не|нет|ни|никак\w*|без|нигде|отсутств\w*",
}
_TOWN = {
    "en": r"town\w*|city|cities|region\w*|province\w*|municipalit\w*|area",
    "nl": r"stad\w*|steden|plaatsnaam|plaats|plaatsen|regio\w*|provincie\w*",
    "de": r"stadt\w*|städte\w*|ort|orte|ortsname\w*|region\w*",
    "fr": r"villes?|régions?|commune\w*",
    "es": r"ciudad\w*|regi[oó]n\w*|localidad\w*",
    "it": r"città|region\w*|località",
    "pt": r"cidades?|região|regiões|localidade\w*",
    "pl": r"miast\w*|miejscowo\w*|region\w*",
    "uk": r"міст\w*|регіон\w*|област\w*",
    "ru": r"город\w*|регион\w*|област\w*",
}
_PRICE = {
    "en": r"prices?|pricing", "nl": r"prijs|prijzen|prijs\w*|tarie\w*", "de": r"preis\w*", "fr": r"prix|tarifs?",
    "es": r"precios?", "it": r"prezz\w*", "pt": r"preços?", "pl": r"cen|cena|ceny|cenę|cennik\w*",
    "uk": r"цін\w*", "ru": r"цен|цена|цены|цену|ценник\w*",
}  # fmt: skip
_NAMES = {
    "en": r"nam(?:e|es|ed|ing)|mention\w*|says?|said|states?|stated|tells?|given|gives?|shown|shows?",
    "nl": r"noem\w*|genoemd\w*|vermeld\w*|zegt|staat|geeft",
    "de": r"nenn\w*|genannt\w*|erwähn\w*|sagt|steht|angegeben",
    "fr": r"nomm\w*|mentionn\w*|dit|indiqu\w*|donn\w*",
    "es": r"nombr\w*|mencion\w*|dice|indic\w*",
    "it": r"nomin\w*|menzion\w*|dice|indic\w*",
    "pt": r"mencion\w*|nome\w*|diz|indic\w*",
    "pl": r"wymieni\w*|podaj\w*|podan\w*|wspomin\w*|wspomn\w*",
    "uk": r"назива\w*|назван\w*|згад\w*|вказ\w*|каже",
    "ru": r"назыв\w*|назван\w*|упомин\w*|упомян\w*|указ\w*|говор\w*",
}
# “No price for a lunch” may be true next to the price of a coffee. This is about the whole site.
_ALL_OF_IT = (
    r"site|website|anywhere|nowhere|page|pages|pagina\w*|nergens|seiten?|nirgend\w*|nulle|página\w*|sitio|sito|pagine"
    r"|stron\w*|nigdzie|сайт\w*|сторін\w*|ніде|страниц\w*|нигде"
)
# The work of the agent is nobody's business, and least of all the owner's.
INSIDE = re.compile(
    r"research note|\bnote (?:was|is|were) |attached|\bJSON\b|\bschema\b|\bprompt\b|\bthe task\b|\bno research\b"
    r"|without (?:the |any )?research\b"
    r"|onderzoeksnotitie|geen onderzoek|recherchenotiz|keine recherche"
    r"|note de recherche|nota de investigaci|nota di ricerca|nota de pesquisa"
    r"|notatk\w+ z bada|нотатк\w+ (?:до )?дослідж"
    r"|дослідженн\w+ не (?:було )?дода|заметк\w+ (?:об? )?исследован|исследовани\w+ не (?:было )?прилож",
    re.I,
)

_MONEY = r"(?:€|£|\$|₽|₴|zł|CHF|EUR|USD|GBP|PLN|руб|грн)"
_AMOUNT = r"\d[\d.,\u00a0 ]{0,12}"
PRICE = re.compile(rf"{_MONEY}\s?{_AMOUNT}|{_AMOUNT}\s?{_MONEY}(?!\w)", re.I)
MILLIONS = re.compile(r"^\s?(?:k|m|mln|bn|million\w*|billion\w*|miljoen|miljard|mio|mrd|млн|млрд|тыс)\b", re.I)

_SIDE = re.compile(
    r"^(?:zuid|noord|oost|west|midden|south|southern|north|northern|east|eastern|western|central|süd|nord|ost|mittel|greater)[\s-]+", re.I
)
# “companies in East Flanders”: a name with a capital after a word like “in”.
_NAME = r"[^\W\d_a-zß-öø-ÿа-яіїєґё][\w’'-]*"
_NEXT = r"(?:\s*[,(/]\s*(?:(?:and|or|en|of|und|et|y|e|i|и|та)\s+)?|\s+(?:and|or|en|of|und|et|y|e|i|и|та)\s+)"
_IN = re.compile(
    rf"\b(?:in|around|near|across|bij|rond|rondom|um|bei|à|en|près de|em|w|в|у|около|біля)\s+"
    rf"({_NAME}(?:\s+{_NAME}){{0,2}}(?:{_NEXT}{_NAME}(?:\s+{_NAME}){{0,2}})*)"
)
_NO_SPACES = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\u0e00-\u0e7f]")
SENTENCE = re.compile(r"(?<=[.!?…])\s+")


def plain(text: str) -> str:
    """Words only, in small letters and without accents: “Oost-Vlaanderen” is “oost vlaanderen”."""
    bare = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", bare).split())


def names_in(market: str) -> list[str]:
    """Places that the owner has named: “companies in East Flanders (Ghent, Aalst and nearby)”."""
    return [name for found in _IN.finditer(market) for name in re.split(_NEXT, found[1])]


class Live:
    """All that could be read of the live site. `places`: names of towns and regions that would matter there."""

    def __init__(self, texts: Sequence[dict[str, str]], places: Iterable[str] = ()) -> None:
        self.texts = list(texts)
        self._plain = [f" {plain(page['text'])} " for page in self.texts]
        found: dict[str, str] = {}
        for name in places:
            for one in (name, _SIDE.sub("", name.strip())):  # who names Flanders has said where they are
                if len(one) >= 3 and self.has(one):
                    found.setdefault(plain(one), one)
                    break
        self.places = list(found.values())[:10]
        self.prices = self._prices()

    def has(self, phrase: str) -> bool:
        words = plain(phrase)
        if not words:
            return False
        if _NO_SPACES.search(words):
            return any(words.replace(" ", "") in page.replace(" ", "") for page in self._plain)
        # A plural is the same word, but “art” is not “article”.
        end = r"\w{0,2} " if len(words) >= 5 else " "
        return any(re.search(f" {re.escape(words)}{end}", page) for page in self._plain)

    def _prices(self) -> list[dict[str, str]]:
        found = []
        for page in self.texts:
            if LEGAL.search(urlsplit(page["url"]).path):
                continue  # a fine is no price
            for line in page["text"].split("\n"):
                match = PRICE.search(line)
                if match and not MILLIONS.match(line[match.end() :]):
                    found.append({"url": page["url"], "quote": line[max(0, match.start() - 60) : match.end() + 40].strip()})
                    if len(found) == 5:
                        return found
        return found

    @property
    def facts(self) -> dict[str, Any]:
        """For the agents, so that they don't miss it in the first place."""
        where = []
        for name in self.places:
            line = next((ln for page in self.texts for ln in page["text"].split("\n") if plain(name) in plain(ln)), "")
            at = max(0, line.casefold().find(name.casefold()))
            where.append({"name": name, "quote": line[max(0, at - 60) : at + 80].strip()})
        return {"names_these_places": where, "names_these_prices": self.prices}

    # --- What an agent has said ---------------------------------------------------------------

    def _denies(self, sentence: str, what: str, no: str, names: str, near: bool = True) -> bool:
        """“names no X”, “does not mention any X”, “X is not mentioned”."""
        some, few = r"(?:\W+\w+){0,2}?\W+", r"(?:\W+\w+){0,4}?\W+"
        ways = [rf"\b(?:{no})\b{few}(?:{names})\b.{{0,100}}?\b(?:{what})\b", rf"\b(?:{what})\b{few}(?:{no})\b{few}(?:{names})\b"]
        if near:
            ways.append(rf"\b(?:{no})\b{some}(?:{what})\b")
        return any(re.search(way, sentence, re.I) for way in ways)

    def wrong(self, sentence: str, language: str) -> bool:
        """It says that the site names no place or no price, and the site does."""
        said = re.sub(r"n[’']t\b", " not", sentence)
        for code in dict.fromkeys((language, "en")):
            if code not in _NO:
                continue
            no, names = _NO[code], _NAMES[code]
            if self.places:
                # “Place” has other meanings, so only where something is named.
                if code == "en" and re.search(rf"\b(?:{names})\W+(?:{no})\W+(?:\w+\W+)?(?:places?|locations?)\b", said, re.I):
                    return True
                if self._denies(said, _TOWN[code], no, names):
                    return True
                if self._denies(said, "|".join(map(re.escape, self.places)), no, names, near=False):
                    return True
            if self.prices and re.search(rf"\b(?:{_ALL_OF_IT})\b", said, re.I) and self._denies(said, _PRICE[code], no, names):
                return True
        return False

    def honest(self, text: str | None, language: str) -> str:
        """Without the sentences that are wrong, and without those about the work itself."""
        kept = [s for s in SENTENCE.split(text or "") if s and not INSIDE.search(s) and not self.wrong(s, language)]
        return " ".join(kept)

    def holds(self, finding: dict[str, Any], language: str) -> dict[str, Any] | None:
        """The finding without what is wrong in it. None: nothing is left of it."""
        if self.wrong(finding["title"], language):
            return None
        why = self.honest(finding["why"], language)
        return {**finding, "why": why} if why else None

    def understood(self, said: dict[str, Any]) -> dict[str, Any]:
        """What the agent has not found, and Pass has."""
        where = said["where"] or ", ".join(self.places) or None
        price = said["price"] or (self.prices[0]["quote"] if self.prices else None)
        return {**said, "where": where, "price": price}
