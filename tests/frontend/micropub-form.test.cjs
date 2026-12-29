const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {JSDOM} = require('jsdom');

const template = readFileSync(resolve(__dirname, '../../homepage/templates/micropub/form.html'), 'utf8');
const script = template.match(/<script>[\s\S]*?<\/script>/)[0];

// The form as Django renders it, with the script of the template. ``storage`` is what the tab still holds.
async function openForm(t, {type = 'article', content = '', submission = 'first', storage = {}, created = false} = {}) {
  const {window} = new JSDOM(`
    ${created ? '<div class="alert" data-post-created></div>' : ''}
    <div id="draft-restored" hidden></div>
    <form>
      <input type="hidden" name="csrfmiddlewaretoken" value="secret">
      <input type="hidden" name="submission" value="${submission}">
      <input type="radio" name="post_type" value="article" ${type === 'article' ? 'checked' : ''}>
      <input type="radio" name="post_type" value="note" ${type === 'note' ? 'checked' : ''}>
      <div id="title-field"><input id="id_name" name="name"></div>
      <textarea id="id_content" name="content">${content}</textarea>
    </form>
    ${script}
  `, {
    runScripts: 'dangerously',
    url: 'https://example.invalid/',
    beforeParse: ({sessionStorage}) => Object.entries(storage).forEach(([key, value]) => sessionStorage.setItem(key, value)),
  });
  t.after(() => window.close());
  await new Promise(resolve => window.document.addEventListener('DOMContentLoaded', resolve, {once: true}));
  return window;
}

function submit(window) {
  const {document, sessionStorage} = window;
  document.querySelector('form').dispatchEvent(new window.Event('submit', {cancelable: true}));
  return {...sessionStorage};
}

test('switching to a note excludes the title and switching back restores the draft', async (t) => {
  const window = await openForm(t);
  const {document, FormData} = window;

  const form = document.querySelector('form');
  const titleField = document.getElementById('title-field');
  const title = document.getElementById('id_name');
  const draft = '  A draft with café & 猫  ';
  title.value = draft;

  document.querySelector('[value="note"]').click();
  assert(titleField.classList.contains('d-none'));
  assert(title.disabled);
  assert(!new FormData(form).has('name'));

  document.querySelector('[value="article"]').click();
  assert(!titleField.classList.contains('d-none'));
  assert.equal(new FormData(form).get('name'), draft);
});

test('the input is still there after the login page took the place of the form', async t => {
  const first = await openForm(t);
  first.document.getElementById('id_name').value = 'A title';
  first.document.getElementById('id_content').value = 'A long text';
  const storage = submit(first);
  assert(!JSON.stringify(storage).includes('secret'));

  // After the login the form opens empty, as a note.
  const {document} = await openForm(t, {type: 'note', submission: 'second', storage});

  assert.equal(document.getElementById('id_content').value, 'A long text');
  assert.equal(document.getElementById('id_name').value, 'A title');
  // The server tells by it that it may already have published this text.
  assert.equal(document.querySelector('[name="submission"]').value, 'first');
  assert(document.querySelector('[value="article"]').checked);
  assert(!document.getElementById('title-field').classList.contains('d-none'));
  assert(!document.getElementById('draft-restored').hidden);
});

test('a created post ends the draft', async t => {
  const first = await openForm(t, {content: 'Published'});
  const {document, sessionStorage} = await openForm(t, {submission: 'second', storage: submit(first), created: true});

  assert.equal(document.querySelector('[name="submission"]').value, 'second');
  assert.equal(sessionStorage.length, 0);
  assert.equal(document.getElementById('id_content').value, '');
  assert(document.getElementById('draft-restored').hidden);
});

test('a refused form keeps what the server sent back', async t => {
  const first = await openForm(t, {content: 'Before'});
  const {document} = await openForm(t, {content: 'From the server', storage: submit(first)});

  assert.equal(document.getElementById('id_content').value, 'From the server');
  assert(document.getElementById('draft-restored').hidden);
});
