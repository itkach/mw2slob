"""How convert() hands formulas to the renderer, and the article it makes of
what the renderer gives back."""

import lxml.html
import pytest

from formulas import Formula, article, convert_article, paragraphs
from mw2slob import convert

# Whether formulas are in MediaWiki's native MathML output (see Formula)
both_forms = pytest.mark.parametrize("native", [False, True], ids=["span", "native"])


def formulas_to_render(body: str) -> list:
    """The formulas convert() asks to render in an article with body."""
    asked = []

    def render(formulas):
        asked.extend(formulas)
        return ["<svg></svg>"] * len(formulas)

    convert_article(article(body), render)
    return asked


@both_forms
def test_math_source(native):
    [formula] = formulas_to_render(f"<p>{Formula('a+b', native=native).html()}</p>")
    assert formula["tex"] == "a+b"


@both_forms
def test_chem_typeset_as_ce(native):
    [formula] = formulas_to_render(f"<p>{Formula('H2O', name='chem', native=native).html()}</p>")
    assert formula["tex"] == r"\ce{H2O}"


def test_normalized_tex():
    unbraced = Formula(r"\frac ab", normalized=r"{\displaystyle {\frac {a}{b}}}")
    [formula] = formulas_to_render(f"<p>{unbraced.html()}</p>")
    assert formula["normalized"] == r"{\displaystyle {\frac {a}{b}}}"


@both_forms
def test_block(native):
    block, block_attr, inline_attr, plain = formulas_to_render(
        paragraphs(
            {
                "block": Formula("a", display="block", block_class=True, native=native),
                "block-attr": Formula("a", display="block", native=native),
                "inline-attr": Formula("a", display="inline", native=native),
                "plain": Formula("a", native=native),
            }
        )
    )
    assert block["block"]
    assert block_attr["block"]
    assert not inline_attr["block"]
    assert not plain["block"]


@both_forms
def test_alone(native):
    a, b = Formula("a", native=native), Formula("b", native=native)
    alone, in_text = formulas_to_render(
        f"<dl><dd>{a.html()}</dd></dl><p>Text {b.html()} text</p>"
    )
    assert alone["alone"]
    assert not in_text["alone"]


@both_forms
def test_inline(native):
    inline_attr, block_attr, plain = formulas_to_render(
        paragraphs(
            {
                "inline-attr": Formula("a", display="inline", native=native),
                "block-attr": Formula("a", display="block", native=native),
                "plain": Formula("a", native=native),
            }
        )
    )
    assert inline_attr["inline"]
    assert not block_attr["inline"]
    assert not plain["inline"]


@both_forms
def test_rendered_at_build_time(native):
    converted = convert_article(
        article(f"<p>{Formula('a', native=native).html()}</p>"),
        lambda formulas: ['<svg id="rendered"></svg>'],
    )
    assert '<svg id="rendered"></svg>' in converted
    assert "mwe-math-element" not in converted
    assert convert.MATHJAX_STYLESHEET_LINK in converted
    assert convert.MATH_JAX_SCRIPTS not in converted


def test_left_for_reader():
    """Formulas the renderer gives no HTML for are left for MathJax in the
    dictionary reader"""
    converted = convert_article(
        article(f"<p>{Formula('a').html()}</p><p>{Formula('b').html()}</p>"),
        lambda formulas: ["<svg></svg>", None],
    )
    assert 'data-tex="b"' in converted
    assert 'data-tex="a"' not in converted
    assert convert.MATH_JAX_SCRIPTS in converted


@both_forms
def test_speech_of_mathml(native):
    """The formula's MathML alone is spoken, without the text after it"""
    spoken = []
    formula = Formula("a", mathml="<mi>a</mi>", native=native)
    convert_article(
        article(f"<p>Before {formula.html()} after.</p>"),
        lambda formulas: ["<svg></svg>"] * len(formulas),
        speak=lambda mathml: spoken.append(mathml) or "a",
    )
    [mathml] = spoken
    assert mathml.startswith("<math") and mathml.endswith("</math>")
    assert "<mi>a</mi>" in mathml


@both_forms
@pytest.mark.parametrize("speech_lang", [None, "en"])
def test_speech_lang_rendered(native, speech_lang):
    """A formula rendered at build time is marked with the language of its
    spoken description, if it isn't the article's"""
    asked = []

    def render(formulas):
        asked.extend(formulas)
        return ["<svg></svg>"] * len(formulas)

    formula = Formula("a", mathml="<mi>a</mi>", native=native)
    convert_article(
        article(f"<p>{formula.html()}</p>"), render, speak=lambda mathml: "a", speech_lang=speech_lang
    )
    [formula] = asked
    assert (formula["label"], formula["lang"]) == ("a", speech_lang)


@both_forms
def test_speech_lang_in_reader(native):
    """A formula left for the dictionary reader keeps the language of its
    spoken description for wiki2jax.mjs to move to the rendered formula"""
    formula = Formula("a", mathml="<mi>a</mi>", native=native)
    converted = convert_article(
        article(f"<p>{formula.html()}</p>"), speak=lambda mathml: "a", speech_lang="en"
    )
    [item] = lxml.html.fromstring(converted).cssselect(".mwe-math-element")
    assert (item.get("aria-label"), item.get("lang")) == ("a", "en")


def error(formulas):
    """MathJax's rendering of TeX it can't make sense of"""
    return ['<svg data-mjx-error="x"></svg>'] * len(formulas)


@both_forms
@pytest.mark.parametrize("block", [False, True], ids=["inline", "block"])
def test_tex_error(native, block):
    """A formula whose TeX MathJax renders only as an error is left as its
    MathML"""
    formula = Formula(
        "a", mathml="<mi>a</mi>", native=native, display="block" if block else None
    )
    converted = convert_article(
        article(f'<p id="p">Before {formula.html()} after.</p>'),
        error,
        speak=lambda mathml: "a",
        speech_lang="en",
    )
    [p] = lxml.html.fromstring(converted).xpath('//p[@id="p"]')
    assert (p.text, len(p), p[0].tag, p[0].tail) == ("Before ", 1, "math", " after.")
    assert (p[0].get("display") == "block") == block
    content = lxml.html.tostring(p[0], encoding="unicode")
    assert 'aria-label="a"' in content
    assert 'lang="en"' in content
    assert "<mi>a</mi>" in content
    assert "data-mjx-error" not in content
    assert "data-tex" not in content
    assert "display: none" not in content
    assert convert.MATH_JAX_SCRIPTS not in converted


def test_tex_error_without_mathml():
    converted = convert_article(article('<p><img class="tex" alt="a"></p>'), error)
    assert '<svg data-mjx-error="x"></svg>' in converted


def test_mathml_kept():
    formula = Formula("a", mathml="<mfrac><mi>a</mi><mi>b</mi></mfrac>", native=True)
    converted = convert_article(article(f"<p>{formula.html()}</p>"))
    assert "<mfrac><mi>a</mi><mi>b</mi></mfrac></math>" in converted


def test_bdi_and_svg_kept():
    converted = convert_article(
        article('<p><bdi>a</bdi><svg><g><text>b</text></g></svg></p>')
    )
    assert "<bdi>a</bdi>" in converted
    assert "<svg><g><text>b</text></g></svg>" in converted


@both_forms
def test_rendered_in_reader(native):
    converted = convert_article(article(f"<p>{Formula('a', native=native).html()}</p>"))
    assert 'data-tex="a"' in converted
    assert convert.MATH_JAX_SCRIPTS in converted
    assert convert.MATHJAX_STYLESHEET_LINK not in converted
