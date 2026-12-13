/**
 * wiki2jax.mjs - render MediaWiki math elements offline with MathJax 4
 *
 * MediaWiki's HTML marks up formulas as
 *   <span class="mwe-math-element" data-tex="...">
 *     <span class="mwe-math-mathml-inline">...</span>
 *     <img class="mwe-math-fallback-image-inline" src="https://wikimedia.org/...">
 *   </span>
 * or, with native MathML output, as the MathML itself,
 *   <math class="mwe-math-element" data-tex="...">...</math>
 * where data-tex holds the raw TeX source (set by mw2slob/convert.py from
 * the extension's data-mw.body.extsrc, since the original data-mw
 * attribute itself is stripped elsewhere in the conversion pipeline),
 * data-tex-normalized the TeX as MediaWiki normalized it (see typeset), and
 * data-display the extension's display attribute, if it has one.
 * The fallback <img> points at the Wikimedia REST API and is useless
 * offline, so convert.py already strips its src/srcset.
 *
 * This module finds those elements and replaces each one with an SVG
 * rendered locally by MathJax, so no network access is needed, laid out as
 * Wikipedia shows it (see typesetting), or, if MathJax can't typeset its
 * TeX, with the formula's MathML, as MediaWiki made it, which the browser
 * draws. A spoken description convert.py gave the element (role and
 * aria-label), and its language (lang), move to the rendered formula.
 * mw2slob/render/mathjax.mjs renders formulas the same way at build time.
 */

const MATH_SELECTOR = 'span.mwe-math-element[data-tex], math.mwe-math-element[data-tex]';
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
// ...</span></dd> (an indented line) or a table cell, in display style,
// unless it's marked inline, which MediaWiki typesets in text style.
export function typesetting(tex, { block, alone, inline }) {
  tex = prefilter(tex);
  if (block) {
    return { tex, display: true };
  }
  return { tex: alone && !inline ? `{\\displaystyle ${tex}}` : tex, display: false };
}

// MediaWiki's normalized TeX, {\displaystyle ...}, without the style, which
// typesetting chooses. The braces stay: MediaWiki takes TeX whose braces
// balance only inside them, as {P}}_{{i,j}.
function unstyled(normalized) {
  return normalized.replace(/^\{\\(?:display|text)style /, '{');
}

function hasError(adaptor, node) {
  return adaptor.kind(node) !== '#text'
    && (adaptor.hasAttribute(node, 'data-mjx-error')
      || adaptor.childNodes(node).some((child) => hasError(adaptor, child)));
}

// Typesets a formula, laid out as typesetting lays it out. TeX MathJax can't
// make sense of, as with arguments MediaWiki takes without braces
// (\frac\mathit{a}\mathit{b}), is typeset from normalized, the TeX as
// MediaWiki normalized it, if there is one and MathJax can.
export async function typeset(tex, normalized, layout) {
  const t = typesetting(tex, layout);
  const node = await MathJax.tex2svgPromise(t.tex, { display: t.display });
  const adaptor = MathJax.startup.adaptor;
  if (!normalized || !hasError(adaptor, node)) {
    return node;
  }
  const n = typesetting(unstyled(normalized), layout);
  const retry = await MathJax.tex2svgPromise(n.tex, { display: n.display });
  return hasError(adaptor, retry) ? node : retry;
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

async function renderOne(node, tex, normalized) {
  let rendered;
  try {
    rendered = await typeset(tex, normalized, {
      block: isBlock(node),
      alone: isAlone(node),
      inline: node.dataset.display === 'inline',
    });
  } catch (err) {
    console.error('[wiki2jax] failed to render "%s": %s', tex, err.message);
    return;
  }
  if (hasError(MathJax.startup.adaptor, rendered)) {
    const mathml = node.localName === 'math' ? node : node.querySelector('math');
    if (mathml === node) {
      node.removeAttribute('data-tex');
      return;
    }
    if (mathml) {
      rendered = mathml;
      // The MathML a span holds is inline even when the formula isn't
      if (isBlock(node)) {
        rendered.setAttribute('display', 'block');
      }
    }
  }
  for (const name of ['role', 'aria-label', 'lang']) {
    if (node.hasAttribute(name)) {
      rendered.setAttribute(name, node.getAttribute(name));
    }
  }
  node.replaceWith(rendered);
}

export async function renderMath(root) {
  // tex2svgPromise leaves out the stylesheet the formulas need
  document.head.appendChild(MathJax.svgStylesheet());

  const jobs = [];

  for (const node of root.querySelectorAll(MATH_SELECTOR)) {
    jobs.push(renderOne(node, node.getAttribute('data-tex'), node.getAttribute('data-tex-normalized')));
  }

  for (const node of root.querySelectorAll(LEGACY_MATH_SELECTOR)) {
    jobs.push(renderOne(node, node.getAttribute('alt'), null));
  }

  await Promise.all(jobs);
}
