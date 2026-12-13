"""Articles with formulas as MediaWiki's HTML has them, for the tests."""

import html
import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Optional

import lxml.html
import pytest

from mw2slob import convert
from mw2slob.js_host import find_js_runtime

HERE = os.path.dirname(__file__)


@dataclass
class Formula:
    """A formula's <math> or <chem> as MediaWiki has it: extsrc, its source;
    normalized, the TeX MediaWiki normalized it to; display, its display
    attribute; block_class, whether its element has mwe-math-element-block;
    mathml, the MathML MediaWiki gives for it, without the <math> element;
    native, whether it's in MediaWiki's native MathML output, which has the
    <math> element, without alttext, as the formula's element."""

    extsrc: str
    name: str = "math"
    display: Optional[str] = None
    normalized: Optional[str] = None
    block_class: bool = False
    mathml: str = "<mrow></mrow>"
    native: bool = False

    def html(self) -> str:
        data_mw = {"name": self.name, "body": {"extsrc": self.extsrc}}
        if self.display:
            data_mw["attrs"] = {"display": self.display}
        block = self.display == "block"
        if self.native:
            display = ' display="block"' if block else ""
            return (
                '<math xmlns="http://www.w3.org/1998/Math/MathML" class="mwe-math-element'
                f' mwe-math-element-{"block" if self.block_class else "inline"}"{display}'
                f' typeof="mw:Extension/math" data-mw="{html.escape(json.dumps(data_mw))}">'
                f"{self.mathml}</math>"
            )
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
    return "".join(
        f'<p id="{html.escape(id)}">{formula.html()}</p>' for id, formula in formulas.items()
    )


def convert_article(text: str, render=None, speak=None, speech_lang=None) -> str:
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
    return convert.convert(
        params, [], {}, {}, speak=speak, render=render, speech_lang=speech_lang
    ).decode("utf-8")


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
    "native": Formula(r"\frac{a}{b}", mathml="<mfrac><mi>a</mi><mi>b</mi></mfrac>", native=True),
    "native-block": Formula(
        r"\sum_{n=0}^\infty x^n", display="block", block_class=True, native=True
    ),
    "native-chem": Formula("H3C-COOH -> H3C-COO- + H+", name="chem", native=True),
}

# Formulas MathJax can't typeset, either their TeX or the normalized TeX,
# which MediaWiki did, by id: in native MathML, as on ukwiki's Chebyshev
# polynomials page, with no normalized TeX, and with a triple bond after a
# charge, which mhchem took when Mathoid made the MathML, as on ukwiki's
# Diazomethane page
UNTYPESET = {
    "untypeset-native": Formula(
        r"\frac1\sqrt{1-x^2}",
        mathml="<mfrac><mn>1</mn>"
        "<msqrt><mn>1</mn><mo>-</mo><msup><mi>x</mi><mn>2</mn></msup></msqrt></mfrac>",
        native=True,
    ),
    "untypeset-span": Formula(
        "CH2- -N+#N",
        name="chem",
        normalized=r"{\displaystyle {\ce {CH2- -N+#N}}}",
        mathml="<mrow><msubsup><mtext>CH</mtext><mn>2</mn><mo>-</mo></msubsup><mo>-</mo>"
        "<msup><mtext>N</mtext><mo>+</mo></msup><mo>#</mo><mtext>N</mtext></mrow>",
    ),
    "untypeset-span-block": Formula(
        "CH2- -N+#N",
        name="chem",
        display="block",
        block_class=True,
        normalized=r"{\displaystyle {\ce {CH2- -N+#N}}}",
        mathml="<mtext>N</mtext>",
    ),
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


# MediaWiki's table of the TeX it takes: each command, environment and named
# color, with how MediaWiki renders it. Copied from
# https://github.com/wikimedia/mediawiki-extensions-Math/blob/master/src/WikiTexVC/texutil.json
# at effe543 (2026-12-05); a newer one may have commands to add to texvc.mjs.
with open(os.path.join(HERE, "texutil.json"), encoding="utf-8") as f:
    TEXUTIL = json.load(f)

# Usages the table doesn't tell
TEXUTIL_USAGES = {
    # The line break, as its callback, crLaTeX, has it
    "\\": r"a \\ b",
    # The backslash as a delimiter
    r"\\": r"\left\\ a \right.",
    r"\limits": r"\sum\limits_a^b",
    r"\nolimits": r"\sum\nolimits_a^b",
    r"\above": r"{a \above 1pt b}",
    r"\abovewithdelims": r"{a \abovewithdelims() 1pt b}",
    r"\begin{alignedat}": r"\begin{alignedat}{2} a & b \end{alignedat}",
    r"\genfrac": r"\genfrac(){0pt}{0}{a}{b}",
    r"\hdashline": r"\begin{array}{c} a \\ \hdashline b \end{array}",
    r"\lower": r"\lower{2mu}{a}",
    r"\raise": r"\raise{2mu}{a}",
    r"\sideset": r"\sideset{_a}{^b}\sum",
}

# TeX of TEXUTIL that MathJax doesn't take, which none of the 297,283
# formulas in the whole Simple English and ukwiki dumps uses: commands it
# doesn't have, and the backslash as a delimiter
TEXUTIL_UNSUPPORTED = {
    r"\\",
    r"\'",
    r"\bbFont",
    r"\bond",
    r"\ca",
    r"\scr",
    r"\xLeftrightharpoons",
    r"\xRightleftharpoons",
    r"\xleftrightarrow",
    r"\xrightleftharpoons",
}

# Commands of TEXUTIL for characters MathJax's fonts lack, which build time
# leaves for the reader
TEXUTIL_LEFT_FOR_READER = {r"\circledS"}


def texutil_usage(name: str, entry: dict) -> str:
    """TeX using a command or named color of TEXUTIL as MediaWiki would
    take it."""
    if name in TEXUTIL_USAGES:
        return TEXUTIL_USAGES[name]
    if "color" in entry:
        return rf"{{\color{{{name}}} a}}"
    environment = re.fullmatch(r"\\begin\{(\w+)\}", name)
    if environment:
        return rf"\begin{{{environment[1]}}} a & b \\ c & d \end{{{environment[1]}}}"
    callback = entry.get("callback")
    if isinstance(callback, list):
        callback = callback[0]
    if entry.get("definecolor_function"):
        return r"\definecolor{c}{rgb}{0,0,1}{\color{c} a}"
    if entry.get("color_function"):
        # Blue, as red is what assert_typeset takes for an undefined macro
        return f"{{{name}{{blue}} a}}"
    if entry.get("left_function") or entry.get("right_function"):
        return r"\left( a \right)"
    if entry.get("hline_function"):
        return rf"\begin{{array}}{{c}} a \\ {name} b \end{{array}}"
    if callback == "over":
        return f"{{a {name}() b}}" if name.endswith("withdelims") else f"{{a {name} b}}"
    if callback == "makeBig":
        return f"{name}("
    if callback == "hskip":
        return f"a {name}{{2mu}} b"
    if entry.get("declaration"):
        return f"{{{name} a}}"
    # Enough arguments for any other command, which those taking fewer, or
    # none, typeset as they are
    return f"{name}{{a}}{{b}}{{c}}{{d}}"


# A formula using each command and named color of TEXUTIL, by id
TEXUTIL_FORMULAS = {
    f"texutil-{name}": Formula(texutil_usage(name, entry))
    for name, entry in TEXUTIL.items()
    if name.startswith("\\") or "color" in entry
}


def texutil_param(id: str):
    """id of TEXUTIL_FORMULAS as a test parameter, expected to fail for TeX
    in TEXUTIL_UNSUPPORTED"""
    if texutil_name(id) in TEXUTIL_UNSUPPORTED:
        return pytest.param(id, marks=pytest.mark.xfail(strict=True, reason="MathJax doesn't take it"))
    return id


def texutil_name(id: str) -> str:
    """The command or named color of TEXUTIL an id of TEXUTIL_FORMULAS is for"""
    return id.removeprefix("texutil-")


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
