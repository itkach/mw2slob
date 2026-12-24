// Runs Speech Rule Engine (sre/sre.js) for mw2slob/math_speech.py in Bun,
// Node or Deno, for languages MathCAT has no speech rules for.
//
// Usage: <runtime> sre.mjs
//
// Reads one JSON request per line from stdin, {"call": <call>, "text":
// <its input, omitted for calls that take none>}, and writes one JSON
// response per line to stdout, {"status": 0, "text": <result>}, or
// {"status": 1, "text": <error message>}, as speech/mathcat.mjs does for
// MathCAT's exports. Calls:
//   version - Speech Rule Engine's version.
//   languages - the languages it has speech rules for, space separated:
//     its locales but for the braille codes (euro, nemeth), which aren't
//     languages.
//   set_language - sets the language for speak, one of languages.
//   speak - the speech for the MathML text.
import { createRequire } from 'node:module';
import process from 'node:process';
import readline from 'node:readline';
import { fileURLToPath } from 'node:url';

// Responses are the only output. Speech Rule Engine's own messages are
// dropped: they're about formulas it fails on, one or more for each, which
// would swamp the build's output, and the response shows the failure, as an
// error or as no speech.
console.log = console.info = console.warn = console.error = () => {};

// Speech Rule Engine looks for its speech rules where SRE_JSON_PATH says,
// then in a speech-rule-engine package Node can find, wherever it is
// installed, then in lib/mathmaps next to sre.js
process.env.SRE_JSON_PATH = fileURLToPath(new URL('./sre/mathmaps', import.meta.url));
const sre = createRequire(import.meta.url)('./sre/sre.js');

// Names languages, and nothing else: no name for a braille code
const LANGUAGE_NAMES = new Intl.DisplayNames(['en'], { type: 'language', fallback: 'none' });

function isLanguage(locale) {
  try {
    return LANGUAGE_NAMES.of(locale) !== undefined;
  } catch {
    // Not even a well-formed language code, such as euro
    return false;
  }
}

async function setLanguage(locale) {
  // ClearSpeak, as MathCAT speaks by default, where Speech Rule Engine has
  // it for the language, MathSpeak otherwise
  await sre.setupEngine({ locale, domain: 'clearspeak', modality: 'speech' });
  await sre.engineReady();
  // Speech Rule Engine falls back to English for a language it doesn't have
  if (sre.engineSetup().locale !== locale) {
    throw new Error(`no speech rules for ${locale}`);
  }
  return '';
}

async function call(name, text) {
  switch (name) {
    case 'version':
      return sre.version;
    case 'languages':
      return [...sre.variables.LOCALES.keys()].filter(isLanguage).join(' ');
    case 'set_language':
      return setLanguage(text);
    case 'speak':
      return sre.toSpeech(text);
    default:
      throw new Error(`unknown call ${name}`);
  }
}

for await (const line of readline.createInterface({ input: process.stdin })) {
  let response;
  try {
    const request = JSON.parse(line);
    response = { status: 0, text: await call(request.call, request.text) };
  } catch (err) {
    response = { status: 1, text: String(err && err.message || err) };
  }
  process.stdout.write(JSON.stringify(response) + '\n');
}
