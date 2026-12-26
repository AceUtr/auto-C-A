// 页面内框选截图 + 快捷提问框（Shadow DOM 隔离，不受页面样式影响）
(() => {
  // 扩展重载后旧的内容脚本会失联；再次注入时先拆掉旧实例，避免"已加载"标记把新实例挡在门外
  if (typeof window.__sbBridgeTeardown === 'function') {
    try { window.__sbBridgeTeardown(); } catch (e) {}
  }

  const HOST_ID = 'sb-bridge-host';
  const AUTO_SEND_MS = 5000;

  let mode = null; // null | 'select' | 'ask' | 'sending' | 'toast'
  let host = null;
  let shadow = null;
  let topLayer = null; // 页面已有的 top layer 元素（modal dialog / popover），遮罩挂在它内部
  let startX = 0;
  let startY = 0;
  let dragging = false;
  let autoTimer = null;
  let tickTimer = null;
  let toastTimer = null;

  function clog(msg) {
    try {
      chrome.runtime.sendMessage({ type: 'SB_LOG', msg: String(msg).slice(0, 500) }).catch(() => {});
    } catch (e) {}
  }

  const STYLE = `
    .root { position: fixed; inset: 0; pointer-events: none;
      font-family: -apple-system, "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif; }
    .overlay { position: absolute; inset: 0; pointer-events: auto; cursor: crosshair; background: transparent; }
    .hint { position: absolute; top: 18px; left: 50%; transform: translateX(-50%);
      padding: 8px 16px; border-radius: 999px; background: rgba(17,24,39,0.9); color: #fff;
      font-size: 13px; font-weight: 500; line-height: 1.4; letter-spacing: 0.2px;
      box-shadow: 0 8px 24px rgba(0,0,0,0.25); white-space: nowrap; pointer-events: none; }
    .sel { position: absolute; display: none; box-sizing: border-box; border: 2px solid #6366f1;
      background: rgba(99,102,241,0.10); box-shadow: 0 0 0 9999px rgba(15,23,42,0.45);
      border-radius: 2px; pointer-events: none; }
    .size { position: absolute; left: 0; top: -28px; padding: 3px 8px; border-radius: 6px;
      background: rgba(17,24,39,0.92); color: #fff; font: 600 12px/1.4 ui-monospace, Consolas, monospace;
      white-space: nowrap; pointer-events: none; }
    .panel { position: absolute; pointer-events: auto; box-sizing: border-box; width: 620px; max-width: calc(100vw - 20px);
      background: #ffffff; border: 1px solid #e6e9f2; border-radius: 16px; padding: 14px 14px 10px;
      box-shadow: 0 16px 48px rgba(15,23,42,0.30), 0 2px 8px rgba(15,23,42,0.08); color: #1f2430; }
    .row { display: flex; align-items: flex-end; gap: 10px; }
    .dot { flex: 0 0 auto; width: 9px; height: 9px; border-radius: 50%; background: #6366f1;
      box-shadow: 0 0 0 3px rgba(99,102,241,0.18); margin: 0 2px 12px 4px; }
    .q { flex: 1 1 auto; min-width: 0; border: none; outline: none; background: transparent; resize: none;
      font-family: inherit; font-size: 16px; line-height: 1.6; color: #1f2430; padding: 8px 4px;
      min-height: 64px; max-height: 180px; box-sizing: border-box; }
    .q::placeholder { color: #9aa3b5; }
    .send { flex: 0 0 auto; border: none; cursor: pointer; border-radius: 10px; padding: 10px 20px; margin-bottom: 6px;
      background: linear-gradient(135deg, #6366f1, #8b5cf6); color: #fff; font-size: 14px; font-weight: 600;
      box-shadow: 0 4px 12px rgba(99,102,241,0.3); }
    .send:hover { filter: brightness(1.05); }
    .tip { margin: 6px 0 0 23px; font-size: 12px; line-height: 1.6; color: #7b8496; }
    .toast { position: absolute; right: 24px; bottom: 24px; pointer-events: none; max-width: 380px;
      padding: 10px 16px; border-radius: 10px; background: rgba(17,24,39,0.92); color: #fff;
      font-size: 13px; line-height: 1.5; box-shadow: 0 10px 30px rgba(0,0,0,0.28); }
  `;

  function onRuntimeMessage(msg, sender, sendResponse) {
    if (msg && msg.type === 'SB_START_SELECT') {
      try {
        startSelect();
        sendResponse({ ok: true });
      } catch (e) {
        clog('startSelect ERR ' + ((e && (e.stack || e.message)) || e));
        sendResponse({ ok: false, error: String((e && e.message) || e) });
      }
    }
  }
  chrome.runtime.onMessage.addListener(onRuntimeMessage);

  window.__sbBridgeTeardown = () => {
    try { chrome.runtime.onMessage.removeListener(onRuntimeMessage); } catch (e) {}
    stopTimers();
    mode = null;
    dragging = false;
    try { removeHost(); } catch (e) {}
  };

  /* ---------------- host 管理 ---------------- */

  // 遮罩必须能盖住"页面自己用 showModal() 打开的弹窗"（例如题图放大层），而且遮罩自己必须可交互。
  //
  // 关键约束（Chrome 的 top layer / inert 规则）：
  //   1. top layer 只能由 <dialog>.showModal() 或 popover 进入，普通 fixed div 盖不住；
  //   2. 但 showModal() 会把整个 document 置为 inert —— 包括之后才 showPopover() 的元素
  //      （它在视觉上位于最上层，却收不到鼠标事件）；
  //   3. popover 同样收不到事件，因为 inert 是 document 级的。
  //
  // 因此这里不自己开 top layer，而是"钻进"页面已有的 top layer 元素里：
  // 把 shadow host 作为该 dialog / popover 的子节点插入 —— 它是那个元素的后代，
  // 不受 inert 影响，同时天然与页面弹窗同层，能盖住弹窗内容。
  // 页面没有 top layer 元素时，退回普通 fixed + 最高 z-index。
  function findTopLayerHost() {
    // :modal 精确匹配 modal dialog；:popover-open 匹配已展开的 popover
    const modals = Array.from(document.querySelectorAll('dialog[open]')).filter((d) => {
      try { return d.matches(':modal'); } catch (e) { return false; }
    });
    if (modals.length) return modals[modals.length - 1];
    const pops = Array.from(document.querySelectorAll('[popover]')).filter((p) => {
      try { return p.matches(':popover-open'); } catch (e) { return false; }
    });
    if (pops.length) return pops[pops.length - 1];
    return null;
  }

  function ensureHost(modal) {
    removeHost();
    if (modal === false) {
      // 轻提示用普通容器：不抢页面焦点、不阻塞页面交互
      host = document.createElement('div');
      host.id = HOST_ID;
      host.style.cssText = 'all:initial;position:fixed;inset:0;z-index:2147483647;pointer-events:none;';
      shadow = host.attachShadow({ mode: 'open' });
      const st = document.createElement('style');
      st.textContent = STYLE;
      shadow.appendChild(st);
      const r = document.createElement('div');
      r.className = 'root';
      shadow.appendChild(r);
      (document.documentElement || document.body).appendChild(host);
      return r;
    }

    host = document.createElement('div');
    host.id = HOST_ID;
    shadow = host.attachShadow({ mode: 'open' });
    const style = document.createElement('style');
    style.textContent = STYLE;
    shadow.appendChild(style);
    const root = document.createElement('div');
    root.className = 'root';
    shadow.appendChild(root);

    const layer = findTopLayerHost();
    if (layer) {
      // 挂在页面弹窗内部：position:fixed 让它铺满视口（fixed 不受 dialog 的 overflow 裁剪，
      // 除非祖先有 transform/filter，这里再退一步用 absolute 兜底）
      host.style.cssText =
        'all:initial;display:block;position:fixed;inset:0;width:100vw;height:100vh;' +
        'pointer-events:none;z-index:2147483647;';
      layer.appendChild(host);
      topLayer = layer;
    } else {
      // 没有 top layer 元素：普通 fixed 容器 + 最高 z-index 即可
      host.style.cssText =
        'all:initial;display:block;position:fixed;inset:0;width:100vw;height:100vh;' +
        'pointer-events:none;z-index:2147483647;';
      (document.documentElement || document.body).appendChild(host);
    }
    return root;
  }

  function removeHost() {
    topLayer = null;
    const old = document.getElementById(HOST_ID);
    if (old) old.remove();
    host = null;
    shadow = null;
  }

  // Esc 取消要稳：遮罩挂在页面弹窗内部，键盘事件目标可能在 shadow DOM 内的输入框、
  // 也可能在页面其它地方，因此多处挂捕获监听；host 拿到焦点时最稳。
  function bindEscape(onEscape) {
    const handler = (e) => {
      if (e.key !== 'Escape' && e.key !== 'Esc') return;
      if (mode !== 'select' && mode !== 'ask') return;
      e.preventDefault();
      e.stopPropagation();
      try { e.stopImmediatePropagation(); } catch (err) {}
      onEscape();
    };
    const targets = [];
    if (host) targets.push(host);
    targets.push(document, window);
    targets.forEach((t) => t.addEventListener('keydown', handler, true));
    return () => {
      targets.forEach((t) => t.removeEventListener('keydown', handler, true));
    };
  }

  function stopTimers() {
    if (autoTimer) { clearTimeout(autoTimer); autoTimer = null; }
    if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
    if (toastTimer) { clearTimeout(toastTimer); toastTimer = null; }
  }

  /* ---------------- 框选 ---------------- */

  function startSelect() {
    if (mode === 'select' || mode === 'ask') return;
    stopTimers();
    removeHost();
    mode = 'select';
    dragging = false;
    clog('select start on ' + location.href.slice(0, 80));

    const root = ensureHost();
    const overlay = document.createElement('div');
    overlay.className = 'overlay';
    overlay.tabIndex = -1;
    const hint = document.createElement('div');
    hint.className = 'hint';
    hint.textContent = '拖动框选截图区域 · 松开后自动发送 · Esc 取消';
    const sel = document.createElement('div');
    sel.className = 'sel';
    const size = document.createElement('span');
    size.className = 'size';
    sel.appendChild(size);
    overlay.appendChild(hint);
    overlay.appendChild(sel);
    root.appendChild(overlay);

    overlay.addEventListener('mousedown', onMouseDown);
    // 把焦点放到遮罩上，键盘事件（Esc）才能稳定送达页面而不是浏览器 UI
    try { overlay.focus({ preventScroll: true }); } catch (e) { overlay.focus(); }
    const unbindEsc = bindEscape(() => {
      mode = null;            // 先置位，避免 removeHost() 触发的 toggle 再次进入清理
      cleanupSelect();
    });

    function onMouseDown(e) {
      if (e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      dragging = true;
      startX = e.clientX;
      startY = e.clientY;
      sel.style.display = 'block';
      updateSel(e.clientX, e.clientY);
      window.addEventListener('mousemove', onMouseMove, true);
      window.addEventListener('mouseup', onMouseUp, true);
    }

    function getRect(cx, cy) {
      const x = Math.max(0, Math.min(startX, cx));
      const y = Math.max(0, Math.min(startY, cy));
      const right = Math.min(window.innerWidth, Math.max(startX, cx));
      const bottom = Math.min(window.innerHeight, Math.max(startY, cy));
      return { x, y, w: Math.max(0, right - x), h: Math.max(0, bottom - y) };
    }

    function updateSel(cx, cy) {
      const r = getRect(cx, cy);
      sel.style.left = r.x + 'px';
      sel.style.top = r.y + 'px';
      sel.style.width = r.w + 'px';
      sel.style.height = r.h + 'px';
      size.textContent = `${Math.round(r.w)} × ${Math.round(r.h)}`;
      size.style.left = Math.max(0, Math.min(r.x, window.innerWidth - 92)) + 'px';
      size.style.top = (r.y > 34 ? r.y - 30 : r.y + 8) + 'px';
    }

    function onMouseMove(e) {
      if (!dragging) return;
      e.preventDefault();
      updateSel(e.clientX, e.clientY);
    }

    function onMouseUp(e) {
      if (!dragging) return;
      dragging = false;
      const rect = getRect(e.clientX, e.clientY);
      cleanupSelect();
      clog('mouseup rect=' + Math.round(rect.w) + 'x' + Math.round(rect.h) + ' dpr=' + (window.devicePixelRatio || 1));
      if (rect.w < 6 || rect.h < 6) {
        mode = null;
        return;
      }
      sendRegion(rect);
    }

    function cleanupSelect() {
      window.removeEventListener('mousemove', onMouseMove, true);
      window.removeEventListener('mouseup', onMouseUp, true);
      try { unbindEsc(); } catch (e) {}
      removeHost();
    }
  }

  /* ---------------- 截图并请求后台裁剪 ---------------- */

  function sendRegion(rect) {
    mode = 'sending';
    const payload = {
      type: 'SB_REGION_DONE',
      rect: { x: rect.x, y: rect.y, w: rect.w, h: rect.h },
      dpr: window.devicePixelRatio || 1,
      url: location.href,
      title: document.title
    };

    // 等两帧 + 短暂延时，确保遮罩已从画面上消失再截图
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        setTimeout(() => {
          chrome.runtime.sendMessage(payload)
            .then((res) => {
              clog('region resp ok=' + !!(res && res.ok) + ' err=' + ((res && res.error) || ''));
              if (res && res.ok) {
                showAskPanel(rect, res.defaultPrompt || '');
              } else {
                showToast('截图失败：' + ((res && res.error) || '未知错误'), 3200);
              }
            })
            .catch((e) => {
              clog('region send ERR ' + ((e && e.message) || e));
              showToast('截图失败：' + ((e && e.message) || e), 3200);
            });
        }, 50);
      });
    });
  }

  /* ---------------- 快捷提问框 ---------------- */

  function showAskPanel(rect, defaultPrompt) {
    mode = 'ask';
    clog('panel shown');
    const root = ensureHost();

    const panel = document.createElement('div');
    panel.className = 'panel';

    const row = document.createElement('div');
    row.className = 'row';
    const dot = document.createElement('span');
    dot.className = 'dot';
    const input = document.createElement('textarea');
    input.className = 'q';
    input.rows = 2;
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.placeholder = '想问什么？回车发送；空着不输入，5 秒后按默认提问自动发送';
    const btn = document.createElement('button');
    btn.className = 'send';
    btn.textContent = '发送';
    row.appendChild(dot);
    row.appendChild(input);
    row.appendChild(btn);

    const tip = document.createElement('div');
    tip.className = 'tip';
    tip.textContent = '自动发送中…';

    panel.appendChild(row);
    panel.appendChild(tip);
    root.appendChild(panel);

    // 定位在选区下方；放不下则放上方
    const pw = panel.offsetWidth || 420;
    const ph = panel.offsetHeight || 72;
    let left = Math.max(8, Math.min(rect.x, window.innerWidth - pw - 8));
    let top = rect.y + rect.h + 12;
    if (top + ph > window.innerHeight - 8) top = rect.y - ph - 12;
    if (top < 8) top = Math.max(8, window.innerHeight - ph - 16);
    panel.style.left = left + 'px';
    panel.style.top = top + 'px';

    // 输入事件：阻止冒泡到页面；首次输入暂停自动计时
    let typed = false;
    const stop = (e) => e.stopPropagation();
    ['keydown', 'keyup', 'keypress', 'input', 'mousedown', 'click'].forEach((ev) => {
      input.addEventListener(ev, stop);
      btn.addEventListener(ev, stop);
    });

    function onTyping() {
      if (typed) return;
      typed = true;
      if (autoTimer) { clearTimeout(autoTimer); autoTimer = null; }
      if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
      tip.textContent = '输入完成后按回车发送（Shift+Enter 换行）· Esc 取消';
    }

    function autoGrow() {
      input.style.height = 'auto';
      input.style.height = Math.min(180, Math.max(64, input.scrollHeight)) + 'px';
    }
    input.addEventListener('input', autoGrow);

    function sendNow() {
      if (mode !== 'ask') return;
      const prompt = input.value.trim();
      clog('ask send prompt=' + prompt.slice(0, 80));
      cancelTimers();
      mode = 'sending';
      try { unbindEsc(); } catch (e) {}
      removeHost();
      chrome.runtime.sendMessage({ type: 'SB_ASK', prompt })
        .then((res) => {
          clog('ask resp ok=' + !!(res && res.ok) + ' err=' + ((res && res.error) || ''));
          if (res && res.ok) {
            const r = res.result || {};
            if (r.autoSent) {
              showToast('已发送到 ' + (r.targetLabel || '所选应用') + '…', 1800);
            } else {
              showToast((r.error || '未自动发送') + (r.saved ? '（截图已存收件箱，可手动粘贴）' : ''), 5500);
            }
          } else {
            showToast('发送失败：' + ((res && res.error) || '未知错误'), 3200);
          }
        })
        .catch((e) => {
          clog('ask send ERR ' + ((e && e.message) || e));
          showToast('发送失败：' + ((e && e.message) || e), 3200);
        });
    }

    function cancelAll() {
      cancelTimers();
      mode = null;
      try { unbindEsc(); } catch (e) {}
      removeHost();
    }

    function cancelTimers() {
      if (autoTimer) { clearTimeout(autoTimer); autoTimer = null; }
      if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
    }

    // Esc 取消：popover/页面焦点不稳时靠 bindEscape 兜底
    const unbindEsc = bindEscape(() => cancelAll());

    input.addEventListener('input', onTyping);
    input.addEventListener('keydown', (e) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendNow(); // 空内容直接回车 = 跳过等待，立即用默认提问发送
      } else if (e.key === 'Escape') {
        e.preventDefault();
        cancelAll();
      }
    });
    btn.addEventListener('click', sendNow);

    // 自动发送倒计时
    const deadline = Date.now() + AUTO_SEND_MS;
    const renderTip = () => {
      const remain = Math.max(0, deadline - Date.now());
      tip.textContent = `不输入将自动提问 · ${(remain / 1000).toFixed(1)}s 后发送（直接回车立即发送，输入可暂停，Esc 取消）`;
    };
    renderTip();
    tickTimer = setInterval(renderTip, 100);
    autoTimer = setTimeout(() => {
      if (mode === 'ask' && !typed) sendNow();
    }, AUTO_SEND_MS);

    setTimeout(() => {
      try { input.focus({ preventScroll: true }); } catch (e) { input.focus(); }
    }, 0);
  }

  /* ---------------- 轻提示 ---------------- */

  function showToast(text, ms) {
    stopTimers();
    mode = 'toast';
    clog('toast: ' + text);
    const root = ensureHost(false);
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = text;
    root.appendChild(toast);
    toastTimer = setTimeout(() => {
      if (mode === 'toast') {
        mode = null;
        removeHost();
      }
    }, ms || 2000);
  }
})();
