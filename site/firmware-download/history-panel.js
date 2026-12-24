/* Historical downloads are independent of the current release registry. */
(() => {
  const toggle = document.querySelector('#show-history');
  const panel = document.querySelector('#history-panel');
  const platform = document.querySelector('#history-platform');
  const board = document.querySelector('#history-board');
  const search = document.querySelector('#history-search');
  const list = document.querySelector('#history-list');
  const status = document.querySelector('#history-status');
  if (!toggle || !panel) return;
  let releases = null;
  let loading = false;
  const platforms = {ardupilot: 'ArduPilot', inav9: 'INAV 9', inav10: 'INAV 10'};
  const boards = {mini: 'Mini 1.1', 'mini-v2': 'Mini 1.2', 'mini-v2-vib': 'Mini 1.2 Vib', pro: 'Pro'};
  function element(tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function link(text, url) {
    const node = element('a', text);
    node.href = url;
    node.target = '_blank';
    node.rel = 'noreferrer';
    return node;
  }
  function render() {
    if (!releases) return;
    const query = search.value.trim().toLowerCase();
    const selected = releases.filter(row =>
      (platform.value === 'all' || row.platform === platform.value) &&
      (board.value === 'all' || row.board === board.value) &&
      (!query || row.tag.toLowerCase().includes(query)));
    list.replaceChildren();
    status.textContent = `Архив — ${selected.length} из ${releases.length} выпусков`;
    for (const row of selected) {
      const card = element('article');
      card.className = 'history-card';
      card.append(element('h3', `${platforms[row.platform]} · ${boards[row.board]}`));
      card.append(link(row.tag, row.release_url));
      card.append(element('p', new Date(row.published_at).toLocaleDateString('ru-RU')));
      card.append(element('h4', 'Что изменилось'));
      const changes = element('p', row.changes);
      changes.className = 'history-changes';
      card.append(changes);
      card.append(link(`Исходный коммит ${row.source_commit}`, row.source_url));
      const files = element('details');
      files.append(element('summary', `Файлы (${row.files.length})`));
      for (const file of row.files) {
        const item = element('div');
        item.className = 'history-file';
        item.append(link(file.name, file.url));
        item.append(element('span', `${file.size.toLocaleString('ru-RU')} байт`));
        item.append(element('code', `SHA-256 ${file.sha256}`));
        files.append(item);
      }
      card.append(files);
      list.append(card);
    }
  }
  async function show() {
    panel.hidden = !toggle.checked;
    if (!toggle.checked || releases || loading) return;
    loading = true;
    status.textContent = 'Загружаем архив…';
    try {
      const response = await fetch('history-index.json', {cache: 'no-store'});
      if (!response.ok) throw new Error('Архив временно недоступен');
      const data = await response.json();
      if (data.schema !== 1 || data.releases.length !== data.release_count) throw new Error('Некорректный архив');
      releases = data.releases.sort((a, b) => b.published_at.localeCompare(a.published_at));
      render();
    } catch (error) {
      status.textContent = `${error.message}. Выключите и включите «Показать архив» для повтора.`;
    } finally {
      loading = false;
    }
  }
  toggle.addEventListener('change', show);
  platform.addEventListener('change', render);
  board.addEventListener('change', render);
  search.addEventListener('input', render);
})();
