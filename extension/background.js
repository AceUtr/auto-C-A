// 截图传送门 · 后台 Service Worker
// 流程：Alt+A / 弹窗 -> 页面框选 -> captureVisibleTab -> offscreen 裁剪
//       -> 页面内快捷提问框（可留空自动提问）-> 上传本地服务 -> 服务自动送入 WorkBuddy 并发送

const DEFAULTS = {
  serverUrl: 'http://127.0.0.1:17890',
  autoCopy: true,
  autoSend: true,
  defaultPrompt: '帮我看看这张截图：先说明画面里有什么；如果里面有题目请解答，如果是报错或界面问题请分析原因并给出解决办法。'
};

async function getSettings() {
  const stored = await chrome.storage.local.get('settings');
  return { ...DEFAULTS, ...(stored.settings || {}) };
}

function normalizeServer(url) {
  return String(url || DEFAULTS.serverUrl).trim().replace(/\/+$/, '');
}

// 诊断日志：写入本地服务（inbox/extension.log），失败不影响主流程
async function log(msg, src) {
  try {
    const s = await getSettings();
    await fetch(normalizeServer(s.serverUrl) + '/log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ src: src || 'bg', msg: String(msg).slice(0, 1500) })
    });
  } catch (e) {}
}

function errText(e) {
  return String((e && (e.stack || e.message)) || e).slice(0, 800);
}

/* ---------------- offscreen 文档（裁剪 / 写剪贴板） ---------------- */

let offscreenPromise = null;

function ensureOffscreen() {
  if (!offscreenPromise) {
    offscreenPromise = (async () => {
      const url = chrome.runtime.getURL('offscreen.html');
      if (chrome.runtime.getContexts) {
        const contexts = await chrome.runtime.getContexts({
          contextTypes: ['OFFSCREEN_DOCUMENT'],
          documentUrls: [url]
        });
        if (contexts.length > 0) return;
      }
      try {
        await log('ensureOffscreen: creating');
        await chrome.offscreen.createDocument({
          url: 'offscreen.html',
          reasons: ['CLIPBOARD', 'BLOBS'],
          justification: '裁剪截图并写入系统剪贴板'
        });
        await log('ensureOffscreen: created');
      } catch (err) {
        const msg = String((err && err.message) || err);
        if (!/single offscreen/i.test(msg)) throw err;
      }
    })().finally(() => {
      offscreenPromise = null;
    });
  }
  return offscreenPromise;
}

function withTimeout(promise, ms, label) {
  return Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error(label + ' timeout')), ms))
  ]);
}

// 在 Service Worker 内用 OffscreenCanvas 裁剪（offscreen 文档不可用时的兜底）
async function cropInSW(dataUrl, rect, dpr) {
  const blob = await (await fetch(dataUrl)).blob();
  const bmp = await createImageBitmap(blob);
  const scale = dpr || 1;
  const iw = bmp.width;
  const ih = bmp.height;
  let sx = Math.round(rect.x * scale);
  let sy = Math.round(rect.y * scale);
  let sw = Math.round(rect.w * scale);
  let sh = Math.round(rect.h * scale);
  sx = Math.max(0, Math.min(sx, iw - 1));
  sy = Math.max(0, Math.min(sy, ih - 1));
  sw = Math.max(1, Math.min(sw, iw - sx));
  sh = Math.max(1, Math.min(sh, ih - sy));
  const canvas = new OffscreenCanvas(sw, sh);
  const ctx = canvas.getContext('2d');
  ctx.drawImage(bmp, sx, sy, sw, sh, 0, 0, sw, sh);
  const out = await canvas.convertToBlob({ type: 'image/png' });
  const buf = new Uint8Array(await out.arrayBuffer());
  let bin = '';
  const CH = 0x8000;
  for (let i = 0; i < buf.length; i += CH) {
    bin += String.fromCharCode.apply(null, buf.subarray(i, i + CH));
  }
  return 'data:image/png;base64,' + btoa(bin);
}

async function cropShot(dataUrl, rect, dpr) {
  // 优先在 Service Worker 内用 OffscreenCanvas 裁剪：不依赖 offscreen 文档，稳定且快
  try {
    const out = await cropInSW(dataUrl, rect, dpr);
    await log('crop: SW ok len=' + out.length);
    return out;
  } catch (e) {
    await log('crop: SW error ' + errText(e));
  }
  // 兜底：交给 offscreen 文档裁剪
  try {
    await ensureOffscreen();
    await log('crop: sending to offscreen');
    const res = await offscreenSend({ target: 'offscreen', type: 'crop', dataUrl, rect, dpr }, 4000);
    if (res && res.ok) return res.dataUrl;
    await log('crop: offscreen failed ' + JSON.stringify(res));
  } catch (e) {
    await log('crop: offscreen error ' + errText(e));
  }
  throw new Error('裁剪截图失败');
}

// 给 offscreen 文档发消息：文档刚创建时监听器可能还没注册，遇到"连接不存在"就重试
async function offscreenSend(msg, timeoutMs) {
  let lastErr = null;
  for (let i = 0; i < 15; i++) {
    try {
      return await withTimeout(chrome.runtime.sendMessage(msg), timeoutMs, 'offscreen ' + msg.type);
    } catch (e) {
      lastErr = e;
      const m = String((e && e.message) || e);
      if (!/Receiving end does not exist|Could not establish connection/i.test(m)) throw e;
      await new Promise((r) => setTimeout(r, 120));
    }
  }
  throw lastErr;
}

async function copyToClipboard(dataUrl, settings) {
  // 优先交给本地收件服务写剪贴板（Windows 上最可靠）
  try {
    const server = normalizeServer((settings || await getSettings()).serverUrl);
    const blob = await (await fetch(dataUrl)).blob();
    const res = await withTimeout(
      fetch(`${server}/clipboard`, { method: 'POST', headers: { 'Content-Type': 'image/png' }, body: blob }),
      3000,
      'local clipboard'
    );
    const info = await res.json().catch(() => null);
    if (info && info.ok) return true;
    await log('copy: local service failed ' + JSON.stringify(info));
  } catch (e) {
    await log('copy: local service error ' + errText(e));
  }
  // 兜底：offscreen 文档（本地服务未启动时）
  try {
    await ensureOffscreen();
    const res = await offscreenSend({ target: 'offscreen', type: 'copy', dataUrl }, 3000);
    if (!res || !res.ok) await log('copy: offscreen failed ' + JSON.stringify(res));
    return !!(res && res.ok);
  } catch (e) {
    await log('copy: error ' + errText(e));
    return false;
  }
}

/* ---------------- 上传（本地服务会负责自动送入 WorkBuddy） ---------------- */

async function uploadShot(dataUrl, meta, prompt, settings) {
  const blob = await (await fetch(dataUrl)).blob();
  const server = normalizeServer(settings.serverUrl);
  const qs = new URLSearchParams({
    url: meta.url || '',
    title: meta.title || '',
    prompt: prompt || '',
    autosend: settings.autoSend ? '1' : '0'
  });
  const res = await fetch(`${server}/upload?${qs.toString()}`, {
    method: 'POST',
    headers: { 'Content-Type': 'image/png' },
    body: blob
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

/* ---------------- 收尾：上传自动发送 + 复制 + 通知 ---------------- */

async function finishShot(dataUrl, meta, prompt, settings) {
  const result = {
    time: Date.now(),
    meta,
    prompt,
    dataUrl,
    copied: false,
    copyError: null,
    saved: null,
    autoSent: false,
    error: null
  };

  if (settings.autoSend) {
    try {
      const info = await uploadShot(dataUrl, meta, prompt, settings);
      result.saved = { path: info.path, file: info.file };
      if (info.autosend) {
        result.autoSent = !!info.autosend.ok;
        result.targetLabel = info.autosend.target || null;
        if (!info.autosend.ok) {
          result.error = `自动发送失败：${info.autosend.error || '未知原因'}`;
        }
      } else {
        result.error = '本地服务未返回自动发送结果（请重启 start-receiver.bat 更新服务）';
      }
    } catch (e) {
      result.error = `发送失败：${(e && e.message) || e}（本地收件服务可能未启动）`;
    }
  }

  if (settings.autoCopy) {
    try {
      result.copied = await copyToClipboard(dataUrl, settings);
      if (!result.copied) result.copyError = '剪贴板写入被拒绝';
    } catch (e) {
      result.copyError = String((e && e.message) || e);
    }
  }

  try {
    await chrome.storage.local.set({ lastShot: result });
  } catch (e) {
    const { dataUrl: _omit, ...light } = result;
    try { await chrome.storage.local.set({ lastShot: { ...light, dataUrl: null } }); } catch (_) {}
  }

  await showResult(result);
  return result;
}

async function showResult(result) {
  const parts = [];
  if (result.autoSent) parts.push('已发送到 WorkBuddy 并自动提问，回答正在生成中。');
  if (result.saved && !result.autoSent) parts.push(`已存入收件箱：${result.saved.file}`);
  if (result.copied) parts.push('截图已复制到剪贴板，也可手动 Ctrl+V 粘贴提问。');
  if (result.error) parts.push(result.error);
  if (!result.copied && result.copyError) parts.push('剪贴板复制失败，可在弹窗里点「复制图片」。');

  const ok = !!(result.autoSent || result.saved || result.copied);
  await setBadge(ok ? '✓' : '!', ok ? '#16a34a' : '#dc2626');

  try {
    await chrome.notifications.create('sb-' + Date.now(), {
      type: 'basic',
      iconUrl: chrome.runtime.getURL('icons/icon128.png'),
      title: result.autoSent ? '已发送到 WorkBuddy' : ok ? '截图已捕获' : '截图失败',
      message: parts.join('\n') || '未知错误',
      priority: 1,
      silent: true
    });
  } catch (e) {}
}

async function reportError(err) {
  const msg = String((err && err.message) || err);
  await setBadge('!', '#dc2626');
  try {
    await chrome.notifications.create('sb-err-' + Date.now(), {
      type: 'basic',
      iconUrl: chrome.runtime.getURL('icons/icon128.png'),
      title: '截图失败',
      message: msg,
      priority: 2,
      silent: true
    });
  } catch (e) {}
}

let badgeTimer = null;

async function setBadge(text, color) {
  try {
    await chrome.action.setBadgeBackgroundColor({ color });
    await chrome.action.setBadgeText({ text });
  } catch (e) {}
  clearTimeout(badgeTimer);
  badgeTimer = setTimeout(() => {
    chrome.action.setBadgeText({ text: '' }).catch(() => {});
  }, 4000);
}

/* ---------------- 截图流程 ---------------- */

function isRestricted(url) {
  if (!url) return true;
  if (/^(chrome|edge|about|chrome-extension|extension|devtools|view-source|moz-extension|opera):/i.test(url)) return true;
  if (/^https:\/\/(chromewebstore\.google\.com|chrome\.google\.com\/webstore|microsoftedge\.microsoft\.com\/addons)/i.test(url)) return true;
  return false;
}

async function startRegion() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id) throw new Error('找不到当前标签页');
  if (isRestricted(tab.url)) throw new Error('当前页面是浏览器内置页面，无法截图');
  await log('startRegion tab=' + (tab.url || '').slice(0, 120));

  try {
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['content.js'] });
  } catch (e) {
    await log('executeScript ERR ' + errText(e));
    throw new Error('无法在当前页面截图（PDF 或浏览器内置页面不支持）');
  }
  await chrome.tabs.sendMessage(tab.id, { type: 'SB_START_SELECT' });
  await log('startRegion ok');
  return { ok: true };
}

async function captureFull(tab) {
  if (isRestricted(tab.url)) throw new Error('当前页面是浏览器内置页面，无法截图');
  const settings = await getSettings();
  const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: 'png' });
  const meta = { url: tab.url || '', title: tab.title || '', mode: 'full' };
  return finishShot(dataUrl, meta, settings.defaultPrompt, settings);
}

function pendingKey(tabId) {
  return 'pending_' + tabId;
}

async function setPending(tabId, data) {
  const key = pendingKey(tabId);
  await chrome.storage.session.set({ [key]: data });
  setTimeout(() => { chrome.storage.session.remove(key).catch(() => {}); }, 60000);
}

/* ---------------- 消息与命令 ---------------- */

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || typeof msg !== 'object') return;

  if (msg.type === 'SB_START_REGION') {
    startRegion()
      .then((r) => sendResponse(r))
      .catch(async (e) => {
        await reportError(e);
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      });
    return true;
  }

  if (msg.type === 'SB_CAPTURE_FULL') {
    (async () => {
      try {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (!tab) throw new Error('找不到当前标签页');
        const result = await captureFull(tab);
        sendResponse({ ok: true, result });
      } catch (e) {
        await reportError(e);
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }

  if (msg.type === 'SB_LOG') {
    log('content: ' + msg.msg);
    sendResponse({ ok: true });
    return;
  }

  // 框选完成：立即截屏并裁剪，暂存，等页面里的提问框确认
  if (msg.type === 'SB_REGION_DONE') {
    if (!sender.tab || !sender.tab.id) return;
    (async () => {
      try {
        const settings = await getSettings();
        await log('region_done rect=' + JSON.stringify(msg.rect) + ' dpr=' + msg.dpr + ' tab=' + (msg.url || '').slice(0, 80));
        const full = await chrome.tabs.captureVisibleTab(sender.tab.windowId, { format: 'png' });
        await log('captured full len=' + full.length);
        const cropped = await cropShot(full, msg.rect, msg.dpr || 1);
        await log('cropped len=' + cropped.length);
        const meta = {
          url: msg.url || sender.tab.url || '',
          title: msg.title || sender.tab.title || '',
          mode: 'region'
        };
        await setPending(sender.tab.id, { dataUrl: cropped, meta });
        await log('pending saved tabId=' + sender.tab.id);
        sendResponse({ ok: true, defaultPrompt: settings.defaultPrompt });
      } catch (e) {
        await log('REGION_ERR ' + errText(e));
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }

  // 页面内提问框确认发送
  if (msg.type === 'SB_ASK') {
    (async () => {
      const tabId = sender.tab && sender.tab.id;
      if (!tabId) {
        sendResponse({ ok: false, error: '找不到标签页' });
        return;
      }
      const key = pendingKey(tabId);
      await log('ask tabId=' + tabId + ' prompt=' + String(msg.prompt || '').slice(0, 100));
      const stored = await chrome.storage.session.get(key);
      const pending = stored[key];
      await chrome.storage.session.remove(key).catch(() => {});
      if (!pending) {
        await log('ask ERR pending missing');
        sendResponse({ ok: false, error: '截图已过期，请重新截图' });
        return;
      }
      try {
        const settings = await getSettings();
        const prompt = String(msg.prompt || '').trim() || settings.defaultPrompt;
        const result = await finishShot(pending.dataUrl, pending.meta, prompt, settings);
        await log('ask done autoSent=' + result.autoSent + ' saved=' + !!result.saved + ' err=' + (result.error || '') + ' copyErr=' + (result.copyError || ''));
        sendResponse({ ok: true, result });
      } catch (e) {
        await log('ask ERR ' + errText(e));
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    })();
    return true;
  }
});

chrome.commands.onCommand.addListener((command) => {
  if (command === 'capture-region' || command === 'capture-region-backup') {
    log('command ' + command);
    startRegion().catch((e) => {
      log('startRegion ERR ' + errText(e));
      reportError(e);
    });
  }
});

chrome.runtime.onInstalled.addListener(async () => {
  const stored = await chrome.storage.local.get('settings');
  const merged = { ...DEFAULTS, ...(stored.settings || {}) };
  await chrome.storage.local.set({ settings: merged });
});
