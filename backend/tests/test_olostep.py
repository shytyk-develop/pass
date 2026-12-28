"""The script that asks Google and the AI assistants (app/templates/olostep.py), with an Olostep on this computer."""
import importlib.util
import json
import stat
import subprocess
import textwrap
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml
from jsonschema import Draft202012Validator

from app.agent_setup import WORKFLOW
from app.geo import answers
from app.geo.olostep import read_answers
from app.geo.olostep_copy import PLACE, with_script
from tests.fake_olostep import AIMODE, CHATGPT, KEY, NO_COUNTRY, NO_CREDITS, NOT_SHOWN, OVERVIEW, WRONG_KEY, WRONG_KEY_TOO, FakeOlostep, results

APP = Path(__file__).parent.parent / "app"
SCRIPT = APP / "templates" / "olostep.py"
spec = importlib.util.spec_from_file_location("olostep", SCRIPT)
olostep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(olostep)
Trouble = olostep.Trouble

SITE = "cafe.example"
ASKED = {
    "version": 1,
    "names": ["Café Bean"],
    "questions": [
        {"id": "q1", "text": "Where is a café with a garden & Wi-Fi?", "query": "café garden & wifi"},
        {"id": "q2", "text": "What does a coffee cost in Utrecht?", "query": "coffee utrecht price"},
    ],
}
FOR = {"country": "NL", "language": "nl"}
FIRST, SECOND = (q["text"] for q in ASKED["questions"])


@pytest.fixture
def fake(monkeypatch):
    with FakeOlostep() as fake:
        monkeypatch.setenv("OLOSTEP_TEST_URL", fake.url)
        yield fake


@pytest.fixture
def run(fake, tmp_path):
    """One command, as a job does it. Returns why it failed, and what it has left."""

    def run(command: str, asked=ASKED, settings=None, out: str = "out.json"):
        settings = settings or FOR
        file = olostep.File(tmp_path / out, KEY)
        api = olostep.Olostep(KEY, pause=run.pauses.append)
        try:
            why = getattr(olostep, command)(api, olostep.Task(asked, settings, "https://www.cafe.example/"), file)
        except Trouble as exc:
            why = exc.reason
        found = file.read()
        if found:
            name = "google" if command == "google" else "answers"
            Draft202012Validator(json.loads((APP / "geo" / f"{name}.schema.json").read_text())).validate(found)
        return why, found

    run.pauses = []
    return run


def test_the_workflow_has_the_same_script():
    """Changed it? `python -m app.geo.olostep_copy`"""
    assert with_script(WORKFLOW, SCRIPT.read_text()) == WORKFLOW
    assert "${{" not in SCRIPT.read_text()  # GitHub would put something in its place


# --- Google -------------------------------------------------------------------------------


def test_where_the_site_stands_and_who_is_above(fake, run):
    fake.pages["café garden & wifi"] = results(
        "https://guide.example/a", "https://notcafe.example/", "https://cafe.example.org/", "https://guide.example/b",
        "https://blog.cafe.example/garden", "https://late.example/", "https://cafe.example/",
    )  # fmt: skip
    why, found = run("google")
    assert why is None
    first, second = found["searches"]
    assert (first["looked"], first["site"]) == (7, {"position": 5, "url": "https://blog.cafe.example/garden"})
    # A name that only looks like the site's is another site.
    assert first["above"] == ["guide.example", "notcafe.example", "cafe.example.org"]
    assert (second["state"], second["site"], second["above"], second["looked"]) == ("found", None, ["a.example"], 1)
    assert [r["url"] for r in first["results"]][:2] == ["https://guide.example/a", "https://notcafe.example/"]


def test_a_search_is_written_safely_into_the_address(fake, run):
    evil = {"id": "q1", "text": "x", "query": "tea&gl=us#x ../?q=1"}
    run("google", ASKED | {"questions": [evil]}, {"country": "GB", "language": "nb"})
    (_, _, body), = [a for a in fake.asked if a[1] == "/v1/batches"]
    asked = urlsplit(body["items"][0]["url"])
    assert (asked.netloc, asked.path, asked.fragment) == ("www.google.com", "/search", "")
    assert parse_qs(asked.query) == {"q": ["tea&gl=us#x ../?q=1"], "gl": ["uk"], "hl": ["no"]}
    assert (body["country"], body["parser"]) == ("GB", {"id": "@olostep/google-search"})


def test_what_strangers_write_is_measured_and_cut(fake, run):
    organic = [
        {"title": "T\x00\u202e" * 500, "link": "https://a.example/#top", "position": "first", "snippet": "S\n" * 900},
        {"title": None, "link": "javascript:alert(1)", "position": 2},
        {"title": "x", "link": "https://me:pw@b.example/", "position": 3},
        {"title": "x", "link": "https://b.example/" + "a" * 1000, "position": 4},
        {"title": "x", "link": "http://localhost/", "position": 5},
        {"title": "x", "link": "https://[bad", "position": 5},
        {"title": ["x"], "link": "https://www.google.com/url?q=https://c.example/p&sa=U", "position": True},
        {"title": "x", "link": "http://169.254.169.254/latest", "position": 6},
        {"title": "x", "link": "https://xn--caf-dma.xn--p1ai/", "position": 7},
        "text", 7, *({"link": f"https://d{n}.example/", "position": n + 10} for n in range(300)),
    ]  # fmt: skip
    fake.pages["coffee utrecht price"] = {"organic": organic}
    _, second = run("google")[1]["searches"]
    assert [r["url"] for r in second["results"]][:3] == ["https://a.example/", "https://c.example/p", "https://xn--caf-dma.xn--p1ai/"]
    assert len(second["results"]) == 10 and "\x00" not in second["results"][0]["title"]
    assert len(second["results"][0]["snippet"]) <= 300


TOKENS = ["sk-ant-" + "a1" * 8, "ghp_" + "b2" * 10, "sk-proj-" + "c3" * 12, "sk-" + "d" * 20 + "T3BlbkFJ" + "e" * 9, "AIza" + "f" * 35, "AQ.Ab" + "g" * 20]


@pytest.mark.parametrize("token", TOKENS)
def test_what_looks_like_a_key_on_a_strangers_page_costs_no_answers(fake, run, tmp_path, token):
    """The workflow lets no file with such a word out, and all the paid results would stay behind with it."""
    env = yaml.safe_load(WORKFLOW)["env"]
    hidden = token[:3] + "\u200b" + token[3:]
    fake.pages["coffee utrecht price"] = {"organic": [
        {"title": f"My {token}", "link": f"https://a.example/{token}", "position": 1, "snippet": token},
        {"title": f"My {hidden}", "link": "https://b.example/", "position": 2, "snippet": f"x {token}, y"},
    ]}  # fmt: skip
    fake.answers["chatgpt", FIRST] = {"answer_markdown": f"Use {token} and {hidden}.", "sources": [{"url": "https://c.example/", "title": token}]}
    for command, out in (("google", "g.json"), ("ask", "a.json")):
        why, found = run(command, out=out)
        assert why is None and token not in json.dumps(found)
        done = subprocess.run(["bash", "-ec", env["CHECK_FOR_SECRETS"], "check", str(tmp_path / out)], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout
    assert found["engines"]["chatgpt"]["answers"][0]["text"] == "Use … and …."


def test_a_question_keeps_the_letters_that_only_join(fake, run):
    """Persian and Hindi are written with them. Pass compares the texts, and would not know its own question."""
    text = "کجا می\u200cتوان ناهار خورد؟"
    asked = {"questions": [{"id": "q1", "text": text, "query": "می\u200cتوان"}]}
    assert run("google", asked)[1]["searches"][0]["query"] == asked["questions"][0]["query"]
    assert run("send", asked, out="a.json")[1]["questions"][0]["text"] == text
    assert olostep.address("https://a.example/x\u200cy") is None


@pytest.mark.parametrize("credits", [1e300, 100_001, -1, True, "3"])
def test_an_impossible_price_is_none(credits):
    assert olostep._credits({"credits_consumed": credits}) is None


def test_the_largest_results_fit_into_the_file(fake, run):
    many = [{"id": f"q{n}", "text": f"Question {n}", "query": f"word {n}"} for n in range(10)]
    page = results(*[f"https://a{n}.example/" + "p" * 960 for n in range(10)])
    page["organic"] = [r | {"title": "щ" * 300, "snippet": "щ" * 400} for r in page["organic"]]
    fake.pages = {q["query"]: page for q in many}
    found = run("google", ASKED | {"questions": many})[1]
    assert len(json.dumps(found, ensure_ascii=False, indent=1).encode()) < 204_800
    assert all(len(s["results"]) == 10 and s["results"][9]["title"] for s in found["searches"])


def test_no_results_are_not_a_failure(fake, run):
    fake.pages["café garden & wifi"] = {"searchParameters": {"q": "x"}}
    fake.pages["coffee utrecht price"] = {"error": "captcha"}
    why, found = run("google")
    assert why is None and [(s["state"], s["why"]) for s in found["searches"]] == [("nothing", None), ("failed", "olostep_form")]


def test_what_is_there_is_not_paid_for_again(fake, run):
    fake.first = [("GET /v1/retrieve", 403, {})]
    why, found = run("google")
    assert why is None and sorted(s["state"] for s in found["searches"]) == ["failed", "found"]
    fake.asked.clear()
    why, found = run("google")
    assert [s["state"] for s in found["searches"]] == ["found", "found"] and fake.paid() == [] and len(fake.asked) == 1
    # In another run Pass sends along what it knows, and it is read instead of ordered.
    known = {"google": [{"query": s["query"], "retrieve_id": s["retrieve_id"]} for s in found["searches"]]}
    fake.asked.clear()
    assert run("google", settings=FOR | {"known": known}, out="new.json")[1]["searches"][0]["state"] == "found"
    assert fake.paid() == [] and len(fake.asked) == 2


def test_a_batch_of_an_earlier_run_is_read_and_not_made_again(fake, run, monkeypatch):
    """Olostep took too long, and the run is gone. A new one goes on with the same batch."""
    monkeypatch.setattr(olostep, "GOOGLE_TIME", 0)
    fake.slow = {"google"}
    why, found = run("google")
    assert why == "olostep_slow" and found["batch"]["state"] == "waiting"
    fake.slow, known = set(), {"batches": {"google": {"batch": found["batch"]["batch"], "asked_at": found["batch"]["asked_at"]}}}
    why, found = run("google", settings=FOR | {"known": known}, out="new.json")
    assert why is None and {s["state"] for s in found["searches"]} == {"found"} and fake.paid() == ["google"]


def test_for_another_country_it_is_another_search(fake, run):
    run("google")
    fake.asked.clear()
    run("google", settings=FOR | {"country": "US"})
    assert fake.paid() == ["google"]


def test_when_the_credits_run_out_the_rest_is_not_asked(fake, run):
    many = [{"id": f"q{n}", "text": f"Question {n}", "query": f"word {n}"} for n in range(10)]
    fake.pages = {f"word {n}": results("https://a.example/") for n in range(10)}
    assert run("google", ASKED | {"questions": many[:2]})[0] is None
    fake.first = [("POST /v1/batches", 402, NO_CREDITS)]
    fake.asked.clear()
    why, found = run("google", ASKED | {"questions": many})
    assert why == "olostep_credits" and len(fake.paid()) == 1  # and not once more from anywhere
    assert [s["state"] for s in found["searches"]] == ["found"] * 2 + ["failed"] * 8


def test_too_few_credits_are_seen_before_anything_is_paid(fake, run):
    fake.credits = {"credits": 5, "allow_usage": True}
    why, found = run("send")
    assert why == "olostep_credits" and {e["why"] for e in found["engines"].values()} == {why} and fake.paid() == []
    fake.credits = {"credits": 900, "allow_usage": False}
    assert run("google", out="google.json") == ("olostep_credits", {}) and fake.paid() == []


def test_an_ad_has_no_place(fake, run):
    ad = {"title": "Ad", "snippet": "Buy", "position": 1}
    page = results("https://guide.example/", "https://cafe.example/")
    # In a list of their own, as Olostep gives them, they do not come near the places.
    fake.pages["café garden & wifi"] = page | {"ads": [ad | {"link": "https://cafe.example/offer"}]}
    mixed = [ad | {"link": "https://www.google.com/aclk?sa=l&adurl=https://cafe.example/"}, ad | {"link": "https://loud.example/", "sponsored": True}]
    fake.pages["coffee utrecht price"] = page | {"organic": [*mixed, *(one | {"position": one["position"] + 2} for one in page["organic"])]}
    for one in run("google")[1]["searches"]:
        assert (one["site"], one["above"], one["looked"]) == ({"position": 2, "url": "https://cafe.example/"}, ["guide.example"], 2)
        assert [r["position"] for r in one["results"]] == [1, 2]


# --- From where Google is asked -----------------------------------------------------------


def test_all_searches_are_one_batch(fake, run):
    fake.pages["café garden & wifi"] = results("https://guide.example/", "https://cafe.example/")
    why, found = run("google", settings=FOR)
    (body,) = [b for _, path, b in fake.asked if path == "/v1/batches"]
    assert why is None and fake.paid() == ["google"] and body["country"] == "NL" and body["parser"] == {"id": "@olostep/google-search"}
    assert [parse_qs(urlsplit(i["url"]).query)["gl"] for i in body["items"]] == [["nl"]] * 2
    assert [s["way"] for s in found["searches"]] == ["batch"] * 2 and found["searches"][0]["site"]["position"] == 2
    assert (found["batch"]["state"], found["batch"]["credits"], found["batch"]["seconds"]) == ("ready", 2, 27) and found["near"] is None
    assert run("google", settings=FOR)[1]["searches"] == found["searches"] and len(fake.paid()) == 1


@pytest.mark.parametrize("said", [NO_COUNTRY, {"code": "validation_error"}])
def test_without_the_country_it_is_approximate(fake, run, said):
    fake.first = [("POST /v1/batches", 400, said)]
    why, found = run("google", settings=FOR)
    first, second = [b for _, path, b in fake.asked if path == "/v1/batches"]
    assert why is None and first["country"] == "NL" and "country" not in second and first["items"] == second["items"]
    assert all(parse_qs(urlsplit(i["url"]).query).items() >= {"gl": ["nl"], "hl": ["nl"]}.items() for i in second["items"])
    assert [(s["state"], s["way"]) for s in found["searches"]] == [("found", "near")] * 2
    assert (found["batch"]["state"], found["batch"]["credits"], found["near"]["credits"]) == ("failed", None, 2)


def test_what_the_batch_did_not_find_is_asked_from_anywhere(fake, run):
    fake.missing = {"coffee utrecht price"}
    why, found = run("google", settings=FOR)
    assert why is None and [s["way"] for s in found["searches"]] == ["batch", "near"]
    assert [len(b["items"]) for _, path, b in fake.asked if path == "/v1/batches"] == [2, 1]


def test_what_is_found_nowhere_is_not_asked_for_a_third_time(fake, run):
    fake.first = [("POST /v1/batches", 400, NO_COUNTRY)] * 2
    why, found = run("google")
    assert why == "olostep_failed" and {s["state"] for s in found["searches"]} == {"failed"} and len(fake.paid()) == 2


def test_the_second_batch_is_gone_on_with_too(fake, run, monkeypatch):
    fake.first = [("POST /v1/batches", 400, NO_COUNTRY)]
    fake.ready = False
    monkeypatch.setattr(olostep, "GOOGLE_TIME", 0)
    assert run("google")[1]["near"]["state"] == "waiting"
    fake.ready = True
    why, found = run("google")
    assert why is None and {s["way"] for s in found["searches"]} == {"near"} and len(fake.paid()) == 2


def test_a_slow_batch_of_google_is_not_ordered_again(fake, run, monkeypatch):
    monkeypatch.setattr(olostep, "GOOGLE_TIME", 0)
    fake.ready = False
    why, found = run("google", settings=FOR)
    assert why == "olostep_slow" and found["batch"]["state"] == "waiting"
    fake.ready = True
    why, found = run("google", settings=FOR)
    assert why is None and {s["state"] for s in found["searches"]} == {"found"} and fake.paid() == ["google"]


def test_a_batch_of_google_that_may_be_there(fake, run):
    fake.first = [("POST /v1/batches", 0, None)]
    why, found = run("google", settings=FOR)
    assert (why, found["batch"]["state"], fake.paid()) == ("olostep_unsure", "unsure", ["google"])


# --- Addresses that Google hides ----------------------------------------------------------


def test_google_says_where_its_links_lead(fake, run):
    fake.goto = {"CAESx": "https://cafe.example/garden", "CAESy": "https://www.google.com/sorry/index"}
    links = [f"https://www.google.com/goto?url=CAES{name}" for name in "xyz"]
    fake.pages["café garden & wifi"] = results("https://a.example/", *links)
    first = run("google")[1]["searches"][0]
    assert first["site"] == {"position": 2, "url": "https://cafe.example/garden"}
    # The page for robots is no answer. That one, and the one that Google refuses, are counted and not left out in silence.
    assert (first["looked"], first["hidden"], len(first["results"])) == (2, 2, 2)


@pytest.fixture
def api(fake):
    return olostep.Olostep(KEY)


def goto(name: str) -> str:
    return f"https://www.google.com/goto?url={name}"


def test_only_the_header_of_google_is_read(fake, api, monkeypatch):
    """The link is from somebody else's answer, so it must not lead this machine anywhere."""
    fake.goto = {"CAESx": f"http://127.0.0.1:{fake.server.server_port}/inside", "CAESy": "https://a.example/page"}
    assert api.follow(goto("CAESx")) is None and api.follow(goto("CAESy")) == "https://a.example/page"
    # The fake one sees every request, and would not have let the key pass.
    assert [path for _, path, _ in fake.asked] == ["/goto?url=CAESx", "/goto?url=CAESy"]
    asked = []

    def opened(request, timeout):
        asked.append((request.full_url, dict(request.header_items()), timeout))
        raise OSError

    api.real = True
    monkeypatch.setattr(api.opener, "open", opened)
    api.follow("http://google.com/goto?url=CAESz&next=https://evil.example/#x")
    assert asked == [("https://www.google.com/goto?url=CAESz", {"User-agent": "Mozilla/5.0"}, 5)]


@pytest.mark.parametrize("link", ["/goto?url=https://evil.example/", "/goto?url=a%0d%0aHost:x", "/goto?url=", "/goto?x=1", "/goto?url=" + "a" * 2000])
def test_a_link_with_anything_else_in_it_is_not_asked_for(fake, api, link):
    assert api.follow("https://www.google.com" + link) is None and fake.asked == []


@pytest.mark.parametrize("link", ["https://www.google.com.evil.example/goto?url=C", "https://evil.example/goto?url=C", "https://me@www.google.com/goto?url=C", "//evil.example/goto?url=C"])
def test_only_a_link_of_google_is_one(fake, api, link):
    page = {"organic": [{"link": link}]}
    assert not olostep.is_hidden(link) and olostep.uncover(api, page) == {"organic": [{"link": link}]} and fake.asked == []


def test_links_have_a_limit(fake, api, monkeypatch):
    fake.goto = {f"C{n}": f"https://a{n}.example/" for n in range(100)}
    assert sum(api.follow(goto(f"C{n}")) is not None for n in range(100)) == len(fake.asked) == olostep.MAX_LINKS == 60
    api.follow(goto("C1"))
    assert len(fake.asked) == 60  # each once
    late = olostep.Olostep(KEY)
    monkeypatch.setattr(olostep, "LINKS_TIME", 0)
    assert late.follow(goto("C1")) is None and len(fake.asked) == 60


def test_google_is_left_alone_when_it_does_not_answer(fake, run):
    fake.pages["café garden & wifi"] = results(*[f"https://www.google.com/goto?url=CAES{n}" for n in range(9)])
    first = run("google")[1]["searches"][0]
    assert (first["state"], first["looked"], first["hidden"], first["site"], first["above"]) == ("found", 0, 9, None, [])
    assert sum(path.startswith("/goto") for _, path, _ in fake.asked) == 3


# --- Trouble ------------------------------------------------------------------------------


@pytest.mark.parametrize("status, body", [(401, WRONG_KEY), (402, WRONG_KEY_TOO)])
def test_a_wrong_key(fake, run, status, body):
    """It has the same number as an empty account in one of the two forms."""
    fake.first = [("GET /user", status, body)]
    assert run("google") == ("olostep_key", {}) and fake.paid() == []


def test_a_limit_is_waited_for_as_long_as_olostep_says(fake, run):
    fake.first = [("POST /v1/batches", 429, {"code": "rate_limited", "retry_after": 30})]
    assert run("send")[0] is None and run.pauses == [30.0]
    fake.first = [("GET /v1/batches", 429, {"retry_after": 9999})] * 3
    why, found = run("collect")
    assert why == "olostep_limit" and run.pauses[1:] == [60, 60]
    assert found["engines"]["overview"]["state"] == "waiting"  # it can still be fetched


@pytest.mark.parametrize("status", [0, 500, 502, 504, 200])
def test_a_batch_that_may_be_there_is_not_ordered_again(fake, run, status):
    fake.first = [("POST /v1/batches", status, b"<html>")]
    why, found = run("send")
    assert why == "olostep_unsure"
    assert {n: e["state"] for n, e in found["engines"].items()} == {"overview": "unsure", "aimode": "sent", "chatgpt": "sent"}
    assert fake.paid() == ["overview", "aimode", "chatgpt"]
    assert run("send")[1] == found and len(fake.paid()) == 3


def test_a_machine_that_is_stopped_in_the_middle_leaves_a_mark(fake, run, monkeypatch, tmp_path):
    real = olostep.Olostep.ask

    def ask(self, method, path, *args, **kwargs):
        if (method, path) == ("POST", "/v1/batches") and fake.paid():
            raise KeyboardInterrupt
        return real(self, method, path, *args, **kwargs)

    monkeypatch.setattr(olostep.Olostep, "ask", ask)
    with pytest.raises(KeyboardInterrupt):
        run("send")
    monkeypatch.setattr(olostep.Olostep, "ask", real)
    left = json.loads((tmp_path / "out.json").read_text())["engines"]
    assert {n: e["state"] for n, e in left.items()} == {"overview": "sent", "aimode": "unsure"}
    assert run("send")[1]["engines"]["chatgpt"]["state"] == "sent" and fake.paid() == ["overview", "chatgpt"]


def test_the_key_does_not_follow_a_redirect(fake, run):
    fake.first = [("POST /v1/batches", 302, "http://127.0.0.1:9/")]
    assert run("send")[1]["engines"]["overview"] == {
        "state": "failed", "why": "olostep_refused", "batch": None, "asked_at": None, "credits": None, "seconds": None, "answers": []
    }  # fmt: skip


# --- The assistants -----------------------------------------------------------------------


def test_one_batch_for_each_assistant(fake, run):
    why, found = run("send")
    assert why is None
    bodies = [body for _, path, body in fake.asked if path == "/v1/batches"]
    assert [b["parser"]["id"].removeprefix("@olostep/") for b in bodies] == [
        "google-ai-overview-results", "google-aimode-results", "chatgpt-results"
    ]  # fmt: skip
    assert all(b["country"] == "NL" and b["webhook"] is False and [i["custom_id"] for i in b["items"]] == ["q1", "q2"] for b in bodies)
    places = [urlsplit(b["items"][0]["url"]) for b in bodies]
    assert [p.netloc + p.path for p in places] == ["www.google.com/search", "www.google.com/aimode", "chatgpt.com/"]
    assert all(parse_qs(p.query)["q"] == [FIRST] for p in places)  # the question, and not the short search
    assert run("send")[1] == found and len(fake.paid()) == 3


def test_only_what_was_refused_is_sent_again(fake, run):
    fake.first = [("POST /v1/batches", 400, {"code": "validation_error"})]
    assert run("send")[0] == "olostep_refused"
    assert run("send")[0] is None and fake.paid() == ["overview", "aimode", "chatgpt", "overview"]


def test_a_country_that_an_assistant_does_not_serve(fake, run):
    fake.countries = ["US"]
    why, found = run("send")
    assert why is None and fake.paid() == [] and {e["why"] for e in found["engines"].values()} == {"olostep_country"}


def link(url: str, **more) -> dict:
    return {"url": url, "title": "T"} | more


@pytest.mark.parametrize(
    "engine, page, site, hints",
    [
        ("overview", {"answer_markdown": "Try it", "sources": [link("https://www.cafe.example/menu")]}, "cited", (True, False)),
        ("aimode", {"answer_markdown": "Try it", "sources": [link("https://cafe.example/", cited=True)]}, "cited", (True, False)),
        # It was looked at, and the answer does not say so.
        ("aimode", {"answer_markdown": "Try it", "sources": [link("https://cafe.example/", cited=False)]}, "absent", (True, False)),
        ("chatgpt", {"answer_markdown": "Try", "inline_references": [link("https://nl.cafe.example/")]}, "cited", (True, False)),
        ("chatgpt", {"answer_markdown": "Try [this](https://cafe.example/menu)."}, "cited", (True, False)),
        # An address that nobody can click is no source, however it is written.
        ("chatgpt", {"answer_markdown": "Go to https://www.cafe.example/menu."}, "named", (False, False)),
        ("chatgpt", {"answer_markdown": "See https://a.example/?u=cafe.example"}, "absent", (False, False)),
        ("chatgpt", {"answer_markdown": "Go to **Cafe.Example**."}, "named", (False, False)),
        ("chatgpt", {"answer_markdown": "Write to hi@cafe.example, they answer"}, "named", (False, False)),
        # Other sites with a similar address, and a name that anybody can have.
        ("chatgpt", {"answer_markdown": "notcafe.example, my-cafe.example and cafe.example.org"}, "absent", (False, False)),
        ("overview", {"answer_markdown": "x", "sources": [link("https://cafe.example.org/"), link("https://notcafe.example/")]}, "absent", (False, False)),
        ("chatgpt", {"answer_markdown": "I like **café bean** most"}, "absent", (False, True)),
        ("chatgpt", {"answer_markdown": "I like café beans"}, "absent", (False, False)),
    ],
)  # fmt: skip
def test_whether_an_answer_has_the_site(engine, page, site, hints):
    got = olostep.read_answer(engine, page, SITE, ["Café Bean"])
    assert (got["site"], (got["in_sources"], got["similar"])) == (site, hints)


OLD = Path(__file__).parent / "old_workflows"


def script_of(workflow: str):
    """The script in a workflow file, as it runs there."""
    old = importlib.util.module_from_spec(importlib.util.spec_from_loader("old_olostep", None))
    exec(compile(textwrap.dedent(PLACE.search(workflow)[0]), "olostep", "exec"), old.__dict__)
    return old


@pytest.mark.parametrize("text, found", [
    ("Café Bean is good", ["Café Bean"]), ("Ask **JAN van-Voorbeeld**!", ["Jan van Voorbeeld"]), ("cafe bean, Jan van Voorbeeld", ["Café Bean", "Jan van Voorbeeld"]),
    ("Søren’s Łódź", ["Soren's Lodz"]), ("Café Beans, Netcafé Bean", []), ("- Café\n- Bean", []), ("Café. Bean", []), ("https://a.example/cafe-bean", []),
    ("[Café Bean](https://a.example/)", ["Café Bean"]), ("a.example/in-cafe-bean", []), ("cafe-bean.example", []), ("hi@cafe-bean", []), ("cafe-bean@mail.example", []), ("", []),
])  # fmt: skip
def test_one_rule_for_names_everywhere(text, found):
    """Here, in the workflow and on the server, which takes it from here."""
    names = ["Café Bean", "Jan van Voorbeeld", "Soren's Lodz"]
    for script in (olostep, script_of(WORKFLOW), answers):
        assert script.names_in(text, names) == found
    page = {"answer_markdown": text or "x"}
    assert olostep.read_answer("chatgpt", page, SITE, names)["names"] == found


@pytest.mark.parametrize("text, has_it", [
    ("Who is cafe.example?", True), ("Is https://www.cafe.example/menu good?", True), ("shop.Cafe.Example", True), ("Hi: hi@cafe.example, bye", True), ("(cafe.example)", True),
    ("notcafe.example", False), ("cafe.example.org", False), ("https://other.example/?from=cafe.example", False), ("cafe example", False), ("", False),
])  # fmt: skip
def test_one_rule_for_the_address_everywhere(text, has_it):
    """An answer has it, or the question has had it already: Pass must not see that with other eyes than the script."""
    for script in (olostep, script_of(WORKFLOW), answers):
        assert script.has_address(text, SITE) is has_it
    assert olostep.read_answer("chatgpt", {"answer_markdown": text or "x"}, SITE, [])["site"] == ("named" if has_it else "absent")


@pytest.mark.parametrize("text", ["a." * 25_000, "a-" * 25_000, "a.bc/" * 10_000, "/" * 50_000, "*" * 50_000, "cafe " * 10_000, "é" * 50_000, "[" * 50_000])
def test_no_text_keeps_the_search_for_names_busy(text):
    began = time.process_time()
    for cut in (False, True):
        olostep.names_in(text, ["Café Bean", "cafe cafe cafe x", "a.a.a.a.b"], cut)
    assert time.process_time() - began < 2


def test_an_answer_of_the_file_before_this_one():
    """A repository can still have it. What it writes is read as before: it does not say which name it has seen."""
    old, page = script_of((OLD / "12.yml").read_text()), {"answer_markdown": "Ask Café Bean, or not"}
    before, now = (script.read_answer("chatgpt", page, SITE, ["Café Bean"]) for script in (old, olostep))
    assert before == {key: value for key, value in now.items() if key != "names"} and now["names"] == ["Café Bean"]
    engine = {"state": "ready", "why": None, "batch": "b-1", "asked_at": "2026-01-01T10:00:00Z", "credits": 3, "seconds": 20}
    for answer in (before, now):
        file = {"version": 1, **FOR, "site": SITE, "questions": [{"id": "q1", "text": FIRST}], "engines": {"chatgpt": {**engine, "answers": [{"id": "q1", "text_asked": FIRST, **answer}]}}}
        kept = read_answers(json.loads(json.dumps(file)), "chatgpt", ASKED["questions"], f"https://{SITE}/", **FOR)
        assert kept["answers"] == [{"id": "q1", **answer}]


def test_the_forms_that_olostep_really_sends(fake, run):
    fake.answers = {("overview", FIRST): OVERVIEW, ("aimode", FIRST): AIMODE, ("chatgpt", FIRST): CHATGPT}
    fake.goto = {"CAESa1": "https://guide.example/cafes"}
    run("send")
    engines = run("collect")[1]["engines"]
    overview, aimode, chatgpt = (engines[name]["answers"][0] for name in ("overview", "aimode", "chatgpt"))
    assert [(s["url"], s["cited"]) for s in overview["sources"]] == [("https://cafe.example/", True), ("https://guide.example/cafes", True)]
    assert (overview["site"], overview["hidden"]) == ("cited", 0)
    # The address is in the text, and the source is another site.
    assert (aimode["site"], aimode["in_sources"], [s["url"] for s in aimode["sources"]]) == ("named", False, ["https://social.example/in/bean"])
    assert aimode["text"].startswith("Bean is a café with a garden in Utrecht. [1]\n")
    # ChatGPT links to it. Olostep's own `cited` is false for all of them.
    assert (chatgpt["site"], chatgpt["searched"]) == ("cited", True)
    assert [(s["url"], s["cited"]) for s in chatgpt["sources"]] == [("https://cafe.example/", True), ("https://social.example/dir/bean", False)]
    assert {(e["credits"], e["seconds"]) for e in engines.values()} == {(6, 27)}


@pytest.mark.parametrize("source, similar", [("cafe.example", True), ("Café Bean", True), ("guide.example", False)])
def test_a_source_without_an_address_is_no_citation(source, similar):
    page = {"answer_markdown": "Try one", "sources": [{"title": "T", "url": "https://www.google.com/goto?url=C", "source": source}]}
    got = olostep.read_answer("overview", page, SITE, ["Café Bean"])
    assert (got["site"], got["sources"], got["hidden"], got["similar"]) == ("absent", [], 1, similar)


@pytest.mark.parametrize("text, clean", [("[Highlight start] A [Highlight end], b", "A, b"), ("- [highlight start]A[Highlight end].", "-A."), ("[Highlights] x", "[Highlights] x")])
def test_marks_of_google_are_no_text(text, clean):
    assert olostep.read_answer("aimode", {"answer_markdown": text}, SITE, [])["text"] == clean


def test_a_job_waits_but_not_for_ever(fake, run):
    fake.slow = {"overview"}
    why, found = run("ask")
    assert why is None and {n: e["state"] for n, e in found["engines"].items()} == {"overview": "waiting", "aimode": "ready", "chatgpt": "ready"}
    fake.slow = set()
    assert run("ask")[1]["engines"]["overview"]["state"] == "ready" and len(fake.paid()) == 3


def test_all_states_of_an_answer(fake, run):
    fake.answers = {
        ("overview", FIRST): NOT_SHOWN,
        ("overview", SECOND): {k: v for k, v in NOT_SHOWN.items() if k != "message"},  # empty without a word: nobody knows
        ("aimode", FIRST): None,
        ("aimode", SECOND): {"answer_markdown": ""},
        ("chatgpt", FIRST): {"answer_markdown": "Go to cafe.example", "web_searched": False},
    }
    run("send")
    fake.ready = False
    why, found = run("collect")
    assert why is None and {e["state"] for e in found["engines"].values()} == {"waiting"}
    fake.ready = True
    del fake.kept[next(i for i in fake.batches["batch_2"]["completed"] if i["custom_id"] == "q2")["retrieve_id"]]
    why, found = run("collect")
    states = {n: [(a["state"], a.get("why") or a.get("site")) for a in e["answers"]] for n, e in found["engines"].items()}
    assert why is None and states == {
        "overview": [("not_shown", None), ("failed", "olostep_form")],
        "aimode": [("failed", "olostep_failed"), ("failed", "olostep_form")],
        "chatgpt": [("answered", "named"), ("gone", "olostep_gone")],
    }
    assert found["engines"]["chatgpt"]["answers"][0]["searched"] is False
    assert [a["text_asked"] for a in found["engines"]["chatgpt"]["answers"]] == [FIRST, SECOND]
    assert len(fake.paid()) == 3


def test_answers_that_olostep_has_no_more_are_not_ordered_again(fake, run):
    run("send")
    fake.batches.clear()
    why, found = run("collect")
    assert why is None and {(e["state"], e["why"]) for e in found["engines"].values()} == {("gone", "olostep_gone")}
    assert run("send")[1] == found and len(fake.paid()) == 3


def test_it_goes_on_where_it_broke_off(fake, run):
    _, sent = run("send")
    fake.first = [("GET /v1/retrieve?retrieve_id=r1", 503, {})] * 3
    why, found = run("collect")
    assert why == "olostep_down"
    assert [e["state"] for e in found["engines"].values()] == ["waiting", "ready", "ready"]
    # Another machine only knows the batches, from Pass.
    known = {"batches": {n: {"batch": e["batch"], "asked_at": e["asked_at"]} for n, e in sent["engines"].items() if n == "overview"}}
    _, again = run("collect", settings=FOR | {"known": known}, out="new.json")
    assert list(again["engines"]) == ["overview"] and again["engines"]["overview"]["state"] == "ready"
    assert again["engines"]["overview"]["asked_at"] == sent["engines"]["overview"]["asked_at"]
    fake.asked.clear()
    assert run("collect")[1]["engines"]["overview"]["state"] == "ready"
    assert sum(path.startswith("/v1/retrieve") for _, path, _ in fake.asked) == 1 and fake.paid() == []


def test_taking_the_questions_back(fake, run):
    run("send")
    fake.first = [("POST /v1/batches/batch_1/cancel", 409, {})]
    why, found = run("cancel")
    assert why == "olostep_refused"
    stopped = [(e["state"], e["canceled"], e["running"]) for e in found["engines"].values()]
    assert stopped == [("stopped", 1, 1), ("stopped", None, None), ("stopped", 1, 1)]


def test_the_file_has_a_limit_and_the_site_stays_in_it(fake, run):
    many = [{"id": f"q{n}", "text": f"Question {n}", "query": f"word {n}"} for n in range(10)]
    sources = [link(f"https://a{n}.example/" + "p" * 900, title="щ" * 300, cited=True) for n in range(150)]
    page = {"answer_markdown": "щ" * 60_000, "sources": [*sources, link("https://cafe.example/", cited=False)]}
    fake.answers = {(engine, q["text"]): page for engine in olostep.ENGINES for q in many}
    asked = ASKED | {"questions": many}
    run("send", asked)
    _, found = run("collect", asked)
    assert len(json.dumps(found, ensure_ascii=False, indent=1).encode()) <= 190_000
    answers = [a for e in found["engines"].values() for a in e["answers"]]
    assert len(answers) == 30
    assert all(a["cut"] and any(s["url"] == "https://cafe.example/" for s in a["sources"]) for a in answers)
    assert all(len(a["sources"]) + a["more_sources"] == 151 for a in answers)


# --- What is asked for --------------------------------------------------------------------


@pytest.mark.parametrize(
    "asked, settings",
    [
        (None, FOR), ({}, FOR), ({"questions": "x"}, FOR), ({"questions": [{"id": "../x", "text": "a", "query": "b"}]}, FOR),
        (ASKED, "x"), (ASKED, {"country": "nl", "language": "nl"}), (ASKED, {"country": "NL", "language": "nl&q=1"}),
    ],
)  # fmt: skip
def test_a_wrong_request_is_not_sent(fake, run, asked, settings):
    assert run("send", asked, settings) == ("olostep_request", {}) and fake.asked == []


def test_there_is_a_limit_for_everything_that_costs(fake, run):
    many = [{"id": f"q{n}", "text": f"{n} " + "x" * 900, "query": f"{n} a b c d e f g"} for n in range(50)]
    run("google", {"questions": [*many, many[0]]})
    searches = [i["url"] for _, path, body in fake.asked if path == "/v1/batches" for i in body["items"]]
    assert len(searches) == 10 and all(len(parse_qs(urlsplit(url).query)["q"][0].split()) == 5 for url in searches)
    fake.asked.clear()
    run("send", {"questions": many}, out="answers.json")
    assert len(fake.paid()) == 3
    items = [i for _, path, body in fake.asked if path == "/v1/batches" for i in body["items"]]
    assert len(items) == 30 and all(len(parse_qs(urlsplit(i["url"]).query)["q"][0]) <= 200 for i in items)


# --- The key ------------------------------------------------------------------------------


@pytest.mark.parametrize("key, reason", [("", "no_olostep_key"), (" \n", "no_olostep_key"), ("ключ", "olostep_key"), ("a\x01b", "olostep_key")])
def test_a_key_that_can_be_none(key, reason):
    with pytest.raises(Trouble) as caught:
        olostep.Olostep(key)
    assert caught.value.reason == reason


def everything(folder: Path) -> str:
    return "".join(f.read_text(errors="replace") for f in folder.rglob("*") if f.is_file())


def test_the_key_is_nowhere(fake, monkeypatch, tmp_path, capsys):
    """Not even when Olostep sends it back, and not when something breaks that nobody has thought of."""
    monkeypatch.setenv("OLOSTEP_API_KEY", KEY)
    for name, data in (("asked", ASKED), ("for", FOR)):
        (tmp_path / name).write_text(json.dumps(data))
    args = ["--site", SITE, "--questions", str(tmp_path / "asked"), "--settings", str(tmp_path / "for"), "--out", str(tmp_path / "out")]
    fake.first = [("GET /user", 200, {}), ("POST /v1/batches", 400, {"detail": f"Bad key {KEY}"})]
    fake.pages = dict.fromkeys(["café garden & wifi", "coffee utrecht price"], results("https://a.example/") | {"organic": [link("https://a.example/") | {"link": f"https://a.example/{KEY}"}]})
    assert olostep.main(["google", *args]) == 1
    assert "pass-reason: secret_found" in (said := capsys.readouterr()).out

    def broken(*_):
        raise ValueError(f"Invalid header value b'Bearer {KEY}'")

    monkeypatch.setenv("OLOSTEP_API_KEY", KEY)
    monkeypatch.setattr(olostep, "send", broken)
    assert olostep.main(["send", *args]) == 1
    more = capsys.readouterr()
    assert more.out.startswith("ValueError in line ") and more.out.endswith("pass-reason: olostep_unknown\n")
    assert KEY not in said.out + said.err + more.out + more.err + everything(tmp_path)


# --- On your own computer -----------------------------------------------------------------


@pytest.fixture
def attempt(fake, monkeypatch, tmp_path, capsys):
    """`python3 olostep.py try …`, and what it says. `answer` is typed when it asks."""
    folder = tmp_path / "olostep-test"

    def attempt(*args: str, answer: str | None = None, key: str = KEY) -> tuple[int, str]:
        def typed(_):
            if answer is None:
                raise AssertionError("It should not ask")
            return answer

        monkeypatch.setattr("builtins.input", typed)
        monkeypatch.setenv("OLOSTEP_API_KEY", key)
        code = olostep.main(["try", "--folder", str(folder), "--every", "0", "--minutes", "0", *args])
        said = capsys.readouterr()
        assert KEY not in said.out + said.err + everything(folder)
        return code, said.out

    attempt.folder = folder
    return attempt


NEW = ["--site", "https://cafe.example", "--country", "nl", "--language", "nl", "--ask", FIRST, "café garden", "--ask", SECOND, "coffee price"]


def test_nothing_is_sent_without_a_yes(fake, attempt):
    code, said = attempt(*NEW, answer="y")
    assert code == 0 and said.endswith("Nothing was sent\n") and fake.asked == []
    # 2 × 1 for Google. 3 for each of 2 questions to 3 assistants, and of the one that is to have no overview.
    assert "At most 23 credits: 2 for Google and 21 for the answers. What is here" in said
    assert all(text in said for text in (FIRST, SECOND, "café garden", "coffee price", "Google AI Overview: youtube"))


def test_it_can_be_left_and_goes_on_without_paying_again(fake, attempt):
    fake.slow = {"overview"}
    fake.answers = {("overview", "youtube"): NOT_SHOWN, ("chatgpt", FIRST): CHATGPT}
    code, said = attempt(*NEW, answer="yes")
    assert code == 0 and "Run the same command later" in said and sorted(fake.paid()) == ["aimode", "chatgpt", "google", "overview", "overview"]
    # The ones that are ready are shown, and with the address that counts.
    assert "  ChatGPT: ready  · credits: 6 · seconds: 27\n" in said and f"{FIRST}: answered cited · https://cafe.example/ · 2 sources" in said
    fake.slow = set()
    fake.asked.clear()
    code, said = attempt()
    assert code == 0 and fake.paid() == [] and "youtube: not_shown" in said
    assert "Credits for all of it, as Olostep says: 23\n" in said  # 2 for Google, 18 and 3 for the assistants
    assert {f.name for f in (attempt.folder / "raw").iterdir()} >= {
        "google-batch.json", "google-1-batch.json", "overview-batch.json", "overview-q1.json", "probe-overview-q1.json", "chatgpt-q2.json"
    }  # fmt: skip
    assert stat.S_IMODE((attempt.folder / "raw" / "google-1-batch.json").stat().st_mode) == 0o600
    # Once it is over, the same command only shows it again.
    fake.asked.clear()
    assert "youtube: not_shown" in attempt(*NEW)[1] and fake.asked == []


def test_a_test_from_before_only_asks_for_what_is_missing(fake, attempt):
    """As the first version has left it: Google has refused the country, and all assistants have answered."""
    attempt(*NEW, answer="yes")
    (attempt.folder / "probe.json").unlink()
    old = json.loads((attempt.folder / "google.json").read_text())
    del old["batch"], old["near"]
    old["searches"] = [{"id": s["id"], "query": s["query"], "state": "failed", "why": "olostep_refused", "retrieve_id": None, "credits": None} for s in old["searches"]]
    (attempt.folder / "google.json").write_text(json.dumps(old))
    answers = json.loads((attempt.folder / "answers.json").read_text())
    for engine in answers["engines"].values():
        del engine["seconds"]
        for one in engine["answers"]:
            del one["hidden"]
    (attempt.folder / "answers.json").write_text(json.dumps(answers))
    raw = (attempt.folder / "raw" / "overview-batch.json").read_bytes()
    fake.asked.clear()
    code, said = attempt(answer="yes")
    assert code == 0 and "At most 5 credits: 2 for Google and 3 for the answers." in said and FIRST not in said.partition("Send it")[0].partition("ordered")[0]
    assert sorted(fake.paid()) == ["google", "overview"]
    assert [i["url"].split("q=")[1][:7] for _, path, b in fake.asked if path == "/v1/batches" for i in b["items"]][0] == "youtube"
    assert json.loads((attempt.folder / "answers.json").read_text()) == answers
    assert (attempt.folder / "raw" / "overview-batch.json").read_bytes() == raw


def test_nobody_says_that_it_was_free_but_olostep(fake, attempt):
    fake.first = [("POST /v1/batches", 200, {"id": "none"}), *[("POST /v1/batches", 400, {"credits_consumed": 0})] * 3]
    fake.first += [("POST /v1/batches", 400, {"credits_consumed": 0}), ("POST /v1/batches", 400, {})]
    said = attempt(*NEW, answer="yes")[1]
    assert "Google AI Mode: failed olostep_refused · credits: not charged" in said
    google = [line.partition("credits: ")[2] for line in said.splitlines() if line.startswith("  Google, all of them")]
    assert google == ["not charged · seconds: unknown", "unknown · seconds: unknown"] and "None" not in said


def test_a_test_with_a_wrong_key_can_be_repeated(fake, attempt):
    fake.first = [("GET /user", 402, WRONG_KEY_TOO)]
    assert attempt(*NEW, answer="yes") == (1, attempt(*NEW, answer="no")[1].replace("Nothing was sent\n", "Olostep does not accept this key\n"))
    assert attempt(*NEW, answer="yes", key="") == (1, "OLOSTEP_API_KEY is empty\n")
    assert fake.paid() == []
