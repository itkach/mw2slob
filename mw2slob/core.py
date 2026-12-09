import logging
import multiprocessing
import os
import sys
import time
from datetime import timedelta
from typing import Iterable
from typing import List
from typing import Mapping
from typing import Optional
from typing import Tuple

import slob

from . import convert
from . import js_host
from . import math_render
from . import math_speech
from . import siteinfo as si

times = {}


def begin(name):
    times[name] = time.time()


def end(name):
    t0 = times.pop(name)
    dt = timedelta(seconds=int(time.time() - t0))
    return dt


def p(text):
    sys.stdout.write(text)
    sys.stdout.flush()


def default_observer():
    def observer(e):
        if e.name == "begin_finalize":
            p("\nFinished adding content in %s" % end("content"))
            p("\nFinalizing...")
            begin("finalize")
        if e.name == "end_finalize":
            p("\nFinalized in %s" % end("finalize"))
        elif e.name == "begin_resolve_aliases":
            p("\nResolving aliases...")
            begin("aliases")
        elif e.name == "end_resolve_aliases":
            p("\nResolved aliases in %s" % end("aliases"))
        elif e.name == "begin_sort":
            p("\nSorting...")
            begin("sort")
        elif e.name == "end_sort":
            p(" sorted in %s" % end("sort"))

    return observer


class Defaults:
    compression = "lzma2"
    workdir = "."
    min_bin_size = 384
    observer = default_observer()
    no_math = False
    math_in_browser = False
    no_math_speech = False
    js_runtime = None
    html_encoding = "utf-8"


log = logging.getLogger(__name__)

HTML_CHARSET_TMPL = "text/html;charset={0}"

# With JavaScript modules (MathJax/*.mjs), as such in every JavaScript runtime
MIME_TYPES = {**slob.MIME_TYPES, "mjs": slob.MIME_JS}


SELECTORS = []
INTERWIKI: Mapping[str, str] = {}
NAMESPACES: Mapping[str, str] = {}
SPEECH: Optional[math_speech.Config] = None
SPEAKER: Optional[math_speech.Speaker] = None
RENDER: Optional[math_render.Config] = None
RENDERER: Optional[math_render.Renderer] = None


def speak(mathml: str) -> Optional[str]:
    global SPEAKER, SPEECH
    if SPEECH is None:
        return None
    try:
        if SPEAKER is None:
            SPEAKER = math_speech.open_speaker(SPEECH)
        return SPEAKER.speak(mathml)
    except Exception:
        log.exception("Math speech unavailable")
        SPEECH = SPEAKER = None
        return None


def render(formulas: List[dict]) -> List[Optional[str]]:
    global RENDERER
    if RENDERER is None:
        RENDERER = math_render.Renderer(RENDER)
    return RENDERER.render(formulas)


def process_initializer(css_selectors, interwikimap, namespaces, speech, render):
    global SPEECH, RENDER
    logging.basicConfig()
    SPEECH = speech
    RENDER = render
    for css_selector in css_selectors:
        if ":contains(" in css_selector:
            # selectors using :contains() can't be reused,
            # don't create instance here
            SELECTORS.append(css_selector)
        else:
            # creating selector instances for each article
            # appears to be expensive, create them once per process
            SELECTORS.append(convert.CSSSelector(css_selector))
    for item in interwikimap:
        prefix = item.get("prefix")
        url = item.get("url")
        if prefix and url:
            INTERWIKI[prefix] = url
    for item in namespaces.values():
        canonical = item.get("canonical")
        name = item.get("*")
        ns_id = item.get("id")
        if ns_id:
            if canonical:
                NAMESPACES[canonical] = ns_id
                NAMESPACES[canonical.lower()] = ns_id
            if name:
                NAMESPACES[name] = ns_id
                NAMESPACES[name.lower()] = ns_id


def safe_convert(
    params: convert.ConvertParams,
) -> Tuple[str, Iterable[str], Optional[bytes], Optional[str]]:
    text = params.text
    title = params.title
    aliases = params.aliases
    try:
        if text is None:
            return title, aliases, b"", None
        html = convert.convert(
            params,
            SELECTORS,
            NAMESPACES,
            INTERWIKI,
            speak if SPEECH else None,
            render if RENDER else None,
        )
        return title, aliases, html, None
    except KeyboardInterrupt:
        raise
    except Exception as ex:
        log.exception("Failed to convert %r", title)
        return title, aliases, None, str(ex)


def run(
    slb: slob.Writer,
    articles: Iterable[convert.ConvertParams],
    filters: Iterable[str],
    interwikimap: Iterable[Mapping[str, str]],
    namespaces: Mapping[str, dict],
    html_encoding: str,
    speech: Optional[math_speech.Config] = None,
    render: Optional[math_render.Config] = None,
) -> int:
    """Adds the converted articles to slb. Returns how many of them have
    formulas rendered in the dictionary reader."""
    pool = multiprocessing.Pool(
        None,
        process_initializer,
        [filters, interwikimap, namespaces, speech, render],
    )
    html_content_type = HTML_CHARSET_TMPL.format(html_encoding)
    math_jax_marker = convert.MATH_JAX_MARKER.encode(html_encoding)
    math_in_reader = 0
    try:
        resulti = pool.imap_unordered(safe_convert, articles, chunksize=100)
        for title, aliases, text, error in resulti:
            if error:
                print(f"F {title}")
            else:
                if text:
                    keys = [title]
                    if aliases:
                        keys += aliases
                    slb.add(text, *keys, content_type=html_content_type)
                    if math_jax_marker in text:
                        math_in_reader += 1
                    print(f"S {title} ({len(text)})")
                else:
                    print(f"E {title}")
    except KeyboardInterrupt:
        log.warn("User interrupted")
    except:
        log.exception("")
        raise
    finally:
        pool.terminate()
    return math_in_reader


def create_slob(
    outname: str,
    info: si.Info,
    articles: Iterable[convert.ConvertParams],
    content_dirs: Optional[List[str]] = None,
    compression=Defaults.compression,
    workdir=Defaults.workdir,
    min_bin_size=Defaults.min_bin_size,
    no_math=Defaults.no_math,
    math_in_browser=Defaults.math_in_browser,
    no_math_speech=Defaults.no_math_speech,
    js_runtime=Defaults.js_runtime,
    observer=Defaults.observer,
    tags: Optional[Mapping[str, str]] = None,
    html_encoding=Defaults.html_encoding,
    filters: Iterable[str] = (),
):

    with slob.create(
        outname,
        compression=compression,
        workdir=workdir,
        min_bin_size=min_bin_size * 1024,
        observer=observer,
    ) as slb:
        begin("content")
        # create tags
        slb.tag("license.name", "")
        slb.tag("license.url", "")
        slb.tag("created.by", "")
        slb.tag("copyright", "")

        begin("all")

        # override article source
        if tags:
            for (name, value) in tags.items():
                slb.tag(name, value)

        js_runtime_path = js_host.find_js_runtime(js_runtime)
        if js_runtime and not js_runtime_path:
            log.warning("JavaScript runtime %s not found", js_runtime)

        render = None
        if not no_math:
            if math_in_browser:
                p("Math: rendered in the browser\n")
            else:
                render, description, stylesheet = math_render.configure(js_runtime_path)
                if render:
                    p(f"Math: rendered at build time, {description}\n")
                    slb.add(
                        stylesheet.encode("utf-8"),
                        convert.MATHJAX_STYLESHEET,
                        content_type="text/css",
                    )
                else:
                    p(f"Math: rendered in the browser, {description}\n")

        speech = None
        if not no_math and not no_math_speech:
            speech, description = math_speech.configure(info.sitelang, js_runtime_path)
            p(f"Math speech: {description if speech else 'off, ' + description}\n")

        math_in_reader = run(
            slb,
            articles,
            filters,
            info.interwikimap,
            info.namespaces,
            html_encoding,
            speech,
            render,
        )

        include_built_in = {"js", "css", "images"}

        if render and math_in_reader:
            p(
                f"\nMath: some formulas in {math_in_reader} articles are better "
                "rendered in the dictionary reader, including MathJax\n"
            )
        if not no_math and (not render or math_in_reader):
            include_built_in.add("MathJax")

        content_dir = os.path.dirname(__file__)
        slob.add_dir(
            slb,
            content_dir,
            include_only=include_built_in,
            prefix="~/",
            mime_types=MIME_TYPES,
        )
        if content_dirs:
            for content_dir in content_dirs:
                slob.add_dir(slb, content_dir)

    p("\nAll done in %s\n" % end("all"))
