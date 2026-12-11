import pytest

from mw2slob import math_render
from mw2slob.js_host import find_js_runtime


@pytest.fixture(scope="session")
def js_runtime():
    """The JavaScript runtime mw2slob would use"""
    runtime = find_js_runtime()
    if not runtime:
        pytest.skip("no JavaScript runtime (bun, node or deno)")
    return runtime


@pytest.fixture(scope="session")
def math_rendering(js_runtime):
    """What math_render.configure gives for the JavaScript runtime mw2slob
    would use"""
    rendering = math_render.configure(js_runtime)
    config, reason, _ = rendering
    if not config:
        pytest.fail(reason)
    return rendering


@pytest.fixture(scope="session")
def render_config(math_rendering):
    """Config for MathJax in the JavaScript runtime mw2slob would use"""
    config, _, _ = math_rendering
    return config


@pytest.fixture(scope="session")
def renderer(render_config):
    """MathJax in the JavaScript runtime mw2slob would use"""
    renderer = math_render.Renderer(render_config)
    yield renderer
    renderer.close()
