import collections
import functools
import json
import logging
import math
import re
import typing
from typing import Callable
from typing import Iterable
from typing import List
from typing import Mapping
from typing import Optional
from typing import Tuple
from urllib.parse import quote
from urllib.parse import unquote
from urllib.parse import urlparse
from urllib.parse import urlunparse

import cssutils
import lxml.etree
import lxml.html
import lxml.html.clean
from lxml.cssselect import CSSSelector
from lxml.html import builder as E
from lxml.html.soupparser import fromstring

EM = E.ElementMaker()

CSSSelector = functools.partial(CSSSelector, translator="html")

log = logging.getLogger(__name__)

ConvertParams = collections.namedtuple(
    "ConvertParams",
    [
        "title",
        "aliases",
        "text",
        "rtl",
        "server",
        # actual article path in article html,
        # differs from site article path in HTML dumps
        "articlepath",
        # external article path, as in online version
        "site_articlepath",
        "encoding",
        "remove_embedded_bg",
        "ensure_ext_image_urls",
    ],
)

NEWLINE_RE = re.compile(r"[\n]{2,}")

# Modern MediaWiki (1.41+) marks up a formula as <span class="mwe-math-element">
# holding its MathML and a fallback image, or, with native MathML output, as
# <math class="mwe-math-element">, the MathML itself; either has the TeX
# source in its data-mw attribute's body.extsrc
# Legacy (old MediaWiki) math used <img class="tex"> and related elements
SEL_MW_MATH_ELEMENT = CSSSelector("span.mwe-math-element, math.mwe-math-element")
SEL_IMG_TEX = CSSSelector('img.tex,img[class*="mwe-math-fallback"]')
SEL_MATH_FALLBACK_IMG = CSSSelector('img[class*="mwe-math-fallback"]')
SEL_MATHML = CSSSelector("math")
# What wiki2jax.mjs renders besides formula elements with data-tex
SEL_LEGACY_MATH = CSSSelector("img.tex[alt], img.mwe-math-fallback-image-inline[alt]")
SEL_A_NEW = CSSSelector("a.new")
SEL_A_HREF_CITE = CSSSelector('a[href^="#cite"]')
SEL_A_IPA = CSSSelector("span.IPA>a")
# Match both modern (mwe-math-element) and legacy math elements
SEL_MATH = CSSSelector(
    "span.mwe-math-element, math.mwe-math-element, "
    "img.tex, .mwe-math-fallback-png-display, "
    ".mwe-math-fallback-image-inline, "
    ".mwe-math-fallback-png-inline, "
    ".mwe-math-fallback-source-display,"
    ".mwe-math-fallback-source-inline, "
    "strong.texerror"
)
SEL_HREF = CSSSelector("[href]")
SEL_SRC = CSSSelector("[src]")
SEL_ELEMENT_STYLE = CSSSelector("[style]")
SEL_GEO_NONDEFAULT = CSSSelector(".geo-nondefault")
SEL_GEO_MICROFORMAT = CSSSelector(".geo")
SEL_GEO_GEO_DMS = CSSSelector(".geo-geo-dms")

# Enterprise HTML dump
SEL_ONLINE_LINK = CSSSelector('link[rel="dc:isVersionOf"]')
SEL_DOCUMENT_BASE = CSSSelector("base")
SEL_HEAD = CSSSelector("head")
SEL_WITH_DATA_MW_ATTR = CSSSelector("[data-mw]")
SEL_WITH_DATA_MW_SECTION_ID = CSSSelector("section[data-mw-section-id]")
SEL_WITH_ATTR_ID = CSSSelector("[id]")
SEL_WITH_ATTR_TYPEOF = CSSSelector("[typeof]")
SEL_WITH_ATTR_ABOUT = CSSSelector("[about]")
SEL_WITH_ATTR_TITLE = CSSSelector("[title]")
SEL_A_WITH_ATTR_REL = CSSSelector("a[rel]")
SEL_A_AUTONUMBER = CSSSelector("a.autonumber")
SEL_LINKS_ELEMENTS = CSSSelector("link")
SEL_A_MAP = CSSSelector("a.mw-kartographer-map")

SEL_H2 = CSSSelector("h2")
SEL_H3 = CSSSelector("h3")

CLEANER = lxml.html.clean.Cleaner(
    comments=True,
    scripts=True,
    javascript=True,
    style=False,
    links=False,
    meta=True,
    processing_instructions=True,
    embedded=True,
    page_structure=True,
    safe_attrs_only=False,
    # Its list of tags has <math> and <svg> but not the elements in them, nor
    # <bdi> or <rb>, which MediaWiki's HTML has: formulas' MathML, the SVG of
    # charts, and the rest; it has no tags MediaWiki didn't make
    remove_unknown_tags=False,
)


IMG_EXTENSIONS = {"jpg", "jpeg", "png", "svg", "gif", "bmp"}


def is_image(path):
    """
    >>> is_image('/a/bb/ccc/file.jpg')
    True

    >>> is_image('/a/jpg')
    False

    >>> is_image('/a/jpg.pdf')
    False

    """
    parts = path.rsplit(".", 1)
    if len(parts) == 2:
        ext = parts[1].lower()
        return ext in IMG_EXTENSIONS
    return False


def replace_article_path(articlepath, site_articlepath, relative_url):
    """
    >>> replace_article_path("./", "/wiki/", "./File:xyz.jpg")
    '/wiki/File:xyz.jpg'
    >>> replace_article_path("/wiki/", "/wiki/", "/images//8/87/Tango-edit-clear.png")
    '/images//8/87/Tango-edit-clear.png'
    >>> replace_article_path("/wiki/", "/wiki/", "/wiki/File:xyz.jpg")
    '/wiki/File:xyz.jpg'
    """
    if relative_url.startswith(articlepath):
        stripped_articlepath = relative_url[len(articlepath) :]
        return f"{site_articlepath}{stripped_articlepath}"
    return relative_url


def mk_ext_url(server, articlepath, site_articlepath, relative_url):
    return "".join(
        (server, replace_article_path(articlepath, site_articlepath, relative_url))
    )


# Calculate Openstreet map tile coordinates x and y from geo coordinates
# https://wiki.openstreetmap.org/wiki/Slippy_map_tilenames#Lon..2Flat._to_tile_numbers_2
def deg2num(lat_deg, lon_deg, zoom):
    lat_rad = math.radians(lat_deg)
    n = 2.0**zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return (xtile, ytile)


# Wikimedia's image scalers now reject hotlinked thumbnail requests
# for any width other than these standard sizes (a request for any
# other width gets a 404 "Use thumbnail sizes listed on ..." error
# page instead of an image) - see
# https://www.mediawiki.org/wiki/Common_thumbnail_sizes
# Enterprise HTML dumps still embed the pre-standardization widths
# (e.g. 440px, matching a 220px display width at 2x pixel density),
# so those need rounding up to the nearest standard width to load.
STANDARD_THUMB_WIDTHS = (20, 40, 60, 120, 250, 330, 500, 960, 1280, 1920, 3840)

THUMB_WIDTH_RE = re.compile(r"/(\d+)(px-[^/]+)$")


def round_up_thumb_width(width):
    """
    >>> round_up_thumb_width(440)
    500
    >>> round_up_thumb_width(500)
    500
    >>> round_up_thumb_width(5000)
    3840
    """
    for w in STANDARD_THUMB_WIDTHS:
        if width <= w:
            return w
    return STANDARD_THUMB_WIDTHS[-1]


def fix_thumb_width(path):
    """
    >>> fix_thumb_width('/wikipedia/commons/thumb/2/26/x.jpg/440px-x.jpg')
    '/wikipedia/commons/thumb/2/26/x.jpg/500px-x.jpg'
    >>> fix_thumb_width('/wikipedia/commons/thumb/2/26/x.jpg/500px-x.jpg')
    '/wikipedia/commons/thumb/2/26/x.jpg/500px-x.jpg'
    >>> fix_thumb_width('/wikipedia/commons/2/26/x.jpg')
    '/wikipedia/commons/2/26/x.jpg'
    """
    m = THUMB_WIDTH_RE.search(path)
    if not m:
        return path
    width = int(m.group(1))
    new_width = round_up_thumb_width(width)
    if new_width == width:
        return path
    start, end = m.span(1)
    return path[:start] + str(new_width) + path[end:]


def convert_url(
    url,
    server=None,
    articlepath="/wiki/",
    site_articlepath=None,
    namespaces=None,
    interwiki=None,
    ensure_ext_image_urls=False,
    title=None,
):
    """
    >>> convert_url('/wiki/ABC#xyz')
    'ABC#xyz'

    >>> convert_url('/wiki/ABC/123#xyz')
    'ABC%2F123#xyz'

    >>> convert_url('/ABC', articlepath='/')
    'ABC'

    >>> convert_url('./ABC', articlepath='./')
    'ABC'

    >>> convert_url('./ABC', articlepath='./', server="http://simple.wikipedia.org")
    'ABC'

    >>> convert_url('//example.com/ABC', articlepath='/')
    'http://example.com/ABC'


    >>> convert_url('ABC')
    'ABC'

    >>> convert_url('w:ABC', interwiki=dict(w='http://en.wikipedia.org/wiki/$1'))
    'http://en.wikipedia.org/wiki/ABC'

    >>> convert_url('/wiki/%D0%A4%D0%B0%D0%B9%D0%BB:ABC.gif', server='http://ru.wikipedia.org', namespaces={'Файл'})
    'http://ru.wikipedia.org/wiki/%D0%A4%D0%B0%D0%B9%D0%BB:ABC.gif'

    >>> convert_url('http://images.uncyclomedia.co/uncyclopedia/en/thumb/a/ac/Melone-Cesare-Borgia-BR600.jpg/300px-Melone-Cesare-Borgia-BR600.jpg')
    'http://images.uncyclomedia.co/uncyclopedia/en/thumb/a/ac/Melone-Cesare-Borgia-BR600.jpg/300px-Melone-Cesare-Borgia-BR600.jpg'

    >>> convert_url('/wiki/%D0%A4%D0%B0%D0%B9%D0%BB:ABC.gif', server='http://ru.wikipedia.org', ensure_ext_image_urls=True)
    'http://ru.wikipedia.org/wiki/%D0%A4%D0%B0%D0%B9%D0%BB:ABC.gif'

    >>> convert_url('/wiki/Ab_Def#xyz', title='Ab Def')
    '#xyz'

    >>> convert_url('http://たてかべ和也：Tatekabe%20Kazuya')
    'http://たてかべ和也：Tatekabe%20Kazuya'

    """
    if site_articlepath is None:
        site_articlepath = articlepath
    if namespaces is None:
        namespaces = {}
    if interwiki is None:
        interwiki = {}
    try:
        parsed = urlparse(url)._asdict()
    except ValueError:
        # Malformed links, such as a host name with a full-width colon, are
        # left as they are
        return url

    if parsed["netloc"]:
        if not parsed["scheme"]:
            parsed["scheme"] = "http"
        if parsed["netloc"].endswith("upload.wikimedia.org"):
            parsed["path"] = fix_thumb_width(parsed["path"])
        return urlunparse(tuple(parsed.values()))

    path = parsed["path"]

    if ensure_ext_image_urls and is_image(path):
        return mk_ext_url(server, articlepath, site_articlepath, url)

    if parsed["query"]:
        path += "?" + parsed["query"]

    if path.startswith(articlepath):
        path = path[len(articlepath) :]
        if ":" in path:
            prefix, _ = path.split(":", 1)
            prefix = unquote(prefix)
            if prefix in namespaces and server:
                # Replace links to non-article namespaces
                # like Categories or  Appendix with external links
                return mk_ext_url(server, articlepath, site_articlepath, url)
    else:
        prefix = parsed["scheme"]
        if prefix and prefix in interwiki:
            url_template = interwiki[prefix]
            parsed_interwiki = urlparse(url_template)._asdict()
            parsed_interwiki["path"] = parsed_interwiki["path"].replace("$1", path)
            parsed_interwiki["fragment"] = parsed["fragment"]
            if not parsed_interwiki["scheme"]:
                parsed_interwiki["scheme"] = "http"
            return urlunparse(tuple(parsed_interwiki.values()))

    if title and parsed["fragment"] and title.replace(" ", "_") == path:
        # it's a footnote, get rid of article's own path -
        # works in a browser but confuses aard2-android
        parsed["path"] = ""
    else:
        parsed["path"] = (
            path.replace("/", "%2F").replace(":", "%3A").replace("_", "%20")
        )

    return urlunparse(tuple(parsed.values()))


def convert_srcset(value, **kwargs):
    """
    >>> convert_srcset('mdn-logo-HD.png 2x, mdn-logo-small.png 15w, mdn-banner-HD.png 100w 2x')
    'mdn-logo-HD.png 2x, mdn-logo-small.png 15w, mdn-banner-HD.png 100w 2x'

    >>> convert_srcset('//example.com/mdn-logo-HD.png 2x, //example.com/mdn-logo-small.png 15w')
    'http://example.com/mdn-logo-HD.png 2x, http://example.com/mdn-logo-small.png 15w'

    >>> convert_srcset('http://example.com/mdn-logo-HD.png 2x, //example.com/mdn-logo-small.png 15w')
    'http://example.com/mdn-logo-HD.png 2x, http://example.com/mdn-logo-small.png 15w'

    >>> convert_srcset('http://example.com/mdn-logo-HD.png 2x, http://example.com/mdn-logo-small.png 15w')
    'http://example.com/mdn-logo-HD.png 2x, http://example.com/mdn-logo-small.png 15w'

    >>> convert_srcset("https://maps.wikimedia.org/img/osm-intl,12,a,a,270x200@2x.png?lang=en&amp;domain=simple.wikipedia.org&amp;title=Rebeuvelier&amp;groups=_69ef66da20df012d8c85e16fa2be4e060917327c")
    'https://maps.wikimedia.org/img/osm-intl,12,a,a,270x200@2x.png?lang=en&amp;domain=simple.wikipedia.org&amp;title=Rebeuvelier&amp;groups=_69ef66da20df012d8c85e16fa2be4e060917327c'
    """
    parts = value.split(", ")
    converted = []
    for part in parts:
        subparts = part.strip().split(" ", 1)
        subparts[0] = convert_url(subparts[0], **kwargs)
        converted.append(" ".join(subparts))
    return ", ".join(converted)


def mkgeolink(latitude, longitude):
    return E.A(
        E.IMG(E.CLASS("a2-geo-link-icon"), src="~/images/Globe.svg"),
        href="geo:{},{}".format(latitude.strip(), longitude.strip()),
    )


def convert_geo_microformat(doc, selector=SEL_GEO_NONDEFAULT, drop_parent_tree=True):
    for geo_nondefault in selector(doc):
        geo_items = geo_nondefault.cssselect(".geo")
        for geo in geo_items:
            coords = geo.text
            if coords and ";" in coords:
                latitude, longitude = coords.split(";", 1)
                a = mkgeolink(latitude, longitude)
                geo_nondefault.getparent().addnext(a)
        if drop_parent_tree:
            geo_nondefault.drop_tree()
        else:
            for geo_dec in geo_nondefault.cssselect(".geo-dec"):
                geo_dec.drop_tree()


def convert_geo_microformat2(doc):
    for geo in SEL_GEO_MICROFORMAT(doc):
        latitude = geo.cssselect(".latitude")
        longitude = geo.cssselect(".longitude")
        if latitude and longitude:
            latitude = latitude[0].text
            longitude = longitude[0].text
            a = mkgeolink(latitude, longitude)
            geo.addnext(a)
            geo.drop_tree()


def convert_geo_microformat3(doc):
    convert_geo_microformat(doc, selector=SEL_GEO_GEO_DMS, drop_parent_tree=False)


def convert_map(doc, selector=SEL_A_MAP):
    for item in selector(doc):
        try:
            lat = float(item.attrib.pop("data-lat"))
            lon = float(item.attrib.pop("data-lon"))
            zoom = int(item.attrib.pop("data-zoom"))
            xtile, ytile = deg2num(lat, lon, zoom)
            tile_url = f"https://tile.openstreetmap.org/{zoom}/{xtile}/{ytile}.png"
            map_url = f"https://www.openstreetmap.org/#map={zoom}/{lat}/{lon}"
            item.attrib["href"] = map_url
            item.attrib["target"] = "_blank"
            item.attrib.pop("data-overlays")
            item.attrib.pop("data-style")
            item.attrib.pop("data-height")
            item.attrib.pop("data-width")
            for img in item.cssselect("img"):
                img.attrib.pop("srcset", None)
                img.attrib["src"] = tile_url
        except Exception:
            if log.isEnabledFor(logging.DEBUG):
                log.debug(
                    "Failed to convert map:\n%s",
                    lxml.html.tostring(item, encoding="unicode"),
                    exc_info=True,
                )
            item.drop_tree()


def mktoc_level(container, level) -> typing.List:
    toc_elements = []
    if level > 4:
        return toc_elements
    selectH = CSSSelector(f"h{level}")
    for h in selectH(container):
        h_id = h.attrib.get("id")
        for empty_span in h.cssselect("span:empty"):
            empty_span.drop_tree()
        if h_id:
            parent = h.getparent()
            sub_items = mktoc_level(parent, level + 1)
            sub_items_list = (E.OL(*sub_items),) if sub_items else ()
            toc_item = E.LI(E.A(h.text_content(), href=f"#{h_id}"), *sub_items_list)
            toc_elements.append(toc_item)
    return toc_elements


def mktoc_elements(doc):
    toc_elements = mktoc_level(doc, 2)
    if len(toc_elements) > 0:
        toc_elements.append(E.CLASS("toc"))
    return toc_elements


def mk_article_header(summary_child, details):
    detail_elements = (details,) if details.getchildren() else ()
    return EM(
        "details",
        EM("summary", E.SPAN(id="a2-toc-spacer"), summary_child),
        *detail_elements,
        id="a2-article-header",
    )


MATH_JAX_SCRIPTS = """<script type="importmap">
{"imports":{"mathjax/":"./~/MathJax/"}}</script>
<script type="module" src="./~/MathJax/MediaWiki.js"></script>"""
# In articles with formulas rendered in the dictionary reader
MATH_JAX_MARKER = "~/MathJax/MediaWiki.js"

# The stylesheet formulas rendered at build time need, a dictionary resource
MATHJAX_STYLESHEET = "~/css/mathjax.css"
MATHJAX_STYLESHEET_LINK = f'<link rel="stylesheet" href="{MATHJAX_STYLESHEET}" type="text/css">'

# Where a formula rendered at build time goes in the serialized article
MATH_PLACEHOLDER = "mw2slob-math {}"
MATH_PLACEHOLDER_RE = re.compile(r"<!--mw2slob-math (\d+)-->")

# <html> and <head> are omitted on purpose: HTML5 makes both optional (a
# browser infers them, collecting any leading tags like the <link>s below
# into an implicit <head>), and skipping them saves a few dozen bytes per
# article, multiplied by however many articles a dump has. The doctype is
# unaffected by that omission - it only has to be the very first thing in
# the document to put the browser in standards rather than quirks mode.
DOCTYPE = "<!DOCTYPE html>"

CSS_LINKS = (
    '<link rel="stylesheet" href="~/css/shared.css" type="text/css">'
    '<link rel="stylesheet" href="~/css/mediawiki_shared.css" type="text/css">'
    '<link rel="stylesheet" href="~/css/mediawiki_monobook.css" type="text/css">'
    '<link rel="alternate stylesheet" href="~/css/night.css" type="text/css" title="Night">'
)


def wrap_rtl(text):
    return f'<div dir="rtl" class="rtl">{text}</div>'


def keep_normalized_tex(doc):
    """Keeps the TeX of each formula as MediaWiki normalized it (its MathML's
    alttext) as data-tex-normalized, which wiki2jax.mjs falls back to when
    MathJax can't make sense of the formula's TeX source (data-tex)."""
    for item in SEL_MW_MATH_ELEMENT(doc):
        mathml = SEL_MATHML(item)
        if mathml and mathml[0].get("alttext"):
            item.set("data-tex-normalized", mathml[0].get("alttext"))


def add_math_speech(doc, speak: Callable[[str], Optional[str]], lang: Optional[str] = None):
    """Gives each formula a spoken description, made by speak from the
    formula's MathML, as the aria-label of the element MathJax renders the
    formula from, which goes to the rendered formula (see wiki2jax.mjs and
    render_math), with lang, the language of the description, if it isn't
    the article's."""
    for item in SEL_MW_MATH_ELEMENT(doc):
        mathml = SEL_MATHML(item)
        if mathml:
            speech = speak(lxml.etree.tostring(mathml[0], encoding="unicode", with_tail=False))
            if speech:
                item.set("role", "math")
                item.set("aria-label", speech)
                if lang:
                    item.set("lang", lang)


def is_alone(item) -> bool:
    """Whether a formula is the only content of its parent, but for
    whitespace, as in <dd><span ...></span></dd>; isAlone in wiki2jax.mjs."""
    parent = item.getparent()
    return (
        parent is not None
        and len(parent) == 1
        and not (parent.text or "").strip()
        and not (item.tail or "").strip()
    )


def use_mathml(item) -> bool:
    """Leaves item, a formula element, as its MathML, as MediaWiki made it,
    which the browser draws: the element itself, in native MathML, or the
    MathML it holds, which takes its place, as renderOne in wiki2jax.mjs does
    in the reader. False if the formula has no MathML."""
    found = SEL_MATHML(item)
    if not found:
        return False
    mathml = found[0]
    if mathml is item:
        for name in ("data-tex", "data-tex-normalized", "data-display"):
            item.attrib.pop(name, None)
        return True
    for name in ("role", "aria-label", "lang"):
        if name in item.attrib:
            mathml.set(name, item.get(name))
    # The MathML a span holds is inline even when the formula isn't
    if "mwe-math-element-block" in item.classes:
        mathml.set("display", "block")
    mathml.tail = item.tail
    item.getparent().replace(item, mathml)
    return True


def render_math(
    doc, render: Callable[[List[dict]], List[Optional[str]]]
) -> Tuple[List[str], bool]:
    """Replaces each formula wiki2jax.mjs would render with a placeholder
    (MATH_PLACEHOLDER) for its HTML rendered by render, laid out as
    wiki2jax.mjs lays it out, with its spoken description and language (see
    add_math_speech). A formula whose TeX MathJax renders only as an error is
    left as its MathML, if it has any (see use_mathml). Returns the HTML in
    placeholder order, and whether any formula is left for wiki2jax.mjs to
    render in the dictionary reader: those render gives no HTML for."""
    items = [(item, item.get("data-tex")) for item in SEL_MW_MATH_ELEMENT(doc) if item.get("data-tex")]
    items += [
        (item, item.get("alt"))
        for item in SEL_LEGACY_MATH(doc)
        if not any(a.get("data-tex") for a in item.iterancestors("span"))
    ]
    if not items:
        return [], False
    formulas = [
        {
            "tex": tex,
            "block": "mwe-math-element-block" in (item.get("class") or "").split(),
            "alone": is_alone(item),
            "inline": item.get("data-display") == "inline",
            "normalized": item.get("data-tex-normalized"),
            "label": item.get("aria-label") if item.get("role") == "math" else None,
            "lang": item.get("lang"),
        }
        for item, tex in items
    ]
    rendered = []
    in_reader = False
    for (item, _), html in zip(items, render(formulas)):
        if html is None:
            in_reader = True
            continue
        if "data-mjx-error" in html and use_mathml(item):
            continue
        placeholder = lxml.html.HtmlComment(MATH_PLACEHOLDER.format(len(rendered)))
        placeholder.tail = item.tail
        item.getparent().replace(item, placeholder)
        rendered.append(html)
    return rendered, in_reader


def convert(
    params: ConvertParams,
    filters: Iterable,
    namespaces: Mapping[str, str],
    interwiki: Mapping[str, str],
    speak: Optional[Callable[[str], Optional[str]]] = None,
    render: Optional[Callable[[List[dict]], List[Optional[str]]]] = None,
    speech_lang: Optional[str] = None,
):
    """speech_lang is the language speak speaks, if it isn't the article's
    (see add_math_speech)."""
    (
        title,
        _,
        text,
        rtl,
        server,
        articlepath,
        site_articlepath,
        encoding,
        remove_embedded_bg,
        ensure_ext_image_urls,
    ) = params
    text = NEWLINE_RE.sub("\n", text)
    doc = fromstring(text)

    keep_normalized_tex(doc)
    if speak:
        add_math_speech(doc, speak, speech_lang)

    x_url = functools.partial(
        convert_url,
        server=server,
        articlepath=articlepath,
        site_articlepath=site_articlepath,
        ensure_ext_image_urls=ensure_ext_image_urls,
        namespaces=namespaces,
        interwiki=interwiki,
        title=title,
    )

    x_srcset = functools.partial(
        convert_srcset,
        server=server,
        articlepath=articlepath,
        site_articlepath=site_articlepath,
        ensure_ext_image_urls=ensure_ext_image_urls,
        namespaces=namespaces,
        interwiki=interwiki,
    )

    CLEANER(doc)

    for convert_geo in (
        convert_geo_microformat,
        convert_geo_microformat2,
        convert_geo_microformat3,
    ):
        try:
            convert_geo(doc)
        except Exception:
            log.exception("Failed to convert geo")

    for selector in filters:
        if isinstance(selector, str):
            selector = CSSSelector(selector)
        for item in selector(doc):
            item.drop_tree()

    for item in SEL_HEAD(doc):
        item.drop_tree()

    for item in SEL_DOCUMENT_BASE(doc):
        item.drop_tree()

    for item in SEL_A_IPA(doc):
        item.drop_tag()

    for item in SEL_A_NEW(doc):
        item.drop_tag()

    for sel_element_with_style in selector_list(remove_embedded_bg):
        for item in sel_element_with_style(doc):
            style = item.attrib["style"]
            try:
                ss = cssutils.parseStyle(style)
            except Exception:
                log.exception("Failed to parse style attr with value %r", style)
            else:
                ss.backgroundColor = None
                ss.background = None
                item.attrib["style"] = ss.cssText

    convert_map(doc)

    for item in SEL_HREF(doc):
        item.attrib["href"] = x_url(item.attrib["href"])

    for i, item in enumerate(SEL_A_AUTONUMBER(doc)):
        # a elements with "autonumber" class are not actually autonumbered in enterprise dumps
        if not item.text:
            item.text = f"[{i + 1}]"

    for item in SEL_SRC(doc):
        item.attrib["src"] = x_url(item.attrib["src"])

        if "srcset" in item.attrib:
            srcset = item.attrib["srcset"]
            if srcset:
                item.attrib["srcset"] = x_srcset(srcset)

        if item.tag == "img":
            # Article images are typically numerous and often large;
            # deprioritizing them keeps them from competing for
            # bandwidth against more important resources. loading="lazy"
            # additionally defers offscreen images until they're
            # actually needed.
            item.attrib["loading"] = "lazy"
            item.attrib["fetchpriority"] = "low"

    for item in SEL_MW_MATH_ELEMENT(doc):
        data_mw = item.attrib.get("data-mw")
        if data_mw:
            try:
                mw = json.loads(data_mw)
            except json.JSONDecodeError:
                continue
            extsrc = mw.get("body", {}).get("extsrc")
            if extsrc:
                # <chem> holds the formula alone, which MediaWiki typesets as \ce{...}
                item.set("data-tex", rf"\ce{{{extsrc}}}" if mw.get("name") == "chem" else extsrc)
            display = mw.get("attrs", {}).get("display")
            if display:
                item.set("data-display", display)
            # Some pages mark a block formula only with the display attribute,
            # without this class
            if display == "block":
                item.classes.add("mwe-math-element-block")

    for item in SEL_WITH_DATA_MW_ATTR(doc):
        item.attrib.pop("data-mw")
    for item in SEL_WITH_DATA_MW_SECTION_ID(doc):
        item.attrib.pop("data-mw-section-id")
    for item in SEL_WITH_ATTR_ID(doc):
        if item.attrib["id"].startswith("mw"):
            item.attrib.pop("id")
    for item in SEL_WITH_ATTR_TYPEOF(doc):
        item.attrib.pop("typeof")
    for item in SEL_A_WITH_ATTR_REL(doc):
        item.attrib.pop("rel")
    for item in SEL_WITH_ATTR_ABOUT(doc):
        item.attrib.pop("about")
    for item in SEL_WITH_ATTR_TITLE(doc):
        item.attrib.pop("title")

    has_math = len(SEL_MATH(doc)) > 0
    # Formulas rendered here, and whether any are left for the reader
    rendered_math, math_in_reader = (
        render_math(doc, render) if has_math and render else ([], has_math)
    )

    if has_math:
        # Modern math: MediaWiki.js replaces the whole span.mwe-math-element
        # (see MATH_SELECTOR in MathJax/wiki2jax.mjs) once it has data-tex,
        # so the nested fallback <img> never needs to actually load
        # anything. But keep the element itself (rather than dropping it):
        # its width/height/vertical-align inline style, set by MediaWiki
        # to match the formula's real rendered size, reserves the right
        # amount of layout space before MathJax has run, avoiding a
        # layout jump when the SVG is inserted. Strip src/srcset (the
        # unreachable Wikimedia URL) and alt (so no raw TeX/MathML text
        # shows as a placeholder, and so it stops matching wiki2jax.mjs's
        # *legacy* image selector, which requires [alt] - leaving alt in
        # place would otherwise make every formula render twice, once via
        # the span and once via this same img).
        for item in SEL_MW_MATH_ELEMENT(doc):
            if item.attrib.get("data-tex"):
                for img in SEL_MATH_FALLBACK_IMG(item):
                    img.attrib.pop("srcset", None)
                    img.attrib.pop("src", None)
                    img.attrib.pop("alt", None)

        # Legacy standalone <img class="tex"> (and any fallback image not
        # nested in a data-tex span) *is* the node MathJax.js replaces
        # directly - keep the element, just remove the unreachable
        # Wikimedia REST API URL.
        for item in SEL_IMG_TEX(doc):
            item.attrib.pop("srcset", None)
            item.attrib.pop("src", None)

    article_link_elements = SEL_ONLINE_LINK(doc)
    has_article_link = len(article_link_elements) > 0
    if has_article_link or (server and articlepath):
        if has_article_link:
            article_url = article_link_elements[0].attrib["href"]
            article_link_elements[0].tail = None
        else:
            article_url = "".join((server, site_articlepath, quote(title)))
        a = E.A(id="view-online-link", href=article_url)
        a.text = title
        title_heading = E.SPAN(id="a2-title")
        title_heading.append(a)

        mw_toc = doc.cssselect("#toc")

        def mktoc():
            toc_elements = mktoc_elements(doc)
            return E.DIV(E.OL(*toc_elements), id="a2-toc") if toc_elements else E.DIV()

        toc_details = mw_toc[0] if mw_toc else mktoc()
        toc = mk_article_header(title_heading, toc_details)
        body = doc.find("body")
        if not body is None:
            body.insert(0, toc)
        else:
            doc.insert(0, toc)

    for item in SEL_LINKS_ELEMENTS(doc):
        item.drop_tree()

    math_head = (MATHJAX_STYLESHEET_LINK if rendered_math else "") + (
        MATH_JAX_SCRIPTS if math_in_reader else ""
    )
    # Cleaner(page_structure=True) above rewrites the original <html> root
    # into a <div> (its documented way of stripping page-structure markup),
    # so serializing doc itself would emit that leftover, meaningless <div>
    # wrapping the actual content. Serialize the real <body> element instead
    # - it's already what the toc-insertion code above treats as the
    # article's content root - so the output is just the body element (with
    # its real lang/class/dir/data-mw-* attributes intact) and nothing else.
    content_root = doc.find("body")
    if content_root is None:
        content_root = doc
    serialized = str(lxml.html.tostring(content_root, encoding="unicode"))
    if rendered_math:
        serialized = MATH_PLACEHOLDER_RE.sub(lambda m: rendered_math[int(m[1])], serialized)
    result = "".join(
        (DOCTYPE, CSS_LINKS, math_head, wrap_rtl(serialized) if rtl else serialized)
    ).encode(encoding)

    return result


def selector_list(str_value):
    if str_value:
        return [CSSSelector(s) for s in str_value.split(",")]
    else:
        return []
