import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import vm from 'node:vm';
import {
  POLICY_KEYS,
  POLICY_LABELS,
  STATE_KEYS,
  STATE_LABELS,
} from '../../lib/policy-labels.ts';

const read = path => readFileSync(new URL('../../' + path, import.meta.url), 'utf8');

test('TypeScript, Python fallback, and interactive report share identical policy and state labels', () => {
  const pyJson = execFileSync(
    'python3',
    [
      '-c',
      'import importlib.util, json; '
      + 'spec = importlib.util.spec_from_file_location("sr", "python/dotmatch/sensitivity_review.py"); '
      + 'mod = importlib.util.module_from_spec(spec); '
      + 'assets_spec = importlib.util.spec_from_file_location("sensitivity_review_assets", "python/dotmatch/sensitivity_review_assets.py"); '
      + 'assets_mod = importlib.util.module_from_spec(assets_spec); '
      + 'import sys; sys.modules["sensitivity_review_assets"] = assets_mod; assets_spec.loader.exec_module(assets_mod); '
      + 'spec.loader.exec_module(mod); '
      + 'print(json.dumps({"modes": list(mod.MODES), "states": list(mod.STATES), "policy_labels": mod.POLICY_LABELS, "state_labels": mod.STATE_LABELS}))',
    ],
    { cwd: new URL('../../', import.meta.url), encoding: 'utf8' },
  );
  const py = JSON.parse(pyJson);

  assert.deepEqual([...POLICY_KEYS], py.modes);
  assert.deepEqual([...STATE_KEYS], py.states);
  assert.deepEqual({ ...POLICY_LABELS }, py.policy_labels);
  assert.deepEqual({ ...STATE_LABELS }, py.state_labels);

  const assets = read('python/dotmatch/sensitivity_review_assets.py');
  const labelMatch = assets.match(/const LABEL = (\{[^;]+\});/);
  assert(labelMatch, 'JS LABEL object not found in sensitivity_review_assets.py');
  const jsLabels = vm.runInNewContext(`(${labelMatch[1]})`);

  for (const key of POLICY_KEYS) {
    assert.equal(jsLabels[key], POLICY_LABELS[key], `JS LABEL mismatch for policy ${key}`);
  }
  for (const key of STATE_KEYS) {
    assert.equal(jsLabels[key], STATE_LABELS[key], `JS LABEL mismatch for state ${key}`);
  }
});
