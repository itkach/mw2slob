"""Spoken descriptions of formulas, so dictionary readers can read them aloud.

MathCAT (https://github.com/daisy/MathCAT), compiled to WebAssembly by
update-mathcat, turns a formula's MathML into speech. The module runs in
wasmtime when that is installed, otherwise in a JavaScript runtime (Bun,
Node or Deno) through speech/mathcat.mjs.
"""

import importlib.metadata
import logging
import os
from dataclasses import dataclass
from typing import Optional

from .js_host import JSProcess

log = logging.getLogger(__name__)

SPEECH_DIR = os.path.join(os.path.dirname(__file__), "speech")
MATHCAT_WASM = os.path.join(SPEECH_DIR, "mathcat.wasm")
MATHCAT_JS_HOST = os.path.join(SPEECH_DIR, "mathcat.mjs")


class MathCATError(Exception):
    """MathCAT reported an error; the host still works."""


class WasmtimeHost:
    """Runs mathcat.wasm in this process."""

    def __init__(self):
        import wasmtime

        self.store = wasmtime.Store()
        module = wasmtime.Module.from_file(self.store.engine, MATHCAT_WASM)
        self.exports = wasmtime.Instance(self.store, module, []).exports(self.store)
        self.memory = self.exports["memory"]
        self.description = f"wasmtime {importlib.metadata.version('wasmtime')}"

    def close(self):
        pass

    def call(self, name: str, text: Optional[str] = None) -> str:
        if text is None:
            status = self.exports[name](self.store)
        else:
            data = text.encode()
            ptr = self.exports["alloc"](self.store, len(data))
            self.memory.write(self.store, data, ptr)
            status = self.exports[name](self.store, ptr, len(data))
        ptr = self.exports["result_ptr"](self.store)
        length = self.exports["result_len"](self.store)
        result = self.memory.read(self.store, ptr, ptr + length).decode()
        if status:
            raise MathCATError(result)
        return result


class JSHost:
    """Runs mathcat.wasm in a JavaScript runtime subprocess."""

    def __init__(self, runtime: str):
        self.process = JSProcess(
            runtime, MATHCAT_JS_HOST, MATHCAT_WASM, deno_permissions=["--allow-read"]
        )
        self.description = runtime

    def close(self):
        self.process.close()

    def call(self, name: str, text: Optional[str] = None) -> str:
        request = {"call": name}
        if text is not None:
            request["text"] = text
        response = self.process.request(request)
        if response["status"]:
            raise MathCATError(response["text"])
        return response["text"]


@dataclass(frozen=True)
class Config:
    """What open_speaker() needs; picklable, for worker processes."""

    language: str
    js_runtime: Optional[str]


class Speaker:
    """MathCAT set to config.language, in host or in a host opened for config.

    Anything that goes wrong in the host other than a MathCATError, such as a
    panic in MathCAT, which traps in wasm, may leave it unusable, so the next
    formula gets a new host.
    """

    def __init__(self, config: Config, host=None):
        self.config = config
        self._start(host)
        self.description = (
            f"MathCAT {self.host.call('version')} in {self.host.description},"
            f" language {config.language}"
        )

    def _start(self, host=None):
        self.host = host or _open_host(self.config.js_runtime)
        self.host.call("set_language", self.config.language)

    def close(self):
        if self.host:
            self.host.close()
            self.host = None

    def speak(self, mathml: str) -> Optional[str]:
        if self.host is None:
            self._start()
        try:
            return " ".join(self.host.call("speak", mathml).split()) or None
        except MathCATError as ex:
            log.debug("No speech for %s: %s", mathml, ex)
        except Exception:
            log.warning("MathCAT failed on %s, restarting it", mathml, exc_info=True)
            try:
                self.close()
            except Exception:
                self.host = None
        return None


def _open_host(js_runtime: Optional[str]):
    try:
        return WasmtimeHost()
    except Exception as ex:
        log.debug("wasmtime unavailable: %s", ex)
    if js_runtime:
        return JSHost(js_runtime)
    return None


def match_language(language: str, available: list) -> Optional[str]:
    """The MathCAT language for a site language: the same language, or
    failing that its base language (pt for pt-br)."""
    language = language.lower()
    for candidate in (language, language.split("-")[0]):
        if candidate in available:
            return candidate
    return None


def configure(site_language: str, js_runtime: Optional[str] = None):
    """Checks that speech can be generated for site_language, with wasmtime
    or js_runtime, the path of the JavaScript runtime to use, if any.

    Returns (Config for open_speaker(), what will generate the speech), or
    (None, the reason there will be no speech).
    """
    host = _open_host(js_runtime)
    if host is None:
        return None, (
            "install mw2slob[speech] or a JavaScript runtime (bun, node or deno)"
        )
    try:
        language = match_language(site_language, host.call("languages").split())
        if language is None:
            return None, f"MathCAT has no speech rules for {site_language}"
        config = Config(language=language, js_runtime=js_runtime)
        description = Speaker(config, host).description
    finally:
        host.close()
    return config, description


def open_speaker(config: Config) -> Speaker:
    return Speaker(config)
