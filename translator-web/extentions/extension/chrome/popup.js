const urlInput = document.getElementById('url');
const msg = document.getElementById('msg');

chrome.storage.local.get(['serverUrl'], (res) => {
  if (res && res.serverUrl) {
    urlInput.value = res.serverUrl;
  } else {
    urlInput.value = 'http://127.0.0.1';
  }
});

document.getElementById('save').addEventListener('click', () => {
  let val = urlInput.value.trim().replace(/\/+$/, '');
  if (!val.startsWith('http://') && !val.startsWith('https://')) {
    val = 'http://' + val;
  }
  
  chrome.storage.local.set({ serverUrl: val }, () => {
    urlInput.value = val;
    msg.style.display = 'block';
    setTimeout(() => {
      msg.style.display = 'none';
    }, 2000);
  });
});
