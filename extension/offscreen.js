// 隐藏的 offscreen 文档：负责图像裁剪（canvas）和写入剪贴板

function olog(msg) {
  try {
    fetch('http://127.0.0.1:17890/log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ src: 'off', msg: String(msg).slice(0, 800) })
    }).catch(() => {});
  } catch (e) {}
}
olog('offscreen document loaded');

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || msg.target !== 'offscreen') return;

  if (msg.type === 'crop') {
    olog('crop start');
    crop(msg)
      .then((dataUrl) => { olog('crop ok len=' + dataUrl.length); sendResponse({ ok: true, dataUrl }); })
      .catch((e) => { olog('crop err ' + String((e && e.message) || e)); sendResponse({ ok: false, error: String((e && e.message) || e) }); });
    return true;
  }

  if (msg.type === 'copy') {
    olog('copy start');
    copyImage(msg.dataUrl)
      .then((ok) => { olog('copy result=' + ok); sendResponse({ ok }); })
      .catch((e) => { olog('copy err ' + String((e && e.message) || e)); sendResponse({ ok: false, error: String((e && e.message) || e) }); });
    return true;
  }
});

function blobToDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error || new Error('读取图片失败'));
    reader.readAsDataURL(blob);
  });
}

async function crop({ dataUrl, rect, dpr }) {
  olog('crop: fetching blob');
  const blob = await (await fetch(dataUrl)).blob();
  olog('crop: blob size=' + blob.size);
  const bmp = await createImageBitmap(blob);
  olog('crop: bitmap ' + bmp.width + 'x' + bmp.height);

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

  const canvas = document.createElement('canvas');
  canvas.width = sw;
  canvas.height = sh;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(bmp, sx, sy, sw, sh, 0, 0, sw, sh);
  olog('crop: drawn ' + sw + 'x' + sh);

  const outBlob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
  if (!outBlob) throw new Error('导出图片失败');
  olog('crop: blob out=' + outBlob.size);
  return blobToDataUrl(outBlob);
}

async function copyImage(dataUrl) {
  olog('copy: fetching blob');
  let blob;
  try {
    blob = await (await fetch(dataUrl)).blob();
  } catch (e) {
    olog('copy: fetch failed');
    return false;
  }
  olog('copy: blob size=' + blob.size);

  // 优先使用异步剪贴板 API
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
    olog('copy: clipboard.write ok');
    return true;
  } catch (e) {
    olog('copy: clipboard.write failed ' + String((e && e.message) || e));
  }

  // 回退：可编辑区域里放图片，选中后 execCommand('copy')
  try {
    const holder = document.createElement('div');
    holder.contentEditable = 'true';
    holder.style.cssText = 'position:fixed;left:-9999px;top:0;width:10px;height:10px;overflow:hidden;opacity:0;';

    const img = document.createElement('img');
    img.src = dataUrl;
    holder.appendChild(img);
    document.body.appendChild(holder);
    await new Promise((res) => setTimeout(res, 200));

    const range = document.createRange();
    range.selectNodeContents(holder);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);

    const ok = document.execCommand('copy');
    sel.removeAllRanges();
    holder.remove();
    olog('copy: execCommand=' + ok);
    return ok;
  } catch (e) {
    olog('copy: fallback err ' + String((e && e.message) || e));
    return false;
  }
}
