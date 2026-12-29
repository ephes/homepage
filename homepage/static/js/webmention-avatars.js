// Remote avatars disappear over time. Show the same placeholder as for a webmention without one.
(() => {
  const selector = 'img[data-avatar]';

  function showPlaceholder(image) {
    const placeholder = document.createElement('div');
    placeholder.className = `avatar-placeholder d-flex align-items-center justify-content-center ${image.className}`;
    placeholder.style.width = `${image.getAttribute('width')}px`;
    placeholder.style.height = `${image.getAttribute('height')}px`;
    placeholder.style.backgroundColor = '#e9ecef';
    const icon = document.createElement('i');
    icon.className = 'bi bi-person-fill';
    placeholder.append(icon);
    image.replaceWith(placeholder);
  }

  // The error event does not bubble, so listen while it is captured. This also covers posts loaded later.
  document.addEventListener('error', event => {
    if (event.target instanceof Element && event.target.matches(selector)) showPlaceholder(event.target);
  }, true);

  // Avatars that failed before this script ran.
  document.querySelectorAll(selector).forEach(image => {
    if (image.complete && image.naturalWidth === 0) showPlaceholder(image);
  });
})();
