"""How convert() hands formulas to the renderer, and the article it makes of
what the renderer gives back."""

from formulas import Formula, article, convert_article, paragraphs
from mw2slob import convert


def formulas_to_render(body: str) -> list:
    """The formulas convert() asks to render in an article with body."""
    asked = []

    def render(formulas):
        asked.extend(formulas)
        return ["<svg></svg>"] * len(formulas)

    convert_article(article(body), render)
    return asked


def test_math_source():
    [formula] = formulas_to_render(f"<p>{Formula('a+b').html()}</p>")
    assert formula["tex"] == "a+b"


def test_chem_typeset_as_ce():
    [formula] = formulas_to_render(f"<p>{Formula('H2O', name='chem').html()}</p>")
    assert formula["tex"] == r"\ce{H2O}"


def test_normalized_tex():
    unbraced = Formula(r"\frac ab", normalized=r"{\displaystyle {\frac {a}{b}}}")
    [formula] = formulas_to_render(f"<p>{unbraced.html()}</p>")
    assert formula["normalized"] == r"{\displaystyle {\frac {a}{b}}}"


def test_block():
    block, block_attr, inline_attr, plain = formulas_to_render(
        paragraphs(
            {
                "block": Formula("a", display="block", block_class=True),
                "block-attr": Formula("a", display="block"),
                "inline-attr": Formula("a", display="inline"),
                "plain": Formula("a"),
            }
        )
    )
    assert block["block"]
    assert block_attr["block"]
    assert not inline_attr["block"]
    assert not plain["block"]


def test_alone():
    alone, in_text = formulas_to_render(
        f"<dl><dd>{Formula('a').html()}</dd></dl><p>Text {Formula('b').html()} text</p>"
    )
    assert alone["alone"]
    assert not in_text["alone"]


def test_inline():
    inline_attr, block_attr, plain = formulas_to_render(
        paragraphs(
            {
                "inline-attr": Formula("a", display="inline"),
                "block-attr": Formula("a", display="block"),
                "plain": Formula("a"),
            }
        )
    )
    assert inline_attr["inline"]
    assert not block_attr["inline"]
    assert not plain["inline"]


def test_rendered_at_build_time():
    converted = convert_article(
        article(f"<p>{Formula('a').html()}</p>"), lambda formulas: ['<svg id="rendered"></svg>']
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


def test_rendered_in_reader():
    converted = convert_article(article(f"<p>{Formula('a').html()}</p>"))
    assert 'data-tex="a"' in converted
    assert convert.MATH_JAX_SCRIPTS in converted
    assert convert.MATHJAX_STYLESHEET_LINK not in converted
