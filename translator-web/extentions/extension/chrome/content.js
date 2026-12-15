let popupEl = null;

function createPopup() {
  if (popupEl) return popupEl;
  popupEl = document.createElement('div');
  popupEl.id = 'chrome-translator-tooltip';
  Object.assign(popupEl.style, {
    position: 'absolute',
    zIndex: '2147483647',
    maxWidth: '340px',
    minWidth: '160px',
    background: '#0f172a',
    color: '#f8fafc',
    padding: '10px 14px',
    borderRadius: '8px',
    boxShadow: '0 10px 25px -5px rgba(0,0,0,0.5), 0 0 0 1px #334155',
    fontFamily: 'system-ui, -apple-system, sans-serif',
    fontSize: '13px',
    lineHeight: '1.5',
    direction: 'rtl',
    textAlign: 'right',
    display: 'none',
    transition: 'opacity 0.15s ease',
    pointerEvents: 'auto'
  });
  document.body.appendChild(popupEl);
  return popupEl;
}

document.addEventListener('mouseup', (e) => {
  if (popupEl && popupEl.contains(e.target)) return;

  const selectedText = window.getSelection().toString().trim();
  const tooltip = createPopup();

  if (!selectedText || selectedText.length < 2 || selectedText.length > 500) {
    tooltip.style.display = 'none';
    return;
  }

  const selection = window.getSelection();
  if (selection.rangeCount === 0) return;
  const range = selection.getRangeAt(0);
  const rect = range.getBoundingClientRect();

  tooltip.style.left = `${window.scrollX + rect.left}px`;
  tooltip.style.top = `${window.scrollY + rect.bottom + 8}px`;
  tooltip.style.display = 'block';
  tooltip.innerHTML = '<span style="color:#94a3b8;font-size:11px;">در حال ترجمه و کش...</span>';

  chrome.runtime.sendMessage({ action: 'translate', text: selectedText }, (res) => {
    if (chrome.runtime.lastError) {
      tooltip.innerHTML = `<span style="color:#ef4444;font-size:11px;">⚠️ خطا: ${chrome.runtime.lastError.message}</span>`;
      return;
    }

    if (!res || !res.success) {
      tooltip.innerHTML = `<span style="color:#ef4444;font-size:11px;">⚠️ خطا در دریافت: ${res ? res.error : 'عدم پاسخ'}</span>`;
      return;
    }

    const data = res.data;
    const trans = data.result || data.translation || 'ترجمه‌ای یافت نشد';
    const isCached = data.stats && data.stats.offline;

    tooltip.innerHTML = `
      <div style="font-weight:600; color:#38bdf8; margin-bottom:4px; font-size:13px;">${trans}</div>
      <div style="display:flex; justify-content:space-between; align-items:center; font-size:10px; color:#64748b; border-top:1px solid #1e293b; padding-top:4px; margin-top:6px;">
        <span>${isCached ? '⚡ از حافظه دائمی (Cache)' : '🌐 ترجمه جدید و ذخیره‌شده'}</span>
        <span style="direction:ltr; opacity:0.7;">${selectedText.slice(0, 15)}...</span>
      </div>
    `;
  });
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && popupEl) popupEl.style.display = 'none';
});
document.addEventListener('mousedown', (e) => {
  if (popupEl && !popupEl.contains(e.target)) popupEl.style.display = 'none';
});
