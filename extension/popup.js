// 截图传送门 · 弹窗逻辑

const DEFAULTS = {
  serverUrl: 'http://127.0.0.1:17890',
  autoCopy: true,
  autoSend: true,
  defaultPrompt: '帮我看看这张截图：先说明画面里有什么；如果里面有题目请解答，如果是报错或界面问题请分析原因并给出解决办法。'
};

const $ = (id) => document.getElementById(id);

async function loadSettings() {
  const stored = await chrome.storage.local.get('settings');
  return { ...DEFAULTS, ...(stored.settings || {}) };
}

function normalizeServer(url) {
  return String(url || DEFAULTS.serverUrl).trim().replace(/\/+$/, '');
}

function showHint(text, isError) {
  const el = $('hint');
  el.textContent = text;
  el.classList.toggle('error', !!isError);
}

async function pingServer(serverUrl) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 1500);
  try {
    const res = await fetch(normalizeServer(serverUrl) + '/ping', { signal: ctrl.signal });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

async function refreshServer(serverUrl) {
  const dot = $('serverDot');
  const info = $('serverInfo');
  dot.className = 'dot';
  info.textContent = '正在检测本地服务…';
  try {
    const data = await pingServer(serverUrl);
    dot.classList.add('ok');
    info.textContent = `本地服务已连接 · 已收 ${data.count || 0} 张` + (data.autosend === false ? '（未启用自动发送）' : '');
    info.title = data.inbox || '';
  } catch (e) {
    dot.classList.add('bad');
    info.textContent = '本地服务未启动：请先双击 start-receiver.bat，否则截图无法自动发送';
    info.title = '';
  }
}

async function renderLast() {
  const { lastShot } = await chrome.storage.local.get('lastShot');
  const card = $('lastCard');
  if (!lastShot || !lastShot.dataUrl) {
    card.hidden = true;
    return;
  }
  card.hidden = false;
  $('lastImg').src = lastShot.dataUrl;
  $('lastTime').textContent = new Date(lastShot.time).toLocaleTimeString('zh-CN', { hour12: false });

  const bits = [];
  if (lastShot.autoSent) bits.push('已发送到 WorkBuddy');
  else if (lastShot.saved) bits.push('已存入收件箱');
  if (lastShot.copied) bits.push('已复制');
  if (lastShot.error) bits.push('发送失败');
  $('lastStatus').textContent = bits.join(' · ') || '已捕获';
  $('lastStatus').title = lastShot.error || (lastShot.saved ? lastShot.saved.path : '');
}

$('btnRegion').addEventListener('click', async () => {
  const btn = $('btnRegion');
  btn.disabled = true;
  try {
    const r = await chrome.runtime.sendMessage({ type: 'SB_START_REGION' });
    if (!r || !r.ok) {
      showHint((r && r.error) || '启动框选失败', true);
      btn.disabled = false;
      return;
    }
    window.close();
  } catch (e) {
    showHint('启动框选失败：' + ((e && e.message) || e), true);
    btn.disabled = false;
  }
});

$('btnFull').addEventListener('click', async () => {
  const btn = $('btnFull');
  btn.disabled = true;
  btn.textContent = '正在截图并发送…';
  try {
    const r = await chrome.runtime.sendMessage({ type: 'SB_CAPTURE_FULL' });
    if (!r || !r.ok) {
      showHint((r && r.error) || '截图失败', true);
    } else {
      const res = r.result || {};
      if (res.autoSent) showHint('已发送到 WorkBuddy 并自动提问，请到 WorkBuddy 查看回答。', false);
      else if (res.saved) showHint((res.error || '已存入收件箱，但未自动发送') + '。可手动 Ctrl+V 粘贴提问。', true);
      else if (res.copied) showHint('已复制到剪贴板，但未能发送到 WorkBuddy：' + (res.error || '本地服务未启动'), true);
      else showHint((res.error || '截图已捕获，但复制与发送均失败'), true);
    }
  } catch (e) {
    showHint('截图失败：' + ((e && e.message) || e), true);
  }
  btn.disabled = false;
  btn.textContent = '截取当前可见页面并发送';
  await renderLast();
});

$('btnCopy').addEventListener('click', async () => {
  const btn = $('btnCopy');
  const { lastShot } = await chrome.storage.local.get('lastShot');
  if (!lastShot || !lastShot.dataUrl) return;
  try {
    const blob = await (await fetch(lastShot.dataUrl)).blob();
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
    btn.textContent = '已复制 ✓';
  } catch (e) {
    btn.textContent = '复制失败';
  }
  setTimeout(() => { btn.textContent = '复制图片'; }, 1500);
});

$('btnSave').addEventListener('click', async () => {
  const settings = {
    serverUrl: normalizeServer($('serverUrl').value),
    autoCopy: $('autoCopy').checked,
    autoSend: $('autoSend').checked,
    defaultPrompt: $('defaultPrompt').value.trim() || DEFAULTS.defaultPrompt
  };
  if (!/^https?:\/\//i.test(settings.serverUrl)) {
    $('saveTip').textContent = '地址需以 http:// 开头';
    return;
  }
  await chrome.storage.local.set({ settings });
  $('serverUrl').value = settings.serverUrl;
  $('defaultPrompt').value = settings.defaultPrompt;
  $('saveTip').textContent = '已保存';
  setTimeout(() => { $('saveTip').textContent = ''; }, 1500);
  await refreshServer(settings.serverUrl);
});

(async function init() {
  const settings = await loadSettings();
  $('serverUrl').value = settings.serverUrl;
  $('autoCopy').checked = settings.autoCopy;
  $('autoSend').checked = settings.autoSend;
  $('defaultPrompt').value = settings.defaultPrompt;
  await Promise.all([refreshServer(settings.serverUrl), renderLast()]);
})();
