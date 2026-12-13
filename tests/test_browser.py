"""Formulas rendered in the dictionary reader, with MediaWiki.js in Chrome."""

import functools
import http.server
import os
import threading
from dataclasses import dataclass

import pytest

from formulas import (
    FORMULAS,
    LOADING_FORMULAS,
    STYLES_ARTICLE,
    TEXUTIL_FORMULAS,
    UNTYPESET,
    Formula,
    article,
    assert_styles,
    assert_typeset,
    convert_article,
    macro_formulas,
    paragraphs,
    texutil_param,
)

sync_api = pytest.importorskip("playwright.sync_api")

PACKAGE = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, "mw2slob"))
MACROS = macro_formulas()
# Text MathJax's fonts don't cover, which build time leaves for the reader
READER_FORMULAS = {"chinese": Formula(r"\text{中文}")}


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """A server for a directory with the stylesheets and MathJax where a
    dictionary has them, in ~/"""
    root = tmp_path_factory.mktemp("site")
    (root / "~").mkdir()
    for name in ("css", "MathJax"):
        (root / "~" / name).symlink_to(os.path.join(PACKAGE, name))
    (root / "favicon.ico").touch()
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(QuietHandler, directory=root)
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


@pytest.fixture(scope="module")
def chrome():
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="chrome")
        except sync_api.Error as ex:
            pytest.skip(f"Chrome unavailable: {ex}")
        yield browser
        browser.close()


# Not shown in full in test failures
@dataclass(repr=False)
class Page:
    """An article MediaWiki.js rendered: the content of each paragraph and
    indented line, by id, and the messages logged"""

    content: dict
    messages: list


def render(site, chrome, name: str, text: str, **convert_args) -> Page:
    """An article name, the HTML text, converted with convert_args and
    rendered by MediaWiki.js"""
    root, url = site
    (root / f"{name}.html").write_text(convert_article(text, **convert_args), encoding="utf-8")
    page = chrome.new_page()
    messages = []
    page.on("console", lambda message: messages.append(message))
    page.on("pageerror", lambda error: messages.append(error))
    page.goto(f"{url}{name}.html")
    try:
        page.wait_for_function(
            "!document.querySelector('.mwe-math-element[data-tex]')", timeout=10_000
        )
    except sync_api.TimeoutError:
        pass  # The formulas left fail their tests
    content = page.evaluate(
        "Object.fromEntries([...document.querySelectorAll('p[id], dd[id]')]"
        ".map((e) => [e.id, e.innerHTML]))"
    )
    page.close()
    return Page(content, messages)


@pytest.fixture(scope="module")
def page(site, chrome) -> Page:
    return render(
        site,
        chrome,
        "article",
        article(paragraphs({**FORMULAS, **MACROS, **READER_FORMULAS, **TEXUTIL_FORMULAS})),
    )


@pytest.mark.parametrize("id", {**FORMULAS, **READER_FORMULAS})
def test_formula(page, id):
    formula = {**FORMULAS, **READER_FORMULAS}[id]
    assert_typeset(page.content[id], block=formula.display == "block")


@pytest.mark.parametrize("id", MACROS)
def test_macro(page, id):
    assert_typeset(page.content[id])


@pytest.mark.parametrize("id", [texutil_param(id) for id in TEXUTIL_FORMULAS])
def test_texutil(page, id):
    assert_typeset(page.content[id])


@pytest.mark.parametrize("id", LOADING_FORMULAS)
def test_loading_formula(site, chrome, id):
    page = render(site, chrome, id, article(paragraphs({id: LOADING_FORMULAS[id]})))
    assert_typeset(page.content[id])
    assert_nothing_logged(page)


def test_styles(site, chrome):
    page = render(site, chrome, "styles", STYLES_ARTICLE)
    assert_styles(page.content)
    assert_nothing_logged(page)


@pytest.mark.parametrize("native", [False, True], ids=["span", "native"])
def test_speech_lang(site, chrome, native):
    """The language of a formula's spoken description moves to the rendered
    formula with the description"""
    formula = Formula("a", mathml="<mi>a</mi>", native=native)
    page = render(
        site,
        chrome,
        f"speech-lang-{native}",
        article(paragraphs({"f": formula})),
        speak=lambda mathml: "a",
        speech_lang="en",
    )
    assert page.content["f"].startswith("<mjx-container")
    assert 'aria-label="a"' in page.content["f"]
    assert 'lang="en"' in page.content["f"]
    assert_nothing_logged(page)


@pytest.mark.parametrize("id", UNTYPESET)
def test_untypeset(site, chrome, id):
    page = render(site, chrome, id, article(paragraphs({id: UNTYPESET[id]})))
    assert page.content[id].startswith("<math")
    assert ('display="block"' in page.content[id]) == (UNTYPESET[id].display == "block")
    assert UNTYPESET[id].mathml in page.content[id]
    assert_nothing_logged(page)


def test_nothing_logged(page):
    assert_nothing_logged(page)


def assert_nothing_logged(page: Page):
    assert [
        str(message)
        for message in page.messages
        if not isinstance(message, sync_api.ConsoleMessage) or message.type in ("error", "warning")
    ] == []
