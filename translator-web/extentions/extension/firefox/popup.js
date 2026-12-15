const storage = (typeof browser !== 'undefined' ? browser : chrome).storage.local;
const urlInput = document.getElementById('url');
const msg = document.getElementById('msg');

// بارگذاری آدرس ذخیره‌شده قبلی
storage.get(['serverUrl'], (res) => {
  if (res && res.serverUrl) {
    urlInput.value = res.serverUrl;
  } else {
    urlInput.value = 'http://127.0.0.1';
  }
});

// ذخیره آدرس جدید
document.getElementById('save').addEventListener('click', () => {
  let val = urlInput.value.trim().replace(/\/+$/, '');
  if (!val.startsWith('http://') && !val.startsWith('https://')) {
    val = 'http://' + val;
  }
  
  storage.set({ serverUrl: val }, () => {
    urlInput.value = val;
    msg.style.display = 'block';
    setTimeout(() => {
      msg.style.display = 'none';
    }, 2000);
  });
});
