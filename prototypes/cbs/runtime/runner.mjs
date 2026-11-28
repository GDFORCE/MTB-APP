import fs from 'node:fs';
import { pathToFileURL } from 'node:url';
import { parse } from 'acorn';
import { getQuickJS } from 'quickjs-emscripten';

const INPUT_LIMIT = 2 * 1024 * 1024, OUTPUT_LIMIT = 1024 * 1024, CODE_LIMIT = 128 * 1024;
const coreSource = fs.readFileSync(new URL('./core.js', import.meta.url), 'utf8');

export function inspect(source) {
  if (typeof source !== 'string' || Buffer.byteLength(source) > CODE_LIMIT) throw Error('code_limit');
  const tree = parse(source, {ecmaVersion: 2022, sourceType: 'script'});
  if (!tree.body.some(n => n.type === 'FunctionDeclaration' && n.id.name === 'schedule')) throw Error('missing_schedule');
  const forbidden = new Set(['ImportExpression', 'ImportDeclaration', 'ExportNamedDeclaration', 'AwaitExpression', 'YieldExpression', 'WithStatement', 'DebuggerStatement']);
  const names = new Set(['eval', 'Function', 'Date', 'process', 'require', 'fetch', 'XMLHttpRequest', 'WebSocket', 'setTimeout', 'setInterval', 'Promise', 'SharedArrayBuffer', 'Atomics', 'WeakRef', 'FinalizationRegistry']);
  function visit(node) {
    if (!node || typeof node !== 'object') return;
    if (forbidden.has(node.type) || node.async || node.generator) throw Error('forbidden_language_feature');
    if (node.type === 'Identifier' && names.has(node.name)) throw Error('forbidden_identifier');
    if (node.type === 'Literal' && ['constructor', '__proto__', 'prototype'].includes(node.value)) throw Error('forbidden_reflection');
    if (node.type === 'MemberExpression' && !node.computed && ['constructor', '__proto__', 'prototype', 'random'].includes(node.property.name)) throw Error('forbidden_reflection');
    for (const value of Object.values(node)) {
      if (Array.isArray(value)) value.forEach(visit);
      else if (value && typeof value === 'object') visit(value);
    }
  }
  visit(tree);
  return {functions: tree.body.filter(n => n.type === 'FunctionDeclaration').map(n => n.id.name)};
}

export async function execute(request) {
  inspect(request.program);
  const module = await getQuickJS();
  const runtime = module.newRuntime();
  runtime.setMemoryLimit(32 * 1024 * 1024);
  runtime.setMaxStackSize(256 * 1024);
  const deadline = Date.now() + Math.min(1000, Math.max(10, request.timeout_ms || 500));
  runtime.setInterruptHandler(() => Date.now() > deadline);
  const vm = runtime.newContext();
  function evaluate(code) {
    const result = vm.evalCode(code);
    if (result.error) { result.error.dispose(); throw Error('guest_execution_failed'); }
    return result.value;
  }
  try {
    evaluate(coreSource).dispose();
    evaluate('globalThis.__CBS_PROGRAM__ = (() => { "use strict";\n' + request.program + '\n; return schedule; })();').dispose();
    const input = vm.newString(JSON.stringify(request.input));
    vm.setProp(vm.global, '__CBS_INPUT__', input); input.dispose();
    const value = evaluate('__CBS_RUN__(__CBS_PROGRAM__, __CBS_INPUT__)');
    let output;
    try { output = vm.getString(value); } finally { value.dispose(); }
    if (Buffer.byteLength(output) > OUTPUT_LIMIT) throw Error('output_limit');
    return JSON.parse(output);
  } finally { vm.dispose(); runtime.dispose(); }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  let chunks = [], bytes = 0;
  try {
    for await (const chunk of process.stdin) {
      bytes += chunk.length; if (bytes > INPUT_LIMIT) throw Error('input_limit'); chunks.push(chunk);
    }
    const request = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    const value = request.inspect_only ? inspect(request.program) : await execute(request);
    process.stdout.write(JSON.stringify({ok: true, value}));
  } catch (error) {
    // Never echo input, generated source or a user-controlled error message into logs.
    const codes = new Set(['code_limit','missing_schedule','forbidden_language_feature','forbidden_identifier','forbidden_reflection','guest_execution_failed','output_limit','input_limit']);
    process.stdout.write(JSON.stringify({ok: false, error: codes.has(error.message) ? error.message : 'runtime_rejected'}));
    process.exitCode = 1;
  }
}
