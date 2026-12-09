"""Scripts mw2slob runs in a JavaScript runtime (Bun, Node or Deno)."""

import json
import os
import shutil
import subprocess
from typing import Optional

JS_RUNTIMES = ("bun", "node", "deno")


def find_js_runtime(runtime: Optional[str] = None) -> Optional[str]:
    """Path of the given JavaScript runtime (name or path), or of the first
    of JS_RUNTIMES found on PATH."""
    for name in (runtime,) if runtime else JS_RUNTIMES:
        path = shutil.which(name)
        if path:
            return path
    return None


class JSProcess:
    """script running in runtime, answering each JSON request written to its
    stdin with a JSON response on a line of its stdout. deno_permissions are
    what Deno, which grants nothing by default, has to allow it."""

    def __init__(self, runtime: str, script: str, *args: str, deno_permissions=()):
        command = [runtime]
        if os.path.basename(runtime).startswith("deno"):
            command += ["run", *deno_permissions]
        command += [script, *args]
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        )
        self.runtime = runtime

    def close(self):
        self.process.stdin.close()
        self.process.wait()

    def request(self, request: dict) -> dict:
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f"{self.runtime} exited")
        return json.loads(line)
