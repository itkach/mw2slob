"""Articles with formulas as MediaWiki's HTML has them, for the tests."""

import html
import json
import os
import subprocess
from dataclasses import dataclass
from typing import Optional

import lxml.html

from mw2slob import convert
from mw2slob.js_host import find_js_runtime

HERE = os.path.dirname(__file__)


@dataclass
class Formula:
    """A formula's <math> or <chem> as MediaWiki has it: extsrc, its source;
    normalized, the TeX MediaWiki normalized it to; display, its display
    attribute; block_class, whether its element has mwe-math-element-block;
    mathml, the MathML MediaWiki gives for it, without the <math> element."""

    extsrc: str
    name: str = "math"
    display: Optional[str] = None
    normalized: Optional[str] = None
    block_class: bool = False
    mathml: str = "<mrow></mrow>"

    def html(self) -> str:
        data_mw = {"name": self.name, "body": {"extsrc": self.extsrc}}
        if self.display:
            data_mw["attrs"] = {"display": self.display}
        block = self.display == "block"
        alttext = self.normalized or self.extsrc
        return (
            f'<span class="mwe-math-element{" mwe-math-element-block" if self.block_class else ""}"'
            f' typeof="mw:Extension/math" data-mw="{html.escape(json.dumps(data_mw))}">'
            f'<span class="mwe-math-mathml-{"display" if block else "inline"} mwe-math-mathml-a11y"'
            ' style="display: none;"><math xmlns="http://www.w3.org/1998/Math/MathML"'
            f' alttext="{html.escape(alttext)}"><semantics>{self.mathml}'
            f'<annotation encoding="application/x-tex">{html.escape(alttext)}</annotation>'
            "</semantics></math></span>"
            f'<img src="https://wikimedia.org/api/rest_v1/media/math/render/svg/0"'
            f' class="mwe-math-fallback-image-{"display" if block else "inline"}"'
            f' aria-hidden="true" alt="{html.escape(alttext)}"></span>'
        )


def article(body: str) -> str:
    return f"<html><head><title>Test</title></head><body><section>{body}</section></body></html>"


def paragraphs(formulas: dict) -> str:
    """Each formula, keyed by id, alone in a paragraph with that id."""
    return "".join(f'<p id="{id}">{formula.html()}</p>' for id, formula in formulas.items())


def convert_article(text: str, render=None) -> str:
    params = convert.ConvertParams(
        title="Test",
        aliases=[],
        text=text,
        rtl=False,
        server="",
        articlepath="",
        site_articlepath="",
        encoding="utf-8",
        remove_embedded_bg="",
        ensure_ext_image_urls=False,
    )
    return convert.convert(params, [], {}, {}, render=render).decode("utf-8")


def by_id(converted: str) -> dict:
    """The content of each element with an id in a converted article."""
    doc = lxml.html.fromstring(converted)
    return {
        element.get("id"): "".join(lxml.html.tostring(child, encoding="unicode") for child in element)
        for element in doc.iter()
        if element.get("id")
    }


def texvc_macros() -> dict:
    """texvc.mjs's macro table, read with the JavaScript runtime, or nothing
    without one."""
    runtime = find_js_runtime()
    if not runtime:
        return {}
    command = [runtime]
    if os.path.basename(runtime).startswith("deno"):
        command += ["run", "--allow-read"]
    command.append(os.path.join(HERE, "texvc_macros.mjs"))
    return json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)


def macro_formulas() -> dict:
    """A formula using each texvc.mjs macro, with an argument x for each
    parameter it takes."""
    formulas = {}
    for name, definition in sorted(texvc_macros().items()):
        params = definition[1] if isinstance(definition, list) else 0
        formulas[f"macro-{name}"] = Formula("\\" + name + "{x}" * params)
    return formulas


# Formulas the renderers have to typeset without error, by id
FORMULAS = {
    # MediaWiki typesets <chem> as \ce{...}
    "chem": Formula("H3C-COOH -> H3C-COO- + H+", name="chem"),
    "math-chem": Formula(r"\ce{A <=> B}"),
    "pu": Formula(r"\pu{123 kJ/mol}"),
    "cancel": Formula(r"\cancel{a} + \bcancel{b} + \xcancel{c} + \cancelto{0}{d}"),
    "intent": Formula(r"\intent{x^2}{power(x,2)} + 1"),
    # MediaWiki takes arguments without braces, which MathJax can't make
    # sense of here, but can of the TeX MediaWiki normalized this to
    "unbraced": Formula(
        r"\frac\mathit{a}\mathit{b}",
        normalized=r"{\displaystyle {\frac {\mathit {a}}{\mathit {b}}}}",
    ),
    # Block formulas, some marked only by the display attribute
    "block": Formula(r"\sum_{n=0}^\infty x^n", display="block", block_class=True),
    "block-attr": Formula(r"\sum_{n=0}^\infty x^n", display="block"),
}

# Formulas that load a MathJax extension themselves, each typeset in a
# MathJax that hasn't loaded it yet: in one with FORMULAS, those before them
# would have, as would any other macro in the same formula
LOADING_FORMULAS = {
    # mhchem's arrows, outside \ce
    arrow: Formula(rf"A \{arrow} B")
    for arrow in (
        "longrightleftharpoons",
        "longRightleftharpoons",
        "longLeftrightharpoons",
        "longleftrightarrows",
    )
}


def assert_typeset(content: str, block: bool = False):
    """That content is a formula MathJax typeset without error or undefined
    macros, which it draws in red, as display math if block."""
    assert content.startswith("<mjx-container"), content[:200]
    assert "data-mjx-error" not in content
    assert 'fill="red"' not in content
    container = content[: content.index(">")]
    assert ('display="true"' in container) == block


# A sum, whose limits go above and below it in display style: alone in an
# indented line, and so in display style, but in text style when marked
# inline, as MediaWiki typesets it, and in text
SUM = r"\sum_{n=0}^\infty x^n"
STYLES_ARTICLE = article(
    f'<dl><dd id="alone">{Formula(SUM).html()}</dd>'
    f'<dd id="inline-alone">{Formula(SUM, display="inline").html()}</dd></dl>'
    f'<p id="in-text">Text {Formula(SUM).html()} text</p>'
)


def svg_size(content: str) -> tuple:
    """The size of the first formula in content, which tells display style
    from text style"""
    svg = lxml.html.fragment_fromstring(content, create_parent=True).find(".//svg")
    return svg.get("width"), svg.get("height"), svg.get("style")


def assert_styles(content: dict):
    """That of STYLES_ARTICLE's formulas, by id in content, only the one
    alone and not marked inline is in display style"""
    assert svg_size(content["inline-alone"]) == svg_size(content["in-text"])
    assert svg_size(content["alone"]) != svg_size(content["in-text"])
