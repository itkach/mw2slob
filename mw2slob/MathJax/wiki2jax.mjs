/**
 * wiki2jax.mjs - render MediaWiki math elements offline with MathJax 4
 *
 * MediaWiki's HTML marks up formulas as
 *   <span class="mwe-math-element" data-tex="...">
 *     <span class="mwe-math-mathml-inline">...</span>
 *     <img class="mwe-math-fallback-image-inline" src="https://wikimedia.org/...">
 *   </span>
 * where data-tex holds the raw TeX source (set by mw2slob/convert.py from
 * the extension's data-mw.body.extsrc, since the original data-mw
 * attribute itself is stripped elsewhere in the conversion pipeline).
 * The fallback <img> points at the Wikimedia REST API and is useless
 * offline, so convert.py already strips its src/srcset.
 *
 * This module finds those elements and replaces each one with an SVG
 * rendered locally by MathJax, so no network access is needed, laid out as
 * Wikipedia shows it (see typesetting). A spoken description convert.py gave
 * the element (role and aria-label) moves to the rendered formula.
 * mw2slob/render/mathjax.mjs renders formulas the same way at build time.
 */

const MATH_SELECTOR = 'span.mwe-math-element[data-tex]';
const LEGACY_MATH_SELECTOR = 'img.tex[alt], img.mwe-math-fallback-image-inline[alt]';

// MediaWiki-specific TeX source massaging, ported from the old texvc
// wiki2jax prefilter. These are plain string transforms so they don't
// depend on any MathJax input jax hook.
export function prefilter(tex) {
  return tex
    // MediaWiki source uses unescaped % as a literal percent sign
    .replace(/([^\\])%/g, '$1\\%')
    // MediaWiki's old surface/volume integral spacing hacks
    .replace(/\\iiint([^!]*)!\\!\\!\\!\\!.*\\subset\\!\\supset/g, '\\iiint$1\\!\\subset\\!\\supset')
    .replace(/\\iint([^!]*)!\\!\\!\\!\\!\\!\\!\\!\\!\\!\\!(.*)\\subset\\!\\supset/g, '\\iint$1$2\\subset\\!\\!\\supset')
    .replace(/\\int\\!\\!\\!(\\!)+\\int\\!\\!\\!(\\!)+\\int([^!]*)!\\!\\!\\!\\!.*\\bigcirc(\\,)*/g, '\\iiint$3\\subset\\!\\supset')
    .replace(/\\int\\!\\!\\!(\\!)+\\int([^!]*)!\\!\\!\\!\\!\\!\\!\\!\\!(.*)\\bigcirc(\\,)*/g, '\\iint$2$3\\subset\\!\\!\\supset')
    // align and alignat as MediaWiki has them: as aligned and alignedat,
    // which, unlike them, work in inline math (see typesetting)
    .replace(/\\(begin|end)\{align\*?\}/g, '\\$1{aligned}')
    .replace(/\\(begin|end)\{alignat\*?\}/g, '\\$1{alignedat}');
}

// How a formula is typeset: the TeX and whether it's display math. As on
// Wikipedia, MediaWiki's block formulas are display math, and the rest are
// inline; one alone in its parent, as in <dd><span class="mwe-math-element">
// ...</span></dd> (an indented line) or a table cell, in display style.
export function typesetting(tex, { block, alone }) {
  tex = prefilter(tex);
  if (block) {
    return { tex, display: true };
  }
  return { tex: alone ? `{\\displaystyle ${tex}}` : tex, display: false };
}

function isBlock(node) {
  return node.classList.contains('mwe-math-element-block');
}

// Whether node is the only content of its parent, but for whitespace;
// mw2slob/convert.py's is_alone, for build time.
function isAlone(node) {
  const parent = node.parentNode;
  if (!parent) {
    return false;
  }
  for (const sibling of parent.childNodes) {
    if (sibling === node) {
      continue;
    }
    if (sibling.nodeType === Node.TEXT_NODE && sibling.textContent.trim() === '') {
      continue;
    }
    return false;
  }
  return true;
}

async function renderOne(node, tex) {
  let typeset;
  try {
    const t = typesetting(tex, { block: isBlock(node), alone: isAlone(node) });
    typeset = await MathJax.tex2svgPromise(t.tex, { display: t.display });
  } catch (err) {
    console.error('[wiki2jax] failed to render "%s": %s', tex, err.message);
    return;
  }
  for (const name of ['role', 'aria-label']) {
    if (node.hasAttribute(name)) {
      typeset.setAttribute(name, node.getAttribute(name));
    }
  }
  node.replaceWith(typeset);
}

export async function renderMath(root) {
  // tex2svgPromise leaves out the stylesheet the formulas need
  document.head.appendChild(MathJax.svgStylesheet());

  const jobs = [];

  for (const node of root.querySelectorAll(MATH_SELECTOR)) {
    jobs.push(renderOne(node, node.getAttribute('data-tex')));
  }

  for (const node of root.querySelectorAll(LEGACY_MATH_SELECTOR)) {
    jobs.push(renderOne(node, node.getAttribute('alt')));
  }

  await Promise.all(jobs);
}
