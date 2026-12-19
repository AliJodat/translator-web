const storage = (typeof browser !== 'undefined' ? browser : chrome).storage.local;

// آدرس سرور می‌تواند شامل نام‌کاربری/رمز باشد (https://user:pass@host) برای حالت auth_basic در Nginx.
// fetch() آدرس‌های دارای رمز را رد می‌کند، پس رمز را جدا و به‌صورت هدر Authorization می‌فرستیم.
function buildTarget(server) {
  const u = new URL(server);
  const headers = { 'Content-Type': 'application/json' };
  if (u.username || u.password) {
    const cred = decodeURIComponent(u.username) + ':' + decodeURIComponent(u.password);
    headers['Authorization'] = 'Basic ' + btoa(unescape(encodeURIComponent(cred)));
    u.username = '';
    u.password = '';
  }
  return { base: u.origin + u.pathname.replace(/\/+$/, ''), headers };
}

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === 'translate') {
    storage.get(['serverUrl'], async (data) => {
      let server = (data && data.serverUrl) ? data.serverUrl.replace(/\/+$/, '') : 'http://127.0.0.1';
      
      try {
        const target = buildTarget(server);
        const response = await fetch(`${target.base}/api/translate`, {
          method: 'POST',
          headers: target.headers,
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
