/* Local API client (same-origin; the server validates the Host header). */
(function () {
  async function request(path, options) {
    options = options || {};
    const opts = {
      method: options.method || 'GET',
      credentials: 'same-origin',
      headers: {}
    };
    if (options.body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(options.body);
    }
    let res;
    try {
      res = await fetch(path, opts);
    } catch (err) {
      throw new Error('无法连接本地服务，请确认工具箱窗口仍在运行');
    }
    let data = {};
    try { data = await res.json(); } catch (err) { data = {}; }
    if (!res.ok || (data.ok === false && !data.cancelled)) {
      const err = new Error(data.error || ('请求失败（' + res.status + '）'));
      err.status = res.status;
      throw err;
    }
    return data;
  }

  const API = {
    request,
    state: () => request('/api/state'),
    processes: () => request('/api/processes'),
    saveTool: (body) => request('/api/tools', { method: 'POST', body }),
    deleteTool: (id) => request('/api/tools/' + encodeURIComponent(id), { method: 'DELETE' }),
    runTool: (id, body) => request('/api/tools/' + encodeURIComponent(id) + '/run', { method: 'POST', body: body || {} }),
    stopTool: (id) => request('/api/tools/' + encodeURIComponent(id) + '/stop', { method: 'POST', body: {} }),
    relocateTool: (id, path) => request('/api/tools/' + encodeURIComponent(id) + '/relocate', { method: 'POST', body: { path } }),
    clearRecent: (id) => request('/api/tools/' + encodeURIComponent(id) + '/clear-recent', { method: 'POST', body: {} }),
    favoriteTool: (id) => request('/api/tools/' + encodeURIComponent(id) + '/favorite', { method: 'POST', body: {} }),
    duplicateTool: (id) => request('/api/tools/' + encodeURIComponent(id) + '/duplicate', { method: 'POST', body: {} }),
    revealTool: (id) => request('/api/tools/' + encodeURIComponent(id) + '/reveal', { method: 'POST', body: {} }),
    terminalTool: (id, shell) => request('/api/tools/' + encodeURIComponent(id) + '/terminal', { method: 'POST', body: { shell } }),
    scan: (path) => request('/api/scan', { method: 'POST', body: { path } }),
    importTools: (body) => request('/api/import', { method: 'POST', body }),
    saveCategory: (body) => request('/api/categories', { method: 'POST', body }),
    reorderCategories: (order) => request('/api/categories/reorder', { method: 'POST', body: { order } }),
    deleteCategory: (name) => request('/api/categories/' + encodeURIComponent(name), { method: 'DELETE' }),
    saveSettings: (body) => request('/api/settings', { method: 'POST', body }),
    checkRuntime: () => request('/api/runtime/check', { method: 'POST', body: {} }),
    migrateStart: () => request('/api/migrate/start', { method: 'POST', body: {} }),
    migrateStatus: () => request('/api/migrate/status'),
    migrateReveal: () => request('/api/migrate/reveal', { method: 'POST', body: {} }),
    resetPreview: () => request('/api/reset/preview'),
    resetApply: () => request('/api/reset', { method: 'POST', body: { confirm: true } }),
    saveBaseline: () => request('/api/baseline', { method: 'POST', body: {} }),
    windowChrome: () => request('/api/window/chrome'),
    windowAction: (action) => request('/api/window/action', { method: 'POST', body: { action } }),
    syncTheme: (theme) => request('/api/theme/sync', { method: 'POST', body: { theme } }),
    systemTheme: () => request('/api/system-theme'),
    dialogFile: (body) => request('/api/dialog/file', { method: 'POST', body: body || {} }),
    dialogFolder: (body) => request('/api/dialog/folder', { method: 'POST', body: body || {} }),
    dialogSave: (body) => request('/api/dialog/save', { method: 'POST', body: body || {} }),
    exportConfig: (body) => request('/api/export', { method: 'POST', body: body || {} }),
    importConfig: () => request('/api/import-config', { method: 'POST', body: {} }),
    logs: (lines) => request('/api/logs?lines=' + encodeURIComponent(lines || 200)),
    openLog: () => request('/api/open-log', { method: 'POST', body: {} }),
    quit: () => request('/api/quit', { method: 'POST', body: {} }),
    restart: () => request('/api/restart', { method: 'POST', body: {} }),
    closeIntent: () => request('/api/close-intent'),
    getTutorial: (id) => request('/api/tutorials/' + encodeURIComponent(id)),
    saveTutorial: (id, body) => request('/api/tutorials/' + encodeURIComponent(id), { method: 'POST', body }),
    importReadme: (id, overwrite) => request('/api/tutorials/' + encodeURIComponent(id) + '/import-readme', { method: 'POST', body: { overwrite: !!overwrite } }),
    tutorialTemplate: (id) => request('/api/tutorials/' + encodeURIComponent(id) + '/template', { method: 'POST', body: {} })
  };

  window.API = API;
})();
