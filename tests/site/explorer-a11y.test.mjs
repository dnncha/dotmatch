import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = path => readFileSync(new URL('../../' + path, import.meta.url), 'utf8');

test('hidden file input is removed from keyboard tab order and disabled while busy', () => {
  const explorer = read('app/tools/library-safety/explorer.tsx');
  const css = read('app/research.module.css');

  const inputMatch = explorer.match(/<input[^>]*id="library-file"[^>]*>/);
  assert(inputMatch, 'expected #library-file input');
  const inputTag = inputMatch[0];
  assert(inputTag.includes('tabIndex={-1}'), 'file input must set tabIndex={-1}');
  assert(inputTag.includes('aria-hidden="true"'), 'file input must set aria-hidden="true"');
  assert(inputTag.includes('disabled={busy}'), 'file input must set disabled={busy}');
  assert(!inputTag.includes('aria-label='), 'file input should drop redundant aria-label');

  const fileInputBlock = css.match(/\.fileInput\s*\{[^}]*\}/);
  assert(fileInputBlock, 'expected .fileInput CSS rule');
  assert(fileInputBlock[0].includes('clip-path: inset(50%);'), '.fileInput must use clip-path: inset(50%)');
  assert(!fileInputBlock[0].includes('clip: rect('), '.fileInput must not use deprecated clip: rect(...)');
});

test('self-disabling controls wire post-render focus transfers without stealing focus on example load', () => {
  const explorer = read('app/tools/library-safety/explorer.tsx');

  for (const refName of [
    'textareaRef',
    'searchInputRef',
    'tableRegionRef',
    'prevPageButtonRef',
    'nextPageButtonRef',
    'pendingFocusRef',
  ]) {
    assert(explorer.includes(refName), `expected ${refName} in explorer.tsx`);
  }

  assert(explorer.includes('ref={textareaRef} id="library-input"'));
  assert(explorer.includes('ref={searchInputRef} type="search"'));
  assert(explorer.includes('ref={tableRegionRef} className={styles.scroll}'));
  assert(explorer.includes('ref={prevPageButtonRef}'));
  assert(explorer.includes('ref={nextPageButtonRef}'));
  assert(explorer.includes('onClick={clearInput}'), 'Clear button should call clearInput');
  assert(explorer.includes('onClick={() => replaceText(example)}'), 'Load synthetic example should call replaceText directly');
  assert(explorer.includes('pendingFocusRef.current = "textarea"'), 'Clear must request textarea focus');
  assert(explorer.includes('pendingFocusRef.current = "search"'), 'Reset filters must request search focus');
  assert(explorer.includes('pendingFocusRef.current = totalPages > 1 ? "nextPage" : "tableRegion"'), 'Previous reaching page 1 must move focus');
  assert(explorer.includes('pendingFocusRef.current = totalPages > 1 ? "prevPage" : "tableRegion"'), 'Next reaching last page must move focus');
});

test('table updates announce politely via a dedicated debounced/immediate status region', () => {
  const explorer = read('app/tools/library-safety/explorer.tsx');

  const statusRegions = explorer.match(/<p className=\{styles\.srOnly\} role="status" aria-live="polite" aria-atomic="true">[^<]*<\/p>/g) ?? [];
  assert.equal(statusRegions.length, 2, 'expected both audit status and table status polite live regions');
  assert(statusRegions.some(tag => tag.includes('{liveStatus}')), 'expected audit liveStatus region');
  assert(statusRegions.some(tag => tag.includes('{tableStatus}')), 'expected tableStatus region');
  assert(explorer.includes('TABLE_STATUS_DEBOUNCE_MS = 300'), 'search status updates must debounce by 300 ms');
  assert(explorer.includes('0 matching targets'), 'empty table status must announce 0 matching targets');
  assert(explorer.includes('clearTableStatusTimer()'), 'search debounce timer must be cleaned up');
});
