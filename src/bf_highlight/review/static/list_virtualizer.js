(function (root) {
  function visibleRange({ count, scrollTop, viewportHeight, rowHeight, overscan = 6 }) {
    const total = Math.max(0, Math.floor(count));
    const height = Math.max(1, Number(rowHeight) || 1);
    const visible = Math.ceil(Math.max(0, viewportHeight) / height) + overscan * 2;
    const start = Math.min(Math.max(0, total - visible), Math.max(0, Math.floor(Math.max(0, scrollTop) / height) - overscan));
    const end = Math.min(total, start + visible);
    return { start, end, topSpacer: start * height, bottomSpacer: Math.max(0, (total - end) * height) };
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = { visibleRange };
  if (root) root.PreCutListVirtualizer = { visibleRange };
})(typeof window === 'undefined' ? null : window);
