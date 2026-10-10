const assert = require('node:assert/strict');
const test = require('node:test');
const { visibleRange } = require('../src/bf_highlight/review/static/list_virtualizer.js');

test('returns an empty range for empty lists', () => assert.deepEqual(visibleRange({ count: 0, scrollTop: 0, viewportHeight: 500, rowHeight: 50 }), { start: 0, end: 0, topSpacer: 0, bottomSpacer: 0 }));
test('includes partial rows and overscan at the beginning', () => assert.deepEqual(visibleRange({ count: 100, scrollTop: 25, viewportHeight: 101, rowHeight: 50, overscan: 2 }), { start: 0, end: 7, topSpacer: 0, bottomSpacer: 4650 }));
test('bounds the last range for very large collections', () => assert.deepEqual(visibleRange({ count: 5000, scrollTop: 4990 * 40, viewportHeight: 300, rowHeight: 40, overscan: 4 }), { start: 4984, end: 5000, topSpacer: 199360, bottomSpacer: 0 }));
