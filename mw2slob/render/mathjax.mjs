// Renders formulas for mw2slob/math_render.py in Bun, Node or Deno, with the
// MathJax that dictionaries rendered in the browser get (../MathJax), set up
// the same way: the same TeX macros, SVG output, laid out as wiki2jax.mjs
// lays them out.
//
// Usage: <runtime> mathjax.mjs
//
// Reads one JSON request per line from stdin and writes one JSON response per
// line to stdout, {"status": 0, "result": <result>}, or {"status": 1,
// "result": <error message>}. Requests:
//   {"call": "version"} - MathJax's version.
//   {"call": "stylesheet"} - the CSS the rendered formulas need.
//   {"call": "render", "formulas": [{"tex", "normalized", "block", "alone",
//     "inline", "label", "lang"}, ...]}
//     - for each formula (tex, normalized and the layout as typeset in
//     wiki2jax.mjs takes them), {"html": <mjx-container element>,
//     "estimated": <whether it has text drawn with the page's font, whose
//     width MathJax can only guess here>}, its spoken description, if it has
//     a label, as the container's aria-label, and lang, if it has one, as
//     the container's, or {"error": <message>}. TeX
//     MathJax can't make sense of is rendered as the error MathJax shows for
//     it, as in the browser.
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import process from 'node:process';
import readline from 'node:readline';
import { fileURLToPath } from 'node:url';

// Responses are the only output: MathJax's own messages go to stderr.
console.log = console.info = console.error;

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MATHJAX = path.join(HERE, '..', 'MathJax');
const { TEXVC_MACROS, TEXVC_AUTOLOAD } = await import(new URL('../MathJax/texvc.mjs', import.meta.url));
const { typeset } = await import(new URL('../MathJax/wiki2jax.mjs', import.meta.url));

// MathJax loads its components, font chunks and TeX extensions with this, as
// CommonJS scripts.
const requireScript = createRequire(import.meta.url);

globalThis.MathJax = {
  loader: {
    paths: { mathjax: MATHJAX, fonts: path.join(MATHJAX, 'fonts') },
    source: { 'adaptors/liteDOM': path.join(HERE, 'liteDOM.js') },
    load: ['adaptors/liteDOM'],
    // Without require.resolve, which MathJax would use to look for the
    // speech rule engine, not shipped with mw2slob
    require: (file) => requireScript(file),
  },
  tex: { macros: TEXVC_MACROS, autoload: TEXVC_AUTOLOAD },
  // Each glyph drawn where it is, rather than once per formula and referred
  // to by an id numbered by how many formulas came before: no larger once
  // compressed, and the same for an article whichever worker renders it
  svg: { fontCache: 'none' },
  startup: { typeset: false },
  options: { enableSpeech: false, enableBraille: false, enableEnrichment: false },
};
// Run as a script, as in a browser, not as a CommonJS module, whose require
// MathJax would use instead of the one above
(0, eval)(fs.readFileSync(path.join(MATHJAX, 'tex-svg.js'), 'utf8'));
await MathJax.startup.promise;
const adaptor = MathJax.startup.adaptor;

// The data-mml-node values the stylesheet styles
const STYLED_NODES = new Set(['merror', 'mtable', 'maction']);

// Drops what MathJax adds for its menu and explorer, which rendered
// formulas don't have, and the stylesheet doesn't use.
function prune(node) {
  if (adaptor.kind(node) === '#text') {
    return;
  }
  adaptor.removeAttribute(node, 'data-latex');
  const mml = adaptor.getAttribute(node, 'data-mml-node');
  if (mml && !STYLED_NODES.has(mml)) {
    adaptor.removeAttribute(node, 'data-mml-node');
  }
  for (const child of adaptor.childNodes(node)) {
    prune(child);
  }
}

// Whether node has text MathJax's font doesn't cover, drawn as a <text>
// element with the page's font, which it can't measure outside a browser.
// An error message is shown that way too, but in a browser it would be the
// same error.
function hasEstimatedText(node) {
  const kind = adaptor.kind(node);
  if (kind === 'text') {
    return true;
  }
  if (kind === '#text' || adaptor.getAttribute(node, 'data-mml-node') === 'merror') {
    return false;
  }
  return adaptor.childNodes(node).some(hasEstimatedText);
}

async function render({ tex, normalized, block, alone, inline, label, lang }) {
  try {
    const node = await typeset(tex, normalized, { block, alone, inline });
    prune(node);
    if (label) {
      adaptor.setAttribute(node, 'role', 'math');
      adaptor.setAttribute(node, 'aria-label', label);
    }
    if (lang) {
      adaptor.setAttribute(node, 'lang', lang);
    }
    return { html: adaptor.outerHTML(node), estimated: hasEstimatedText(node) };
  } catch (err) {
    return { error: err.message };
  }
}

async function handle(request) {
  switch (request.call) {
    case 'version':
      return MathJax.version;
    case 'stylesheet':
      return adaptor.textContent(MathJax.svgStylesheet());
    case 'render': {
      const results = [];
      for (const formula of request.formulas) {
        results.push(await render(formula));
      }
      return results;
    }
    default:
      throw new Error(`unknown call ${request.call}`);
  }
}

for await (const line of readline.createInterface({ input: process.stdin })) {
  let response;
  try {
    response = { status: 0, result: await handle(JSON.parse(line)) };
  } catch (err) {
    response = { status: 1, result: String(err && err.message || err) };
  }
  process.stdout.write(JSON.stringify(response) + '\n');
}
