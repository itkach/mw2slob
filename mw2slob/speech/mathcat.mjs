// Runs mathcat.wasm for mw2slob/math_speech.py in Bun, Node or Deno, when
// wasmtime isn't available to run it in Python.
//
// Usage: <runtime> mathcat.mjs <mathcat.wasm>
//
// Reads one JSON request per line from stdin, {"call": <export name>,
// "text": <input text, omitted for exports that take none>}, and writes one
// JSON response per line to stdout, {"status": <export's status>, "text":
// <its result>}.
import fs from 'node:fs';
import process from 'node:process';
import readline from 'node:readline';

const wasm = fs.readFileSync(process.argv.at(-1));
const mathcat = new WebAssembly.Instance(new WebAssembly.Module(wasm)).exports;
const encoder = new TextEncoder();
const decoder = new TextDecoder();

function call(name, text) {
  let status;
  if (text === undefined) {
    status = mathcat[name]();
  } else {
    const bytes = encoder.encode(text);
    const ptr = mathcat.alloc(bytes.length);
    new Uint8Array(mathcat.memory.buffer, ptr, bytes.length).set(bytes);
    status = mathcat[name](ptr, bytes.length);
  }
  const result = new Uint8Array(mathcat.memory.buffer, mathcat.result_ptr(), mathcat.result_len());
  return { status, text: decoder.decode(result) };
}

for await (const line of readline.createInterface({ input: process.stdin })) {
  const request = JSON.parse(line);
  process.stdout.write(JSON.stringify(call(request.call, request.text)) + '\n');
}
