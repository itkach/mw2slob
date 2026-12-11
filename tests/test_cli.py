"""How the command line sets up rendering formulas."""

import argparse

import pytest

from mw2slob import cli, js_host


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


@pytest.mark.parametrize("command", [["dump", "x"], ["scrape", "x"]])
def test_option_prefix_rejected(command, capsys):
    """Rather than taken for --no-math-speech"""
    cli.arg_parser().parse_args(command)
    with pytest.raises(SystemExit):
        cli.arg_parser().parse_args([*command, "--no-math"])
    assert "unrecognized arguments: --no-math" in capsys.readouterr().err
