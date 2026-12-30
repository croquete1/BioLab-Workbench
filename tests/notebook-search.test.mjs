import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

test('reutiliza pesquisa ao restringir o estado e invalida ao trocar registos', () => {
  const page = readFileSync(new URL('../workbench/notebook.html', import.meta.url), 'utf8');
  let calls = 0;
  const fields = {pesquisa:{value:'ABC'}, filtro:{value:''}};
  const ctx = {
    records: [{title:'abc', state:'revisto'}, {title:'abcd', state:'novo'}, {title:'def', state:'novo'}],
    lastSearch:null, previousSearch:null, $:id => fields[id],
    matchesQuery(row, query) { calls++; return row.title.includes(query); }
  };
  const visible = runInNewContext(page.slice(page.indexOf('function visibleRecords()'),
    page.indexOf('function createIdAllocator(')) + '\nvisibleRecords', ctx);
  assert.equal(visible().length, 2);
  fields.filtro.value = 'revisto';
  assert.deepEqual(Array.from(visible()), [ctx.records[0]]);
  fields.filtro.value = 'novo';
  assert.deepEqual(Array.from(visible()), [ctx.records[1]]);
  assert.equal(calls, 3);
  ctx.records = [{title:'abcde', state:'novo'}];
  assert.deepEqual(Array.from(visible()), [ctx.records[0]]);
});
