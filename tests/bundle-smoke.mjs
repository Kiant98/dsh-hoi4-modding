// Run this against the extracted npm tarball so missing "files" entries fail CI.
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';

const root = resolve(process.argv[2] ?? '.');
if (process.argv[2]) {
  const files = await readdir(root, { recursive: true });
  const generated = files.filter(name =>
    /(^|[\\/])(__pycache__|\.cache|\.modkit)([\\/]|$)|\.(py[co]|log|sqlite)$/i.test(name));
  assert.deepEqual(generated, [], 'generated files in the distributed package');
}
const read = (name) => readFile(resolve(root, name), 'utf8');
const plugin = JSON.parse(await read('plugin.json'));
const pkg = JSON.parse(await read('package.json'));
assert.equal(pkg.version, plugin.version);
assert.match(await read(pkg.dsh.bundle.patch), /name: dsh-hoi4-modding/);
const { apply } = await import(pathToFileURL(resolve(root, pkg.main)));
let provider;
await apply({ skills: { registerProvider: create => { provider = create(); } } }, { mcp: false });
const candidates = await provider.list();
const expected = plugin.capabilities.skills.map(s => s.name).sort();
assert.deepEqual(candidates.map(s => s.name).sort(), expected);
for (const candidate of candidates) {
  const item = await provider.get(candidate);
  assert.ok(item.content.length && item.description.length);
}
const fallback = [];
await apply({ skills: { register: item => fallback.push(item.name) } }, { mcp: false });
assert.deepEqual(fallback.sort(), expected);

const requests = [
  ['initialize', {}],
  ['tools/list', {}],
  ['tools/call', { name: 'kiant_hoi4_audit_mod', arguments: {
    mod_path: resolve(root, 'examples/sample_mod'), checks: ['map', 'fonts', 'scripts'], limit: 2,
  } }],
];
const input = requests.map(([method, params], id) => JSON.stringify({ jsonrpc: '2.0', id, method, params })).join('\n') + '\n';
const run = spawnSync(process.env.PYTHON || 'python', ['-B', '-X', 'utf8', 'mcp-server/server.py'], {
  cwd: root, input, encoding: 'utf8', timeout: 30000,
});
assert.equal(run.status, 0, run.stderr);
const [init, listing, call] = run.stdout.trim().split(/\r?\n/).map(line => JSON.parse(line).result);
assert.equal(init.serverInfo.version, pkg.version);
const names = listing.tools.map(t => t.name).sort();
assert.deepEqual(names, plugin.capabilities.mcpServers['kiant-hoi4-modkit'].tools.toSorted());
assert.ok(!call.isError, call.content[0].text);
const report = JSON.parse(call.content[0].text);
assert.ok(report.scripts && report.map && report.fonts);
console.log(pkg.version, candidates.length, 'skills,', names.length, 'MCP tools, diagnostics OK');
