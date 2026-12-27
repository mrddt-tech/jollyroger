import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

// Use Jolly Roger's parser so the tests see the same text as the command.
export function readJol(filename) {
  const script = `
import json
from pathlib import Path
import sys
from jollyroger import load_patch

patch = load_patch(Path(sys.argv[1]), Path.cwd())
print(json.dumps({"find": patch.find, "replace": patch.replace}))
`;
  return JSON.parse(execFileSync('python3', ['-B', '-c', script, fileURLToPath(filename)], {
    cwd: fileURLToPath(new URL('../', import.meta.url)),
    encoding: 'utf8',
  }));
}
