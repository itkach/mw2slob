// Prints texvc.mjs's macro table as JSON, for the tests
const { TEXVC_MACROS } = await import(new URL('../mw2slob/MathJax/texvc.mjs', import.meta.url));
console.log(JSON.stringify(TEXVC_MACROS));
