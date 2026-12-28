"""Whether the site is found by its name: Google knows it better than the agent that did the research."""
import pytest
from sqlalchemy import select

from app.geo.by_name import honest, in_google, says_found
from app.models import GeoReport
from tests.audit_github import GOOGLE, RESEARCH, REVIEW
from tests.test_answers import audit, clock, googled, keyed, search  # noqa: F401
from tests.test_audits import at_once, begin, github, press, ready, report  # noqa: F401
from tests.test_geo import geo, waits, web  # noqa: F401
from tests.test_restore import site  # noqa: F401
from tests.test_sites import two_people  # noqa: F401

pytestmark = pytest.mark.anyio

NL = {"country": "NL", "language": "en"}
FIRST = {"position": 1, "url": "https://cafe.example.dev/"}

# --- What a sentence says -----------------------------------------------------------------

NOT_FOUND = [
    ("A search for the name and address found other people's profiles, not this site.", "en"),
    ("The site is not found by its name.", "en"),
    ("A search for the name shows no page of the site.", "en"),
    ("The site doesn’t come up for its own name.", "en"),
    ("Searching the site’s name brought up profiles of people, but not this site.", "en"),
    ("De site verschijnt niet bij het zoeken op naam.", "nl"),
    ("Een zoekopdracht op naam vindt andere mensen.", "nl"),
    ("Die Seite erscheint bei der Suche nach dem Namen nicht.", "de"),
    ("Eine Suche nach dem Namen fand andere Personen, nicht diese Website.", "de"),
    ("Le site n’apparaît pas quand on cherche son nom.", "fr"),
    ("Una búsqueda por el nombre encontró perfiles de otras personas, no este sitio.", "es"),
    ("Il sito non compare cercando il nome.", "it"),
    ("O site não aparece na busca pelo nome.", "pt"),
    ("Strona nie pojawia się po wpisaniu nazwy.", "pl"),
    ("За назвою сайт не знайдено.", "uk"),
    ("По имени сайт не находится.", "ru"),
    ("Поиск по имени нашёл чужие профили, а не этот сайт.", "ru"),
    ("Even a search for its exact name did not return this site.", "en"),
    ("Searches for the name returned nothing from this site.", "en"),
    ("Google shows nothing of this site for its name.", "en"),
    ("Unter seinem Namen ist die Website nicht auffindbar.", "de"),
    ("Une recherche sur le nom ne trouve pas ce site.", "fr"),
    ("El sitio no aparece al buscar su nombre.", "es"),
    ("Una ricerca del nome ha trovato altre persone.", "it"),
    ("Uma pesquisa pelo nome não encontrou o site.", "pt"),
    ("Wyszukiwanie nazwy nie zwraca tej strony.", "pl"),
    ("Пошук за назвою показує інші компанії.", "uk"),
    ("При поиске по названию сайт не появляется.", "ru"),
    ("Поиск по названию ничего не нашёл.", "ru"),
]
FOUND = [
    ("The site is the first result for its name.", "en"),
    ("A search for the name finds the site first, but the site names no price.", "en"),
    ("Een zoekopdracht op naam vindt de site meteen.", "nl"),
    ("По имени сайт находится первым.", "ru"),
    ("Bei der Suche nach dem Namen erscheint die Website zuerst.", "de"),
    ("Searching for the name brings up the site at once.", "en"),
    ("La recherche du nom trouve le site en premier.", "fr"),
]
# About something else, or Pass is not sure: then the sentence stays.
UNSURE = [
    ("Looking for the name, we found only namesakes.", "en"),
    ("Wie op de naam zoekt, vindt de site niet.", "nl"),
    ("Buscando el nombre, el sitio aparece primero.", "es"),
    ("The site is not among the first Google results for any of the 8 questions.", "en"),
    ("The site names no town.", "en"),
    ("The site does not name a price, and the search found no competitors.", "en"),
    ("The site does not come up for any of 8 questions, though its name leads straight to it.", "en"),
    ("The site does not come up for any question without its name.", "en"),
    ("The name belongs to other people too.", "en"),
    ("A search for the name of Pushing Bikes found no prices.", "en"),
    ("The site should be found by its name.", "en"),
    ("A search for the name finds the site and other people’s profiles.", "en"),
    ("Search results show mostly job boards.", "en"),
    ("The site is hard to find by its name.", "en"),
    ("По вопросам клиентов сайт не найден.", "ru"),
    ("De plaatsnaam staat niet in de resultaten.", "nl"),
    ("The company name does not appear in the page title.", "en"),
    ("The name of the owner does not appear on the site.", "en"),
    ("The site does not show its name in the search results.", "en"),
    ("The business name is not found in the structured data.", "en"),
    ("No page of the site shows the name of the founder.", "en"),
    ("Searches for lunch show other cafés, and the site has no page about it.", "en"),
    ("The site is not in the results, and its name is easy to mistake for a town.", "en"),
    ("Other sites come up for the name of the street.", "en"),
    ("De naam staat niet in de titel van de site.", "nl"),
    ("Der Name erscheint nicht im Titel der Seite.", "de"),
    ("Le nom n’apparaît pas dans le titre de la page.", "fr"),
    ("El nombre no aparece en el título.", "es"),
    ("Il nome non compare nel titolo della pagina.", "it"),
    ("O nome não aparece no título da página.", "pt"),
    ("Nazwa nie pojawia się w tytule strony.", "pl"),
    ("Назва не з’являється в заголовку сторінки.", "uk"),
    ("Название не появляется в заголовке страницы.", "ru"),
    ("Имя владельца на сайте не найти.", "ru"),
    ("В поиске по услугам сайт не появляется, а имя мастера указано только в подвале.", "ru"),
    ("Nobody who searches for a repair finds the site, because its name says nothing about bikes.", "en"),
    ("Searches that name the town find other shops.", "en"),
    ("Kunden, die nach Preisen suchen, finden die Seite nicht.", "de"),
]


@pytest.mark.parametrize("sentences, said", [(NOT_FOUND, False), (FOUND, True), (UNSURE, None)])
def test_what_a_sentence_says_about_the_name(sentences, said):
    assert {s: says_found(s, language, ["Pushing Bikes"]) for s, language in sentences} == {s: said for s, _ in sentences}


def shown(**changes) -> dict:
    """What Google has shown for the name."""
    one = {"query": "Cafe", "by_name": True, "state": "found", "looked": 9, "hidden": 0, "approximate": False, "place": None}
    return {**NL, "searches": [{**one, "by_name": False, "place": FIRST}, one | changes]}


@pytest.mark.parametrize("found, left", [
    ({"place": FIRST}, "The offer is clear. The site is the first result for its name."),
    ({}, "The offer is clear. A search for the name finds no page of the site."),
    # One of those without an address could be the site, and another country’s Google proves nothing.
    ({"hidden": 2}, None), ({"approximate": True}, None),
    # Google was not asked, or it was for other customers.
    ({"state": "failed"}, None), ({"by_name": False}, None),
])  # fmt: skip
def test_only_what_is_wrong_goes(found, left):
    text = "The offer is clear. A search for the name finds no page of the site. The site is the first result for its name."
    assert honest(text, in_google(shown(**found), NL), "en") == (left or text)


def test_other_customers():
    assert in_google(shown(place=FIRST), NL | {"country": "BE"}) is None and in_google(None, NL) is None


@pytest.mark.parametrize("found, status, note", [
    ({"place": FIRST}, "found", "Google shows the site at place 1 for “Cafe”"),
    ({}, "not_found", "The site is not among the first 9 results of Google for “Cafe”"),
    ({"hidden": 2}, "not_found", "not among the first 9 results of Google for “Cafe”. 2 more had no address, and one of them could be the site"),
    ({"looked": 0, "hidden": 3}, "not_found", "came without addresses"),
    ({"state": "nothing", "looked": 0}, "not_found", "Google has no results for “Cafe”"),
    ({"place": FIRST, "approximate": True}, "found", "This is approximate"),
])  # fmt: skip
def test_what_google_says(found, status, note):
    said = in_google(shown(**found), NL).shown
    assert said["status"] == status and note in said["note"] and said["source"] == "google"
    assert said["url"] == (FIRST["url"] if found.get("place") else None)


# --- In a report --------------------------------------------------------------------------

WRONG = "A search for the name found other people’s profiles, not this site."


@pytest.fixture
def unknown(github):  # noqa: F811
    """The search of the agent does not know the site, and both agents say so."""
    told = github.answers[RESEARCH]
    told["research"] |= {"summary": f"Two cafés are named again and again. {WRONG}", "found_by_name": {"status": "not_found", "note": "Only namesakes came up", "url": None}}
    next(s for s in told["searches"] if s["query"] == "cafe example")["site"] = False
    github.answers[REVIEW] = lambda: github.reviewed() | {"report": report(summary=f"The prices are missing. {WRONG}")}


async def test_google_knows_better(client, github, db, jobs, keyed, unknown):  # noqa: F811
    github.answers[GOOGLE] = googled(search(1), search(2), search(3, site=FIRST))
    got = await audit(client, jobs, keyed)
    assert got["research"]["found_by_name"] == {"status": "found", "note": "Google shows the site at place 1 for “Cafe”", "url": FIRST["url"], "source": "google"}
    assert got["research"]["summary"] == "Two cafés are named again and again." and got["review"]["summary"] == "The prices are missing."
    for kind in ("md", "json"):
        file = (await client.get(f"/sites/{keyed}/geo/report.{kind}")).text
        assert "Google shows the site at place 1 for “Cafe”" in file and "profiles" not in file and "namesakes" not in file, kind
    # It is decided when the report is shown. What the agent has said is kept, so an older report is right as well.
    kept = await db.scalar(select(GeoReport.data["research"]).where(GeoReport.data.has_key("research")))
    assert WRONG in kept["summary"] and kept["found_by_name"]["status"] == "not_found"


async def test_google_does_not_find_it_either(client, github, jobs, keyed, unknown):  # noqa: F811
    got = await audit(client, jobs, keyed)
    assert got["research"]["found_by_name"]["status"] == "not_found" and got["research"]["found_by_name"]["source"] == "google"
    assert WRONG in got["research"]["summary"] and WRONG in got["review"]["summary"]


async def test_without_google_the_agent_is_believed(client, github, jobs, keyed, unknown):  # noqa: F811
    got = await audit(client, jobs, keyed, olostep=False)
    assert got["research"]["found_by_name"] == {"status": "not_found", "note": "Only namesakes came up", "url": None, "source": "claude"}
    assert WRONG in got["research"]["summary"]
    file = (await client.get(f"/sites/{keyed}/geo/report.md")).text
    assert "- By its name, in Claude’s own search: Only namesakes came up." in file


async def test_google_for_other_customers_says_nothing(client, github, jobs, keyed, unknown):  # noqa: F811
    github.answers[GOOGLE] = googled(search(1), search(2), search(3, site=FIRST))
    await audit(client, jobs, keyed)
    await jobs.pop()
    got = await audit(client, jobs, keyed, country="BE", olostep=False)
    assert got["google"]["country"] == "NL" and got["research"]["country"] == "BE"
    assert got["research"]["found_by_name"]["source"] == "claude" and WRONG in got["research"]["summary"] and WRONG in got["review"]["summary"]
