"""How the command line sets up rendering formulas."""

import argparse

import pytest

from mw2slob import cli, js_host, math_speech, siteinfo


def args(js_runtime=None, math_in_browser=False):
    return argparse.Namespace(js_runtime=js_runtime, math_in_browser=math_in_browser)


@pytest.fixture
def no_js_runtime(monkeypatch):
    monkeypatch.setattr(js_host, "find_js_runtime", lambda runtime=None: None)


def test_no_js_runtime(no_js_runtime):
    with pytest.raises(SystemExit) as exit:
        cli.math_rendering(args())
    assert "no JavaScript runtime" in exit.value.code
    assert "--js-runtime" in exit.value.code
    assert "--math-in-browser" in exit.value.code


def test_no_js_runtime_math_in_browser(no_js_runtime):
    assert cli.math_rendering(args(math_in_browser=True)) is None


@pytest.mark.parametrize("math_in_browser", [False, True])
def test_js_runtime_not_found(math_in_browser):
    with pytest.raises(SystemExit) as exit:
        cli.math_rendering(args(js_runtime="no-such-runtime", math_in_browser=math_in_browser))
    assert exit.value.code == "JavaScript runtime no-such-runtime not found"


def test_mathjax_fails_to_start():
    """As in a runtime that can't run render/mathjax.mjs"""
    with pytest.raises(SystemExit) as exit:
        cli.math_rendering(args(js_runtime="false"))
    assert "MathJax failed to start" in exit.value.code
    assert "--math-in-browser" in exit.value.code


def test_js_runtime(math_rendering):
    config, _, _ = cli.math_rendering(args())
    assert config == math_rendering[0]


def speech_args(*options):
    return cli.arg_parser().parse_args(["dump", "x", *options])


def site(lang: str) -> siteinfo.Info:
    return siteinfo.info(
        {
            "general": {"sitename": "Test", "lang": lang},
            "rightsinfo": {"text": "License", "url": "https://example.org/license"},
        }
    )


def test_no_speech_rules():
    """Rather than build a dictionary whose formulas read-aloud skips"""
    with pytest.raises(SystemExit) as exit:
        cli.math_speech_config(speech_args(), site("uk"))
    assert "spoken descriptions in uk: no speech rules for uk" in exit.value.code
    assert "--math-speech-language" in exit.value.code
    assert "--no-math-speech" in exit.value.code
    assert ", en, " in exit.value.code


def test_no_speech_engine():
    message = cli.speech_unavailable(
        math_speech.SpeechUnavailable("uk", {}, missing=[math_speech.MATHCAT, math_speech.SRE])
    )
    assert message == (
        "Formulas can't be given spoken descriptions in uk: no speech engine available.\n"
        "Either\n"
        "  - install mw2slob[speech], or Bun, Node.js or Deno, making sure it's on PATH,\n"
        "  - give the JavaScript runtime to use with --js-runtime, or\n"
        "  - leave them without spoken descriptions with --no-math-speech"
    )


def test_mathcat_only():
    """Another language MathCAT has, or a JavaScript runtime for Speech Rule
    Engine"""
    message = cli.speech_unavailable(
        math_speech.SpeechUnavailable(
            "uk", {math_speech.MATHCAT: ["en", "de"]}, missing=[math_speech.SRE]
        )
    )
    assert message == (
        "Formulas can't be given spoken descriptions in uk: no speech rules for uk in "
        "MathCAT; Speech Rule Engine needs a JavaScript runtime (bun, node or deno).\n"
        "Either\n"
        "  - have them spoken in another language with --math-speech-language,\n"
        "    one of de, en,\n"
        "  - install Bun, Node.js or Deno, making sure it's on PATH,\n"
        "  - give the JavaScript runtime to use with --js-runtime, or\n"
        "  - leave them without spoken descriptions with --no-math-speech"
    )


def test_engines_fail_to_start():
    """As in a JavaScript runtime that's there but broken, without wasmtime"""
    message = cli.speech_unavailable(
        math_speech.SpeechUnavailable(
            "en",
            {},
            failed=[
                f"{math_speech.MATHCAT} failed to start: boom",
                f"{math_speech.SRE} failed to start: boom",
            ],
        )
    )
    assert message == (
        "Formulas can't be given spoken descriptions in en: MathCAT failed to start: boom; "
        "Speech Rule Engine failed to start: boom.\n"
        "Either\n"
        "  - give another JavaScript runtime with --js-runtime, or\n"
        "  - leave them without spoken descriptions with --no-math-speech"
    )


def test_one_option():
    message = cli.speech_unavailable(math_speech.SpeechUnavailable("en", {}))
    assert message == (
        "Formulas can't be given spoken descriptions in en: no speech engine available.\n"
        "Leave them without spoken descriptions with --no-math-speech."
    )


def test_speech_language_unavailable(monkeypatch):
    """--math-speech-language is checked like the site's language"""

    def configure(site_language, js_runtime, language):
        raise math_speech.SpeechUnavailable(
            language or site_language, {}, missing=[math_speech.MATHCAT, math_speech.SRE]
        )

    monkeypatch.setattr(cli.math_speech, "configure", configure)
    with pytest.raises(SystemExit) as exit:
        cli.math_speech_config(speech_args("--math-speech-language", "en"), site("uk"))
    assert "spoken descriptions in en: no speech engine available" in exit.value.code


def test_math_speech_language():
    config, _ = cli.math_speech_config(speech_args("--math-speech-language", "en"), site("uk"))
    assert (config.language, config.mark_language) == ("en", True)


def test_no_math_speech():
    assert cli.math_speech_config(speech_args("--no-math-speech"), site("uk")) is None


def test_speech_options_exclusive(capsys):
    with pytest.raises(SystemExit):
        speech_args("--no-math-speech", "--math-speech-language", "en")
    assert "not allowed with" in capsys.readouterr().err


@pytest.mark.parametrize("command", [["dump", "x"], ["scrape", "x"]])
def test_option_prefix_rejected(command, capsys):
    """Rather than taken for --no-math-speech"""
    cli.arg_parser().parse_args(command)
    with pytest.raises(SystemExit):
        cli.arg_parser().parse_args([*command, "--no-math"])
    assert "unrecognized arguments: --no-math" in capsys.readouterr().err
