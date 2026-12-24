"""Spoken descriptions of formulas, by MathCAT or Speech Rule Engine."""

import os
import shutil

import pytest

from mw2slob import math_speech
from mw2slob.js_host import JS_RUNTIMES, find_js_runtime

FRACTION = "<math><mfrac><mi>a</mi><mi>b</mi></mfrac></math>"
ENGLISH_FRACTION = "a over b"
# As in MediaWiki's HTML, with the TeX as an annotation
ANNOTATED = (
    '<math xmlns="http://www.w3.org/1998/Math/MathML" alttext="{\\displaystyle x^{2}}">'
    "<semantics><mrow><mstyle displaystyle=\"true\" scriptlevel=\"0\">"
    "<msup><mi>x</mi><mn>2</mn></msup></mstyle></mrow>"
    '<annotation encoding="application/x-tex">{\\displaystyle x^{2}}</annotation>'
    "</semantics></math>"
)
# Languages MathCAT has no speech rules for
SRE_LANGUAGES = ["af", "ca", "da", "hi", "it", "ko", "nn"]


@pytest.fixture
def speaker(request, js_runtime):
    config, reason = math_speech.configure(request.param, js_runtime)
    assert config, reason
    speaker = math_speech.open_speaker(config)
    yield speaker
    speaker.close()


@pytest.mark.parametrize("speaker", SRE_LANGUAGES, indirect=True)
def test_sre_language(speaker):
    assert speaker.config.engine == math_speech.SRE
    speech = speaker.speak(FRACTION)
    assert speech
    assert speech != ENGLISH_FRACTION


@pytest.mark.parametrize("speaker", ["it"], indirect=True)
def test_sre_speech(speaker):
    assert speaker.speak(FRACTION) == "a fratto b"
    assert speaker.speak(ANNOTATED) == "x quadrato"


@pytest.mark.parametrize("speaker", ["de"], indirect=True)
def test_mathcat_preferred(speaker):
    assert speaker.config.engine == math_speech.MATHCAT
    assert speaker.speak(FRACTION)


def test_sre_failure(js_runtime, capfd):
    """Leaves the host working, and nothing in the build's output"""
    config, reason = math_speech.configure("it", js_runtime)
    assert config, reason
    speaker = math_speech.open_speaker(config)
    try:
        host = speaker.host
        assert speaker.speak("<math><mi>x</math>") is None
        assert speaker.speak(FRACTION) == "a fratto b"
        assert speaker.host is host
    finally:
        speaker.close()
    assert capfd.readouterr().err == ""


@pytest.mark.parametrize("runtime", JS_RUNTIMES)
def test_sre_runs_on_its_own(runtime, tmp_path, monkeypatch):
    """With nothing but the files mw2slob has, rather than packages or speech
    rules in a node_modules above it, or packages Bun installs when it can't
    find them"""
    path = find_js_runtime(runtime)
    if not path:
        pytest.skip(f"no {runtime}")
    speech_dir = tmp_path / "speech"
    shutil.copytree(os.path.join(math_speech.SPEECH_DIR, "sre"), speech_dir / "sre")
    shutil.copy(math_speech.SRE_JS_HOST, speech_dir)
    monkeypatch.setattr(math_speech, "SRE_JS_HOST", str(speech_dir / "sre.mjs"))
    # Bun installs nothing with a node_modules in the working directory
    (tmp_path / "node_modules").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NODE_PATH", raising=False)
    config, reason = math_speech.configure("it", path)
    speaker = math_speech.open_speaker(config)
    try:
        assert speaker.speak(FRACTION) == "a fratto b"
    finally:
        speaker.close()


def test_sre_unknown_language(js_runtime):
    """Rather than speaking English"""
    host = math_speech._open_host(math_speech.SRE, js_runtime)
    try:
        with pytest.raises(math_speech.SpeechError):
            host.call("set_language", "uk")
    finally:
        host.close()


def test_no_speech_rules(js_runtime):
    with pytest.raises(math_speech.SpeechUnavailable) as raised:
        math_speech.configure("uk", js_runtime)
    assert str(raised.value) == "no speech rules for uk in MathCAT or Speech Rule Engine"
    assert raised.value.language == "uk"
    assert set(raised.value.available) == {math_speech.MATHCAT, math_speech.SRE}
    assert (raised.value.failed, raised.value.missing) == ([], [])
    assert "en" in raised.value.available[math_speech.MATHCAT]
    assert "it" in raised.value.available[math_speech.SRE]


def test_sre_languages_without_braille(js_runtime):
    host = math_speech._open_host(math_speech.SRE, js_runtime)
    try:
        languages = host.call("languages").split()
    finally:
        host.close()
    assert "it" in languages
    assert "nemeth" not in languages
    assert "euro" not in languages


@pytest.mark.parametrize(
    "site_language, language, speech_language, marked",
    [
        ("en", None, "en", False),
        ("uk", "en", "en", True),
        ("de", "de", "de", False),
    ],
)
def test_speech_language(js_runtime, site_language, language, speech_language, marked):
    """Formulas are marked with the speech language when it isn't the
    site's"""
    config, _ = math_speech.configure(site_language, js_runtime, language)
    assert (config.language, config.mark_language) == (speech_language, marked)


def test_speech_language_without_rules(js_runtime):
    with pytest.raises(math_speech.SpeechUnavailable) as raised:
        math_speech.configure("en", js_runtime, "xx")
    assert raised.value.language == "xx"


def test_regional_variant_without_rules(js_runtime):
    """Rather than taken for its base language, which it isn't"""
    with pytest.raises(math_speech.SpeechUnavailable) as raised:
        math_speech.configure("pt-br", js_runtime)
    assert str(raised.value) == "no speech rules for pt-br in MathCAT or Speech Rule Engine"


@pytest.fixture
def sre_broken(monkeypatch, tmp_path):
    monkeypatch.setattr(math_speech, "SRE_JS_HOST", str(tmp_path / "missing.mjs"))


def test_sre_fails_to_start(sre_broken, js_runtime):
    with pytest.raises(math_speech.SpeechUnavailable) as raised:
        math_speech.configure("it", js_runtime)
    assert str(raised.value).startswith("Speech Rule Engine failed to start: ")
    assert raised.value.available == {}
    assert raised.value.missing == []


@pytest.fixture
def no_wasmtime(monkeypatch):
    def unavailable():
        raise ImportError("No module named 'wasmtime'")

    monkeypatch.setattr(math_speech, "WasmtimeHost", unavailable)


def test_no_speech_engine(no_wasmtime):
    """Without wasmtime or a JavaScript runtime"""
    with pytest.raises(math_speech.SpeechUnavailable) as raised:
        math_speech.configure("en")
    assert str(raised.value) == (
        "MathCAT needs mw2slob[speech] or a JavaScript runtime (bun, node or deno); "
        "Speech Rule Engine needs a JavaScript runtime (bun, node or deno)"
    )
    assert raised.value.available == {}
    assert raised.value.missing == [math_speech.MATHCAT, math_speech.SRE]


@pytest.fixture
def wasmtime_only(monkeypatch, js_runtime):
    """MathCAT runs as with wasmtime, without a JavaScript runtime given"""
    monkeypatch.setattr(
        math_speech,
        "WasmtimeHost",
        lambda: math_speech.JSHost(
            js_runtime,
            math_speech.MATHCAT_JS_HOST,
            math_speech.MATHCAT_WASM,
            deno_permissions=["--allow-read"],
        ),
    )


def test_sre_language_without_js_runtime(wasmtime_only):
    with pytest.raises(math_speech.SpeechUnavailable) as raised:
        math_speech.configure("it")
    assert str(raised.value) == "Speech Rule Engine needs a JavaScript runtime (bun, node or deno)"
    assert raised.value.available == {}
    assert raised.value.missing == [math_speech.SRE]


def test_mathcat_language_without_js_runtime(wasmtime_only):
    config, _ = math_speech.configure("de")
    assert config.engine == math_speech.MATHCAT


def test_sre_fails_to_start_mathcat_language(sre_broken, js_runtime):
    config, _ = math_speech.configure("de", js_runtime)
    assert config.engine == math_speech.MATHCAT
