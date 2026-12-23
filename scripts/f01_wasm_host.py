"""Sonda sintética de compatibilidade. Não concede autorização de execução."""
import json
import os
from pathlib import Path
import shutil
import subprocess

PROBE = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
assert.throws(() => fs.openSync(process.execPath, 'r'), {code:'ERR_ACCESS_DENIED'});
// Cada letra descreve um tipo escalar. O primeiro carácter é o retorno.
const shapes = [
  'viiiiiiiiii','vi','vi','diiiii','iiii','viiiiiiii','viii','ii','vi','iii',
  'viiiii','viiiiiiiiiiiii','viii','iii','viiiiii','i','iiii','ii','viii','ii',
  'ii','i','ii','viiii','vii','iiiii','iiiii','iiiii','d','viii',
  'viiijj','iii','ii','v','iiiiijii','iiiiiij','iji','viiii','iijii','iii',
  'iii','iiiii','iii','iiii','iiji','vi','vii','viiii','vii'
];
const names = [...'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVW'];
const signatures = [...new Set(shapes)];
const scalar = {i:127, j:126, d:124};
function section(id, payload) {
  const n = payload.length;
  assert(n < 16384);
  return [id, ...(n < 128 ? [n] : [128 | (n & 127), n >> 7]), ...payload];
}
const types = signatures.flatMap(([result, ...args]) =>
  [96, args.length, ...args.map(x => scalar[x]), ...(result === 'v' ? [0] : [1,scalar[result]])]);
const imports = names.flatMap((name, i) =>
  [1,97,1,name.charCodeAt(0),0,signatures.indexOf(shapes[i])]);
const exportsList = names.flatMap((name, i) => [1,name.charCodeAt(0),0,i]);
// Sem código do candidato. Reexporta apenas funções sintéticas.
const fixture = Uint8Array.from([
  0,97,115,109,1,0,0,0,
  ...section(1,[signatures.length,...types]), ...section(2,[names.length,...imports]),
  ...section(5,[1,1,128,2,128,128,4]), ...section(7,[names.length,...exportsList])
]);
function loadFixture(input) {
  if (!(input instanceof Uint8Array) || input.length !== 694) throw Error('size');
  const copy = new Uint8Array(input);
  const digest = require('node:crypto').createHash('sha256').update(copy).digest('hex');
  if (digest !== '8039e252a09de27ae05d927fcbd85cbcb76c86217ba53b00fc0d693fb173d86d')
    throw Error('digest');
  return new WebAssembly.Module(copy);
}
assert.throws(() => loadFixture(), /^Error: size$/);
assert.throws(() => loadFixture(fixture.subarray(1)), /^Error: size$/);
const changed = fixture.slice();
changed[changed.length - 1] ^= 1;
assert.throws(() => loadFixture(changed), /^Error: digest$/);
const profile = loadFixture(fixture);
assert.throws(() => new WebAssembly.Instance(profile,{a:{}}), WebAssembly.LinkError);
const mocks = Object.fromEntries(names.map((name,i) => [name,(...args) => {
  assert.deepEqual(args,[...shapes[i].slice(1)].map(t => t === 'j' ? 1n : 1));
  return 1.5;
}]));
const linked = new WebAssembly.Instance(profile,{a:mocks});
for (const [i,name] of names.entries()) {
  const args = [...shapes[i].slice(1)].map(t => t === 'j' ? 1n : 1);
  assert.equal(linked.exports[name](...args), {i:1,d:1.5,v:undefined}[shapes[i][0]]);
}
assert.throws(() => linked.exports.K(1,1,1,1,1), TypeError);
// Sonda separada para limites de memória importada.
const wasm = new WebAssembly.Module(Uint8Array.from([
  0,97,115,109,1,0,0,0,2,12,1,1,97,1,109,2,1,128,2,128,128,4
]));
const memory = new WebAssembly.Memory({initial:256, maximum:65536});
assert.equal(memory.buffer.byteLength, 16777216);
new WebAssembly.Instance(wasm, {a:{m:memory}});
const small = new WebAssembly.Memory({initial:1, maximum:1});
assert.throws(() => new WebAssembly.Instance(wasm, {a:{m:small}}), WebAssembly.LinkError);
assert.throws(() => small.grow(1), RangeError);
console.log(JSON.stringify({version:process.version, arch:process.arch, os:process.platform,
                           initial:memory.buffer.byteLength, shapes, isolation_verified:false}));
"""


def probe() -> dict:
    executable = shutil.which("node")
    if not executable or not Path(executable).is_absolute():
        raise FileNotFoundError("Node indisponível")
    node = Path(executable).resolve(strict=True)
    if node.is_relative_to(Path(__file__).resolve().parents[1]) or node.is_relative_to(Path.cwd()):
        raise ValueError("Node local ao projeto")
    result = subprocess.run(
        [str(node), "--permission", "--disable-wasm-trap-handler", "-e", PROBE],
        env={k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ},
        stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=True,
    )
    return json.loads(result.stdout)


if __name__ == "__main__":
    print(json.dumps(probe()))
