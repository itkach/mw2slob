/**
 * texvc.mjs - MediaWiki texvc-compatible macros for MathJax 4
 *
 * MediaWiki's texvc/mathoid TeX dialect defines a number of macros and
 * symbols that are not part of plain TeX/LaTeX. MathJax 4 has no
 * "package" concept for a handful of macros like this - the supported
 * way to add them is the tex.macros config option, so this module just
 * exports a plain object suitable for that option instead of trying to
 * register a MathJax input jax extension.
 *
 * See https://www.mediawiki.org/wiki/Extension:Math/Texvc for the
 * symbols this mirrors, and, for how MediaWiki renders each,
 * https://github.com/wikimedia/mediawiki-extensions-Math/blob/master/src/WikiTexVC/texutil.json
 */

export const TEXVC_MACROS = {
  // Blackboard bold letters
  C: '\\mathbb{C}',
  Complex: '\\mathbb{C}',
  cnums: '\\mathbb{C}',
  H: '\\mathbb{H}',
  N: '\\mathbb{N}',
  natnums: '\\mathbb{N}',
  Q: '\\mathbb{Q}',
  R: '\\mathbb{R}',
  reals: '\\mathbb{R}',
  Reals: '\\mathbb{R}',
  Z: '\\mathbb{Z}',

  // Greek variants
  thetasym: '\\vartheta',
  koppa: '\\unicode{x3DF}',
  stigma: '\\unicode{x3DB}',
  varstigma: '\\unicode{x3DB}',
  coppa: '\\unicode{x3D9}',
  varcoppa: '\\unicode{x3D9}',
  Digamma: '\\unicode{x3DC}',
  sampi: '\\unicode{x3E1}',
  Sampi: '\\unicode{x3E0}',

  // Uppercase Greek letters that look like Latin letters, and so have
  // no standard LaTeX control sequence of their own
  Alpha: '\\unicode{x391}',
  Beta: '\\unicode{x392}',
  Epsilon: '\\unicode{x395}',
  Zeta: '\\unicode{x396}',
  Eta: '\\unicode{x397}',
  Iota: '\\unicode{x399}',
  Kappa: '\\unicode{x39A}',
  Mu: '\\unicode{x39C}',
  Nu: '\\unicode{x39D}',
  Omicron: '\\unicode{x39F}',
  Rho: '\\unicode{x3A1}',
  Tau: '\\unicode{x3A4}',
  Chi: '\\unicode{x3A7}',
  Koppa: '\\unicode{x3DE}',
  Stigma: '\\unicode{x3DA}',
  Coppa: '\\unicode{x3D8}',

  // Other ord symbols
  sect: '\\S',
  P: '\\unicode{xB6}',
  AA: '\\unicode{xC5}',
  alef: '\\aleph',
  alefsym: '\\aleph',
  weierp: '\\wp',
  real: '\\Re',
  part: '\\partial',
  infin: '\\infty',
  empty: '\\emptyset',
  O: '\\emptyset',
  ang: '\\angle',
  exist: '\\exists',
  clubs: '\\clubsuit',
  diamonds: '\\diamondsuit',
  hearts: '\\heartsuit',
  spades: '\\spadesuit',
  textvisiblespace: '\\unicode{x2423}',
  Dagger: '\\ddagger',
  euro: '\\unicode{x20AC}',
  geneuro: '\\unicode{x20AC}',
  geneuronarrow: '\\unicode{x20AC}',
  geneurowide: '\\unicode{x20AC}',
  officialeuro: '\\unicode{x20AC}',

  // Binary operators/relations
  and: '\\land',
  or: '\\lor',
  bull: '\\bullet',
  plusmn: '\\pm',
  sdot: '\\cdot',
  divsymbol: '\\div',
  sub: '\\subset',
  supe: '\\supseteq',
  sube: '\\subseteq',
  isin: '\\in',

  // Arrows
  hAar: '\\Leftrightarrow',
  hArr: '\\Leftrightarrow',
  Harr: '\\Leftrightarrow',
  Lrarr: '\\Leftrightarrow',
  lrArr: '\\Leftrightarrow',
  lArr: '\\Leftarrow',
  Larr: '\\Leftarrow',
  rArr: '\\Rightarrow',
  Rarr: '\\Rightarrow',
  harr: '\\leftrightarrow',
  lrarr: '\\leftrightarrow',
  larr: '\\leftarrow',
  gets: '\\leftarrow',
  rarr: '\\rightarrow',
  uarr: '\\uparrow',
  darr: '\\downarrow',
  Uarr: '\\Uparrow',
  uArr: '\\Uparrow',
  Darr: '\\Downarrow',
  dArr: '\\Downarrow',
  rang: '\\rangle',
  lang: '\\langle',

  // Big operators: integrals with circles and bars. \char, unlike
  // \unicode, makes them operators, sized as \int is.
  ointctrclockwise: '\\char"2233',
  varointclockwise: '\\char"2232',
  intbar: '\\char"2A0D',
  intBar: '\\char"2A0E',

  // mhchem's arrows, which MediaWiki takes outside \ce too
  longrightleftharpoons: '\\mhchemlongrightleftharpoons',
  longRightleftharpoons: '\\mhchemlongRightleftharpoons',
  longLeftrightharpoons: '\\mhchemlongLeftrightharpoons',
  longleftrightarrows: '\\mhchemlongleftrightarrows',

  // Macros
  sgn: '\\operatorname{sgn}',
  arccot: '\\operatorname{arccot}',
  arcsec: '\\operatorname{arcsec}',
  arccsc: '\\operatorname{arccsc}',
  sen: '\\operatorname{sen}',
  emph: ['\\mathit{#1}', 1],
  overarc: ['\\overparen{#1}', 1],
  // The expression without its annotation, which MathJax has no use for
  intent: ['#1', 2],
  bold: ['\\mathbf{#1}', 1],
  // \href and \style are disabled (rendered inert) rather than
  // interpreted, same as upstream texvc does
  href: '\\operatorname{href}',
  style: '\\operatorname{style}',
  pagecolor: ['', 1],
  vline: '\\smash{\\large\\lvert}',
  image: '\\Im',
};

// The tex.autoload option: the macros that load mhchem, which define the
// arrows above, besides \ce and \pu, which load it by default
export const TEXVC_AUTOLOAD = {
  mhchem: [
    'ce', 'pu',
    'mhchemlongrightleftharpoons', 'mhchemlongRightleftharpoons',
    'mhchemlongLeftrightharpoons', 'mhchemlongleftrightarrows',
  ],
};
