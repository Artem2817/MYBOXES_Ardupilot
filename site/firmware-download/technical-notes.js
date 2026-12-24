/* Developer Pages annotations are separate from immutable firmware metadata. */
const technicalNotes = (() => {
  let entries = {};
  async function load(request = fetch) {
    const response = await request('technical-notes.json', {cache: 'no-store'});
    if (!response.ok) throw new Error('Описания изменений временно недоступны');
    const data = await response.json();
    if (data.schema !== 1 || !data.entries) throw new Error('Некорректные описания изменений');
    entries = data.entries;
  }
  function summary(release) {
    const entry = entries[release.id];
    return entry && entry.content_sha256 === release.content_sha256 &&
      entry.source_commit === release.source_commit && typeof entry.text === 'string'
      ? entry.text.trim() : '';
  }
  return {load, summary};
})();
if (typeof module !== 'undefined') module.exports = technicalNotes;
