import pytest

from mw2slob import math_render
from mw2slob.js_host import find_js_runtime


@pytest.fixture(scope="session")
def render_config():
    """Config for MathJax in the JavaScript runtime mw2slob would use"""
    runtime = find_js_runtime()
    if not runtime:
        pytest.skip("no JavaScript runtime (bun, node or deno)")
    config, reason, _ = math_render.configure(runtime)
    if not config:
        pytest.fail(reason)
    return config


@pytest.fixture(scope="session")
def renderer(render_config):
    """MathJax in the JavaScript runtime mw2slob would use"""
    renderer = math_render.Renderer(render_config)
    yield renderer
    renderer.close()
