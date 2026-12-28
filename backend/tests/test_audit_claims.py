"""What went wrong in the first audit from the window. The site here is invented: a bicycle repair shop in Ghent."""
import json

import pytest
from sqlalchemy import select

from app.geo.audit import fit
from app.geo.audit_result import read_research
from app.geo.claims import REPORT_LANGUAGES, Live, names_in
from app.geo.pages import PageText
from app.geo.scan import scan
from app.geo.source import FOREIGN, is_source
from app.github import client_for
from app.models import GeoReport, Site
from app.reference import TASK_BYTES, size
from tests.audit_github import RESEARCH, REVIEW
from tests.test_audit_workflow import RESEARCH_TOOLS, Log, packed, searcher, ask  # noqa: F401
from tests.test_audit_workflow import question as asked
from tests.test_audit_workflow import research as answered
from tests.test_audits import (  # noqa: F401
    CUSTOMERS, at_once, audit, begin, finding, geo, github, of, press, question, ready, report, research, site, states, waits,
)  # fmt: skip
from tests.test_audits import ask as send
from tests.test_geo_checks import URL, page, sitemap, web  # noqa: F401


pytestmark = pytest.mark.anyio

LINES = [f"We take good care of every bicycle that comes in, story number {n} of our workshop." for n in range(80)]
ABOUT = "\n".join([*LINES, "Since 2011 our workshop has been in Ghent and it serves all of East Flanders."])
PAGES = {
    "/": "We repair bicycles while you wait, and we tell you first what it takes.",
    "/about": ABOUT,
    "/prices": "New brake pads € 25 with the work.\nA whole check of the bicycle is € 60.",
}


def live(*places: str, **pages: str) -> Live:
    texts = [{"url": URL + path, "text": text} for path, text in (pages or PAGES).items()]
    return Live(texts, places or ["Ghent", "East Flanders", "Bruges"])


def shop(web, pages: dict[str, str] = PAGES) -> None:  # noqa: F811
    links = "".join(f'<a href="{path}">x</a>' for path in pages)
    web.pages = {
        URL + path: page(path, path, lang=' lang="en"', body=links, text="".join(f"<p>{line}</p>" for line in text.split("\n")))
        for path, text in pages.items()
    }


# --- 1. What the site says, it says -------------------------------------------------------


def test_the_end_of_a_long_page_is_sent_too():
    """It was cut at 4,000 characters, and the town stood after that. Pages about privacy took room as well."""
    long = [PageText(URL + path, "", text) for path, text in PAGES.items()]
    legal = [PageText(f"{URL}/{name}", "", f"{name} rules " * 900) for name in ("your-rights", "privacy")]
    sent = {p["url"].removeprefix(URL): p for p in fit([*long, *legal])}
    assert len(ABOUT) > 6000 and "Ghent" in sent["/about"]["text"] and "cut" not in sent["/about"]
    assert len(sent["/your-rights"]["text"]) <= 300 and sent["/your-rights"]["cut"] and sent["/privacy"]["cut"]
    # Where there is no room for all of it, the page says that it goes on, and the short ones stay whole.
    sent = fit([*long, PageText(f"{URL}/more", "", "Long story. " * 9000)], 9000)
    assert [bool(p.get("cut")) for p in sent] == [False, True, False, True] and size(json.dumps(sent, ensure_ascii=False)) <= 9000


async def test_an_audit_reads_the_whole_site(web):  # noqa: F811
    paths = [f"/en/p{n}" for n in range(14)] + ["/nl/p0", "/nl/p1"]
    web.pages = {f"{URL}/": page("Shop", lang=' lang="en"', description="Repairs in Ghent"), f"{URL}/sitemap.xml": sitemap("/", *paths)}
    web.pages |= {URL + path: page(path, path, lang=f' lang="{path[1:3]}"', text=f"<p>Text of {path}</p>") for path in paths}
    found = await scan(URL, language="en")
    assert len(found.texts) == 10 and len(found.all_texts) == 17 and found.whole
    said = "\n".join(t.text for t in found.all_texts)
    assert "Text of /nl/p1" in said and "Text of /en/p13" in said and "Repairs in Ghent" in said
    del web.pages[f"{URL}/en/p13"]
    assert (await scan(URL)).all_texts == []


@pytest.mark.parametrize(
    "language, sentence",
    [
        ("en", "The site never names Ghent, a town, a price or a duration."),
        ("en", "No region or city is named."),
        ("en", "The site itself names no place."),
        ("en", "The site doesn’t mention any town."),
        ("en", "It never says that it works in East Flanders."),
        ("en", "Ghent is not mentioned."),
        ("en", "No price, price range or package anywhere on the site."),
        ("nl", "De site noemt geen regio en geen stad."),
        ("nl", "Er staat nergens een prijs op de site."),
        ("de", "Die Website nennt weder Stadt noch Region."),
        ("fr", "Le site ne mentionne aucune ville."),
        ("es", "El sitio no menciona ninguna ciudad."),
        ("it", "Il sito non nomina nessuna città."),
        ("pt", "O site não menciona nenhuma cidade."),
        ("pl", "Strona nie podaje miasta ani regionu."),
        ("uk", "Сайт не називає ні регіону, ні міста."),
        ("ru", "Сайт не называет ни региона, ни города."),
        ("ru", "На сайте нигде не указаны цены."),
    ],
)
def test_wrong_about_what_is_missing(language, sentence):
    assert live().wrong(sentence, language)
    nothing = live(**{"/": "We repair bicycles while you wait."})
    assert not nothing.wrong(sentence, language)  # there it is right


@pytest.mark.parametrize(
    "sentence",
    [
        "The site does not come up in the results for any of 8 questions about the region.",
        "Bruges is not mentioned.",
        "There is no price for a new wheel.",
        "Shops that name a town and a price come first.",
        "The site has no examples of its work in Ghent.",
        "Nothing says how long a repair takes.",
        "It is not a quiet place.",
    ],
)
def test_right_or_not_about_that(sentence):
    assert not live().wrong(sentence, "en")


def test_words_are_looked_up_in_the_whole_text():
    site = live(**{"/": "Fietsenmaker in Oost-Vlaanderen. Wij doen reparaties, ook van bakfietsen. An article. Café"})  # noqa: F811
    assert all(map(site.has, ("fietsenmaker", "oost vlaanderen", "Reparatie", "bakfiets", "cafe")))
    assert not any(map(site.has, ("art", "fiets", "elektrische fiets", "", "…")))
    assert Live([{"url": URL, "text": "東京の自転車修理"}]).has("自転車")


def test_what_counts_as_a_place_and_a_price():
    assert names_in("Companies in East Flanders (Ghent, Sint Niklaas and Aalst, nearby)") == ["East Flanders", "Ghent", "Sint Niklaas", "Aalst"]
    assert names_in("Bedrijven in Gent en Brugge") == ["Gent", "Brugge"] and names_in("Companies that plan in advance") == []
    assert live("South Ghent", "Bruges").places == ["Ghent"]
    assert [p["quote"][:27] for p in live().prices] == ["New brake pads € 25 with th", "A whole check of the bicycl"]
    assert live(**{"/privacy": "A fine of € 500", "/": "We have raised $ 5 million since 2020"}).prices == []


async def test_a_wrong_claim_is_not_shown(client, github, db, jobs, ready, web):  # noqa: F811
    shop(web)
    github.push("The shop", {"app/shop.tsx": f"export const text = `{ABOUT}`"})
    told = research()
    inside = told["research"]
    inside["summary"] = "Two shops come first. The site names no town. It says nothing about the time that a repair takes."
    inside["market"]["place"] = "Ghent; the site itself names no place"
    inside["market"]["place_names"] = ["Ghent", "East Flanders"]
    inside["questions"][0]["missing"] = "The site names no region or town."
    inside["questions"][1]["missing"] = "How long it takes."
    inside["phrases"] = [{"text": text, "seen_at": inside["phrases"][0]["seen_at"], "on_site": False} for text in ("brake pads", "wheel")]
    github.answers[RESEARCH] = told
    review = github.reviewed(
        finding(title="No town or region is named"),
        finding("contact", title="Nobody is named", why="The site never mentions a city. Nobody knows who repairs."),
        finding("pricing", title="No price anywhere on the site"),
    )
    review["report"] |= {
        "summary": "The site names no town. It has no examples.",
        "understood": {"who": None, "what": "Repairs", "for_whom": None, "where": None, "price": None},
    }
    github.answers[REVIEW] = review
    begun = await begin(client, ready, market="People who cycle in Ghent")
    assert begun.status_code == 202
    await jobs.pop()
    # Both agents have been told in the first place, and the first one has got the whole page.
    sent = github.audits[0]
    assert '"names_these_places"' in sent["research_task"] and "serves all of East Flanders" in sent["research_task"]
    assert "Since 2011 our workshop" in sent["task"] and "€ 25" in sent["task"]
    assert sum(size(sent[key]) for key in ("task", "research_task", "schemas")) <= TASK_BYTES
    got = await geo(client, ready)
    found, review = got["research"], got["review"]
    assert found["summary"] == "Two shops come first. It says nothing about the time that a repair takes."
    assert found["market"]["place"] == "Ghent"
    assert [q["missing"] for q in found["questions"]] == [None, "How long it takes."]
    assert [(p["text"], p["on_site"]) for p in found["phrases"]] == [("brake pads", True), ("wheel", False)]
    assert [(f["title"], f["why"]) for f in review["findings"]] == [("Nobody is named", "Nobody knows who repairs.")]
    assert review["left_out"] == 2 and review["summary"] == "It has no examples."
    assert review["understood"]["where"] == "Ghent, East Flanders" and "€ 25" in review["understood"]["price"]
    row = await db.scalar(select(GeoReport).where(GeoReport.kind == "audit"))
    assert "given" not in row.data and row.data["compared"] == {"pages": 3, "whole": True}


# --- 2 and 3. Questions about the main offer, and pages that answer them -------------------


def test_one_question_about_what_is_only_mentioned(searcher):  # noqa: F811
    log = Log(RESEARCH_TOOLS)
    for query in ("bike repair", "bike rental", "bike tours", "brake repair"):
        log.search(query, "https://shop.example/")
    log.end(answered(questions=[
        asked("bike repair", text="bike repair"), asked("bike rental", text="bike rental", main=False),
        asked("bike tours", text="bike tours", main=False), asked("brake repair", text="brake repair"),
    ]))  # fmt: skip
    got = packed(searcher, log)
    assert [q["text"] for q in got["research"]["questions"]] == ["bike repair", "bike rental", "brake repair"]
    # The server does the same with a workflow that somebody has changed.
    got["research"]["questions"].append(asked("bike tours", text="bike tours", main=False))
    kept = read_research(got, "https://cafe.example/")["research"]["questions"]
    assert [q["text"] for q in kept] == ["bike repair", "bike rental", "brake repair"]


def test_the_agent_hears_that_it_asks_about_the_wrong_thing(ask):  # noqa: F811
    aside = [asked(f"q {n}", main=n > 2) for n in range(4)]
    said = ask("StructuredOutput", **answered(questions=aside))
    assert "only mentions: 3, and one is enough" in said


def test_only_pages_that_answer(searcher):  # noqa: F811
    kinds = ("provider", "comparison", "facts", "other")
    log = Log(RESEARCH_TOOLS)
    for query in ("who repairs bikes", "bike repair price"):
        log.search(query, *(f"https://{kind}.example/" for kind in kinds))
    pages = [{"url": f"https://{kind}.example/", "why": "x", "kind": kind, "local": False} for kind in kinds]
    price = asked("bike repair price", intent="price", who_answers=pages)
    log.end(answered(questions=[asked("who repairs bikes", who_answers=pages), price]))
    got = packed(searcher, log)
    for some in (got, read_research(json.loads(json.dumps(got)), "https://cafe.example/")):
        named = [[w["kind"] for w in q["who_answers"]] for q in some["research"]["questions"]]
        assert named == [["provider", "comparison"], ["provider", "comparison", "facts"]]


async def test_no_local_answer(client, github, jobs, ready):  # noqa: F811
    told = research()
    first, second = told["research"]["questions"]
    first["who_answers"][0]["local"], second["who_answers"][0]["kind"] = False, "other"
    github.answers[RESEARCH] = told
    got = await audit(client, jobs, ready)
    assert [[w["local"] for w in q["who_answers"]] for q in got["research"]["questions"]] == [[False], []]
    file = (await client.get(f"/sites/{ready}/geo/report.md")).text
    assert "No local answer was found. These pages are from elsewhere." in file and "\nNo local answer was found.\n" in file


async def test_a_search_of_other_people_is_no_loss(client, github, jobs, ready):  # noqa: F811
    told = research()
    told["research"]["questions"][0]["missing"] = "People who search this want something else: they look for a job."
    github.answers[RESEARCH] = told
    got = await audit(client, jobs, ready)
    first = got["research"]["questions"][0]
    assert first["who_answers"] == [] and first["missing"].startswith("People who search this want something else")
    file = (await client.get(f"/sites/{ready}/geo/report.md")).text
    part = file.split(f"### {first['text']}\n")[1].split("###")[0]
    assert "they look for a job." in part and "local answer" not in part and "The site" not in part


# --- 4. One page in several languages -----------------------------------------------------


async def titles(web, **pages: str) -> dict:  # noqa: F811
    paths = ["/" + name.replace("_", "/") for name in pages]
    web.pages = {f"{URL}/": page("Shop", lang=' lang="en"'), f"{URL}/sitemap.xml": sitemap("/", *paths)}
    for path, title in zip(paths, pages.values(), strict=True):
        web.pages[URL + path] = page(title, path, lang=f' lang="{path[1:3]}"', description=f"About {path}")
    return {r.check: r for r in (await scan(URL)).results}


async def test_copies_in_other_languages_have_no_double_titles(web):  # noqa: F811
    got = await titles(web, en_prices="Prices", nl_prices="Prices", en_about="About us", nl_about="Over ons")
    assert got["title"].status == "passed"
    left = got["translated"].finding
    assert (left.severity, left.title) == ("nice", "1 page has the same title in several languages")
    assert [p["url"].removeprefix(URL) for p in left.places] == ["/en/prices", "/nl/prices"]
    # Two pages of one language are still two.
    got = await titles(web, en_prices="Shop now", en_about="Shop now", nl_prices="Prijzen")
    assert got["title"].status == "failed" and got["translated"].status == "passed"


# --- 5. The code of another site ----------------------------------------------------------

TEXTS = [{"url": URL + path, "text": text} for path, text in PAGES.items()]


async def test_whether_the_code_is_that_of_the_site(github, db, ready):  # noqa: F811
    row = await db.scalar(select(Site))
    gh = client_for(row)
    assert await is_source(gh, "trunk", TEXTS, URL) is False
    assert await is_source(gh, "trunk", [{"url": URL, "text": "Short"}], URL) is None  # nothing to go by
    github.push("Readme", {"README.md": "\n".join(PAGES.values())})
    assert await is_source(gh, "trunk", TEXTS, URL) is False
    source = f'export const a = "{LINES[3]}"\n'
    source += 'export const b = <p>We repair <b>bicycles</b> while you wait, and we tell you first what it takes.</p>'
    github.push("Source", {"app/text.tsx": source})
    assert await is_source(gh, "trunk", TEXTS, URL) is True
    # The texts come from a service, or the code names the address: then it can't be told.
    for name, text in (("package.json", '{"dependencies": {"contentful": "1"}}'), ("app/site.ts", f'export const url = "{URL}"')):
        github.push("Other", {"app/text.tsx": "export const a = 1", "package.json": "{}", "app/site.ts": ""} | {name: text})
        assert await is_source(gh, "trunk", TEXTS, URL) is None
    assert await is_source(gh, "no-such-branch", TEXTS, URL) is None


async def test_no_findings_about_the_code_of_another_site(client, github, jobs, ready, web):  # noqa: F811
    before = await audit(client, jobs, ready)
    assert before["review"]["findings"] and before["warning"] is None
    old = of(before)["vague_claims"]["id"]
    shop(web, PAGES | {"/": "\n".join(f"A sentence of quite another site, number {n}." for n in range(9))})
    github.plans = [["Research in_progress", "Research success", "Code review skipped", "end"]]
    got = await audit(client, jobs, ready)
    assert got["warning"] == FOREIGN and got["review"] is None and states(got) == ["done", "done", "skipped"]
    assert got["run"]["status"] == "done" and got["run"]["steps"][2]["error"] == FOREIGN and got["research"]
    assert github.audits[-1]["task"] == "none" and not github.artifacts
    assert (await send(client, ready, "Fix 1 GEO finding", finding_ids=[old])).status_code == 409
    file = (await client.get(f"/sites/{ready}/geo/report.md")).text
    assert "look like the source of this site" in file and "What is missing on the site" not in file


# --- 6 and 7. The words of the report -----------------------------------------------------


@pytest.mark.parametrize(
    "language, inside",
    [("en", "No research note was attached."), ("ru", "Заметка об исследовании не была приложена."),
     ("nl", "Er is geen onderzoek bijgevoegd.")],
)
def test_nothing_about_the_work_itself(language, inside):
    assert live().honest(f"The offer is clear. {inside}", language) == "The offer is clear."


async def test_the_language_of_the_report(client, github, jobs, ready):  # noqa: F811
    started = await begin(client, ready, report_language="ru")
    assert started.status_code == 202
    await jobs.pop()
    sent = github.audits[0]
    assert "Write the report in Russian." in sent["task"] and "Write the report in Russian." in sent["research_task"]
    assert (await geo(client, ready))["customers"]["report_language"] == "ru"  # for the next time
    assert (await begin(client, ready, report_language="xx")).status_code == 422
    assert len(REPORT_LANGUAGES) == 10


async def test_few_competitors(client, github, jobs, ready):  # noqa: F811
    await audit(client, jobs, ready)
    said = "The search found few direct competitors: 2."
    assert said in (await client.get(f"/sites/{ready}/geo/report.md")).text
    told = research()
    told["research"]["competitors"] += [{"name": n, "url": f"https://{n}.example/", "strengths": []} for n in ("one", "two")]
    told["pages"] += ["https://one.example/", "https://two.example/"]
    github.answers[RESEARCH] = told
    await audit(client, jobs, ready)
    assert "few direct competitors" not in (await client.get(f"/sites/{ready}/geo/report.md")).text
