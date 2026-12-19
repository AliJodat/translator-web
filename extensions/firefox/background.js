const storage = (typeof browser !== 'undefined' ? browser : chrome).storage.local;

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === 'translate') {
    storage.get(['serverUrl'], async (data) => {
      let server = (data && data.serverUrl) ? data.serverUrl.replace(/\/+$/, '') : 'http://127.0.0.1';
      
      try {
        const response = await fetch(`${server}/api/translate`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            q: request.text,
            text: request.text,
            mode: 'auto',
            commit: true
          })
        });

        if (!response.ok) {
          sendResponse({ success: false, error: 'HTTP ' + response.status });
          return;
        }

        const result = await response.json();
        sendResponse({ success: true, data: result });
      } catch (err) {
        sendResponse({ success: false, error: err.message });
      }
    });

    return true; // برای فعال نگه‌داشتن ارتباط آسنکرون
  }
});
