"""Spoken descriptions of formulas, so dictionary readers can read them aloud.

MathCAT (https://github.com/daisy/MathCAT), compiled to WebAssembly by
update-mathcat, turns a formula's MathML into speech. The module runs in
wasmtime when that is installed, otherwise in a JavaScript runtime (Bun,
Node or Deno) through speech/mathcat.mjs.

For languages MathCAT has no speech rules for, Speech Rule Engine
(https://github.com/Speech-Rule-Engine/speech-rule-engine), installed by
update-sre, does the same in a JavaScript runtime through speech/sre.mjs.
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
SRE_JS_HOST = os.path.join(SPEECH_DIR, "sre.mjs")

MATHCAT = "MathCAT"
SRE = "Speech Rule Engine"
# In the order they're preferred in, for a language both have speech rules for
ENGINES = (MATHCAT, SRE)


class SpeechError(Exception):
    """The speech engine reported an error; the host still works."""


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
            raise SpeechError(result)
        return result


class JSHost:
    """Runs a speech engine in a JavaScript runtime subprocess, through a
    script answering requests as speech/mathcat.mjs does."""

    def __init__(self, runtime: str, script: str, *args: str, deno_permissions):
        self.process = JSProcess(
            runtime, script, *args, deno_permissions=deno_permissions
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
            raise SpeechError(response["text"])
        return response["text"]


@dataclass(frozen=True)
class Config:
    """What open_speaker() needs; picklable, for worker processes."""

    engine: str
    language: str
    js_runtime: Optional[str]


class Speaker:
    """config.engine set to config.language, in host or in a host opened for
    config.

    Anything that goes wrong in the host other than a SpeechError, such as a
    panic in MathCAT, which traps in wasm, may leave it unusable, so the next
    formula gets a new host.
    """

    def __init__(self, config: Config, host=None):
        self.config = config
        self._start(host)
        self.description = (
            f"{config.engine} {self.host.call('version')} in {self.host.description},"
            f" language {config.language}"
        )

    def _start(self, host=None):
        self.host = host or _open_host(self.config.engine, self.config.js_runtime)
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
        except SpeechError as ex:
            log.debug("No speech for %s: %s", mathml, ex)
        except Exception:
            log.warning(
                "%s failed on %s, restarting it", self.config.engine, mathml, exc_info=True
            )
            try:
                self.close()
            except Exception:
                self.host = None
        return None


def _open_host(engine: str, js_runtime: Optional[str]):
    """A host running engine, or None if there's nothing to run it in."""
    if engine == MATHCAT:
        try:
            return WasmtimeHost()
        except Exception as ex:
            log.debug("wasmtime unavailable: %s", ex)
    if not js_runtime:
        return None
    if engine == MATHCAT:
        return JSHost(
            js_runtime, MATHCAT_JS_HOST, MATHCAT_WASM, deno_permissions=["--allow-read"]
        )
    # Speech Rule Engine reads an environment variable for where its speech
    # rules are
    return JSHost(js_runtime, SRE_JS_HOST, deno_permissions=["--allow-read", "--allow-env"])


def match_language(language: str, available: list) -> Optional[str]:
    """The speech engine's language for a site language: the same language,
    or failing that its base language (pt for pt-br)."""
    language = language.lower()
    for candidate in (language, language.split("-")[0]):
        if candidate in available:
            return candidate
    return None


def configure(site_language: str, js_runtime: Optional[str] = None):
    """Checks that speech can be generated for site_language, with the first
    of ENGINES that has speech rules for it, run in wasmtime or js_runtime,
    the path of the JavaScript runtime to use, if any. An engine that fails
    to start is passed over.

    Returns (Config for open_speaker(), what will generate the speech), or
    (None, the reason there will be no speech).
    """
    no_rules, problems = [], []
    for engine in ENGINES:
        try:
            host = _open_host(engine, js_runtime)
            if host is None:
                continue
            try:
                language = match_language(site_language, host.call("languages").split())
                if language:
                    config = Config(engine=engine, language=language, js_runtime=js_runtime)
                    return config, Speaker(config, host).description
            finally:
                host.close()
            no_rules.append(engine)
        except Exception as ex:
            log.debug("%s failed to start", engine, exc_info=True)
            problems.append(f"{engine} failed to start: {ex}")
    if not js_runtime:
        if not no_rules and not problems:
            return None, (
                "install mw2slob[speech] or a JavaScript runtime (bun, node or deno)"
            )
        problems.append(f"{SRE} needs a JavaScript runtime (bun, node or deno)")
    if no_rules:
        problems.insert(0, f"no speech rules for {site_language} in {' or '.join(no_rules)}")
    return None, "; ".join(problems)


def open_speaker(config: Config) -> Speaker:
    return Speaker(config)
