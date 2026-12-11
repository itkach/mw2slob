"""Formulas rendered at build time, with MathJax in a JavaScript runtime."""

import pytest

from mw2slob import math_render

from formulas import (
    FORMULAS,
    LOADING_FORMULAS,
    STYLES_ARTICLE,
    Formula,
    assert_styles,
    article,
    assert_typeset,
    by_id,
    convert_article,
    macro_formulas,
    paragraphs,
)

MACROS = macro_formulas()


@pytest.fixture(scope="module")
def rendered(renderer):
    """The rendered formulas of an article with FORMULAS and MACROS, by id"""
    return by_id(convert_article(article(paragraphs({**FORMULAS, **MACROS})), renderer.render))


@pytest.mark.parametrize("id", FORMULAS)
def test_formula(rendered, id):
    assert_typeset(rendered[id], block=FORMULAS[id].display == "block")


@pytest.mark.parametrize("id", LOADING_FORMULAS)
def test_loading_formula(render_config, id):
    renderer = math_render.Renderer(render_config)
    try:
        converted = convert_article(article(paragraphs({id: LOADING_FORMULAS[id]})), renderer.render)
    finally:
        renderer.close()
    assert_typeset(by_id(converted)[id])


@pytest.mark.parametrize("id", MACROS)
def test_macro(rendered, id):
    assert_typeset(rendered[id])


def test_styles(renderer):
    assert_styles(by_id(convert_article(STYLES_ARTICLE, renderer.render)))


def test_unbraced_needs_normalized(renderer):
    """What test_formula's unbraced is there for: without the normalized TeX,
    MathJax can't make sense of it"""
    [html] = renderer.render(
        [{"tex": FORMULAS["unbraced"].extsrc, "normalized": None, "block": False, "alone": True, "label": None}]
    )
    assert "data-mjx-error" in html


def test_undefined_macro_drawn_red(renderer):
    """What assert_typeset relies on to find undefined macros"""
    [html] = renderer.render(
        [{"tex": r"\undefinedmacro", "normalized": None, "block": False, "alone": False, "label": None}]
    )
    assert 'fill="red"' in html


def test_label(renderer):
    [html] = renderer.render(
        [{"tex": "a+b", "normalized": None, "block": False, "alone": False, "label": "a plus b"}]
    )
    assert 'aria-label="a plus b"' in html


def test_estimated_text_left_for_reader(renderer):
    """Text in a script MathJax's fonts don't cover is drawn with the page's
    font, whose width MathJax can't know at build time"""
    chinese = Formula(r"\text{中文}")
    converted = convert_article(article(f"<p>{chinese.html()}</p>"), renderer.render)
    assert "data-tex=" in converted
