"""Formulas rendered at build time, so dictionaries don't need MathJax.

The MathJax that dictionaries rendered in the browser get runs in a
JavaScript runtime (Bun, Node or Deno) through render/mathjax.mjs, and each
formula's SVG takes the place of its element.
"""

import logging
import os
from dataclasses import dataclass
from typing import List, Optional

from .js_host import JSProcess

log = logging.getLogger(__name__)

RENDER_HOST = os.path.join(os.path.dirname(__file__), "render", "mathjax.mjs")
# MathJax reads an environment variable for its speech rule engine
DENO_PERMISSIONS = ["--allow-read", "--allow-env"]


class MathJaxError(Exception):
    """MathJax couldn't do what was asked; the runtime still works."""


@dataclass(frozen=True)
class Config:
    """What Renderer needs; picklable, for worker processes."""

    js_runtime: str


class Renderer:
    """MathJax in a JavaScript runtime. Anything that goes wrong in it other
    than a MathJaxError may leave the runtime unusable, so the next request
    starts a new one."""

    def __init__(self, config: Config):
        self.config = config
        self.process: Optional[JSProcess] = None

    def close(self):
        if self.process:
            self.process.close()
            self.process = None

    def request(self, request: dict):
        if self.process is None:
            self.process = JSProcess(
                self.config.js_runtime, RENDER_HOST, deno_permissions=DENO_PERMISSIONS
            )
        response = self.process.request(request)
        if response["status"]:
            raise MathJaxError(response["result"])
        return response["result"]

    def render(self, formulas: List[dict]) -> List[Optional[str]]:
        """The HTML of each formula, {"tex", "normalized", "block", "alone",
        "inline", "label"} (see render/mathjax.mjs), or None for one that's
        better rendered in the dictionary reader: one that couldn't be
        rendered, or with text whose width could only be guessed."""
        try:
            results = self.request({"call": "render", "formulas": formulas})
        except Exception:
            log.warning("MathJax failed, restarting it", exc_info=True)
            try:
                self.close()
            except Exception:
                self.process = None
            return [None] * len(formulas)
        for formula, result in zip(formulas, results):
            if "error" in result:
                log.warning("Formula %r not rendered: %s", formula["tex"], result["error"])
        return [None if result.get("estimated") else result.get("html") for result in results]


def configure(js_runtime: Optional[str]):
    """Checks that formulas can be rendered with js_runtime, the path of the
    JavaScript runtime to use.

    Returns (Config for Renderer, what will render them, the stylesheet the
    rendered formulas need), or (None, the reason they won't be, None).
    """
    if not js_runtime:
        return None, "no JavaScript runtime (bun, node or deno)", None
    renderer = Renderer(Config(js_runtime=js_runtime))
    try:
        version = renderer.request({"call": "version"})
        stylesheet = renderer.request({"call": "stylesheet"})
    except Exception as ex:
        log.debug("MathJax unavailable", exc_info=True)
        return None, f"MathJax failed to start in {js_runtime}: {ex}", None
    finally:
        try:
            renderer.close()
        except Exception:
            pass
    return renderer.config, f"MathJax {version} in {js_runtime}", stylesheet
