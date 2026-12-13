"""Dictionaries create_slob makes: MathJax goes into them only for formulas
rendered in the dictionary reader."""

import pytest
import slob

from formulas import Formula, article
from mw2slob import convert, core, js_host, math_speech, siteinfo


def info(lang: str):
    return siteinfo.info(
        {
            "general": {"sitename": "Test", "lang": lang},
            "rightsinfo": {"text": "License", "url": "https://example.org/license"},
        }
    )


def build(
    path, bodies: dict, math_rendering=None, lang="en", speech=False, speech_language=None
) -> dict:
    """The content of a dictionary at path, for a site in lang, with an
    article of each body, by key; with speech, formulas get spoken
    descriptions, in speech_language, by default lang"""
    articles = [
        convert.ConvertParams(
            title=title,
            aliases=[],
            text=article(body),
            rtl=False,
            server="",
            articlepath="",
            site_articlepath="",
            encoding="utf-8",
            remove_embedded_bg="",
            ensure_ext_image_urls=False,
        )
        for title, body in bodies.items()
    ]
    core.create_slob(
        str(path),
        info(lang),
        articles,
        workdir=str(path.parent),
        # Faster than lzma2, with MathJax's files
        compression="zlib",
        math_rendering=math_rendering,
        speech=math_speech.configure(lang, js_host.find_js_runtime(None), speech_language)
        if speech
        else None,
    )
    with slob.open(str(path)) as s:
        return {blob.key: blob.content for blob in s}


def has_mathjax(content: dict) -> bool:
    return "~/MathJax/MediaWiki.js" in content


def test_no_formulas(tmp_path):
    assert not has_mathjax(build(tmp_path / "test.slob", {"Text": "<p>Text</p>"}))


def test_formulas_in_reader(tmp_path):
    content = build(tmp_path / "test.slob", {"Math": f"<p>{Formula('a+b').html()}</p>"})
    assert has_mathjax(content)
    assert "~/MathJax/LICENSE.txt" in content
    assert b'data-tex="a+b"' in content["Math"]


def test_formulas_at_build_time(tmp_path, math_rendering):
    content = build(
        tmp_path / "test.slob", {"Math": f"<p>{Formula('a+b').html()}</p>"}, math_rendering
    )
    assert not has_mathjax(content)
    assert b"<mjx-container" in content["Math"]


def test_formulas_left_for_reader(tmp_path, math_rendering):
    chinese = Formula(r"\text{中文}")
    content = build(tmp_path / "test.slob", {"Math": f"<p>{chinese.html()}</p>"}, math_rendering)
    assert has_mathjax(content)


@pytest.mark.parametrize("native", [False, True], ids=["span", "native"])
def test_math_speech(tmp_path, js_runtime, native):
    """In a language only Speech Rule Engine has speech rules for"""
    fraction = Formula(
        r"\frac{a}{b}", mathml="<mfrac><mi>a</mi><mi>b</mi></mfrac>", native=native
    )
    content = build(
        tmp_path / "test.slob", {"Math": f"<p>{fraction.html()}</p>"}, lang="it", speech=True
    )
    assert b'aria-label="a fratto b"' in content["Math"]
    assert b'lang="' not in content["Math"]


@pytest.mark.parametrize("native", [False, True], ids=["span", "native"])
def test_math_speech_in_another_language(tmp_path, math_rendering, native):
    """For a site in a language there are no speech rules for"""
    fraction = Formula(
        r"\frac{a}{b}", mathml="<mfrac><mi>a</mi><mi>b</mi></mfrac>", native=native
    )
    content = build(
        tmp_path / "test.slob",
        {"Math": f"<p>{fraction.html()}</p>"},
        math_rendering,
        lang="uk",
        speech=True,
        speech_language="en",
    )
    assert b'aria-label="a over b"' in content["Math"]
    assert b'lang="en"' in content["Math"]
