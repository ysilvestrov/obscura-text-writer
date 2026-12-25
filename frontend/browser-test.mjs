// Tests live beside Python tests; resolve the dev-only runner from this package.
import {test, expect} from '@playwright/test';
export {test, expect};

// Routes are taken off with page.unrouteAll({behavior:'ignoreErrors'}), not 'wait' (#736, #737): with two requests in
// flight Playwright 1.64 drops the interception after the first handler ends and continues the second request itself, so
// the second handler fails with «Route is already handled!». A handler that fails before the clean-up still fails the test.

// WORKSPACE-TRANSITION: the page template already says aria-busy="false", so the panel tells of a loaded material only
// once the tab of that material is selected (the tabs are drawn when the scene starts to open).
export async function materialReady(page, mode) {
  await expect(page.locator(`#mode-tabs [data-mode="${mode}"]`)).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#workspace-material')).toHaveAttribute('aria-busy', 'false');
}

// The rich editor takes text a moment later than the material is in: a draft stays locked until its comments are read.
// toBeEditable() passes over a contenteditable="false" element, so the attribute itself is the sign.
export async function richEditorReady(page, mode) {
  await materialReady(page, mode);
  await expect(page.locator('.rich-text-surface .ProseMirror')).toHaveAttribute('contenteditable', 'true');
}
