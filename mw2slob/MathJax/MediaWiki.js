/*
 * MediaWiki.js - bootstraps MathJax 4 to render MediaWiki math offline.
 *
 * Loaded as a module script from article HTML (see MATH_JAX_SCRIPTS in
 * mw2slob/convert.py). Configures MathJax, loads the bundled tex-svg
 * component (TeX input, SVG output - no external fonts or network
 * access needed, since tex-svg.js embeds its own font glyph data and
 * SVG output embeds the glyph paths it uses directly in each formula),
 * then renders every MediaWiki math element found in the document.
 */

import { TEXVC_AUTOLOAD, TEXVC_MACROS } from './texvc.mjs';
import { renderMath } from './wiki2jax.mjs';

// Absolute URL of this MathJax directory. Must be absolute (not e.g.
// "./~/MathJax/") because the loader's own require() below runs from
// wherever this module happens to be loaded from, and a relative path
// would get re-resolved against that (and, since this module itself
// lives inside the MathJax directory, doubled up).
const MATHJAX_BASE = new URL('.', import.meta.url).href;

// tex-svg.js bundles a right-click context-menu extension whose real
// Menu class unconditionally (regardless of enableMenu, and regardless
// of any of its settings we configure) does two things from inside its
// own constructor: reads/writes MathJax-Menu-Settings in localStorage,
// and schedules an "apply these settings" pass once the document is
// ready. That pass tries to reconcile things we don't ship - it
// compares the (possibly stale, persisted) renderer setting against
// our actual SVG-only output and tries to fetch output/chtml.js, and
// separately tries to fetch a11y/complexity.js - and since neither
// file exists here, those fetches fail. Worse, that failure rejects
// MathJax.startup.promise itself, which was silently killing math
// rendering entirely, not just the menu.
//
// MathJax's document-level code reads `.settings` directly off the menu
// object (synchronously, in the document mixin's own constructor, not
// the real Menu's), to compute enableEnrichment/enableSpeech/
// enableBraille/enableComplexity, and the TeX require package, when it
// loads an extension with fonts of its own (mhchem), calls
// addRequiredExtensions with them, for the menu to load for whichever
// renderer it switches to. A stub providing those, with everything off
// and no renderer to switch to, is enough to fully neutralize the real
// Menu's behavior while keeping speech/enrichment disabled too.
class NoMenu {
  constructor() {
    this.settings = { enrich: false, speech: false, braille: false, collapsible: false };
  }

  addRequiredExtensions() {}
}

globalThis.MathJax = {
  loader: {
    // tex-svg.js only embeds the "static" glyph set for its default
    // MathJax-Newcm font; less common blocks (Cyrillic, Fraktur,
    // double-struck, braille, etc.) are compiled as separate "dynamic"
    // font chunks and loaded on demand from `[fonts]/mathjax-newcm-font/
    // svg/dynamic/*.js`. Left unconfigured, `paths.fonts` defaults to
    // https://cdn.jsdelivr.net/npm/@mathjax - a live fetch that hangs
    // offline/on slow networks with no fallback. Point it at the copies
    // bundled alongside this file (see mw2slob/MathJax/fonts/) instead.
    paths: { mathjax: MATHJAX_BASE, fonts: MATHJAX_BASE + 'fonts' },
    require: (url) => import(url),
  },
  tex: {
    // tex-svg.js activates base/ams/newcommand/textmacros/noundefined/
    // require/autoload/configmacros by default. color, cancel, enclose
    // (which cancel loads), unicode, boldsymbol and mhchem are not compiled
    // into the bundle, but are shipped alongside as separate files (see
    // input/tex/extensions/) and picked up on demand by the "autoload"
    // package when their macros are first used - no network access needed,
    // since the fetch is same-origin/relative.
    macros: TEXVC_MACROS,
    autoload: TEXVC_AUTOLOAD,
  },
  // As in render/mathjax.mjs
  svg: {
    fontCache: 'none',
  },
  startup: {
    typeset: false,
  },
  options: {
    skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'option'],
    // No context menu (most of its entries need features - speech,
    // the online "Show Source" popup, etc - we don't ship or that
    // don't apply to a static offline dictionary page), and no real
    // Menu instance backing it - see NoMenu above for why.
    enableMenu: false,
    MenuClass: NoMenu,
  },
};

import('mathjax/tex-svg.js')
  .then(() => MathJax.startup.promise)
  .then(() => renderMath(document))
  .catch((err) => console.error('[MathJax] failed to render math:', err));
