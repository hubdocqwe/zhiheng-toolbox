/* 智恒工具箱 / ZHSS Toolbox — frontend */
(function () {
  'use strict';

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const JAVA_VERSIONS = [8, 11, 17, 21, 25];
  const TYPE_INFO = {
    exe: { label: 'EXE', color: '#34d399', bg: 'rgba(52,211,153,.12)' },
    jar: { label: 'JAR', color: '#a78bfa', bg: 'rgba(167,139,250,.12)' },
    py: { label: 'PY', color: '#60a5fa', bg: 'rgba(96,165,250,.12)' },
    url: { label: 'WEB', color: '#22d3ee', bg: 'rgba(34,211,238,.12)' },
    bat: { label: 'BAT', color: '#fbbf24', bg: 'rgba(251,191,36,.12)' },
    ps1: { label: 'PS1', color: '#818cf8', bg: 'rgba(129,140,248,.12)' },
    vbs: { label: 'VBS', color: '#f472b6', bg: 'rgba(244,114,182,.12)' },
    lnk: { label: 'LNK', color: '#94a3b8', bg: 'rgba(148,163,184,.12)' }
  };
  const TYPE_LABEL = { exe: 'EXE 程序', jar: 'Java 程序', py: 'Python 脚本', url: '网页', bat: '批处理', ps1: 'PowerShell', vbs: 'VBScript', lnk: '快捷方式' };

  const state = {
    data: null,
    page: 'tools',
    quickTab: 'codec',
    filter: 'all',
    category: '',
    search: '',
    sort: 'default',
    view: 'grid',
    processes: [],
    tutorials: {},
    drawer: { id: null, tab: 'overview', loading: false },
    drawerWidth: 440,
    scan: null,
    palette: {
      open: false, index: 0, items: [], query: '',
      fileQuery: '', fileRows: [], fileLoading: false, fileTimer: null
    },
    ctxTool: null,
    ctxCategory: null,
    quitPromptOpen: false,
    quitting: false,
    categoriesCollapsed: (() => {
      try { return localStorage.getItem('zhss-categories-collapsed') === '1'; } catch (e) { return false; }
    })(),
    loading: true,
    themeMode: 'system',
    systemTheme: null
  };

  /* ---------------- utilities ---------------- */
  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
  }
  const escAttr = esc;

  function safeUrl(value) {
    try {
      const u = new URL(String(value || ''), location.origin);
      return (u.protocol === 'http:' || u.protocol === 'https:') ? u.href : '';
    } catch (e) { return ''; }
  }

  function fmtBytes(n) {
    n = Number(n || 0);
    if (!n) return '—';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i === 0 ? n : n.toFixed(n >= 10 ? 1 : 2)) + ' ' + units[i];
  }

  function fmtTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    const p = (x) => String(x).padStart(2, '0');
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  function relTime(iso) {
    if (!iso) return '从未';
    const t = new Date(iso).getTime();
    if (isNaN(t)) return fmtTime(iso);
    const diff = Date.now() - t;
    if (diff < 60000) return '刚刚';
    if (diff < 3600000) return Math.floor(diff / 60000) + ' 分钟前';
    if (diff < 86400000) return Math.floor(diff / 3600000) + ' 小时前';
    if (diff < 86400000 * 7) return Math.floor(diff / 86400000) + ' 天前';
    return fmtTime(iso);
  }

  function initials(name) {
    const s = String(name || '?').trim();
    if (!s) return '?';
    if (/^[\x00-\x7F]+$/.test(s)) {
      const words = s.replace(/[^A-Za-z0-9]+/g, ' ').trim().split(/\s+/);
      if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase();
      return s.replace(/[^A-Za-z0-9]/g, '').slice(0, 2).toUpperCase() || '?';
    }
    return Array.from(s)[0] || '?';
  }

  function typeInfo(type) { return TYPE_INFO[type] || { label: String(type || '?').toUpperCase(), color: '#94a3b8', bg: 'rgba(148,163,184,.12)' }; }
  function toolById(id) { return (state.data && state.data.tools || []).find((t) => t.id === id) || null; }
  function isRunning(id) { return state.processes.some((p) => p.tool_id === id); }
  function runningProcesses(id) { return state.processes.filter((p) => p.tool_id === id); }

  function debounce(fn, ms) {
    let timer = null;
    return function () {
      const args = arguments;
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(null, args), ms);
    };
  }

  // UI preference writes (view/sort toggles) are debounced: flipping through
  // views used to hit the disk (and the backup rotation) once per click.
  const savePrefs = debounce((body) => { API.saveSettings(body).catch(() => {}); }, 4000);

  async function copyText(text) {
    const value = String(text == null ? '' : text);
    let ok = false;
    let reason = '';
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(value);
        ok = true;
      } catch (e) {
        // Clipboard API rejects when the document is not focused (for example
        // right after a global-hotkey summon).  Fall through to execCommand.
        reason = e.message;
      }
    }
    if (!ok) {
      try {
        const ta = document.createElement('textarea');
        ta.value = value;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand('copy');
        ta.remove();
      } catch (e) {
        reason = reason || e.message;
      }
    }
    if (ok) toast('已复制到剪贴板', 'success', 1800);
    else toast('复制失败：' + (reason || '浏览器未授予剪贴板权限'), 'error');
    return ok;
  }

  function toast(message, type, timeout) {
    const root = $('#toast-root');
    if (!root) return;
    const kind = type || 'info';
    const icons = { success: 'check', error: 'warning', info: 'info' };
    const el = document.createElement('div');
    el.className = 'toast ' + kind;
    el.innerHTML = icon(icons[kind] || 'info') + '<div>' + esc(message) + '</div>';
    root.appendChild(el);
    setTimeout(() => {
      el.classList.add('out');
      setTimeout(() => el.remove(), 220);
    }, timeout || 3200);
  }

  /* ---------------- markdown ---------------- */
  let mdSeq = 0;
  window.__mdBlocks = window.__mdBlocks || {};

  function inlineMd(text) {
    let t = esc(text);
    t = t.replace(/`([^`]+)`/g, '<code>$1</code>');
    t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (m, label, url) => {
      // The text was already HTML-escaped, so a query-string "&" arrives as
      // "&amp;".  Decode it before URL parsing, then escape exactly once.
      const safe = safeUrl(url.replace(/&amp;/g, '&'));
      return safe
        ? '<a href="' + escAttr(safe) + '" target="_blank" rel="noreferrer">' + label + '</a>'
        : label;
    });
    return t;
  }

  function markdown(src) {
    let text = String(src || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    const blocks = [];
    text = text.replace(/```([^\n]*)\n([\s\S]*?)```/g, (m, lang, code) => {
      const i = blocks.length;
      blocks.push(code.replace(/\n$/, ''));
      return '\n@@ZHSS_CODE_' + i + '@@\n';
    });
    // Markdown tables → placeholders (extracted BEFORE tag stripping so the
    // pipe syntax survives; cells are escaped by inlineMd at render time).
    const tables = [];
    text = text.replace(/(?:^|\n)[ \t]*\|[^\n]*\|[ \t]*\n[ \t]*\|[ \t:|-]+\|[ \t]*\n(?:[ \t]*\|[^\n]*\|[ \t]*\n?)*/g, (m0) => {
      const i = tables.length;
      tables.push(m0);
      return '\n@@ZHSS_TABLE_' + i + '@@\n';
    });
    // README files often contain raw HTML images/tables. Strip known tags so
    // the tutorial reads as text; keep placeholders like <target>.
    text = text.replace(/<!--[\s\S]*?-->/g, '');
    text = text.replace(/!\[[^\]]*\]\([^)]*\)/g, '');
    text = text.replace(/<br\s*\/?>/gi, '\n');
    text = text.replace(/<\/?(?:img|a|div|span|p|h[1-6]|ul|ol|li|table|thead|tbody|tr|td|th|pre|code|strong|b|em|i|blockquote|hr|font|center|section|article|details|summary)\b[^>]*>/gi, '');
    const key = 'md' + (++mdSeq);
    window.__mdBlocks[key] = blocks;
    const out = [];
    let list = null;
    let para = [];
    const flushPara = () => {
      if (para.length) { out.push('<p>' + inlineMd(para.join(' ')) + '</p>'); para = []; }
    };
    const closeList = () => { if (list) { out.push('</' + list + '>'); list = null; } };
    const lines = text.split('\n');
    for (const raw of lines) {
      const line = raw.replace(/\s+$/, '');
      const codeMatch = line.trim().match(/^@@ZHSS_CODE_(\d+)@@$/);
      if (codeMatch) {
        flushPara(); closeList();
        const i = Number(codeMatch[1]);
        out.push('<pre><code>' + esc(blocks[i] || '') + '</code><button class="copy-code" data-md-key="' + key + '" data-code-index="' + i + '">复制</button></pre>');
        continue;
      }
      const tableMatch = line.trim().match(/^@@ZHSS_TABLE_(\d+)@@$/);
      if (tableMatch) {
        flushPara(); closeList();
        out.push(renderTable(tables[Number(tableMatch[1])] || ''));
        continue;
      }
      if (!line.trim()) { flushPara(); closeList(); continue; }
      let m;
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
        flushPara(); closeList();
        const level = m[1].length;
        out.push('<h' + level + '>' + inlineMd(m[2]) + '</h' + level + '>');
        continue;
      }
      if (/^\s*---+\s*$/.test(line)) { flushPara(); closeList(); out.push('<hr>'); continue; }
      if ((m = line.match(/^>\s?(.*)$/))) {
        flushPara(); closeList();
        out.push('<blockquote>' + inlineMd(m[1]) + '</blockquote>');
        continue;
      }
      if ((m = line.match(/^\s*[-*+]\s+(.*)$/))) {
        flushPara();
        if (list !== 'ul') { closeList(); out.push('<ul>'); list = 'ul'; }
        out.push('<li>' + inlineMd(m[1]) + '</li>');
        continue;
      }
      if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
        flushPara();
        if (list !== 'ol') { closeList(); out.push('<ol>'); list = 'ol'; }
        out.push('<li>' + inlineMd(m[1]) + '</li>');
        continue;
      }
      para.push(line.trim());
    }
    flushPara(); closeList();
    return out.join('\n');
  }

  function renderTable(block) {
    const rows = String(block || '').split('\n').map((l) => l.trim())
      .filter((l) => l.startsWith('|'));
    if (rows.length < 2) return '<pre>' + esc(block) + '</pre>';
    const parse = (row) => row.replace(/^\|/, '').replace(/\|$/, '').split('|')
      .map((c) => inlineMd(c.trim()));
    const header = parse(rows[0]);
    const bodyRows = rows.slice(1).filter((r) => !/^\|[\s:|-]+\|$/.test(r));
    let html = '<div class="table-wrap"><table><thead><tr>';
    for (const c of header) html += '<th>' + c + '</th>';
    html += '</tr></thead><tbody>';
    for (const r of bodyRows) {
      html += '<tr>';
      for (const c of parse(r)) html += '<td>' + c + '</td>';
      html += '</tr>';
    }
    html += '</tbody></table></div>';
    return html;
  }

  /* ---------------- pinyin search support ---------------- */
  let pinyinFn = null;
  const pyCache = new Map();

  function getPinyinFn() {
    if (pinyinFn !== null) return pinyinFn;
    try {
      pinyinFn = (window.pinyinPro && typeof window.pinyinPro.pinyin === 'function')
        ? window.pinyinPro.pinyin : false;
    } catch (e) { pinyinFn = false; }
    return pinyinFn;
  }

  function pinyinKeys(text) {
    const fn = getPinyinFn();
    if (!fn) return null;
    const key = String(text || '');
    if (!key.trim()) return null;
    if (pyCache.has(key)) return pyCache.get(key);
    let out = null;
    try {
      const full = fn(key, { toneType: 'none', type: 'array', v: true })
        .join('').toLowerCase().replace(/[^a-z]/g, '');
      const initials = fn(key, { pattern: 'first', toneType: 'none', type: 'array' })
        .join('').toLowerCase().replace(/[^a-z]/g, '');
      out = { full, initials };
    } catch (e) { out = null; }
    pyCache.set(key, out);
    return out;
  }

  function isSubseq(needle, haystack) {
    let i = 0;
    for (const ch of haystack) {
      if (ch === needle[i]) i++;
      if (i >= needle.length) return true;
    }
    return needle.length === 0;
  }

  /* ---------------- data / filtering ---------------- */
  function allTools() { return (state.data && state.data.tools) || []; }
  function hasCategorized() { return allTools().some((t) => t.category); }

  function scoreTool(tool, query) {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return 1;
    let score = 0;
    const name = String(tool.name || '').toLowerCase();
    if (name === q) score += 120;
    else if (name.startsWith(q)) score += 90;
    else if (name.includes(q)) score += 60;
    const desc = String(tool.description || '').toLowerCase();
    if (desc.includes(q)) score += 26;
    const cat = String(tool.category || '').toLowerCase();
    if (cat.includes(q)) score += 20;
    for (const tag of (tool.tags || [])) {
      if (String(tag).toLowerCase().includes(q)) { score += 18; break; }
    }
    const tut = tool.tutorial || {};
    if (String(tut.summary || '').toLowerCase().includes(q)) score += 14;
    for (const label of (tut.command_labels || [])) {
      if (String(label).toLowerCase().includes(q)) { score += 12; break; }
    }
    // Command bodies + tutorial text (server-side compact index).
    const blob = String(tut.search_blob || '');
    if (blob && blob.indexOf(q) >= 0) score += 16;
    // Pinyin matching: full pinyin substring or initials subsequence
    // ("bx" -> 冰蝎, "bs" -> Burp Suite).  Only for plain a-z queries.
    const letters = q.replace(/[^a-z]/g, '');
    if (letters && letters.length >= 2) {
      const py = pinyinKeys(String(tool.name || '') + ' ' + String(tool.category || ''));
      if (py) {
        if (py.full && py.full.indexOf(letters) >= 0) score += 110;
        if (py.initials && isSubseq(letters, py.initials)) score += 90;
      }
    }
    return score;
  }

  function visibleTools() {
    if (!state.data) return [];
    let tools;
    if (state.filter === 'favorites') {
      tools = allTools().filter((t) => t.favorite);
    } else if (state.filter === 'recent') {
      const map = new Map(allTools().map((t) => [t.id, t]));
      tools = (state.data.recent_ids || []).map((id) => map.get(id)).filter(Boolean);
    } else if (state.filter === 'category') {
      tools = allTools().filter((t) => (t.category || '') === state.category);
    } else if (state.filter === 'uncategorized') {
      tools = allTools().filter((t) => !t.category);
    } else {
      tools = allTools().slice();
    }
    const q = state.search.trim();
    if (q) {
      tools = tools.map((t) => ({ t, s: scoreTool(t, q) }))
        .filter((x) => x.s > 0)
        .sort((a, b) => b.s - a.s || String(a.t.name).localeCompare(String(b.t.name), 'zh'))
        .map((x) => x.t);
      return tools;
    }
    if (state.sort === 'name') {
      tools.sort((a, b) => String(a.name).localeCompare(String(b.name), 'zh'));
    } else if (state.sort === 'usage') {
      tools.sort((a, b) => (b.usage_count || 0) - (a.usage_count || 0));
    } else if (state.sort === 'recent') {
      tools.sort((a, b) => String(b.last_run || '').localeCompare(String(a.last_run || '')));
    }
    return tools;
  }

  function filterTitle() {
    if (state.filter === 'recent') return '最近启动';
    if (state.filter === 'favorites') return '我的收藏';
    if (state.filter === 'category') return state.category || '分类';
    if (state.filter === 'uncategorized') return '未分类';
    return '全部工具';
  }

  /* ---------------- rendering: shell ---------------- */
  function renderAll() {
    renderNav();
    renderHeader();
    document.body.dataset.page = state.page;
    const toolbar = $('#toolbar');
    if (toolbar) toolbar.hidden = state.page !== 'tools';
    const empty = $('#empty');
    if (state.page === 'quick') {
      if (empty) empty.hidden = true;
      if (window.ZHSSQuick) window.ZHSSQuick.render(state.quickTab);
    } else if (state.page === 'usage') {
      if (empty) empty.hidden = true;
      if (window.ZHSSQuick) window.ZHSSQuick.renderUsage();
    } else {
      renderGrid();
    }
    renderRuntimePill();
    if (state.drawer.id && state.page === 'tools') renderDrawer();
  }

  function setPage(page, tab) {
    state.page = page === 'quick' || page === 'usage' ? page : 'tools';
    if (tab) state.quickTab = tab;
    if (state.page !== 'tools' && state.drawer.id) closeDrawer();
    renderAll();
    const content = $('.content');
    if (content && content.scrollTo) content.scrollTo({ top: 0 });
  }

  function renderNav() {
    const nav = $('#nav');
    if (!nav) return;
    const data = state.data;
    const counts = Object.assign(
      { all: 0, favorites: 0, recent: 0, uncategorized: 0 },
      (data && data.counts) || {}
    );
    // Derive the favorite count from the current tool flags so the sidebar
    // badge never lags behind a star click.
    counts.all = allTools().length;
    counts.favorites = allTools().filter((t) => t.favorite).length;
    // Sidebar badges show tools that can actually run; in a stripped-down
    // distribution the manifest lists tools whose files were not shipped.
    if (counts.available == null) counts.available = counts.all;
    else counts.available = allTools().filter((t) => t.exists).length;
    // "最近启动" is merged into the usage page as a quick relaunch strip; the
    // dedicated sidebar entry was mostly a duplicate of the audit history.
    const items = [
      { nav: 'all', icon: 'layers', label: '全部工具', count: counts.available },
      { nav: 'favorites', icon: 'star', label: '我的收藏', count: counts.favorites }
    ];
    let html = items.map((item) => {
      const active = state.page === 'tools' && state.filter === item.nav;
      return '<button class="nav-item' + (active ? ' active' : '') + '" data-nav="' + item.nav + '" type="button">' +
        '<span class="nav-icon">' + icon(item.icon) + '</span>' +
        '<span class="nav-label">' + esc(item.label) + '</span>' +
        '<span class="nav-count">' + item.count + '</span></button>';
    }).join('');

    if (data && (data.has_categories || hasCategorized())) {
      const cats = (data.categories || []).filter((c) => (c.available != null ? c.available : c.count) > 0);
      html += '<div class="nav-divider"></div>' +
        '<div class="nav-section">' +
          '<button class="nav-section-toggle" data-nav="toggle-categories" type="button" title="' +
            (state.categoriesCollapsed ? '展开分类' : '收起分类') + '">' +
            icon(state.categoriesCollapsed ? 'chevronRight' : 'chevronDown') +
            '<span>分类</span></button>' +
          '<button class="nav-section-add" data-nav="new-category" type="button" title="新建分类">' + icon('plus') + '</button>' +
        '</div>';
      if (!state.categoriesCollapsed) html += cats.map((c) => {
        const active = state.page === 'tools' && state.filter === 'category' && state.category === c.name;
        return '<button class="nav-item' + (active ? ' active' : '') + '" data-nav="category" data-category="' + escAttr(c.name) + '" draggable="true" type="button" title="拖拽可调整分类顺序">' +
          '<span class="nav-icon">' + icon('tag') + '</span>' +
          '<span class="nav-label">' + esc(c.name) + '</span>' +
          '<span class="nav-count">' + (c.available != null ? c.available : c.count) + '</span></button>';
      }).join('');
      if (!state.categoriesCollapsed && counts.uncategorized > 0 && (counts.uncategorized_available == null || counts.uncategorized_available > 0)) {
        const active = state.page === 'tools' && state.filter === 'uncategorized';
        html += '<button class="nav-item' + (active ? ' active' : '') + '" data-nav="uncategorized" type="button">' +
          '<span class="nav-icon">' + icon('package') + '</span>' +
          '<span class="nav-label">未分类</span>' +
          '<span class="nav-count">' + (counts.uncategorized_available != null ? counts.uncategorized_available : counts.uncategorized) + '</span></button>';
      }
    }
    html += '<div class="nav-divider"></div>' +
      '<div class="nav-section"><span>快捷功能</span></div>' +
      '<button class="nav-item' + (state.page === 'quick' ? ' active' : '') + '" data-nav="quick" type="button">' +
        '<span class="nav-icon">' + icon('spark') + '</span>' +
        '<span class="nav-label">快捷工具</span>' +
        '<span class="nav-count">' + ((window.ZHSSQuick && window.ZHSSQuick.featureCount) || 6) + '</span></button>' +
      '<button class="nav-item' + (state.page === 'usage' ? ' active' : '') + '" data-nav="usage" type="button">' +
        '<span class="nav-icon">' + icon('clock') + '</span>' +
        '<span class="nav-label">使用记录</span>' +
        '<span class="nav-count"></span></button>';
    nav.innerHTML = html;
  }

  function renderHeader() {
    const meta = $('#result-meta');
    if (state.page === 'quick') {
      $('#page-title').textContent = '快捷工具';
      $('#page-subtitle').textContent = '编码解码 · 命令片段 · 默认口令 · 反弹 Shell · 文件搜索 · 翻译';
      if (meta) meta.innerHTML = '';
      return;
    }
    if (state.page === 'usage') {
      $('#page-title').textContent = '使用记录';
      $('#page-subtitle').textContent = '本机审计记录 · 不记录命令正文与翻译文本';
      if (meta) meta.innerHTML = '';
      return;
    }
    const title = filterTitle();
    $('#page-title').textContent = title;
    const count = visibleTools().length;
    const demo = state.data && state.data.app && state.data.app.demo;
    const subtitle = (demo ? '演示模式 · ' : '') + '共 ' + count + ' 个工具 · 安全工具 · 一站启动';
    $('#page-subtitle').textContent = subtitle;
    if (meta) {
      let text = '共 <strong>' + count + '</strong> 个工具';
      if (state.search.trim()) text += ' · 搜索 “' + esc(state.search.trim()) + '”';
      if (state.filter === 'category') text += ' · 分类 “' + esc(state.category) + '”';
      meta.innerHTML = text;
    }
  }

  function renderRuntimePill() {
    const el = $('#runtime-pill');
    if (!el) return;
    if (!state.data) {
      el.className = 'runtime-pill';
      el.innerHTML = '<span class="dot"></span><span>正在检测运行环境…</span>';
      return;
    }
    if (state.data.app && state.data.app.demo) {
      el.className = 'runtime-pill';
      el.innerHTML = '<span class="dot"></span><span>演示模式 · 不启动真实进程</span>';
      return;
    }
    const rt = state.data.runtime || {};
    const py = rt.python || {};
    const javas = rt.available_java || [];
    const pyText = py.version ? 'Python ' + py.version : 'Python 未配置';
    const javaText = javas.length ? 'Java ' + javas.join('/') : 'Java 未配置';
    const ok = py.exists && javas.length;
    const bad = !py.exists;
    el.className = 'runtime-pill' + (ok ? ' ok' : (bad ? ' bad' : ''));
    el.title = (py.path || '') + (javas.length ? '\nJava: ' + javas.join(', ') : '');
    el.innerHTML = '<span class="dot"></span><span>' + esc(pyText + ' · ' + javaText) + '</span>';
  }

  function renderGrid() {
    const grid = $('#grid');
    const empty = $('#empty');
    if (!grid || !empty) return;
    if (state.loading || !state.data) {
      grid.className = 'grid' + (state.view === 'list' ? ' list' : '');
      grid.innerHTML = Array.from({ length: 8 }).map(() => '<div class="skeleton"></div>').join('');
      empty.hidden = true;
      return;
    }
    const tools = visibleTools();
    renderHeader();
    grid.className = 'grid' + (state.view === 'list' ? ' list' : '');
    const allUnpacked = tools.length > 0 && tools.every((t) => t.type !== 'url' && !t.exists);
    if (allUnpacked) {
      grid.innerHTML = '';
      empty.hidden = false;
      empty.innerHTML = unpackedHtml();
      return;
    }
    if (!tools.length) {
      grid.innerHTML = '';
      empty.hidden = false;
      empty.innerHTML = emptyHtml();
      return;
    }
    empty.hidden = true;
    grid.innerHTML = tools.map((tool, index) => cardHtml(tool, index)).join('');
  }

  function unpackedHtml() {
    return '<div class="empty-mark"><img src="/assets/logo-mark.png" alt=""></div>' +
      '<h2>工具文件还没有解压</h2>' +
      '<p>工具箱已经可以打开，但当前工具目录里没有对应的程序。请运行迁移包里的“恢复工具箱.bat”，或使用扫描导入重新导入工具。</p>' +
      '<div class="empty-actions">' +
        '<button class="primary-btn" data-empty="scan" type="button">' + icon('refresh') + '扫描导入</button>' +
        '<button class="ghost-btn" data-empty="add" type="button">' + icon('plus') + '添加工具</button>' +
      '</div>';
  }

  function emptyHtml() {
    const hasTools = allTools().length > 0;
    if (state.search.trim()) {
      return '<div class="empty-mark"><img src="/assets/logo-mark.png" alt=""></div>' +
        '<h2>没有匹配的工具</h2><p>没有找到与 “' + esc(state.search.trim()) + '” 相关的工具、命令或指南。</p>' +
        '<div class="empty-actions"><button class="ghost-btn" data-empty="clear-search" type="button">清除搜索</button></div>';
    }
    if (!hasTools) {
      const toolsPath = ((state.data && state.data.paths) || {}).tools || 'tools';
      return '<div class="empty-mark"><img src="/assets/logo-mark.png" alt=""></div>' +
        '<h2>还没有工具</h2><p>从 <span class="mono">' + esc(toolsPath) + '</span> 扫描导入，或手动添加第一个工具。工具、命令和指南都保存在这个文件夹里。</p>' +
        '<div class="empty-actions"><button class="primary-btn" data-empty="add" type="button">' + icon('plus') + '添加工具</button>' +
        '<button class="ghost-btn" data-empty="scan" type="button">' + icon('refresh') + '扫描导入</button></div>';
    }
    if (state.filter === 'recent') {
      return '<div class="empty-mark"><img src="/assets/logo-mark.png" alt=""></div><h2>还没有最近启动</h2><p>运行过的工具会出现在这里。</p>';
    }
    if (state.filter === 'favorites') {
      return '<div class="empty-mark"><img src="/assets/logo-mark.png" alt=""></div><h2>还没有收藏</h2><p>点击卡片右上角的星标，把常用工具收藏起来。</p>';
    }
    return '<div class="empty-mark"><img src="/assets/logo-mark.png" alt=""></div><h2>这个分类还没有工具</h2><p>可以在添加/编辑工具时选择这个分类。</p>';
  }

  function cardHtml(tool, index) {
    const ti = typeInfo(tool.type);
    const running = isRunning(tool.id);
    const missing = tool.type !== 'url' && !tool.exists;
    const fav = tool.favorite ? ' on' : '';
    const cat = tool.category ? '<span class="cat-chip">' + icon('tag') + esc(tool.category) + '</span>' : '';
    const cmdCount = Number(((tool.tutorial || {}).command_count) || 0);
    const cmdChip = cmdCount > 0
      ? '<span class="cat-chip">' + icon('terminal') + cmdCount + ' 条命令</span>'
      : '';
    const runningChip = running ? '<span class="running-chip"><span class="pulse"></span>运行中</span>' : '';
    const missingChip = missing ? '<span class="cat-chip">' + icon('download') + '未解压</span>' : '';
    const adminChip = tool.admin_required ? '<span class="admin-chip">' + icon('shield') + '需管理员</span>' : '';
    const runLabel = running ? '停止' : '运行';
    const runIcon = running ? 'stop' : 'play';
    const style = '--tint:' + ti.color + ';--tint-bg:' + ti.bg;
    const desc = tool.description || (tool.type === 'url' ? (tool.url || '网页工具') : '暂无描述');
    return '<article class="tool-card' + (running ? ' running' : '') + '" data-id="' + escAttr(tool.id) + '">' +
      '<div class="card-top">' +
        '<div class="tool-icon" style="' + style + '">' + esc(initials(tool.name)) + '</div>' +
        '<div class="tool-title"><h3>' + esc(tool.name) + '</h3><p class="card-desc">' + esc(desc) + '</p></div>' +
        '<button class="star-btn' + fav + '" data-act="favorite" type="button" title="' + (tool.favorite ? '取消收藏' : '收藏') + '">' + icon('star') + '</button>' +
      '</div>' +
      '<div class="card-meta">' +
        '<span class="badge" style="' + style + '">' + ti.label + '</span>' +
        cat + cmdChip + adminChip + runningChip + missingChip +
      '</div>' +
      '<div class="card-actions">' +
        '<button class="book-btn" data-act="tutorial" type="button" title="命令 / 指南">' + icon('book') + '</button>' +
        '<button class="more-btn" data-act="menu" type="button" title="更多">' + icon('more') + '</button>' +
        '<span class="spacer"></span>' +
        '<button class="run-btn' + (running ? ' running' : '') + '" data-act="' + (running ? 'stop' : 'run') + '" type="button"' + (missing && !running ? ' disabled' : '') + '>' +
          icon(runIcon) + runLabel + '</button>' +
      '</div>' +
    '</article>';
  }

  /* ---------------- drawer ---------------- */
  function openDrawer(id, tab) {
    const tool = toolById(id);
    if (!tool) return;
    state.drawer.id = id;
    state.drawer.tab = tab || 'overview';
    state.drawer.loading = !state.tutorials[id];
    showDrawer();
    renderDrawer();
    if (!state.tutorials[id]) loadTutorial(id);
  }

  function showDrawer() {
    const drawer = $('#drawer');
    const scrim = $('#drawer-scrim');
    if (!drawer || !scrim) return;
    scrim.hidden = false;
    drawer.classList.add('open');
    drawer.setAttribute('aria-hidden', 'false');
    requestAnimationFrame(() => scrim.classList.add('open'));
  }

  function closeDrawer() {
    const drawer = $('#drawer');
    const scrim = $('#drawer-scrim');
    if (!drawer || !scrim) return;
    drawer.classList.remove('open');
    drawer.setAttribute('aria-hidden', 'true');
    scrim.classList.remove('open');
    state.drawer.id = null;
    state.drawer.tab = 'overview';
    setTimeout(() => {
      if (!drawer.classList.contains('open')) {
        scrim.hidden = true;
        drawer.innerHTML = '';
      }
    }, 280);
  }

  async function loadTutorial(id) {
    try {
      const res = await API.getTutorial(id);
      state.tutorials[id] = res.tutorial;
    } catch (e) {
      toast('读取指南失败：' + e.message, 'error');
    }
    if (state.drawer.id === id) {
      state.drawer.loading = false;
      renderDrawer();
    }
  }

  function renderDrawer() {
    const drawer = $('#drawer');
    if (!drawer) return;
    const tool = toolById(state.drawer.id);
    if (!tool) { closeDrawer(); return; }
    drawer.style.setProperty('--drawer-w', state.drawerWidth + 'px');
    const ti = typeInfo(tool.type);
    const tut = state.tutorials[tool.id] || null;
    const running = isRunning(tool.id);
    const missing = tool.type !== 'url' && !tool.exists;
    let tab = state.drawer.tab;
    if (tab === 'files') tab = 'overview';
    const isWin = state.data && state.data.app && state.data.app.platform === 'win32';
    const style = '--tint:' + ti.color + ';--tint-bg:' + ti.bg;
    const cat = tool.category ? '<span class="cat-chip">' + icon('tag') + esc(tool.category) + '</span>' : '';
    const adminBadge = tool.admin_required ? '<span class="admin-chip">' + icon('shield') + '需管理员</span>' : '';
    const adminRun = !!tool.admin_required && tool.type !== 'url';
    const runBtn = running
      ? '<button class="danger-btn" data-act="stop" type="button">' + icon('stop') + '停止</button>'
      : '<button class="primary-btn" data-act="' + (adminRun ? 'admin' : 'run') + '" type="button"' + (missing ? ' disabled' : '') + '>' + icon(adminRun ? 'shield' : 'play') + (adminRun ? '管理员运行' : '运行') + '</button>';
    const adminBtn = (isWin && !adminRun && tool.type !== 'url')
      ? '<button class="ghost-btn" data-act="admin" type="button"' + (missing ? ' disabled' : '') + '>' + icon('shield') + '管理员运行</button>'
      : '';
    const favBtn = '<button class="ghost-btn' + (tool.favorite ? ' on' : '') + '" data-act="favorite" type="button">' + icon('star') + (tool.favorite ? '已收藏' : '收藏') + '</button>';
    const tabs = [
      ['overview', '概览'], ['commands', '命令'], ['tutorial', '指南']
    ].map(([k, label]) => '<button class="drawer-tab' + (tab === k ? ' active' : '') + '" data-tab="' + k + '" type="button">' + label + '</button>').join('');

    let body = '';
    if (state.drawer.loading && (tab === 'commands' || tab === 'tutorial')) {
      body = '<div class="drawer-empty">' + icon('refresh') + '<div>正在读取指南…</div></div>';
    } else if (tab === 'overview') {
      body = drawerOverview(tool, tut);
    } else if (tab === 'commands') {
      body = drawerCommands(tool, tut);
    } else if (tab === 'tutorial') {
      body = drawerTutorial(tool, tut);
    } else {
      body = drawerOverview(tool, tut);
    }

    const scrollEl = $('.drawer-body', drawer);
    const scrollTop = scrollEl ? scrollEl.scrollTop : 0;

    drawer.innerHTML =
      '<div class="drawer-resize" data-drawer-resize title="拖动调整宽度"></div>' +
      '<div class="drawer-header">' +
        '<div class="drawer-head-top">' +
          '<div class="drawer-icon" style="' + style + '">' + esc(initials(tool.name)) + '</div>' +
          '<div class="drawer-title"><h2>' + esc(tool.name) + '</h2>' +
            '<div class="drawer-badges"><span class="badge" style="' + style + '">' + ti.label + '</span>' + cat + adminBadge +
              (running ? '<span class="running-chip"><span class="pulse"></span>运行中</span>' : '') +
              (missing ? '<span class="cat-chip">' + icon('download') + '未解压</span>' : '') +
            '</div>' +
          '</div>' +
          '<button class="drawer-close" data-act="close" type="button" aria-label="关闭">' + icon('close') + '</button>' +
        '</div>' +
        '<div class="drawer-actions">' + runBtn + adminBtn + favBtn +
          '<button class="ghost-btn" data-act="edit" type="button">' + icon('edit') + '编辑</button>' +
          '<button class="ghost-btn" data-act="more" type="button">' + icon('more') + '更多</button>' +
        '</div>' +
      '</div>' +
      '<div class="drawer-tabs">' + tabs + '</div>' +
      '<div class="drawer-body">' + body + '</div>';

    if (scrollTop) {
      const nextScroll = $('.drawer-body', drawer);
      if (nextScroll) nextScroll.scrollTop = scrollTop;
    }
  }

  function drawerOverview(tool, tut) {
    const ti = typeInfo(tool.type);
    const missing = tool.type !== 'url' && !tool.exists;
    const runtimeText = tool.type === 'py' ? 'Python（便携）'
      : (tool.type === 'jar' ? (tool.runtime && tool.runtime !== 'auto' ? 'Java ' + tool.runtime.replace('java', '') : 'Java 自动匹配') : '—');
    const sourceText = tool.source === 'external' ? '外部引用' : (tool.source === 'web' ? '网页' : '工具箱内');
    const summary = (tut && tut.summary) || (tool.tutorial && tool.tutorial.summary) || '';
    const storedPath = tool.path || tool.url || '';
    const actualPath = tool.path_display || '';
    return '' +
      (tool.description ? '<p class="overview-desc">' + esc(tool.description) + '</p>' : '') +
      (tool.first_run_note && !(tool.usage_count > 0) ?
        '<div class="first-run-note">' + icon('info') + '<div><b>首次准备</b>' + esc(tool.first_run_note) + '</div></div>' : '') +
      (summary && summary !== tool.description ? '<p class="overview-desc muted">' + esc(summary) + '</p>' : '') +
      '<div class="overview-grid">' +
        metaItem('类型', TYPE_LABEL[tool.type] || ti.label) +
        metaItem('分类', tool.category || '未分类') +
        metaItem('运行时', runtimeText) +
        metaItem('来源', sourceText) +
        metaItem('使用次数', String(tool.usage_count || 0)) +
        metaItem('最后运行', relTime(tool.last_run)) +
        metaItem('文件大小', tool.type === 'url' ? '—' : fmtBytes(tool.size)) +
        metaItem('修改时间', tool.type === 'url' ? '—' : fmtTime(tool.mtime)) +
        metaItem('状态', tool.type === 'url' ? '网页' : (tool.exists ? '可用' : '未解压')) +
      '</div>' +
      '<div class="section-title">' + icon('file') + '路径</div>' +
      '<div class="path-box"><span class="path-text"><span class="muted">存储：</span>' + esc(storedPath || '—') +
        (actualPath && actualPath !== storedPath ? '<br><span class="muted">实际：</span>' + esc(actualPath) : '') +
      '</span>' +
      '</div>' +
      (tool.type === 'url' ? '' :
        '<div class="file-actions">' +
          '<button class="ghost-btn small" data-act="reveal" type="button">' + icon('folder') + '打开所在目录</button>' +
          (missing ? '<button class="ghost-btn small" data-act="relocate" type="button">' + icon('locate') + '重新定位</button>' : '') +
          '<button class="ghost-btn small" data-act="terminal" data-shell="cmd" type="button">' + icon('terminal') + 'CMD</button>' +
          '<button class="ghost-btn small" data-act="terminal" data-shell="powershell" type="button">' + icon('terminal') + 'PowerShell</button>' +
        '</div>') +
      (tool.tags && tool.tags.length ? '<div class="section-title">' + icon('tag') + '标签</div><div class="drawer-badges">' +
        tool.tags.map((t) => '<span class="cat-chip">' + esc(t) + '</span>').join('') + '</div>' : '');
  }

  function metaItem(label, value) {
    return '<div class="meta-item"><div class="meta-label">' + esc(label) + '</div><div class="meta-value">' + esc(value || '—') + '</div></div>';
  }

  function drawerCommands(tool, tut) {
    const commands = (tut && tut.commands) || [];
    const launchCmd = tool.launch_command || '';
    const launchCard = launchCmd
      ? '<div class="cmd-card"><div class="cmd-head"><span class="cmd-label">启动命令</span><span class="cmd-source">实际执行</span></div>' +
        '<code class="cmd-text">' + esc(launchCmd) + '</code>' +
        '<div class="cmd-actions"><button class="ghost-btn small" data-copy="' + escAttr(launchCmd) + '" type="button">' + icon('copy') + '复制</button></div></div>'
      : '';
    if (!commands.length) {
      if (tool.run_mode === 'gui') {
        const running = isRunning(tool.id);
        const hint = running
          ? '当前正在运行。图形界面工具没有额外命令示例，用上方“停止”按钮关闭；使用步骤见指南页。'
          : '图形界面工具没有命令片段，用上方“运行”按钮启动；使用步骤和参数说明在指南页。';
        return '<div class="section-title">' + icon('terminal') + '启动命令</div>' + launchCard +
          '<div class="drawer-empty">' + icon('monitor') + '<div>' + hint + '</div>' +
          '<div class="drawer-empty-actions">' +
            '<button class="ghost-btn small" data-tab="tutorial" type="button">' + icon('book') + '查看指南</button>' +
          '</div></div>';
      }
      return '<div class="section-title">' + icon('terminal') + '启动命令</div>' + launchCard +
        '<div class="drawer-empty">' + icon('terminal') +
        '<div>还没有常用命令。</div>' +
        '<div class="drawer-empty-actions">' +
          '<button class="ghost-btn small" data-act="edit-commands" type="button">' + icon('plus') + '添加命令</button>' +
          '<button class="ghost-btn small" data-tab="tutorial" type="button">' + icon('book') + '查看指南</button>' +
        '</div></div>';
    }
    const rows = commands.map((cmd) => {
      const isParams = cmd.kind === 'params';
      const runBtn = isParams
        ? '<button class="ghost-btn small" data-act="run-params" data-params="' + escAttr(cmd.command) + '" type="button">' + icon('play') + '带此参数运行</button>'
        : '';
      return '<div class="cmd-card">' +
        '<div class="cmd-head"><span class="cmd-label">' + esc(cmd.label || '示例') + '</span>' +
          (cmd.source ? '<span class="cmd-source">' + esc(cmd.source) + '</span>' : '') + '</div>' +
        '<code class="cmd-text">' + esc(cmd.command) + '</code>' +
        (cmd.note ? '<p class="cmd-note">' + esc(cmd.note) + '</p>' : '') +
        '<div class="cmd-actions"><button class="ghost-btn small" data-copy="' + escAttr(cmd.command) + '" type="button">' + icon('copy') + '复制</button>' + runBtn +
          '<button class="ghost-btn small" data-act="save-snippet" data-label="' + escAttr((tool.name || '') + ' · ' + (cmd.label || '示例')) + '" data-command="' + escAttr(cmd.command) + '" data-note="' + escAttr(cmd.note || '') + '" type="button">' + icon('star') + '收藏</button></div>' +
      '</div>';
    }).join('');
    return '<div class="section-title">' + icon('terminal') + '常用命令</div>' + rows +
      '<div class="file-actions"><button class="ghost-btn small" data-act="edit-commands" type="button">' + icon('edit') + '编辑命令</button></div>';
  }

  function stripLeadingTitle(text, name) {
    const lines = String(text || '').split(/\r?\n/);
    let i = 0;
    while (i < lines.length && !lines[i].trim()) i++;
    if (i < lines.length && /^#\s+/.test(lines[i].trim())) {
      const heading = lines[i].trim().replace(/^#\s+/, '').toLowerCase();
      const target = String(name || '').toLowerCase();
      if (target && (heading === target || heading.includes(target))) lines.splice(i, 1);
    }
    return lines.join('\n');
  }

  function drawerTutorial(tool, tut) {
    const content = (tut && tut.content) || '';
    const hasCommands = tut && tut.commands && tut.commands.length;
    if (!content && !hasCommands) {
      return '<div class="drawer-empty">' + icon('book') +
        '<div>还没有指南。<br>可以自动读取工具目录里的 README，或手动编辑。</div>' +
        '<div class="drawer-empty-actions">' +
          '<button class="primary-btn small" data-act="import-readme" type="button">' + icon('download') + '从 README 导入</button>' +
          '<button class="ghost-btn small" data-act="tutorial-edit" type="button">' + icon('edit') + '手动编辑</button>' +
          '<button class="ghost-btn small" data-act="template" type="button">' + icon('file') + '插入模板</button>' +
        '</div></div>';
    }
    const contentHtml = content
      ? '<div class="tutorial-prose">' + markdown(stripLeadingTitle(content, tool.name)) + '</div>'
      : '<div class="drawer-empty">' + icon('book') + '<div>指南正文为空，点击“编辑指南”补充。</div></div>';
    return contentHtml +
      '<div class="file-actions tutorial-actions">' +
        '<button class="ghost-btn small" data-act="tutorial-edit" type="button">' + icon('edit') + '编辑指南</button>' +
        '<button class="ghost-btn small" data-act="import-readme" type="button">' + icon('download') + '从 README 导入</button>' +
      '</div>';
  }

  /* ---------------- actions ---------------- */
  async function runTool(id, opts) {
    opts = opts || {};
    const tool = toolById(id);
    if (!tool) return;
    if (tool.type !== 'url' && !tool.exists) { toast('工具路径不存在，请先编辑路径', 'error'); return; }
    try {
      const body = {};
      if (opts.admin) body.admin = true;
      if (opts.params_override) body.params_override = opts.params_override;
      if (opts.confirm) body.confirm = true;
      const res = await API.runTool(id, body);
      if (res.demo) { toast(res.message || '演示模式不启动真实进程', 'info'); return; }
      if (res.warning) toast(res.warning, 'info', 6000);
      toast((opts.admin ? '已以管理员身份启动：' : '已启动：') + tool.name, 'success');
      // Update the tool locally instead of reloading the whole state.  A full
      // state reload re-rendered every card and looked like the app was
      // refreshing on each launch.
      tool.usage_count = (tool.usage_count || 0) + 1;
      // The server stores local-time ISO strings; keep the optimistic local
      // update in the same format or "最近启动" sorting mixes UTC and local.
      const d = new Date();
      const pad = (x) => String(x).padStart(2, '0');
      tool.last_run = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) +
        'T' + pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
      if (state.data) {
        state.data.recent_ids = [id].concat((state.data.recent_ids || []).filter((x) => x !== id));
        state.data.counts = state.data.counts || {};
        state.data.counts.recent = state.data.recent_ids.length;
      }
      await refreshProcesses(true);
      renderNav();
    } catch (e) {
      if (e.data && e.data.need_confirm) {
        const ok = await confirmRunAuth(tool);
        if (ok) { opts.confirm = true; return runTool(id, opts); }
        return;
      }
      toast(e.message, 'error');
    }
  }

  function confirmRunAuth(tool) {
    return new Promise((resolve) => {
      const overlay = openModal({
        title: '运行前授权确认',
        subtitle: '即将启动：' + (tool.name || '工具'),
        size: 'small',
        body: '<p style="margin:0 0 12px;font-size:12.5px;line-height:1.75;color:var(--text-2)">' +
            '请确认你已获得目标系统的合法授权，并仅在授权范围内使用该工具。</p>' +
          '<label class="check-row"><input type="checkbox" id="run-auth-check"><span>我确认已获得授权</span></label>',
        footer: '<button class="ghost-btn" data-cancel type="button">取消</button>' +
          '<button class="primary-btn" data-ok type="button" disabled>确认运行</button>',
        onClose: () => resolve(false),
        onMount(el) {
          const check = $('#run-auth-check', el);
          const ok = $('[data-ok]', el);
          check.addEventListener('change', () => { ok.disabled = !check.checked; });
          $('[data-cancel]', el).onclick = () => { resolve(false); closeModal(el); };
          ok.onclick = () => { resolve(true); closeModal(el); };
        }
      });
      return overlay;
    });
  }

  async function stopTool(id) {
    try {
      const res = await API.stopTool(id);
      if (res.stopped) toast('已停止工具', 'success');
      else if (res.cancelled) toast('已取消管理员授权，工具仍在运行', 'error', 5000);
      else if (res.failed) toast('无法停止：请重试一次（会弹出管理员授权）或手动关闭窗口', 'error', 6000);
      else toast('工具已经退出', 'success');
      await refreshProcesses(true);
    } catch (e) {
      toast(e.message, 'error');
    }
  }

  async function quitViaApi() {
    state.quitting = true;
    try {
      await API.quit();
      // If the window somehow survives (stale title / blocked WM_CLOSE), do
      // not leave the UI permanently unable to retry.
      setTimeout(() => { state.quitting = false; state.quitPromptOpen = false; }, 4000);
    } catch (e) {
      state.quitting = false;
      toast(e.message, 'error');
    }
  }

  async function quitToolbox() {
    if (state.quitPromptOpen || state.quitting) return;
    state.quitPromptOpen = true;
    let procs = [];
    try {
      // A hung local server must not leave the quit dialog waiting forever:
      // without a timeout the X click would be swallowed by the close guard
      // and subsequent clicks ignored while quitPromptOpen stays true.
      const res = await Promise.race([
        API.processes(),
        new Promise((_, reject) => setTimeout(
          () => reject(new Error('获取运行中工具超时，请稍后重试')), 3500))
      ]);
      procs = res.processes || [];
    } catch (e) {
      state.quitPromptOpen = false;
      toast(e.message, 'error');
      return;
    }
    const byTool = {};
    procs.forEach((p) => {
      if (!p.tool_id) return;
      if (!byTool[p.tool_id]) byTool[p.tool_id] = { name: p.name || '工具', count: 0 };
      byTool[p.tool_id].count += 1;
    });
    const items = Object.entries(byTool);
    const appSettings = (state.data && state.data.settings && state.data.settings.app) || {};
    const hotkey = (state.data && state.data.hotkey) || {};
    // Only offer "minimize to tray" when the icon is actually present.
    // Hiding without a reachable tray icon makes the app look uncloseable.
    const tray = appSettings.tray_resident !== false && !!hotkey.tray;
    const combo = hotkey.combo || appSettings.hotkey || 'Ctrl+Alt+Q';
    if (!items.length) {
      if (!tray) {
        const ok = await confirmDialog('当前没有正在运行的工具，确定退出智恒工具箱吗？', '退出工具箱');
        state.quitPromptOpen = false;
        if (ok) await quitViaApi();
        return;
      }
      openModal({
        title: '关闭工具箱',
        subtitle: '没有正在运行的工具',
        size: 'small',
        body: '<p class="hint" style="margin:0">最小化到托盘后工具箱继续在后台运行，按 <b>' + esc(combo) +
          '</b> 或双击托盘图标可随时呼出；选择退出则会完全关闭。</p>',
        footer: '<button class="ghost-btn" data-cancel type="button">取消</button>' +
          '<button class="ghost-btn" data-hide type="button">最小化到托盘</button>' +
          '<button class="danger-btn" data-quit type="button">退出工具箱</button>',
        onClose: () => { state.quitPromptOpen = false; },
        onMount(el) {
          $('[data-cancel]', el).onclick = () => closeModal(el);
          $('[data-hide]', el).onclick = async () => {
            // Do not close the dialog first: if the tray is unavailable the
            // API rejects and the user must still see the error/retry.
            try { await API.windowAction('hide'); } catch (e) { toast(e.message, 'error'); }
          };
          $('[data-quit]', el).onclick = () => quitViaApi();
        }
      });
      return;
    }
    const list = items.map(([, v]) =>
      '<div style="display:flex;justify-content:space-between;gap:12px;padding:7px 0;border-bottom:1px solid var(--line)">' +
        '<span>' + esc(v.name) + '</span>' +
        '<span class="hint">' + (v.count > 1 ? '×' + v.count : '') + '</span>' +
      '</div>'
    ).join('');
    openModal({
      title: '退出工具箱',
      subtitle: '检测到还有 ' + items.length + ' 个工具在运行',
      size: 'small',
      body: '<div style="max-height:220px;overflow:auto">' + list + '</div>' +
        '<p class="hint" style="margin:12px 0 0">' +
          (tray ? '最小化到托盘会保留工具箱和正在运行的工具；' : '') +
          '一键关闭会结束上面这些工具；仅退出工具箱会让它们继续运行。</p>',
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button>' +
        (tray ? '<button class="ghost-btn" data-hide type="button">最小化到托盘</button>' : '') +
        '<button class="ghost-btn" data-keep type="button">仅退出工具箱</button>' +
        '<button class="danger-btn" data-close-all type="button">一键关闭并退出</button>',
      onClose: () => { state.quitPromptOpen = false; },
      onMount(el) {
        $('[data-cancel]', el).onclick = () => closeModal(el);
        const hideBtn = $('[data-hide]', el);
        if (hideBtn) hideBtn.onclick = async () => {
          try { await API.windowAction('hide'); } catch (e) { toast(e.message, 'error'); }
        };
        $('[data-keep]', el).onclick = () => quitViaApi();
        $('[data-close-all]', el).onclick = async () => {
          closeModal(el);
          state.quitting = true;
          let failed = 0;
          let cancelled = 0;
          for (const [id] of items) {
            try {
              const r = await API.stopTool(id);
              if (r.cancelled) cancelled += 1;
              else if (Number(r.failed || 0) > 0) failed += Number(r.failed || 0);
            } catch (e) {
              failed += 1;
            }
          }
          if (failed || cancelled) {
            const ok = await confirmDialog(
              '有工具未能停止（可能取消了管理员授权，或权限不足）。仍然退出工具箱吗？未停止的工具会继续运行。',
              '仍有工具在运行');
            if (!ok) { state.quitting = false; return; }
          }
          await quitViaApi();
        };
      }
    });
  }

  async function toggleFavorite(id) {
    try {
      const res = await API.favoriteTool(id);
      const tool = toolById(id);
      if (tool) tool.favorite = res.favorite;
      if (state.filter === 'favorites' && !res.favorite) {
        renderGrid();
      } else {
        // Update the star in place; rebuilding the grid on every star click
        // is what made the whole page look like it refreshed.
        const card = document.querySelector('.tool-card[data-id="' + id + '"]');
        const star = card && card.querySelector('[data-act="favorite"]');
        if (star) {
          star.classList.toggle('on', !!res.favorite);
          star.title = res.favorite ? '取消收藏' : '收藏';
        }
      }
      renderNav();
      if (state.drawer.id === id) renderDrawer();
      toast(res.favorite ? '已收藏' : '已取消收藏', 'success', 1600);
    } catch (e) { toast(e.message, 'error'); }
  }

  async function deleteTool(id) {
    const tool = toolById(id);
    if (!tool) return;
    const ok = await confirmDialog('确定删除工具 “' + tool.name + '” 吗？它的指南也会一起删除，但工具文件本身不会被删除。', '删除工具', true);
    if (!ok) return;
    try {
      await API.deleteTool(id);
      if (state.drawer.id === id) closeDrawer();
      await loadState();
      toast('已删除：' + tool.name, 'success');
    } catch (e) { toast(e.message, 'error'); }
  }

  async function duplicateTool(id) {
    try {
      const res = await API.duplicateTool(id);
      await loadState();
      toast('已创建副本：' + res.tool.name, 'success');
    } catch (e) { toast(e.message, 'error'); }
  }

  async function revealTool(id) {
    try { await API.revealTool(id); } catch (e) { toast(e.message, 'error'); }
  }

  async function openTerminal(id, shell) {
    try { await API.terminalTool(id, shell); } catch (e) { toast(e.message, 'error'); }
  }

  async function relocateFlow(id) {
    const tool = toolById(id);
    if (!tool) return;
    try {
      const res = await API.dialogFile({
        title: '选择工具的新文件',
        initial: ((state.data && state.data.paths) || {}).tools || ''
      });
      if (!res.path) return;
      await API.relocateTool(id, res.path);
      await loadState();
      toast('已重新定位：' + tool.name, 'success');
      if (state.drawer.id === id && toolById(id)) renderDrawer();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function clearRecent(id) {
    const tool = toolById(id);
    if (!tool) return;
    try {
      await API.clearRecent(id);
      tool.last_run = '';
      if (state.data) {
        state.data.recent_ids = (state.data.recent_ids || []).filter((x) => x !== id);
        if (state.data.counts) state.data.counts.recent = state.data.recent_ids.length;
      }
      if (state.filter === 'recent') renderGrid();
      renderNav();
      toast('已从最近启动移除：' + tool.name, 'success', 1600);
    } catch (e) { toast(e.message, 'error'); }
  }

  async function refreshProcesses(forceRender) {
    if (!state.data) return;
    try {
      const res = await API.processes();
      const oldIds = state.processes.map((p) => p.tool_id).sort().join(',');
      const newIds = (res.processes || []).map((p) => p.tool_id).sort().join(',');
      state.processes = res.processes || [];
      if (forceRender || oldIds !== newIds) {
        renderGrid();
        if (state.drawer.id) renderDrawer();
      }
    } catch (e) { /* ignore polling errors */ }
  }

  async function loadState() {
    state.loading = true;
    try {
      const data = await API.state();
      state.data = data;
      state.systemTheme = (data.app && data.app.system_theme) || null;
      state.processes = data.processes || [];
      applySettingsUI(data.settings || {});
      state.loading = false;
      if (state.filter === 'category' && state.category && !(data.categories || []).some((c) => c.name === state.category)) {
        state.filter = 'all';
        state.category = '';
      }
      renderAll();
      return data;
    } catch (e) {
      state.loading = false;
      const grid = $('#grid');
      if (grid) grid.innerHTML = '';
      const empty = $('#empty');
      if (empty) {
        empty.hidden = false;
        empty.innerHTML = '<div class="empty-mark"><img src="/assets/logo-mark.png" alt=""></div>' +
          '<h2>无法连接本地服务</h2><p>' + esc(e.message) + '</p>' +
          '<div class="empty-actions"><button class="primary-btn" data-empty="reload" type="button">重试</button></div>';
      }
      throw e;
    }
  }

  function applySettingsUI(settings) {
    const app = settings.app || {};
    if (app.theme === 'light' || app.theme === 'dark') {
      applyTheme(app.theme, false);
    } else {
      applyTheme('system', false, state.systemTheme || undefined);
    }
    const density = app.density || 'comfortable';
    document.documentElement.dataset.density = density;
    if (app.view === 'list' || app.view === 'grid') state.view = app.view;
    if (app.sort) state.sort = app.sort;
    const sortEl = $('#sort');
    if (sortEl) sortEl.value = state.sort;
    updateViewButtons();
    updateThemeButton();
  }

  function resolveTheme(mode) {
    if (mode === 'system') {
      try {
        return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
      } catch (e) {
        return 'dark';
      }
    }
    return mode === 'light' ? 'light' : 'dark';
  }

  function applyTheme(theme, persist, resolvedOverride) {
    const mode = (theme === 'light' || theme === 'dark') ? theme : 'system';
    const resolved = resolvedOverride || resolveTheme(mode);
    const dark = resolved === 'dark';
    state.themeMode = mode;
    document.documentElement.dataset.theme = resolved;
    // The Edge app-window frame and native controls follow these meta tags.
    const colorMeta = document.getElementById('meta-theme-color');
    const schemeMeta = document.getElementById('meta-color-scheme');
    if (colorMeta) colorMeta.setAttribute('content', dark ? '#0F131A' : '#F8F9FC');
    if (schemeMeta) schemeMeta.setAttribute('content', dark ? 'dark' : 'light');
    try { localStorage.setItem('zhss-theme', mode); } catch (e) {}
    updateThemeButton();
    if (persist) {
      API.saveSettings({ app: { theme: mode } }).catch(() => {});
    } else {
      // Session-only preview: keep the config on "system" so the next launch
      // follows Windows again, but still repaint the native title bar now.
      API.syncTheme(resolved).catch(() => {});
    }
  }

  function updateThemeButton() {
    const btn = $('#btn-theme');
    if (!btn) return;
    const mode = state.themeMode || 'system';
    const iconMap = { system: 'monitor', light: 'sun', dark: 'moon' };
    btn.innerHTML = icon(iconMap[mode] || 'monitor');
    btn.title = mode === 'system'
      ? '主题：跟随系统（点击切换浅色）'
      : mode === 'light' ? '主题：浅色（点击切换深色）' : '主题：深色（点击切换跟随系统）';
  }

  function watchSystemTheme() {
    // Instant response when Windows light/dark flips while "跟随系统" is on.
    // The backend poller stays as a fallback for browsers that do not fire
    // this event inside an --app window.
    try {
      const mq = window.matchMedia('(prefers-color-scheme: dark)');
      const handler = (e) => {
        if (state.themeMode === 'system') {
          applyTheme('system', false, (e.matches ? 'dark' : 'light'));
        }
      };
      if (mq.addEventListener) mq.addEventListener('change', handler);
      else if (mq.addListener) mq.addListener(handler);
    } catch (e) { /* matchMedia unavailable */ }
  }

  function updateViewButtons() {
    $$('[data-view]').forEach((b) => b.classList.toggle('active', b.dataset.view === state.view));
  }

  /* ---------------- modals ---------------- */
  function openModal(opts) {
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    const size = opts.size ? ' ' + opts.size : '';
    const dismissible = opts.dismissible !== false;
    overlay.__locked = !dismissible;
    overlay.innerHTML = '<div class="modal' + size + '" role="dialog" aria-modal="true">' +
      '<div class="modal-head"><div class="modal-title"><h2>' + esc(opts.title || '') + '</h2>' +
        (opts.subtitle ? '<p>' + esc(opts.subtitle) + '</p>' : '') + '</div>' +
        (dismissible ? '<button class="modal-close" data-close type="button" aria-label="关闭">' + icon('close') + '</button>' : '') + '</div>' +
      '<div class="modal-body">' + (opts.body || '') + '</div>' +
      (opts.footer ? '<div class="modal-foot">' + opts.footer + '</div>' : '') +
    '</div>';
    overlay.__onClose = typeof opts.onClose === 'function' ? opts.onClose : null;
    $('#modal-root').appendChild(overlay);
    overlay.addEventListener('click', (e) => {
      if (dismissible && e.target === overlay) closeModal(overlay);
    });
    $$('[data-close]', overlay).forEach((b) => b.addEventListener('click', () => closeModal(overlay)));
    if (opts.onMount) opts.onMount(overlay);
    const first = overlay.querySelector('input:not([type=hidden]), textarea, select');
    if (first) setTimeout(() => first.focus(), 40);
    return overlay;
  }

  function closeModal(overlay) {
    const target = overlay || $('#modal-root .modal-overlay:last-child');
    if (!target) return;
    const onClose = target.__onClose;
    target.__onClose = null;
    target.remove();
    if (onClose) { try { onClose(); } catch (e) {} }
  }

  function confirmDialog(message, title, danger) {
    return new Promise((resolve) => {
      const overlay = openModal({
        title: title || '确认操作',
        size: 'small',
        body: '<p style="margin:0;font-size:12.5px;line-height:1.75;color:var(--text-2)">' + esc(message) + '</p>',
        footer: '<button class="ghost-btn" data-cancel type="button">取消</button>' +
          '<button class="' + (danger ? 'danger-btn' : 'primary-btn') + '" data-ok type="button">确定</button>',
        // Closing via Esc or the overlay also resolves, instead of leaving
        // the caller's promise pending forever.
        onClose: () => resolve(false),
        onMount(el) {
          $('[data-cancel]', el).onclick = () => { resolve(false); closeModal(el); };
          $('[data-ok]', el).onclick = () => { resolve(true); closeModal(el); };
        }
      });
    });
  }

  function promptDialog(title, label, value) {
    return new Promise((resolve) => {
      const overlay = openModal({
        title,
        size: 'small',
        body: '<div class="field"><label>' + esc(label) + '</label><input id="prompt-input" value="' + escAttr(value || '') + '" autocomplete="off"></div>',
        footer: '<button class="ghost-btn" data-cancel type="button">取消</button><button class="primary-btn" data-ok type="button">确定</button>',
        onClose: () => resolve(null),
        onMount(el) {
          const input = $('#prompt-input', el);
          const done = (ok) => { const v = input.value.trim(); resolve(ok ? v : null); closeModal(el); };
          $('[data-cancel]', el).onclick = () => done(false);
          $('[data-ok]', el).onclick = () => done(true);
          input.addEventListener('keydown', (e) => { if (e.key === 'Enter') done(true); });
        }
      });
    });
  }

  /* ---------------- tool editor ---------------- */
  function openToolModal(tool) {
    const editing = !!tool;
    const t = tool || { name: '', type: 'exe', path: '', url: '', category: '', run_mode: 'auto', runtime: '', program_args: '', jvm_args: '', cwd: '', description: '', first_run_note: '', tags: [] };
    const defaultCat = t.category || (state.filter === 'category' ? state.category : '');
    const cats = ((state.data && state.data.categories) || []).map((c) => c.name);
    const catNames = Array.from(new Set(cats.concat(defaultCat ? [defaultCat] : [])));
    const catOptions = '<option value="">未分类</option>' +
      catNames.map((c) => '<option value="' + escAttr(c) + '"' + (c === defaultCat ? ' selected' : '') + '>' + esc(c) + '</option>').join('') +
      '<option value="__new__">＋ 新建分类…</option>';
    const typeOptions = Object.keys(TYPE_LABEL).map((k) => '<option value="' + k + '"' + (t.type === k ? ' selected' : '') + '>' + TYPE_LABEL[k] + '（' + k + '）</option>').join('');
    const runtimeOptions = ['auto', 'python', 'java8', 'java11', 'java17', 'java21', 'java25'].map((r) => '<option value="' + r + '"' + ((t.runtime || '') === r ? ' selected' : '') + '>' + (r === 'auto' ? '自动匹配' : (r === 'python' ? 'Python（便携）' : 'Java ' + r.replace('java', ''))) + '</option>').join('');
    const modeOptions = ['auto', 'gui', 'console'].map((m) => '<option value="' + m + '"' + ((t.run_mode || 'auto') === m ? ' selected' : '') + '>' + (m === 'auto' ? '自动' : (m === 'gui' ? '图形界面（无控制台）' : '命令行（控制台）')) + '</option>').join('');
    const body = '<form id="tool-form" autocomplete="off">' +
      '<input type="hidden" name="id" value="' + escAttr(t.id || '') + '">' +
      '<div class="form-grid">' +
        '<div class="field"><label>名称 <span class="req">*</span></label><input name="name" value="' + escAttr(t.name || '') + '" placeholder="例如 fscan"></div>' +
        '<div class="field"><label>类型</label><select name="type">' + typeOptions + '</select></div>' +
        '<div class="field full" data-field="path"><label>工具路径</label><div class="field-row"><input name="path" value="' + escAttr(t.path || '') + '" placeholder="选择 exe / jar / py / bat …"><button class="ghost-btn" data-browse type="button">浏览</button></div><div class="hint">支持相对路径；也可用 %TOOLBOX_ROOT%、%TOOLBOX_RUNTIME%、%PYTHON_HOME%、%JAVA_HOME%。工具箱内路径会自动保存为相对路径。</div></div>' +
        '<div class="field full" data-field="url"><label>网页 URL</label><input name="url" value="' + escAttr(t.url || '') + '" placeholder="https://example.com"></div>' +
        '<div class="field"><label>分类</label><select name="category">' + catOptions + '</select></div>' +
        '<div class="field"><label>运行方式</label><select name="run_mode">' + modeOptions + '</select></div>' +
        '<div class="field" data-field="runtime"><label>运行时</label><select name="runtime">' + runtimeOptions + '</select></div>' +
        '<div class="field" data-field="jvm"><label>JVM 参数（仅 jar）</label><input name="jvm_args" value="' + escAttr(t.jvm_args || '') + '" placeholder="-Xmx2g -javaagent:..."><div class="hint">支持 %JAVA_HOME%、%TOOLBOX_ROOT% 等变量。</div></div>' +
        '<div class="field full"><label>程序参数</label><input name="program_args" value="' + escAttr(t.program_args || t.params || '') + '" placeholder="可选，例如 -h 192.168.1.1"><div class="hint">支持 %TOOLBOX_ROOT%、%PYTHON_HOME% 等变量。</div></div>' +
        '<div class="field full"><label>工作目录</label><input name="cwd" value="' + escAttr(t.cwd || '') + '" placeholder="默认使用工具所在目录"></div>' +
        '<div class="field full"><label>简介</label><textarea name="description" placeholder="这个工具是做什么的">' + esc(t.description || '') + '</textarea></div>' +
        '<div class="field full"><label>首次准备提示（激活 / 初始化步骤，首次使用时在概览展示，运行一次后自动隐藏）</label><textarea name="first_run_note" placeholder="例如：首次启动需选择工作目录，请选择 tools/webshell/AntSword/antSword-2.1.15">' + esc(t.first_run_note || '') + '</textarea></div>' +
        '<div class="field full"><div class="check-row"><input type="checkbox" id="tool-admin" name="admin_required"' + (t.admin_required ? ' checked' : '') + '><label for="tool-admin">需要管理员权限（启动时自动使用“管理员运行”）</label></div></div>' +
        '<div class="field full"><label>标签</label><input name="tags" value="' + escAttr((t.tags || []).join(', ')) + '" placeholder="多个标签用逗号分隔"></div>' +
      '</div>' +
    '</form>';
    const overlay = openModal({
      title: editing ? '编辑工具' : '添加工具',
      subtitle: editing ? t.name : '工具会保存在工具箱的 tools 目录或引用外部路径',
      size: 'wide',
      body,
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button><button class="primary-btn" data-save type="button">' + (editing ? '保存修改' : '添加工具') + '</button>',
      onMount(el) {
        const form = $('#tool-form', el);
        const typeEl = form.elements.namedItem('type');
        const runtimeEl = form.elements.namedItem('runtime');
        const modeEl = form.elements.namedItem('run_mode');
        const catEl = form.elements.namedItem('category');
        catEl.addEventListener('change', async () => {
          if (catEl.value !== '__new__') return;
          const name = await promptDialog('新建分类', '分类名称', '');
          const val = (name || '').trim();
          if (val) {
            const opt = document.createElement('option');
            opt.value = val;
            opt.textContent = val;
            catEl.insertBefore(opt, catEl.lastElementChild);
            catEl.value = val;
          } else {
            catEl.value = defaultCat || '';
          }
        });
        const toggle = () => {
          const type = typeEl.value;
          $('[data-field="path"]', form).style.display = type === 'url' ? 'none' : '';
          $('[data-field="url"]', form).style.display = type === 'url' ? '' : 'none';
          $('[data-field="runtime"]', form).style.display = (type === 'jar' || type === 'py') ? '' : 'none';
          $('[data-field="jvm"]', form).style.display = type === 'jar' ? '' : 'none';
        };
        typeEl.addEventListener('change', () => {
          const type = typeEl.value;
          toggle();
          if (type === 'py') { runtimeEl.value = 'python'; modeEl.value = 'console'; }
          else if (type === 'jar') { runtimeEl.value = 'auto'; modeEl.value = 'gui'; }
          else if (type === 'bat' || type === 'ps1') { runtimeEl.value = ''; modeEl.value = 'console'; }
          else if (type === 'exe' || type === 'vbs' || type === 'lnk' || type === 'url') { runtimeEl.value = ''; modeEl.value = 'gui'; }
        });
        $('[data-browse]', el).onclick = async () => {
          try {
            const res = await API.dialogFile({ title: '选择工具文件', initial: ((state.data && state.data.paths) || {}).tools || '' });
            if (!res.path) return;
            form.elements.namedItem('path').value = res.path;
            if (!form.elements.namedItem('name').value.trim()) {
              const base = res.path.split(/[\\/]/).pop() || '';
              form.elements.namedItem('name').value = base.replace(/\.[^.]+$/, '');
            }
            const ext = (res.path.match(/\.[^.]+$/) || [''])[0].toLowerCase();
            const map = { '.exe': 'exe', '.jar': 'jar', '.py': 'py', '.bat': 'bat', '.cmd': 'bat', '.ps1': 'ps1', '.vbs': 'vbs', '.lnk': 'lnk' };
            if (map[ext]) { typeEl.value = map[ext]; typeEl.dispatchEvent(new Event('change')); }
          } catch (e) { toast(e.message, 'error'); }
        };
        $('[data-cancel]', el).onclick = () => closeModal(el);
        $('[data-save]', el).onclick = async () => {
          const fd = new FormData(form);
          let category = String(fd.get('category') || '').trim();
          if (category === '__new__') category = '';
          const payload = {
            id: fd.get('id') || undefined,
            name: String(fd.get('name') || '').trim(),
            type: fd.get('type'),
            path: String(fd.get('path') || '').trim(),
            url: String(fd.get('url') || '').trim(),
            category,
            run_mode: fd.get('run_mode'),
            runtime: fd.get('runtime') || '',
            admin_required: fd.get('admin_required') === 'on',
            jvm_args: String(fd.get('jvm_args') || '').trim(),
            program_args: String(fd.get('program_args') || '').trim(),
            cwd: String(fd.get('cwd') || '').trim(),
            description: String(fd.get('description') || '').trim(),
            first_run_note: String(fd.get('first_run_note') || '').trim(),
            tags: String(fd.get('tags') || '').split(/[,，、]/).map((s) => s.trim()).filter(Boolean)
          };
          if (!payload.name) { toast('请填写工具名称', 'error'); return; }
          if (payload.type === 'url' && !payload.url) { toast('请填写网页 URL', 'error'); return; }
          if (payload.type !== 'url' && !payload.path) { toast('请选择工具文件', 'error'); return; }
          try {
            await API.saveTool(payload);
            closeModal(el);
            await loadState();
            toast(editing ? '已保存修改' : '已添加：' + payload.name, 'success');
            if (state.drawer.id && toolById(state.drawer.id)) renderDrawer();
          } catch (e) { toast(e.message, 'error'); }
        };
        toggle();
        if (t.type === 'url') toggle();
      }
    });
  }

  /* ---------------- scan modal ---------------- */
  function openScanModal() {
    const defaultPath = ((state.data && state.data.paths) || {}).tools || '';
    const categoryNames = ((state.data && state.data.categories) || []).map((c) => c.name);
    const body = '<div class="field"><label>扫描目录</label><div class="field-row"><input id="scan-path" value="' + escAttr(defaultPath) + '" placeholder="工具箱内的 tools 目录，或外部工具目录"><button class="ghost-btn" id="scan-browse" type="button">浏览</button></div><div class="hint">扫描会读取目录里的 exe / jar / py / bat / ps1 / vbs / lnk，并自动读取 README。</div></div>' +
      '<div class="field" style="margin-top:10px"><label>导入到分类（可选）</label><select id="scan-category"><option value="">使用扫描到的分类</option>' +
        categoryNames.map((name) => '<option value="' + escAttr(name) + '">' + esc(name) + '</option>').join('') + '</select></div>' +
      '<div style="display:flex;gap:8px;margin-top:12px"><button class="primary-btn" id="scan-start" type="button">' + icon('search') + '开始扫描</button><button class="ghost-btn" id="scan-select-all" type="button">全选 / 取消</button></div>' +
      '<div id="scan-results" style="margin-top:14px"></div>';
    const overlay = openModal({
      title: '扫描导入',
      subtitle: '只导入能明确识别的主程序，辅助程序不会建卡',
      size: 'wide',
      body,
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button><button class="primary-btn" id="scan-import" type="button" disabled>导入选中</button>',
      onMount(el) {
        const pathEl = $('#scan-path', el);
        const results = $('#scan-results', el);
        const importBtn = $('#scan-import', el);
        const cancelBtn = $('[data-cancel]', el);
        if (cancelBtn) cancelBtn.onclick = () => closeModal(el);
        $('#scan-browse', el).onclick = async () => {
          try { const r = await API.dialogFolder({ title: '选择工具目录', initial: pathEl.value }); if (r.path) pathEl.value = r.path; } catch (e) { toast(e.message, 'error'); }
        };
        $('#scan-select-all', el).onclick = () => {
          const boxes = $$('#scan-results input[type=checkbox]:not(:disabled)');
          const anyUnchecked = boxes.some((b) => !b.checked);
          boxes.forEach((b) => { b.checked = anyUnchecked; });
          updateImportState();
        };
        const updateImportState = () => {
          importBtn.disabled = !$$('#scan-results input[type=checkbox]:checked:not(:disabled)').length;
        };
        results.addEventListener('change', updateImportState);
        $('#scan-start', el).onclick = async () => {
          const path = pathEl.value.trim();
          if (!path) { toast('请填写扫描目录', 'error'); return; }
          results.innerHTML = '<div class="drawer-empty">' + icon('refresh') + '<div>正在扫描…</div></div>';
          importBtn.disabled = true;
          try {
            const res = await API.scan(path);
            state.scan = res;
            renderScanResults(res, results, updateImportState);
          } catch (e) {
            results.innerHTML = '<div class="drawer-empty">' + icon('warning') + '<div>' + esc(e.message) + '</div></div>';
            toast(e.message, 'error');
          }
        };
        importBtn.onclick = async () => {
          const keys = $$('#scan-results input[type=checkbox]:checked').map((b) => b.dataset.key);
          if (!keys.length) return;
          const category = $('#scan-category', el).value.trim();
          try {
            const res = await API.importTools({ root: state.scan.root, keys, category });
            if (res.imported) {
              toast('已导入 ' + res.imported + ' 个工具' + (res.skipped ? '，跳过 ' + res.skipped + ' 个（已存在）' : ''), 'success');
            } else {
              toast('没有新增工具：选中的工具都已经在工具箱里', 'info', 5000);
            }
            closeModal(el);
            await loadState();
          } catch (e) { toast(e.message, 'error'); }
        };
        $('#scan-start', el).click();
      }
    });
  }

  function renderScanResults(res, container, updateImportState) {
    const tools = res.tools || [];
    if (!tools.length) {
      container.innerHTML = '<div class="drawer-empty">' + icon('package') + '<div>没有发现可导入的主程序。</div></div>';
      return;
    }
    const newCount = tools.filter((c) => !c.already_added).length;
    const oldCount = tools.length - newCount;
    const externalWarning = res.external
      ? '<div class="scan-warning">' + icon('warning') + '<span>这是工具箱之外的目录。导入后会记录为“外部引用”，移动工具箱或删除源目录后路径会失效。</span></div>'
      : '';
    container.innerHTML = externalWarning + '<div class="section-title">' + icon('package') + '发现 ' + tools.length + ' 个候选' +
      (newCount ? ' · 新增 ' + newCount : '') +
      (oldCount ? ' · 已存在 ' + oldCount : '') + '</div>' +
      tools.map((c) => {
        const ti = typeInfo(c.type);
        const style = '--tint:' + ti.color + ';--tint-bg:' + ti.bg;
        const already = !!c.already_added;
        return '<label class="cmd-card" style="display:flex;gap:10px;align-items:flex-start;cursor:' + (already ? 'default' : 'pointer') + ';opacity:' + (already ? '.62' : '1') + '">' +
          '<input type="checkbox" data-key="' + escAttr(c.key) + '"' + (!already && c.selected ? ' checked' : '') + (already ? ' disabled' : '') + ' style="margin-top:3px;accent-color:var(--accent)">' +
          '<div class="tool-icon" style="width:32px;height:32px;border-radius:9px;font-size:12px;' + style + '">' + esc(initials(c.name)) + '</div>' +
          '<div style="flex:1;min-width:0">' +
            '<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap"><strong style="font-size:12.5px">' + esc(c.name) + '</strong>' +
              '<span class="badge" style="' + style + '">' + ti.label + '</span>' +
              (c.admin_required ? '<span class="admin-chip">' + icon('shield') + '需管理员</span>' : '') +
              (already ? '<span class="cat-chip">已存在</span>' : '') +
              (c.readme ? '<span class="cat-chip">README</span>' : '') +
              (c.command_count ? '<span class="cat-chip">' + c.command_count + ' 条命令</span>' : '') +
            '</div>' +
            '<div class="hint mono" style="margin-top:3px;overflow-wrap:anywhere">' + esc(c.path) + '</div>' +
            (c.description ? '<div class="hint">' + esc(c.description) + '</div>' : '') +
          '</div>' +
        '</label>';
      }).join('');
    updateImportState();
  }

  /* ---------------- tutorial editor ---------------- */
  function cmdRowHtml(cmd) {
    const c = cmd || { label: '', command: '', note: '', kind: 'params' };
    return '<div class="cmd-editor-row" data-cmd-row>' +
      '<div class="cmd-editor-head"><input data-k="label" value="' + escAttr(c.label || '') + '" placeholder="命令名称，例如 快速扫描"><button class="ghost-btn small" data-remove-cmd type="button">' + icon('trash') + '移除</button></div>' +
      '<div class="cmd-editor-grid">' +
        '<div class="field full"><label>命令 / 参数</label><input data-k="command" value="' + escAttr(c.command || '') + '" placeholder="例如 -h <target> 或 python tool.py -u ..."></div>' +
        '<div class="field"><label>类型</label><select data-k="kind"><option value="params"' + (c.kind !== 'full' ? ' selected' : '') + '>参数片段（可带参运行）</option><option value="full"' + (c.kind === 'full' ? ' selected' : '') + '>完整命令（仅复制）</option></select></div>' +
        '<div class="field"><label>说明</label><input data-k="note" value="' + escAttr(c.note || '') + '" placeholder="可选"></div>' +
      '</div>' +
    '</div>';
  }

  function openTutorialEditor(toolId) {
    const tool = toolById(toolId);
    if (!tool) return;
    const tut = state.tutorials[toolId] || { summary: '', commands: [], content: '', links: [] };
    const linksText = (tut.links || []).map((l) => (l.label ? l.label + '|' : '') + l.url).join('\n');
    const body = '<div class="field"><label>指南摘要</label><input id="tut-summary" value="' + escAttr(tut.summary || '') + '" placeholder="一句话说明这个工具做什么"></div>' +
      '<div class="form-section"><div class="form-section-title">指南正文（Markdown）</div>' +
        '<div class="tabs-mini"><button class="active" data-tut-tab="edit" type="button">编辑</button><button data-tut-tab="preview" type="button">预览</button></div>' +
        '<textarea id="tut-content" class="tutorial-editor-textarea" placeholder="# 使用指南&#10;&#10;## 简介&#10;...">' + esc(tut.content || '') + '</textarea>' +
        '<div id="tut-preview" class="tutorial-prose" style="display:none;margin-top:10px"></div>' +
      '</div>' +
      '<div class="form-section"><div class="form-section-title">参考链接</div><textarea id="tut-links" style="min-height:70px" placeholder="每行一个：名称|https://example.com">' + esc(linksText) + '</textarea></div>';
    const overlay = openModal({
      title: '编辑指南',
      subtitle: tool.name,
      size: 'wide',
      body,
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button><button class="primary-btn" data-save type="button">保存指南</button>',
      onMount(el) {
        const content = $('#tut-content', el);
        const preview = $('#tut-preview', el);
        $$('[data-tut-tab]', el).forEach((btn) => {
          btn.onclick = () => {
            const tab = btn.dataset.tutTab;
            $$('[data-tut-tab]', el).forEach((b) => b.classList.toggle('active', b === btn));
            if (tab === 'preview') {
              content.style.display = 'none';
              preview.style.display = '';
              preview.innerHTML = markdown(content.value) || '<p class="muted">还没有内容</p>';
            } else {
              content.style.display = '';
              preview.style.display = 'none';
            }
          };
        });
        $('[data-cancel]', el).onclick = () => closeModal(el);
        $('[data-save]', el).onclick = async () => {
          // Commands live in the dedicated command editor; keep them intact
          // when only the tutorial text is edited.
          const commands = tut.commands || [];
          const links = $('#tut-links', el).value.split('\n').map((line) => {
            const parts = line.split('|');
            if (parts.length >= 2) return { label: parts[0].trim(), url: parts.slice(1).join('|').trim() };
            const url = line.trim();
            return url ? { label: url, url } : null;
          }).filter((l) => l && safeUrl(l.url));
          try {
            const res = await API.saveTutorial(toolId, {
              summary: $('#tut-summary', el).value.trim(),
              commands,
              content: content.value,
              links,
              source: 'manual'
            });
            state.tutorials[toolId] = res.tutorial;
            closeModal(el);
            renderDrawer();
            renderGrid();
            toast('指南已保存', 'success');
          } catch (e) { toast(e.message, 'error'); }
        };
      }
    });
  }

  async function openCommandEditor(toolId) {
    const tool = toolById(toolId);
    if (!tool) return;
    if (!state.tutorials[toolId]) {
      try {
        const res = await API.getTutorial(toolId);
        state.tutorials[toolId] = res.tutorial;
      } catch (e) {
        toast('读取指南失败：' + e.message, 'error');
        return;
      }
    }
    const tut = state.tutorials[toolId] || { summary: '', commands: [], content: '', links: [] };
    const body = '<div class="form-section"><div class="form-section-title">常用命令</div><div id="cmd-rows">' +
        ((tut.commands || []).length ? tut.commands.map(cmdRowHtml).join('') : cmdRowHtml()) +
      '</div><button class="ghost-btn small" id="add-cmd" type="button">' + icon('plus') + '添加命令</button>' +
      '<div class="hint" style="margin-top:8px">“参数片段”会追加到启动命令后面，运行时还可以修改；完整命令只用于复制。指南正文请在“指南”页编辑。</div></div>';
    openModal({
      title: '编辑命令',
      subtitle: tool.name,
      size: 'wide',
      body,
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button><button class="primary-btn" data-save type="button">保存命令</button>',
      onMount(el) {
        const rows = $('#cmd-rows', el);
        $('#add-cmd', el).onclick = () => {
          const wrap = document.createElement('div');
          wrap.innerHTML = cmdRowHtml({});
          rows.appendChild(wrap.firstElementChild);
        };
        rows.addEventListener('click', (e) => {
          const rm = e.target.closest('[data-remove-cmd]');
          if (rm) {
            const row = rm.closest('[data-cmd-row]');
            if (row) row.remove();
          }
        });
        $('[data-cancel]', el).onclick = () => closeModal(el);
        $('[data-save]', el).onclick = async () => {
          const commands = $$('[data-cmd-row]', rows).map((row) => ({
            label: row.querySelector('[data-k="label"]').value.trim(),
            command: row.querySelector('[data-k="command"]').value.trim(),
            note: row.querySelector('[data-k="note"]').value.trim(),
            kind: row.querySelector('[data-k="kind"]').value,
            source: 'manual'
          })).filter((c) => c.command);
          try {
            const res = await API.saveTutorial(toolId, {
              summary: tut.summary || '',
              commands,
              content: tut.content || '',
              links: tut.links || [],
              source: 'manual'
            });
            state.tutorials[toolId] = res.tutorial;
            closeModal(el);
            renderDrawer();
            renderGrid();
            toast('命令已保存', 'success');
          } catch (e) { toast(e.message, 'error'); }
        };
      }
    });
  }

  // Single source of truth for the authorization text.  The first-run gate,
  // the "查看授权声明" modal and the About page must not drift apart.
  const AUTH_PARAGRAPHS = [
    '本工具箱仅面向<b>已获得合法授权</b>的安全测试、教学研究与内部运维场景。使用前请确认你对目标系统拥有书面授权，并严格遵守测试范围与时间窗口。',
    '严禁将本工具箱用于任何未授权访问、数据窃取、破坏、拒绝服务或其他违法用途。使用者须遵守当地法律法规，并对自身行为承担全部责任。',
    '工具箱收录的工具来自互联网公开渠道，仅提供聚合管理与启动便利；工具本身的版权归原作者所有。工具可能存在缺陷或版本滞后，使用风险由使用者自行承担。',
    '全局快捷键、文件搜索、翻译与使用记录均在本机运行；翻译文本会发送至第三方翻译服务，请勿翻译敏感数据。文件搜索只索引用户配置的目录，打开文件前会校验路径。',
  ];

  function authParagraphsHtml() {
    return AUTH_PARAGRAPHS.map((p) => '<p>' + p + '</p>').join('');
  }

  function openAuthorization() {
    const consent = (state.data && state.data.consent) || {};
    openModal({
      title: '授权声明',
      subtitle: '智恒工具箱使用授权、数据与隐私说明',
      size: 'medium',
      body: '<div class="consent-body">' + authParagraphsHtml() +
        '<p class="hint">声明版本 v' + esc(consent.version || 1) +
        '；确认时间：' + esc(consent.accepted_at || '未确认') + '</p></div>',
      footer: '<button class="primary-btn" data-cancel type="button">关闭</button>',
      onMount(el) { $('[data-cancel]', el).onclick = () => closeModal(el); }
    });
  }

  function showConsent() {
    const consent = (state.data && state.data.consent) || {};
    const version = consent.version || 1;
    openModal({
      title: '使用授权提醒',
      subtitle: '首次使用或声明更新后需要确认',
      dismissible: false,
      size: 'medium',
      body: '<div class="consent-body">' + authParagraphsHtml() + '</div>' +
        '<label class="check-row consent-check"><input type="checkbox" id="consent-check">' +
          '<span>我已阅读并同意上述声明，并确认仅在授权范围内使用</span></label>',
      footer: '<button class="primary-btn" id="consent-accept" type="button" disabled>进入工具箱</button>',
      onMount(el) {
        const check = $('#consent-check', el);
        const accept = $('#consent-accept', el);
        check.addEventListener('change', () => { accept.disabled = !check.checked; });
        accept.addEventListener('click', async () => {
          if (!check.checked) return;
          accept.disabled = true;
          try {
            const res = await API.consent(version);
            if (state.data) {
              state.data.consent = Object.assign({}, state.data.consent, res.consent);
              state.data.settings = res.settings || state.data.settings;
            }
            closeModal(el);
            toast('已记录授权确认，仅限授权测试', 'success');
            applyDeepLink();
          } catch (e) {
            toast(e.message, 'error');
            accept.disabled = false;
          }
        });
      }
    });
  }

  async function pollSummon() {
    // Long-poll the local server: the global hotkey/tray sets this event so an
    // already-open window opens the command palette (or settings) without a
    // reload.  Mirrors the close-intent long-poll.
    while (true) {
      try {
        const res = await API.summon();
        if (res.summon) {
          const top = $('#modal-root .modal-overlay:last-child');
          if (top && top.__locked) continue;
          if (top) closeModal(top);
          if (res.mode === 'settings') openSettings();
          else if (res.mode === 'usage') setPage('usage');
          else if (res.mode === 'quick') setPage('quick', 'codec');
          else openPalette();
        }
      } catch (e) {
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
  }

  async function pollCloseIntent() {
    // The native X is intercepted in Python; this long-poll wakes the page so
    // it can show the same three-choice quit dialog before the window closes.
    while (true) {
      try {
        const res = await API.closeIntent();
        if (res.close) quitToolbox();
      } catch (e) {
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
  }

  /* ---------------- settings / about ---------------- */
  function runtimeSectionHtml() {
    const rt = (state.data && state.data.runtime) || {};
    const rows = [];
    const py = rt.python || {};
    rows.push(runtimeRow('Python', py.exists, py.version || '未配置', py.path || ''));
    JAVA_VERSIONS.forEach((v) => {
      const j = (rt.java || {})[String(v)] || {};
      rows.push(runtimeRow('Java ' + v, j.exists, j.label || '未配置', j.home || j.path || ''));
    });
    return '<div class="hint mono" style="margin-bottom:8px">' + esc(rt.runtime_dir || 'runtime') + '</div>' +
      '<div class="kv-list">' + rows.join('') + '</div>';
  }

  function runtimeRow(label, ok, version, path) {
    return '<dt><span class="status-dot ' + (ok ? 'ok' : 'bad') + '" style="display:inline-block;margin-right:6px"></span>' + esc(label) + '</dt>' +
      '<dd><strong>' + esc(version) + '</strong>' + (path ? '<div class="hint mono" style="margin-top:2px;overflow-wrap:anywhere">' + esc(path) + '</div>' : '') + '</dd>';
  }

  function hotkeyStatusText(h) {
    if (!h) return '未启用';
    if (!h.supported) return h.error || '仅 Windows 可用';
    if (h.enabled === false) return '全局快捷键已关闭';
    if (h.registered) {
      return '已注册' + (h.tray ? ' · 托盘常驻' : (h.tray_error ? ' · ' + h.tray_error : ''));
    }
    return h.error || '未注册';
  }

  function filesearchStatusText(f) {
    if (!f) return '尚未建立索引';
    if (f.backend === 'everything') {
      return 'Everything ' + (f.everything_version || '') + ' · 全盘即时搜索';
    }
    if (f.preferred_backend === 'everything' && !f.everything_ready) {
      return 'Everything 未运行，已回退本地索引' + (f.everything_error ? ' · ' + f.everything_error : '');
    }
    const scope = f.scope === 'all' ? '全盘' : '常用目录';
    if (f.building) return scope + ' · 正在建立索引… 已收录 ' + (f.entries || 0) + ' 项';
    const roots = (f.roots && f.roots.length) ? f.roots : (f.default_roots || []);
    return scope + ' · 已索引 ' + (f.entries || 0) + ' 项 · ' + roots.length + ' 个目录' +
      (f.truncated ? ' · 已达上限' : '') + (f.error ? ' · ' + f.error : '');
  }

  function openSettings() {
    const settings = (state.data && state.data.settings) || {};
    const app = settings.app || {};
    const launch = settings.launch || {};
    const themeMode = app.theme || 'system';
    const body = '<div class="form-section"><div class="form-section-title">外观</div><div class="form-grid">' +
        '<div class="field"><label>主题</label><select id="set-theme">' +
          '<option value="system"' + (themeMode === 'system' ? ' selected' : '') + '>跟随系统（默认）</option>' +
          '<option value="dark"' + (themeMode === 'dark' ? ' selected' : '') + '>石墨玻璃（深色）</option>' +
          '<option value="light"' + (themeMode === 'light' ? ' selected' : '') + '>Fluent（浅色）</option>' +
        '</select></div>' +
        '<div class="field"><label>密度</label><select id="set-density"><option value="comfortable"' + (app.density !== 'compact' ? ' selected' : '') + '>舒适</option><option value="compact"' + (app.density === 'compact' ? ' selected' : '') + '>紧凑</option></select></div>' +
      '</div></div>' +
      '<div class="form-section"><div class="form-section-title">启动</div>' +
        '<div class="form-grid" style="margin-bottom:10px"><div class="field"><label>窗口模式</label><select id="set-shell">' +
          '<option value="auto"' + (app.shell === 'auto' ? ' selected' : '') + '>内置窗口（WebView2，推荐）</option>' +
          '<option value="edge"' + (app.shell !== 'auto' ? ' selected' : '') + '>Edge / Chromium 应用窗口（无地址栏）</option>' +
        '</select></div></div>' +
        '<div class="hint" style="margin-top:4px">内置窗口不再经过浏览器，邮件和网页平台也会用工具箱自己的窗口打开；WebView2 不可用或关闭硬件加速时自动回退 Edge，再回退默认浏览器。</div>' +
        '<div class="check-row"><input type="checkbox" id="set-console"' + (launch.keep_console !== false ? ' checked' : '') + '><label for="set-console">命令行工具退出后保留控制台窗口</label></div>' +
        '<div class="hint" style="margin-top:6px">Python / Java / EXE 的命令行窗口会停留在最后一行，方便查看输出。</div>' +
        '<div class="check-row" style="margin-top:8px"><input type="checkbox" id="set-close-guard"' + (app.close_guard !== false ? ' checked' : '') + '><label for="set-close-guard">点右上角关闭按钮时，先弹出退出选择</label></div>' +
        '<div class="hint" style="margin-top:4px">关闭守卫需要全局鼠标钩子；若安全软件拦截可关闭。修改后下次启动生效。</div>' +
        '<div class="check-row" style="margin-top:8px"><input type="checkbox" id="set-confirm-run"' + (launch.confirm_run ? ' checked' : '') + '><label for="set-confirm-run">每次运行工具前确认已获得授权</label></div>' +
        '<div class="hint" style="margin-top:4px">适合共用电脑或演示环境；开启后每次启动工具都会先弹授权确认。</div></div>' +
      '<div class="form-section"><div class="form-section-title">全局快捷键与托盘</div>' +
        '<div class="check-row"><input type="checkbox" id="set-hotkey-enabled"' + (app.hotkey_enabled !== false ? ' checked' : '') + '><label for="set-hotkey-enabled">启用全局快捷键</label></div>' +
        '<div class="check-row" style="margin-top:6px"><input type="checkbox" id="set-tray"' + (app.tray_resident !== false ? ' checked' : '') + '><label for="set-tray">关闭窗口后驻留系统托盘，快捷键可随时呼出</label></div>' +
        '<div class="form-grid" style="margin-top:10px">' +
          '<div class="field"><label>呼出快捷键</label><input id="set-hotkey" class="mono" readonly value="' + escAttr(app.hotkey || 'Ctrl+Alt+Q') + '" placeholder="点击后按下组合键"></div>' +
          '<div class="field"><label>状态</label><div id="set-hotkey-status" class="hint">' +
            esc(hotkeyStatusText(state.data && state.data.hotkey)) + '</div></div>' +
        '</div>' +
        '<div class="hint" style="margin-top:6px">默认 Ctrl+Alt+Q。点击快捷键输入框后按下新的组合键即可修改；被其他程序占用时状态会提示。</div></div>' +
      '<div class="form-section"><div class="form-section-title">文件搜索</div>' +
        '<div class="hint">默认使用 Everything 做全盘即时搜索（需保持 Everything 运行）；未运行时自动回退本地索引，本地索引可选“常用目录 / 全盘”。</div>' +
        '<div class="btn-row" style="margin-top:10px"><button class="ghost-btn small" id="set-files-reindex" type="button">' + icon('refresh') + '重建索引</button>' +
          '<span class="hint" id="set-files-status">' + esc(filesearchStatusText(state.data && state.data.filesearch)) + '</span></div></div>' +
      '<div class="form-section"><div class="form-section-title">翻译</div><div class="form-grid">' +
        '<div class="field"><label>服务</label><select id="set-trans-provider">' +
          '<option value="auto"' + (['google', 'edge', 'mymemory'].indexOf((settings.translate || {}).provider) < 0 ? ' selected' : '') + '>自动（Google → MyMemory → Edge）</option>' +
          '<option value="google"' + ((settings.translate || {}).provider === 'google' ? ' selected' : '') + '>Google</option>' +
          '<option value="mymemory"' + ((settings.translate || {}).provider === 'mymemory' ? ' selected' : '') + '>MyMemory</option>' +
          '<option value="edge"' + ((settings.translate || {}).provider === 'edge' ? ' selected' : '') + '>Microsoft Edge</option>' +
        '</select></div>' +
        '<div class="field"><label>默认目标语言</label><select id="set-trans-target">' +
          ((state.data && state.data.translate && state.data.translate.languages) || []).filter((l) => l.id !== 'auto').map((l) =>
            '<option value="' + escAttr(l.id) + '"' + (((settings.translate || {}).target || 'zh-CN') === l.id ? ' selected' : '') + '>' + esc(l.label) + '</option>').join('') +
        '</select></div>' +
      '</div><div class="hint" style="margin-top:6px">免密钥调用 Google / MyMemory / Microsoft Edge 接口；文本会发送至第三方服务，请勿翻译敏感数据。</div></div>' +
      '<div class="form-section"><div class="form-section-title">兼容性</div>' +
        '<div class="check-row"><input type="checkbox" id="set-hw-accel"' + (app.hardware_acceleration !== false ? ' checked' : '') + '><label for="set-hw-accel">启用浏览器硬件加速（窗口黑屏/花屏时取消勾选）</label></div>' +
        '<div class="hint" style="margin-top:6px">Java 工具的 Java2D Direct3D/DirectDraw 硬件加速已默认关闭（Burp 界面变色修复）。若工具箱窗口黑屏，可关闭本项后重启，或运行根目录“启动工具箱 - 兼容模式”。</div></div>' +
      '<div class="form-section"><div class="form-section-title">授权与使用记录</div>' +
        '<div class="hint">授权声明版本 v' + esc((state.data && state.data.consent && state.data.consent.version) || 1) +
          '；确认时间：' + esc((state.data && state.data.consent && state.data.consent.accepted_at) || '未确认') + '</div>' +
        '<div class="btn-row" style="margin-top:10px">' +
          '<button class="ghost-btn small" id="set-consent-view" type="button">' + icon('shield') + '查看授权声明</button>' +
          '<button class="ghost-btn small" id="set-consent-reset" type="button">重新显示授权提醒</button>' +
          '<button class="ghost-btn small" id="set-usage" type="button">' + icon('clock') + '打开使用记录</button>' +
        '</div></div>' +
      '<div class="form-section"><div class="form-section-title">运行时</div><div id="settings-runtime">' + runtimeSectionHtml() + '</div>' +
        '<div class="btn-row" style="margin-top:10px"><button class="ghost-btn small" id="set-check-runtime" type="button">' + icon('refresh') + '重新检测</button></div>' +
        '<div class="hint" style="margin-top:6px">运行时统一放在 <span class="mono">runtime\\python3</span> 和 <span class="mono">runtime\\Java_path</span> 下，整个工具箱可直接复制搬走。</div></div>' +
      '<div class="form-section"><div class="form-section-title">数据</div><div class="btn-row">' +
        '<button class="ghost-btn small" id="set-export" type="button">' + icon('download') + '导出配置</button>' +
        '<button class="ghost-btn small" id="set-import" type="button">' + icon('upload') + '导入配置</button>' +
        '<button class="ghost-btn small" id="set-logs" type="button">' + icon('file') + '查看日志</button>' +
        '<button class="ghost-btn small" id="set-open-log" type="button">' + icon('folder') + '打开日志目录</button>' +
        '<button class="ghost-btn small" id="set-migrate" type="button">' + icon('package') + '一键打包迁移</button>' +
        '<button class="danger-btn small" id="set-reset" type="button">' + icon('refresh') + '恢复初始状态</button>' +
      '</div>' +
      '</div>' +
      '<div class="form-section"><div class="form-section-title">应用</div><div class="btn-row">' +
        '<button class="ghost-btn small" id="set-about" type="button" style="min-width:120px">' + icon('info') + '关于智恒工具箱</button>' +
        '<button class="ghost-btn small" id="set-restart" type="button" style="min-width:120px">' + icon('refresh') + '重启工具箱</button>' +
        '<button class="ghost-btn small" id="set-quit" type="button" style="min-width:120px">' + icon('power') + '退出工具箱</button>' +
      '</div></div>';
    const overlay = openModal({
      title: '设置',
      subtitle: '外观、运行时与数据',
      size: 'wide',
      body,
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button><button class="primary-btn" data-save type="button">保存设置</button>',
      onMount(el) {
        $('[data-cancel]', el).onclick = () => closeModal(el);
        $('[data-save]', el).onclick = async () => {
          const theme = $('#set-theme', el).value;
          const density = $('#set-density', el).value;
          const shell = $('#set-shell', el).value;
          const keep = $('#set-console', el).checked;
          const guard = $('#set-close-guard', el).checked;
          const confirmRun = $('#set-confirm-run', el).checked;
          const hotkeyEnabled = $('#set-hotkey-enabled', el).checked;
          const hotkey = ($('#set-hotkey', el).value || 'Ctrl+Alt+Q').trim();
          const tray = $('#set-tray', el).checked;
          const hwAccel = $('#set-hw-accel', el).checked;
          const transProvider = $('#set-trans-provider', el).value;
          const transTarget = $('#set-trans-target', el).value;
          try {
            const res = await API.saveSettings({
              app: {
                theme, density, shell, close_guard: guard,
                hotkey_enabled: hotkeyEnabled, hotkey, tray_resident: tray,
                hardware_acceleration: hwAccel
              },
              launch: { keep_console: keep, confirm_run: confirmRun },
              translate: { provider: transProvider, target: transTarget }
            });
            applyTheme(theme, false, theme === 'system' ? (state.systemTheme || undefined) : undefined);
            document.documentElement.dataset.density = density;
            state.data.settings = res.settings;
            try {
              const hs = await API.hotkeyStatus();
              state.data.hotkey = hs;
            } catch (e) {}
            closeModal(el);
            toast('设置已保存', 'success');
            if (state.page === 'tools') renderGrid();
            else renderNav();
          } catch (e) { toast(e.message, 'error'); }
        };
        const hotkeyInput = $('#set-hotkey', el);
        if (hotkeyInput) {
          hotkeyInput.addEventListener('click', () => hotkeyInput.focus());
          hotkeyInput.addEventListener('keydown', (e) => {
            if (e.key === 'Tab') return;
            e.preventDefault();
            if (['Control', 'Alt', 'Shift', 'Meta'].includes(e.key)) return;
            const mods = [];
            if (e.ctrlKey) mods.push('Ctrl');
            if (e.altKey) mods.push('Alt');
            if (e.shiftKey) mods.push('Shift');
            if (e.metaKey) mods.push('Win');
            const key = e.key;
            const single = key.length === 1 && /[a-zA-Z0-9`\-=[\]\\;',./ ]/.test(key);
            const fnKey = /^F([1-9]|1[0-9]|2[0-4])$/.test(key);
            if (!single && !fnKey) {
              toast('请使用字母、数字、F1-F12 或空格等按键', 'error');
              return;
            }
            if (!mods.length) {
              toast('快捷键至少需要一个修饰键（Ctrl / Alt / Shift / Win）', 'error');
              return;
            }
            let label = key === ' ' ? 'Space' : (key.length === 1 ? key.toUpperCase() : key);
            hotkeyInput.value = mods.join('+') + '+' + label;
          });
        }
        const filesReindex = $('#set-files-reindex', el);
        if (filesReindex) {
          filesReindex.onclick = async () => {
            try {
              await API.filesReindex();
              toast('正在重建文件索引…', 'info');
              const status = $('#set-files-status', el);
              if (status) status.textContent = '正在建立索引…';
            } catch (e) { toast(e.message, 'error'); }
          };
        }
        const consentView = $('#set-consent-view', el);
        if (consentView) consentView.onclick = () => { closeModal(el); openAuthorization(); };
        const consentReset = $('#set-consent-reset', el);
        if (consentReset) {
          consentReset.onclick = async () => {
            const ok = await confirmDialog('下次启动时会重新显示授权声明并要求勾选确认。继续吗？', '重新显示授权提醒');
            if (!ok) return;
            try {
              const res = await API.saveSettings({ app: { consent_version: 0, consent_at: '' } });
              state.data.settings = res.settings;
              if (state.data.consent) state.data.consent.required = true;
              closeModal(el);
              showConsent();
            } catch (e) { toast(e.message, 'error'); }
          };
        }
        const usageBtn = $('#set-usage', el);
        if (usageBtn) usageBtn.onclick = () => { closeModal(el); setPage('usage'); };
        $('#set-check-runtime', el).onclick = async () => {
          try {
            const res = await API.checkRuntime();
            state.data.runtime = res.runtime;
            $('#settings-runtime', el).innerHTML = runtimeSectionHtml();
            renderRuntimePill();
            toast('运行时检测完成', 'success');
          } catch (e) { toast(e.message, 'error'); }
        };
        $('#set-export', el).onclick = async () => {
          try {
            const res = await API.exportConfig();
            if (res.cancelled) return;
            toast('已导出：' + res.path, 'success', 5000);
          } catch (e) { toast(e.message, 'error'); }
        };
        $('#set-import', el).onclick = async () => {
          const ok = await confirmDialog('导入配置会同时合并设置（主题、窗口模式、启动选项等），可能覆盖当前外观和启动配置。是否继续？', '导入配置', true);
          if (!ok) return;
          try {
            const res = await API.importConfig();
            if (res.cancelled) return;
            toast('已导入 ' + res.imported + ' 个工具，设置已合并', 'success', 5000);
            await loadState();
          } catch (e) { toast(e.message, 'error'); }
        };
        $('#set-logs', el).onclick = () => openLogsModal();
        $('#set-open-log', el).onclick = async () => { try { await API.openLog(); } catch (e) { toast(e.message, 'error'); } };
        $('#set-migrate', el).onclick = () => openMigrateModal();
        $('#set-reset', el).onclick = () => openResetModal();
        $('#set-about', el).onclick = () => openAbout();
        $('#set-restart', el).onclick = async () => {
          const ok = await confirmDialog('重启会关闭工具箱窗口并自动重新打开，正在运行的工具不会被结束。现在重启吗？', '重启工具箱');
          if (!ok) return;
          try {
            await API.restart();
            toast('正在重启工具箱…', 'info', 4000);
          } catch (e) { toast(e.message, 'error'); }
        };
        $('#set-quit', el).onclick = () => quitToolbox();
      }
    });
  }

  async function openResetModal() {
    let info;
    try {
      info = await API.resetPreview();
    } catch (e) {
      toast(e.message, 'error');
      return;
    }
    const removeNames = info.remove_names || [];
    const shown = removeNames.slice(0, 12);
    const more = removeNames.length > shown.length ? '<div class="hint">…等 ' + removeNames.length + ' 个</div>' : '';
    const running = Number(info.running || 0);
    const baselineInfo = info.baseline_created
      ? '<div class="hint" style="margin-top:6px">当前基线：<b>' + Number(info.keep || 0) + '</b> 个工具 · 保存于 ' + esc(info.baseline_created) + '</div>'
      : '<div class="hint" style="margin-top:6px">尚未设置自定义基线（将按首次导入记录回退）。</div>';
    const body =
      '<div class="form-section"><div class="form-section-title">恢复目标（初始基线）</div>' +
        '<p>初始工具 <b>' + Number(info.keep || 0) + '</b> 个、工具文件、指南/命令内容、主题与设置。' + baselineInfo + '</p>' +
        '<div class="btn-row" style="margin-top:8px"><button class="ghost-btn small" id="reset-save-baseline" type="button"' + (running ? ' disabled' : '') + '>' + icon('check') + '把当前状态设为初始基线</button>' +
        '<span class="hint" style="align-self:center">把当前工具清单与分类保存为"恢复初始状态"的目标状态</span></div></div>' +
      '<div class="form-section"><div class="form-section-title">将清除</div>' +
        '<ul><li>最近启动记录</li><li>所有工具的运行次数</li><li>我的收藏</li></ul></div>' +
      (info.remove ? '<div class="form-section"><div class="form-section-title">将移除 ' + info.remove + ' 个后来添加的工具</div>' +
        '<div class="hint" style="line-height:1.8">' + shown.map(esc).join('、') + more + '</div>' +
        '<div class="hint">只从工具箱列表移除，不会删除 tools 目录里的文件。</div></div>' : '') +
      (info.restore ? '<div class="form-section"><div class="form-section-title">将恢复 ' + info.restore + ' 个被删除的初始工具</div>' +
        '<div class="hint">' + (info.restore_names || []).map(esc).join('、') + '</div></div>' : '') +
      (info.categories_remove && info.categories_remove.length ? '<div class="form-section"><div class="form-section-title">将移除额外分类</div>' +
        '<div class="hint">' + info.categories_remove.map(esc).join('、') + '</div></div>' : '') +
      (info.fallback ? '<div class="form-section"><div class="form-section-title">注意</div>' +
        '<div class="warn-box">没有识别到初始工具基线，本次只会清空使用记录，不会移除工具。</div></div>' : '') +
      (running ? '<div class="form-section"><div class="form-section-title">暂时无法恢复</div>' +
        '<div class="warn-box">有 ' + running + ' 个工具正在运行（' + (info.running_names || []).map(esc).join('、') + '），请先停止后再恢复。</div></div>' : '');
    openModal({
      title: '恢复到初始状态',
      subtitle: '清除使用痕迹与后来添加的工具',
      size: 'wide',
      body,
      footer: '<button class="ghost-btn" data-cancel type="button">取消</button>' +
        '<button class="danger-btn" data-confirm type="button"' + (running ? ' disabled' : '') + '>确认恢复</button>',
      onMount(el) {
        $('[data-cancel]', el).onclick = () => closeModal(el);
        $('#reset-save-baseline', el).onclick = async () => {
          const ok = await confirmDialog('将把当前的工具清单与分类保存为新的初始基线。此后的"恢复初始状态"会回到这一状态（使用记录清零）。继续？', '设置初始基线');
          if (!ok) return;
          try {
            const res = await API.saveBaseline();
            toast('已设为初始基线：' + res.tools + ' 个工具', 'success');
            closeModal(el);
            openResetModal();
          } catch (e) { toast(e.message, 'error'); }
        };
        const confirm = $('[data-confirm]', el);
        confirm.onclick = async () => {
          confirm.disabled = true;
          try {
            const res = await API.resetApply();
            closeModal(el);
            const settingsOverlay = $('#modal-root .modal-overlay');
            if (settingsOverlay) closeModal(settingsOverlay);
            if (state.drawer.id) closeDrawer();
            state.filter = 'all';
            state.category = '';
            state.search = '';
            state.tutorials = {};
            const search = $('#search');
            if (search) search.value = '';
            await loadState();
            toast('已恢复初始状态，备份：' + res.backup, 'success', 6000);
          } catch (e) {
            confirm.disabled = false;
            toast(e.message, 'error', 6000);
          }
        };
      }
    });
  }

  async function openLogsModal() {
    const overlay = openModal({
      title: '运行日志',
      subtitle: 'logs\\app.log',
      size: 'wide',
      body: '<pre class="log-box" id="log-content">正在读取…</pre>',
      footer: '<button class="ghost-btn" data-refresh type="button">' + icon('refresh') + '刷新</button><button class="ghost-btn" data-open type="button">' + icon('folder') + '打开目录</button><button class="primary-btn" data-cancel type="button">关闭</button>',
      onMount(el) {
        const pre = $('#log-content', el);
        const load = async () => {
          try {
            const res = await API.logs(300);
            pre.textContent = (res.lines || []).join('\n') || '（暂无日志）';
            pre.scrollTop = pre.scrollHeight;
          } catch (e) { pre.textContent = e.message; }
        };
        load();
        $('[data-refresh]', el).onclick = load;
        $('[data-open]', el).onclick = async () => { try { await API.openLog(); } catch (e) { toast(e.message, 'error'); } };
        $('[data-cancel]', el).onclick = () => closeModal(el);
      }
    });
  }

  function openMigrateModal() {
    let alive = true;
    let timer = null;
    openModal({
      title: '打包迁移',
      subtitle: '生成可复制到其他设备的迁移包',
      size: 'wide',
      body: '<div class="progress-track"><div class="progress-fill" id="migrate-progress-fill" style="width:0%"></div></div>' +
        '<div class="hint" id="migrate-progress-text" style="margin:6px 0 10px">0%</div>' +
        '<pre class="log-box" id="migrate-log">正在读取状态…</pre>' +
        '<div class="hint" id="migrate-hint" style="margin-top:8px">打包生成单个自解压包（exe）到 桌面\工具箱迁移包；双击 exe 选解压位置，会得到以版本命名的工具箱文件夹（选已有工具箱的上一级目录即覆盖更新）。建议先关闭正在运行的工具。</div>',
      footer: '<button class="ghost-btn" data-open-pkg type="button" disabled>' + icon('folder') + '打开迁移包目录</button>' +
        '<button class="primary-btn" data-start type="button">' + icon('package') + '开始打包</button>' +
        '<button class="ghost-btn" data-cancel type="button">关闭</button>',
      onClose: () => {
        alive = false;
        if (timer) clearTimeout(timer);
      },
      onMount(el) {
        const pre = $('#migrate-log', el);
        const hint = $('#migrate-hint', el);
        const openBtn = $('[data-open-pkg]', el);
        const startBtn = $('[data-start]', el);
        const tick = async () => {
          if (!alive) return;
          try {
            const r = await API.migrateStatus();
            pre.textContent = (r.lines || []).join('\n') || '（暂无输出）';
            pre.scrollTop = pre.scrollHeight;
            const fill = $('#migrate-progress-fill', el);
            const ptext = $('#migrate-progress-text', el);
            const pct = Math.max(0, Math.min(100, Number(r.progress) || 0));
            if (fill) fill.style.width = (r.running ? Math.min(99, pct) : pct) + '%';
            if (ptext) ptext.textContent = (r.running ? '打包中 ' : '已完成 ') + pct + '%';
            if (r.package) {
              openBtn.disabled = false;
              hint.textContent = '迁移包：' + r.package;
            }
            if (r.running) {
              startBtn.disabled = true;
              hint.textContent = '正在打包，请稍候…' + (r.package ? ' 上一次的包：' + r.package : '');
              timer = setTimeout(tick, 1000);
            } else {
              startBtn.disabled = false;
              if (r.returncode && r.returncode !== 0) hint.textContent = '打包失败，请查看上面的日志。';
              else if (r.package) {
                const warnCount = (r.warnings || []).length;
                hint.textContent = '打包完成' + (warnCount ? '（存在 ' + warnCount + ' 处警告）' : '') + '：' + r.package;
              } else hint.textContent = '还没有生成迁移包，点击“开始打包”。';
            }
          } catch (e) {
            if (alive) {
              hint.textContent = '读取状态失败：' + e.message;
              timer = setTimeout(tick, 2000);
            }
          }
        };
        $('[data-cancel]', el).onclick = () => closeModal(el);
        openBtn.onclick = async () => {
          try { await API.migrateReveal(); } catch (e) { toast(e.message, 'error'); }
        };
        startBtn.onclick = async () => {
          startBtn.disabled = true;
          hint.textContent = '正在启动打包…';
          try {
            await API.migrateStart();
            tick();
          } catch (e) {
            startBtn.disabled = false;
            hint.textContent = e.message;
            toast(e.message, 'error');
          }
        };
        tick();
      }
    });
  }

  function openAbout() {
    const info = (state.data && state.data.app) || {};
    const appSettings = (state.data && state.data.settings && state.data.settings.app) || {};
    const localUrl = location.origin + '/';
    const repoUrl = String(appSettings.repo_url || '').trim();
    const repoHref = safeUrl(repoUrl);
    const repoLabel = String(appSettings.repo_label || '开源项目');
    const repoHtml = repoHref
      ? '<p style="margin-top:6px;line-height:1.7">' + esc(repoLabel) + '：<a href="' + escAttr(repoHref) + '" target="_blank" rel="noreferrer">' + esc(repoUrl) + '</a></p>'
      : '<p class="hint" style="margin-top:6px">' + esc(repoLabel) + '地址：待源码上传后补充</p>';
    openModal({
      title: '关于',
      size: 'small',
      body: '<div class="about-card">' +
        '<div class="about-logo-card"><img src="/assets/logo-full.png" alt="ZHSS"></div>' +
        '<h3>' + esc(info.name || '智恒工具箱') + '</h3>' +
        '<p>' + esc(info.company || 'by：沐青序') + '</p>' +
        '<div class="about-meta"><span class="pill">' + esc(info.name_en || 'ZHSS Toolbox') + '</span><span class="pill">v' + esc(info.version || '1.0.0') + '</span><span class="pill">安全工具 · 一站启动</span>' + (info.edition ? '<span class="pill">' + esc(info.edition) + '</span>' : '') + '</div>' +
        (info.edition ? '<p class="hint" style="margin-top:6px">当前副本为「' + esc(info.edition) + '」：内置工具子集；需要完整版时，可用迁移包解压覆盖升级。</p>' : '') +
        '<p class="hint mono" style="margin-top:8px;overflow-wrap:anywhere">本地地址：' + esc(localUrl) + '</p>' +
        '<div class="btn-row" style="justify-content:center;margin-top:2px">' +
          '<button class="ghost-btn small" data-copy="' + escAttr(localUrl) + '" type="button">' + icon('copy') + '复制地址</button>' +
          '<a class="ghost-btn small" href="' + escAttr(localUrl) + '" target="_blank" rel="noreferrer" style="text-decoration:none">' + icon('external') + '在浏览器打开</a>' +
        '</div>' +
        repoHtml +
        '<div class="about-disclaimer">' +
          '<p>本工具箱仅限<b>已获得合法授权</b>的安全测试、教学研究与内部运维使用。完整授权条款、数据与隐私说明集中在一处，避免多处文案不一致。</p>' +
          '<div class="btn-row" style="justify-content:center;margin-top:8px">' +
            '<button class="ghost-btn small" data-auth type="button">' + icon('shield') + '查看授权声明</button>' +
          '</div>' +
        '</div>' +
      '</div>',
      footer: '<button class="primary-btn" data-cancel type="button">关闭</button>',
      onMount(el) {
        $('[data-cancel]', el).onclick = () => closeModal(el);
        const authBtn = $('[data-auth]', el);
        if (authBtn) authBtn.onclick = () => { closeModal(el); openAuthorization(); };
      }
    });
  }

  /* ---------------- command palette ---------------- */
  function quickActionFor(q) {
    const m = String(q || '').match(/^(b64d|base64d|b64|base64|urld|url|hexd|hex|md5|翻译|fy)\s+([\s\S]+)$/i);
    if (!m) return null;
    const cmd = m[1].toLowerCase();
    const text = m[2];
    if (cmd === '翻译' || cmd === 'fy') {
      return { tab: 'translate', mode: '', text, label: '翻译：' + text.slice(0, 42),
               detail: '在快捷工具中翻译', badge: '翻译' };
    }
    const map = {
      b64: ['b64enc', 'Base64 编码'], base64: ['b64enc', 'Base64 编码'],
      b64d: ['b64dec', 'Base64 解码'], base64d: ['b64dec', 'Base64 解码'],
      url: ['urlenc', 'URL 编码'], urld: ['urldec', 'URL 解码'],
      hex: ['hexenc', 'Hex 编码'], hexd: ['hexdec', 'Hex 解码'],
      md5: ['hash', 'Hash 计算']
    };
    const [mode, label] = map[cmd];
    return { tab: 'codec', mode, text, label: label + '：' + text.slice(0, 42),
             detail: '在编码解码中打开', badge: '编码' };
  }

  function openPalette() {
    if (state.palette.open) return;
    state.palette.open = true;
    state.palette.index = 0;
    state.palette.query = '';
    state.palette.fileQuery = '';
    state.palette.fileRows = [];
    state.palette.fileLoading = false;
    clearTimeout(state.palette.fileTimer);
    const overlay = document.createElement('div');
    overlay.className = 'palette-overlay';
    overlay.id = 'palette-overlay';
    overlay.innerHTML = '<div class="palette"><input class="palette-input" id="palette-input" placeholder="搜索工具、片段、文件，或输入 b64 / 翻译…" autocomplete="off" spellcheck="false">' +
      '<div class="palette-list" id="palette-list"></div>' +
      '<div class="palette-hint"><span><kbd>↑</kbd><kbd>↓</kbd> 选择</span><span><kbd>Enter</kbd> 打开</span><span><kbd>Esc</kbd> 关闭</span></div></div>';
    $('#palette-root').appendChild(overlay);
    const input = $('#palette-input', overlay);
    const list = $('#palette-list', overlay);
    if (window.ZHSSQuick) {
      window.ZHSSQuick.loadSnippets().then(() => {
        if (state.palette.open) render();
      });
    }
    const rowHtml = (row, i) => {
      const active = i === state.palette.index ? ' active' : '';
      if (row.kind === 'tool') {
        const t = row.tool;
        const ti = typeInfo(t.type);
        const style = '--tint:' + ti.color + ';--tint-bg:' + ti.bg;
        return '<div class="palette-item' + active + '" data-palette-index="' + i + '">' +
          '<div class="tool-icon" style="' + style + '">' + esc(initials(t.name)) + '</div>' +
          '<div class="palette-item-main"><strong>' + esc(t.name) + '</strong><span>' + esc(t.description || t.category || '') + '</span></div>' +
          '<span class="badge" style="' + style + '">' + ti.label + '</span></div>';
      }
      if (row.kind === 'snippet') {
        const item = row.item;
        return '<div class="palette-item' + active + '" data-palette-index="' + i + '">' +
          '<div class="tool-icon" style="--tint:#4C8DFF;--tint-bg:rgba(76,141,255,.14)">' + icon('terminal') + '</div>' +
          '<div class="palette-item-main"><strong>' + esc(item.title) + '</strong><span class="mono">' + esc(item.command.slice(0, 90)) + '</span></div>' +
          '<span class="badge">' + esc(item.category) + '</span></div>';
      }
      if (row.kind === 'file') {
        const item = row.item;
        return '<div class="palette-item' + active + '" data-palette-index="' + i + '">' +
          '<div class="tool-icon" style="--tint:#8B5CF6;--tint-bg:rgba(139,92,246,.14)">' + icon(row.item.dir ? 'folder' : 'file') + '</div>' +
          '<div class="palette-item-main"><strong>' + esc(item.name) + '</strong><span class="mono">' + esc(item.display_path || item.path) + '</span></div>' +
          '<span class="badge">文件</span></div>';
      }
      if (row.kind === 'action') {
        return '<div class="palette-item' + active + '" data-palette-index="' + i + '">' +
          '<div class="tool-icon" style="--tint:#22C55E;--tint-bg:rgba(34,197,94,.14)">' + icon('spark') + '</div>' +
          '<div class="palette-item-main"><strong>' + esc(row.action.label) + '</strong><span>' + esc(row.action.detail) + '</span></div>' +
          '<span class="badge">' + esc(row.action.badge) + '</span></div>';
      }
      return '';
    };
    const render = () => {
      const q = input.value.trim();
      state.palette.query = q;
      let tools = allTools().map((t) => ({ t, s: scoreTool(t, q) })).filter((x) => x.s > 0);
      tools.sort((a, b) => b.s - a.s || String(a.t.name).localeCompare(String(b.t.name), 'zh'));
      tools = tools.slice(0, q ? 10 : 20);
      const rows = [];
      const action = q ? quickActionFor(q) : null;
      if (action) rows.push({ kind: 'action', action });
      tools.forEach((x) => rows.push({ kind: 'tool', tool: x.t }));
      if (q && window.ZHSSQuick) {
        window.ZHSSQuick.paletteSnippets(q, 6).forEach((item) => rows.push({ kind: 'snippet', item }));
      }
      if (q.length >= 2) {
        if (state.palette.fileQuery !== q) {
          state.palette.fileQuery = q;
          state.palette.fileRows = [];
          state.palette.fileLoading = true;
          clearTimeout(state.palette.fileTimer);
          state.palette.fileTimer = setTimeout(async () => {
            try {
              const res = await API.filesSearch(q, 6);
              if (state.palette.open && state.palette.fileQuery === q) {
                state.palette.fileRows = res.items || [];
                state.palette.fileLoading = false;
                render();
              }
            } catch (e) {
              if (state.palette.open && state.palette.fileQuery === q) {
                state.palette.fileLoading = false;
                render();
              }
            }
          }, 240);
        }
        state.palette.fileRows.forEach((item) => rows.push({ kind: 'file', item }));
        if (state.palette.fileLoading && !state.palette.fileRows.length) {
          rows.push({ kind: 'hint', label: '正在搜索文件…' });
        }
      } else {
        state.palette.fileRows = [];
        state.palette.fileLoading = false;
        state.palette.fileQuery = '';
      }
      state.palette.items = rows.slice(0, 30);
      if (state.palette.index >= state.palette.items.length) state.palette.index = 0;
      if (!state.palette.items.length) {
        list.innerHTML = '<div class="palette-empty">没有匹配的工具、片段或文件</div>';
        return;
      }
      list.innerHTML = state.palette.items.map((row, i) =>
        row.kind === 'hint'
          ? '<div class="palette-empty">' + esc(row.label) + '</div>'
          : rowHtml(row, i)).join('');
      const active = list.querySelector('.palette-item.active');
      if (active) active.scrollIntoView({ block: 'nearest' });
    };
    const activate = (row) => {
      if (!row) return;
      if (row.kind === 'tool') {
        close();
        openDrawer(row.tool.id, 'overview');
        return;
      }
      if (row.kind === 'snippet') {
        close();
        if (window.ZHSSQuick) window.ZHSSQuick.copySnippet(row.item.id);
        return;
      }
      if (row.kind === 'file') {
        close();
        API.filesOpen(row.item.path, false)
          .then(() => toast('已打开：' + row.item.name, 'success'))
          .catch((e) => toast(e.message, 'error'));
        return;
      }
      if (row.kind === 'action') {
        close();
        if (window.ZHSSQuick) window.ZHSSQuick.open(row.action.tab, row.action.text, row.action.mode);
      }
    };
    const close = () => {
      state.palette.open = false;
      clearTimeout(state.palette.fileTimer);
      overlay.remove();
      state.palette.items = [];
    };
    input.addEventListener('input', () => { state.palette.index = 0; render(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown') {
        e.preventDefault(); e.stopPropagation();
        state.palette.index = Math.min(state.palette.index + 1, state.palette.items.length - 1);
        render();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault(); e.stopPropagation();
        state.palette.index = Math.max(state.palette.index - 1, 0);
        render();
      } else if (e.key === 'Enter') {
        e.preventDefault(); e.stopPropagation();
        activate(state.palette.items[state.palette.index]);
      } else if (e.key === 'Escape') {
        e.preventDefault(); e.stopPropagation(); close();
      }
    });
    overlay.addEventListener('click', (e) => {
      if (e.target === overlay) { close(); return; }
      const item = e.target.closest('[data-palette-index]');
      if (item) {
        const idx = Number(item.dataset.paletteIndex);
        activate(state.palette.items[idx]);
      }
    });
    overlay.addEventListener('mousemove', (e) => {
      const item = e.target.closest('[data-palette-index]');
      if (item) {
        const idx = Number(item.dataset.paletteIndex);
        if (idx >= 0 && idx !== state.palette.index) { state.palette.index = idx; render(); }
      }
    });
    render();
    setTimeout(() => input.focus(), 40);
  }

  /* ---------------- context menu ---------------- */
  function hideContextMenu() {
    const menu = $('#ctx-menu');
    if (menu) menu.hidden = true;
    state.ctxTool = null;
    state.ctxCategory = null;
  }

  function positionMenu(menu, x, y) {
    menu.hidden = false;
    menu.style.left = '0px';
    menu.style.top = '0px';
    const rect = menu.getBoundingClientRect();
    const left = Math.min(x, window.innerWidth - rect.width - 10);
    const top = Math.min(y, window.innerHeight - rect.height - 10);
    menu.style.left = Math.max(8, left) + 'px';
    menu.style.top = Math.max(8, top) + 'px';
  }

  function showContextMenu(x, y, tool) {
    const menu = $('#ctx-menu');
    if (!menu || !tool) return;
    state.ctxTool = tool;
    state.ctxCategory = null;
    const isWin = state.data && state.data.app && state.data.app.platform === 'win32';
    const running = isRunning(tool.id);
    const missing = tool.type !== 'url' && !tool.exists;
    const inRecent = state.filter === 'recent';
    const inFavorites = state.filter === 'favorites';
    const favLabel = tool.favorite ? '取消收藏' : '收藏';
    menu.innerHTML =
      '<button class="ctx-item" data-ctx="detail">' + icon('eye') + '打开详情</button>' +
      (running
        ? '<button class="ctx-item" data-ctx="stop">' + icon('stop') + '停止运行</button>'
        : '<button class="ctx-item" data-ctx="run">' + icon('play') + '运行</button>') +
      (isWin ? '<button class="ctx-item" data-ctx="admin">' + icon('shield') + '管理员运行</button>' : '') +
      '<div class="ctx-sep"></div>' +
      '<button class="ctx-item" data-ctx="edit">' + icon('edit') + '编辑工具</button>' +
      (missing ? '<button class="ctx-item" data-ctx="relocate">' + icon('locate') + '重新定位</button>' : '') +
      (inRecent ? '<button class="ctx-item" data-ctx="clear-recent">' + icon('clock') + '从最近启动移除</button>' : '') +
      '<button class="ctx-item" data-ctx="favorite">' + icon('star') + favLabel + '</button>' +
      '<button class="ctx-item" data-ctx="copy-path">' + icon('copy') + '复制路径</button>' +
      '<button class="ctx-item" data-ctx="reveal">' + icon('folder') + '打开所在目录</button>' +
      '<button class="ctx-item" data-ctx="cmd">' + icon('terminal') + '在此打开 CMD</button>' +
      '<button class="ctx-item" data-ctx="ps">' + icon('terminal') + '在此打开 PowerShell</button>' +
      '<div class="ctx-sep"></div>' +
      (!inRecent && !inFavorites
        ? '<button class="ctx-item danger" data-ctx="delete">' + icon('trash') + '删除工具</button>'
        : '');
    positionMenu(menu, x, y);
  }

  function showCategoryMenu(x, y, name) {
    const menu = $('#ctx-menu');
    if (!menu) return;
    state.ctxTool = null;
    state.ctxCategory = name;
    menu.innerHTML = '<button class="ctx-item" data-ctx="cat-rename">' + icon('edit') + '重命名分类</button>' +
      '<button class="ctx-item danger" data-ctx="cat-delete">' + icon('trash') + '删除分类</button>';
    positionMenu(menu, x, y);
  }

  async function handleContextAction(action) {
    const tool = state.ctxTool;
    const category = state.ctxCategory;
    hideContextMenu();
    if (!action) return;
    if (action === 'cat-rename') {
      const name = await promptDialog('重命名分类', '分类名称', category);
      if (name && name !== category) {
        try { await API.saveCategory({ name, old: category }); if (state.filter === 'category' && state.category === category) state.category = name; await loadState(); toast('分类已重命名', 'success'); } catch (e) { toast(e.message, 'error'); }
      }
      return;
    }
    if (action === 'cat-delete') {
      const ok = await confirmDialog('删除分类 “' + category + '”？该分类下的工具会变成未分类，工具本身不会删除。', '删除分类', true);
      if (!ok) return;
      try { await API.deleteCategory(category); if (state.filter === 'category' && state.category === category) { state.filter = 'all'; state.category = ''; } await loadState(); toast('分类已删除', 'success'); } catch (e) { toast(e.message, 'error'); }
      return;
    }
    if (!tool) return;
    if (action === 'detail') openDrawer(tool.id, 'overview');
    else if (action === 'relocate') relocateFlow(tool.id);
    else if (action === 'clear-recent') clearRecent(tool.id);
    else if (action === 'run') runTool(tool.id, { admin: !!tool.admin_required });
    else if (action === 'stop') stopTool(tool.id);
    else if (action === 'admin') runTool(tool.id, { admin: true });
    else if (action === 'edit') openToolModal(tool);
    else if (action === 'favorite') toggleFavorite(tool.id);
    else if (action === 'copy-path') copyText(tool.path_display || tool.url || '');
    else if (action === 'reveal') revealTool(tool.id);
    else if (action === 'cmd') openTerminal(tool.id, 'cmd');
    else if (action === 'ps') openTerminal(tool.id, 'powershell');
    else if (action === 'delete') deleteTool(tool.id);
  }

  /* ---------------- events ---------------- */
  function bindEvents() {
    $('#search').addEventListener('input', debounce((e) => {
      state.search = e.target.value;
      renderGrid();
    }, 90));

    $('#sort').addEventListener('change', (e) => {
      state.sort = e.target.value;
      renderGrid();
      savePrefs({ app: { sort: state.sort } });
    });

    $$('[data-view]').forEach((btn) => btn.addEventListener('click', () => {
      state.view = btn.dataset.view;
      updateViewButtons();
      renderGrid();
      savePrefs({ app: { view: state.view } });
    }));

    $('#btn-add').addEventListener('click', () => openToolModal(null));
    $('#btn-scan').addEventListener('click', openScanModal);
    $('#btn-theme').addEventListener('click', () => {
      // Unified theme cycle: follow-system -> light -> dark -> follow-system.
      // Every pick is remembered (persist) so it survives restarts, and
      // "system" live-syncs with Windows light/dark via the poller + the
      // matchMedia listener registered in watchSystemTheme().
      const order = ['system', 'light', 'dark'];
      const current = state.themeMode || 'system';
      const next = order[(order.indexOf(current) + 1) % order.length];
      applyTheme(next, true);
    });
    $('#btn-settings').addEventListener('click', openSettings);
    $('#btn-about').addEventListener('click', openAbout);
    $('#btn-menu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));
    const authNote = $('#auth-note');
    if (authNote) authNote.addEventListener('click', openAuthorization);

    $('#nav').addEventListener('click', (e) => {
      const item = e.target.closest('[data-nav]');
      if (!item) return;
      const nav = item.dataset.nav;
      if (nav === 'new-category') { createCategoryPrompt(); return; }
      if (nav === 'toggle-categories') {
        state.categoriesCollapsed = !state.categoriesCollapsed;
        try { localStorage.setItem('zhss-categories-collapsed', state.categoriesCollapsed ? '1' : '0'); } catch (e) {}
        renderNav();
        return;
      }
      $('#sidebar').classList.remove('open');
      if (nav === 'quick') { setPage('quick'); return; }
      if (nav === 'usage') { setPage('usage'); return; }
      state.page = 'tools';
      if (nav === 'category') {
        state.filter = 'category';
        state.category = item.dataset.category || '';
      } else {
        state.filter = nav;
        state.category = '';
      }
      state.search = '';
      const searchEl = $('#search');
      if (searchEl) searchEl.value = '';
      renderAll();
    });

    $('#nav').addEventListener('contextmenu', (e) => {
      const item = e.target.closest('[data-nav="category"]');
      if (!item) return;
      e.preventDefault();
      showCategoryMenu(e.clientX, e.clientY, item.dataset.category || '');
    });

    // Drag-to-reorder categories (replaces the old "分类排序" button).
    let dragCat = null;
    const clearDropMarks = () => {
      $$('#nav .nav-item').forEach((el) => el.classList.remove('drop-above', 'drop-below', 'dragging'));
    };
    $('#nav').addEventListener('dragstart', (e) => {
      const item = e.target.closest('[data-nav="category"][data-category]');
      if (!item) { e.preventDefault(); return; }
      dragCat = item.dataset.category;
      item.classList.add('dragging');
      e.dataTransfer.effectAllowed = 'move';
      try { e.dataTransfer.setData('text/plain', dragCat); } catch (err) {}
    });
    $('#nav').addEventListener('dragover', (e) => {
      if (!dragCat) return;
      const item = e.target.closest('[data-nav="category"][data-category]');
      if (!item || item.dataset.category === dragCat) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      const rect = item.getBoundingClientRect();
      const above = e.clientY < rect.top + rect.height / 2;
      $$('#nav .nav-item').forEach((el) => el.classList.remove('drop-above', 'drop-below'));
      item.classList.add(above ? 'drop-above' : 'drop-below');
    });
    $('#nav').addEventListener('drop', async (e) => {
      if (!dragCat) return;
      e.preventDefault();
      const item = e.target.closest('[data-nav="category"][data-category]');
      const target = item ? item.dataset.category : null;
      const cats = ((state.data && state.data.categories) || []).map((c) => c.name);
      const order = cats.filter((n) => n !== dragCat);
      if (target && target !== dragCat) {
        const rect = item.getBoundingClientRect();
        const above = e.clientY < rect.top + rect.height / 2;
        order.splice(above ? order.indexOf(target) : order.indexOf(target) + 1, 0, dragCat);
      } else {
        order.push(dragCat);
      }
      dragCat = null;
      clearDropMarks();
      try {
        await API.reorderCategories(order);
        await loadState();
        toast('分类顺序已保存', 'success', 1600);
      } catch (err) { toast(err.message, 'error'); }
    });
    $('#nav').addEventListener('dragend', () => {
      dragCat = null;
      clearDropMarks();
    });

    $('#grid').addEventListener('click', (e) => {
      const card = e.target.closest('.tool-card');
      if (!card) return;
      const act = e.target.closest('[data-act]');
      const id = card.dataset.id;
      if (act) {
        e.preventDefault();
        e.stopPropagation();
        const action = act.dataset.act;
        if (action === 'run') {
          const tool = toolById(id);
          runTool(id, { admin: !!(tool && tool.admin_required) });
        }
        else if (action === 'stop') stopTool(id);
        else if (action === 'tutorial') openDrawer(id, 'tutorial');
        else if (action === 'favorite') toggleFavorite(id);
        else if (action === 'menu') {
          const rect = act.getBoundingClientRect();
          showContextMenu(rect.right - 6, rect.bottom + 4, toolById(id));
        }
        return;
      }
      openDrawer(id, 'overview');
    });

    $('#grid').addEventListener('contextmenu', (e) => {
      const card = e.target.closest('.tool-card');
      if (!card) return;
      e.preventDefault();
      showContextMenu(e.clientX, e.clientY, toolById(card.dataset.id));
    });

    $('#empty').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-empty]');
      if (!btn) return;
      const action = btn.dataset.empty;
      if (action === 'add') openToolModal(null);
      else if (action === 'scan') openScanModal();
      else if (action === 'clear-search') { state.search = ''; $('#search').value = ''; renderGrid(); }
      else if (action === 'reload') loadState().catch(() => {});
    });

    $('#drawer-scrim').addEventListener('click', closeDrawer);
    // Belt-and-suspenders dismissal: some older Edge builds ignore the CSS
    // `inset` shorthand, the scrim then collapses to zero size and can never
    // receive the click — so a pointer outside the drawer body closes it too.
    document.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || !state.drawer.id) return;
      if (e.target.closest('#drawer')) return;
      closeDrawer();
    }, true);

    $('#drawer').addEventListener('pointerdown', (e) => {
      const handle = e.target.closest('[data-drawer-resize]');
      if (!handle || e.button !== 0) return;
      e.preventDefault();
      const drawer = $('#drawer');
      const startX = e.clientX;
      const startWidth = drawer.getBoundingClientRect().width;
      drawer.classList.add('resizing');
      document.body.classList.add('drawer-resizing');
      const onMove = (ev) => {
        const width = Math.max(340, Math.min(760, startWidth + (startX - ev.clientX)));
        state.drawerWidth = width;
        drawer.style.setProperty('--drawer-w', width + 'px');
      };
      const onUp = () => {
        drawer.classList.remove('resizing');
        document.body.classList.remove('drawer-resizing');
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        window.removeEventListener('pointercancel', onUp);
        try { localStorage.setItem('zhss-drawer-width', String(Math.round(state.drawerWidth))); } catch (err) {}
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
    });

    $('#drawer').addEventListener('click', async (e) => {
      const tab = e.target.closest('[data-tab]');
      if (tab) {
        state.drawer.tab = tab.dataset.tab;
        renderDrawer();
        return;
      }
      const act = e.target.closest('[data-act]');
      if (!act) return;
      e.preventDefault();
      const id = state.drawer.id;
      if (!id) return;
      const action = act.dataset.act;
      if (action === 'close') closeDrawer();
      else if (action === 'run') runTool(id);
      else if (action === 'stop') stopTool(id);
      else if (action === 'admin') runTool(id, { admin: true });
      else if (action === 'favorite') toggleFavorite(id);
      else if (action === 'edit') openToolModal(toolById(id));
      else if (action === 'more') {
        e.stopPropagation();
        const rect = act.getBoundingClientRect();
        showContextMenu(rect.right - 6, rect.bottom + 4, toolById(id));
      } else if (action === 'reveal') revealTool(id);
      else if (action === 'relocate') relocateFlow(id);
      else if (action === 'terminal') openTerminal(id, act.dataset.shell || 'cmd');
      else if (action === 'run-params') {
        const original = act.dataset.params || '';
        const edited = await promptDialog('带参运行', '可以修改参数后运行', original);
        if (edited !== null) runTool(id, { params_override: edited });
      }
      else if (action === 'save-snippet') {
        const tool = toolById(id);
        try {
          await API.saveSnippet({
            item: {
              title: act.dataset.label || '命令片段',
              command: act.dataset.command || '',
              note: act.dataset.note || '',
              category: '工具命令',
              tags: tool ? [tool.name] : [],
              source: 'tool'
            }
          });
          if (state.data) state.data.snippets_count = (state.data.snippets_count || 0) + 1;
          renderNav();
          toast('已收藏到命令片段', 'success');
        } catch (err) { toast(err.message, 'error'); }
      }
      else if (action === 'tutorial-edit') openTutorialEditor(id);
      else if (action === 'edit-commands') openCommandEditor(id);
      else if (action === 'import-readme') {
        const current = state.tutorials[id];
        if (current && current.content) {
          const ok = await confirmDialog('从 README 导入会覆盖当前指南正文（已有命令会尽量保留）。是否继续？', '覆盖指南正文', true);
          if (!ok) return;
        }
        try {
          const res = await API.importReadme(id, !!(current && current.content));
          state.tutorials[id] = res.tutorial;
          renderDrawer();
          renderGrid();
          toast('已导入 README' + (res.commands_found ? '，找到 ' + res.commands_found + ' 条命令' : ''), 'success');
        } catch (err) { toast(err.message, 'error'); }
      } else if (action === 'template') {
        try {
          const res = await API.tutorialTemplate(id);
          state.tutorials[id] = res.tutorial;
          state.drawer.tab = 'tutorial';
          renderDrawer();
          toast('已插入指南模板', 'success');
        } catch (err) { toast(err.message, 'error'); }
      }
    });

    $('#ctx-menu').addEventListener('click', (e) => {
      const item = e.target.closest('[data-ctx]');
      if (item) handleContextAction(item.dataset.ctx);
    });

    document.addEventListener('click', (e) => {
      const copyEl = e.target.closest('[data-copy]');
      if (copyEl) {
        e.preventDefault();
        e.stopPropagation();
        copyText(copyEl.dataset.copy || '');
        return;
      }
      const codeEl = e.target.closest('[data-code-index]');
      if (codeEl) {
        e.preventDefault();
        e.stopPropagation();
        const key = codeEl.dataset.mdKey;
        const index = Number(codeEl.dataset.codeIndex);
        const blocks = window.__mdBlocks[key] || [];
        copyText(blocks[index] || '');
        return;
      }
      if (!e.target.closest('#ctx-menu')) hideContextMenu();
    });

    document.addEventListener('keydown', (e) => {
      if (e.defaultPrevented) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); }
      else if (mod && e.key.toLowerCase() === 'n') { e.preventDefault(); openToolModal(null); }
      else if (mod && e.key.toLowerCase() === 'f') { e.preventDefault(); $('#search').focus(); }
      else if (e.key === 'Escape') {
        if (state.palette.open) {
          const overlay = $('#palette-overlay');
          if (overlay) overlay.remove();
          state.palette.open = false;
          return;
        }
        const modal = $('#modal-root .modal-overlay:last-child');
        if (modal) {
          if (!modal.__locked) closeModal(modal);
          return;
        }
        if (state.drawer.id) { closeDrawer(); return; }
        hideContextMenu();
      }
    });

    // The Edge app window still exposes Chromium's native context menu on
    // empty areas.  Suppress it so the toolbox feels like a desktop app; the
    // app's own card/category menus and input paste menus keep working.
    document.addEventListener('contextmenu', (e) => {
      const target = e.target;
      if (target && target.closest('input, textarea, [contenteditable="true"], .allow-native-menu')) return;
      e.preventDefault();
    });

    window.addEventListener('resize', hideContextMenu);
  }

  async function createCategoryPrompt() {
    const name = await promptDialog('新建分类', '分类名称', '');
    if (!name) return;
    try {
      await API.saveCategory({ name });
      await loadState();
      toast('已创建分类：' + name, 'success');
    } catch (e) { toast(e.message, 'error'); }
  }

  async function pollSystemTheme() {
    if (state.themeMode !== 'system') return;
    try {
      const result = await API.systemTheme();
      if (state.themeMode !== 'system') return;
      if (result.theme && result.theme !== document.documentElement.dataset.theme) {
        applyTheme('system', false, result.theme);
      }
    } catch (e) {
      /* local server may be restarting */
    }
  }

  /* ---------------- init ---------------- */
  function initStaticIcons() {
    $('#search-icon').innerHTML = icon('search');
    $('#add-icon').innerHTML = icon('plus');
    $('#scan-icon').innerHTML = icon('refresh');
    $('#btn-menu').innerHTML = icon('menu');
    $('#btn-settings').innerHTML = icon('settings') + '<span>设置</span>';
    $('#btn-about').innerHTML = icon('info') + '<span>关于</span>';
    const authNote = $('#auth-note');
    if (authNote && !authNote.querySelector('svg')) {
      authNote.insertAdjacentHTML('afterbegin', icon('shield'));
    }
    $$('[data-view]').forEach((b) => { b.innerHTML = icon(b.dataset.view === 'grid' ? 'grid' : 'list'); });
    updateThemeButton();
  }

  async function init() {
    // Native-window handshake: the backend only accepts a token that it gave
    // to the helper it just launched, so a blank WebView2 shell can be caught
    // and retried/fallback instead of leaving an unclosable white window.
    try {
      const wtoken = new URLSearchParams(location.search).get('wtoken');
      if (wtoken) API.windowReady(wtoken).catch(() => {});
    } catch (e) {}
    initStaticIcons();
    if (window.ZHSSQuick) {
      window.ZHSSQuick.init({
        esc,
        escAttr,
        icon,
        toast,
        copy: copyText,
        modal: openModal,
        closeModal,
        confirm: confirmDialog,
        api: API,
        state: () => state,
        setPage,
        openTool: (id) => openDrawer(id, 'overview'),
        saveTranslateTarget: (target) => savePrefs({ translate: { target } }),
        onSnippetsChanged: () => {
          if (state.data && window.ZHSSQuick) {
            state.data.snippets_count = window.ZHSSQuick.state.snippets.items.length;
            renderNav();
          }
        }
      });
    }
    try {
      const savedWidth = parseInt(localStorage.getItem('zhss-drawer-width') || '', 10);
      if (savedWidth) state.drawerWidth = Math.max(340, Math.min(760, savedWidth));
    } catch (e) {}
    bindEvents();
    try {
      const theme = localStorage.getItem('zhss-theme');
      if (theme === 'light' || theme === 'dark') applyTheme(theme, false);
    } catch (e) {}
    try {
      await loadState();
      // Title bar shows the edition (完整版 / 精简版) — the folder name of
      // this copy decides it server-side, and the Edge app window follows.
      document.title = (state.data.app.name || '智恒工具箱') + ' · ' + (state.data.app.name_en || 'ZHSS Toolbox');
      if (state.data.consent && state.data.consent.required) showConsent();
      else applyDeepLink();
    } catch (e) {
      /* loadState already renders the error state */
    }
    pollCloseIntent();
    pollSummon();
    watchSystemTheme();
    pollSystemTheme();
    // Adaptive polling: the toolbox is a long-lived local page; when the
    // window is hidden/minimized there is nothing to repaint, so drop the
    // process/theme poll frequency instead of burning cycles in background.
    let pollTick = 0;
    setInterval(() => {
      pollTick += 1;
      const hidden = document.hidden;
      if (state.data && (hidden ? pollTick % 10 === 0 : pollTick % 2 === 0)) {
        refreshProcesses(false);
      }
      if (!hidden || pollTick % 6 === 0) pollSystemTheme();
    }, 1500);
  }

  function applyDeepLink() {
    const hash = (location.hash || '').replace(/^#/, '');
    const hp = new URLSearchParams(hash);
    const sp = new URLSearchParams(location.search || '');
    const theme = hp.get('theme') || sp.get('theme');
    if (theme === 'light' || theme === 'dark') applyTheme(theme, false);
    const quick = hp.get('quick') || sp.get('quick');
    if (quick && ['codec', 'snippets', 'passwords', 'shell', 'files', 'translate'].includes(quick)) {
      setPage('quick', quick);
      return;
    }
    const usagePage = hp.get('usage') || sp.get('usage');
    if (usagePage === '1') { setPage('usage'); return; }
    const modal = hp.get('modal') || sp.get('modal');
    if (modal === 'add') { openToolModal(null); return; }
    if (modal === 'settings') { openSettings(); return; }
    if (modal === 'scan') { openScanModal(); return; }
    if (modal === 'about') { openAbout(); return; }
    const summon = hp.get('summon') || sp.get('summon');
    if (summon === '1') { setTimeout(() => openPalette(), 80); return; }
    const key = hp.get('tool') || sp.get('tool');
    if (!key) return;
    const tab = hp.get('tab') || sp.get('tab') || 'overview';
    const tool = allTools().find((t) => t.id === key) ||
      allTools().find((t) => String(t.name).toLowerCase() === key.toLowerCase());
    const validTab = tab === 'files' ? 'overview' : tab;
    if (tool) openDrawer(tool.id, ['overview', 'commands', 'tutorial'].includes(validTab) ? validTab : 'overview');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
