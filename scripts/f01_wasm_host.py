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
// Módulo sem funções, apenas importa memória a.m.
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
                           initial:memory.buffer.byteLength, isolation_verified:false}));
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
