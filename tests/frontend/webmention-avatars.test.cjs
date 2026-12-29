const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {JSDOM} = require('jsdom');

const script = readFileSync(resolve(__dirname, '../../homepage/static/js/webmention-avatars.js'), 'utf8');
const avatar = id => `<img id="${id}" data-avatar src="https://example.invalid/${id}.jpg" class="rounded-circle me-3" width="48" height="48">`;

function page(t, html) {
  const {window} = new JSDOM(`<body>${html}</body>`, {runScripts: 'outside-only'});
  t.after(() => window.close());
  return window;
}

function state(window, id, complete, naturalWidth) {
  Object.defineProperties(window.document.getElementById(id), {complete: {value: complete}, naturalWidth: {value: naturalWidth}});
}

test('an avatar that fails to load becomes the placeholder', t => {
  const window = page(t, avatar('a') + avatar('b') + '<img id="other" src="x.jpg">');
  const {document} = window;
  window.eval(script);

  document.getElementById('a').dispatchEvent(new window.Event('error'));
  document.getElementById('other').dispatchEvent(new window.Event('error'));

  const placeholder = document.querySelector('.avatar-placeholder');
  assert.equal(document.getElementById('a'), null);
  assert(placeholder.classList.contains('rounded-circle') && placeholder.classList.contains('me-3'));
  assert.deepEqual([placeholder.style.width, placeholder.style.height], ['48px', '48px']);
  assert(document.getElementById('b'));
  assert(document.getElementById('other'));
});

test('avatars that failed before the script ran are replaced, waiting ones stay', t => {
  const window = page(t, avatar('broken') + avatar('waiting') + avatar('loaded'));
  state(window, 'broken', true, 0);
  state(window, 'waiting', false, 0);
  state(window, 'loaded', true, 96);

  window.eval(script);

  assert.equal(window.document.getElementById('broken'), null);
  assert(window.document.getElementById('waiting'));
  assert(window.document.getElementById('loaded'));
});

test('avatars of a post loaded later are covered too', t => {
  const window = page(t, '<main></main>');
  window.eval(script);
  window.document.querySelector('main').innerHTML = avatar('late');

  window.document.getElementById('late').dispatchEvent(new window.Event('error'));

  assert(window.document.querySelector('.avatar-placeholder'));
});
