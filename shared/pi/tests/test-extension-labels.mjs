import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { stripTypeScriptTypes } from 'node:module';
import { homedir } from 'node:os';
import { test } from 'node:test';
import { readJol } from '../../../tests/read-jol.mjs';

const root = process.env.PI_MONO_ROOT ?? path.join(homedir(), 'src', 'pi-mono');
const source = readFileSync(`${root}/packages/coding-agent/src/modes/interactive/interactive-mode.ts`, 'utf8');
const { find: anchor, replace: replacement } = readJol(new URL('../extension-labels.jol', import.meta.url));
const methods = source.slice(source.indexOf('\tprivate getShortPath('), source.indexOf('\tprivate getDisplaySourceInfo('));
assert.ok(methods.includes('private getCompactExtensionLabels('));
const code = `class Formatter {
  formatDisplayPath(p: string) { return p; }
  isPackageSource(info?: {source: string}) { return /^(npm:|git:)/.test(info?.source ?? ''); }
  ${methods}
  labels(extensions: any[]) { ${replacement} return extensionLabels; }
  originals(extensions: any[]) { return this.getCompactExtensionLabels(extensions); }
}
return new Formatter();`;
const compiled = stripTypeScriptTypes(`function createFormatter() { ${code} }`);
const formatter = new Function('path', 'parseGitUrl', `${compiled}\nreturn createFormatter();`)(path, () => undefined);
const npmRoot = '/agent/npm/node_modules';
const specs = [
  ['@diousk/pi-warm-cache', 'src/index.ts'],
  ['@raquezha/noheadroom', 'extensions/index.ts'],
  ['pi-prompt-snippets', 'index.ts'],
  ['pi-resource-center', 'resource-center/index.ts'],
  ['pi-rtk-optimizer', 'index.ts'],
];
const packages = specs.map(([name, file]) => ({
  path: `${npmRoot}/${name}/${file}`,
  sourceInfo: { source: `npm:${name}`, baseDir: `${npmRoot}/${name}`, scope: 'user', origin: 'package' },
}));
const locals = [{ path: '/agent/extensions/herdr-agent-state.ts' }, { path: '/projects/slash-commands/index.ts' }];
const before = [...packages.slice(0, 2), locals[0], ...packages.slice(2), locals[1]];
const after = before.map((entry) => ({ ...entry, sourceInfo: { ...entry.sourceInfo, source: entry.sourceInfo?.baseDir ?? 'local' } }));
const expected = ['warm-cache', 'noheadroom', 'herdr-agent-state', 'prompt-snippets', 'resource-center', 'rtk-optimizer', 'slash-commands'];

test('matches original labels before applying requested formatting', () => {
  assert.deepEqual(formatter.originals(before), [
    '@diousk/pi-warm-cache:src', '@raquezha/noheadroom', 'herdr-agent-state.ts',
    'pi-prompt-snippets', 'pi-resource-center:resource-center', 'pi-rtk-optimizer', 'slash-commands',
  ]);
  assert.deepEqual(formatter.labels(before), expected);
});

test('labels survive activation without changing resource metadata', () => {
  const snapshot = JSON.stringify(after);
  assert.deepEqual(formatter.labels(after), expected);
  assert.equal(JSON.stringify(after), snapshot);
});

test('recovers npm identity even without source metadata', () => {
  assert.deepEqual(formatter.labels(packages.map(({ path }) => ({ path }))), [
    'warm-cache', 'noheadroom', 'prompt-snippets', 'resource-center', 'rtk-optimizer',
  ]);
});

test('uses innermost npm package and handles Windows separators', () => {
  assert.deepEqual(formatter.labels([
    { path: '/x/node_modules/outer/node_modules/@scope/pi-inner/src/index.ts' },
    { path: 'C:\\agent\\node_modules\\@scope\\pi-windows\\extensions\\index.ts' },
  ]), ['inner', 'windows']);
});

test('formats local labels and leaves non-npm identities alone', () => {
  assert.deepEqual(formatter.labels([
    { path: '/agent/extensions/foo.bar.ts' },
    { path: '/agent/extensions/custom:variant.ts' },
    { path: '/agent/extensions/prefix-pi-thing.ts' },
    { path: '/agent/extensions/plain.ts' },
  ]), ['foo', 'custom', 'thing', 'plain']);
});

test('single-line anchor is unique or replacement is already applied', () => {
  assert.equal(anchor.trim().split('\n').length, 1);
  assert.ok(source.includes(replacement) || source.split(anchor).length === 2);
});
