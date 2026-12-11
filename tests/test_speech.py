"""Spoken descriptions of formulas, by MathCAT or Speech Rule Engine."""

import pytest

from mw2slob import math_speech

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


@pytest.mark.parametrize("speaker", ["de", "pt-br"], indirect=True)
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


def test_sre_unknown_language(js_runtime):
    """Rather than speaking English"""
    host = math_speech._open_host(math_speech.SRE, js_runtime)
    try:
        with pytest.raises(math_speech.SpeechError):
            host.call("set_language", "uk")
    finally:
        host.close()


def test_no_speech_rules(js_runtime):
    config, reason = math_speech.configure("uk", js_runtime)
    assert config is None
    assert reason == "no speech rules for uk in MathCAT or Speech Rule Engine"


@pytest.fixture
def sre_broken(monkeypatch, tmp_path):
    monkeypatch.setattr(math_speech, "SRE_JS_HOST", str(tmp_path / "missing.mjs"))


@pytest.mark.parametrize("language", ["it", "uk"])
def test_sre_fails_to_start(sre_broken, js_runtime, language):
    """Leaves the build without speech, rather than stopping it"""
    config, reason = math_speech.configure(language, js_runtime)
    assert config is None
    assert reason.startswith(
        f"no speech rules for {language} in MathCAT; Speech Rule Engine failed to start: "
    )


def test_sre_fails_to_start_mathcat_language(sre_broken, js_runtime):
    config, _ = math_speech.configure("de", js_runtime)
    assert config.engine == math_speech.MATHCAT
