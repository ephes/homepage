// Höhenlinien im Kopf der Blogliste (#heroCanvas).
(function() {
  var canvas = document.getElementById('heroCanvas');
  if (!canvas || canvas.dataset.heroInit) return;
  canvas.dataset.heroInit = '1';
  var ctx = canvas.getContext('2d');

  function resize() {
    var hero = canvas.parentElement;
    var dpr = window.devicePixelRatio || 1;
    canvas.width = hero.offsetWidth * dpr;
    canvas.height = hero.offsetHeight * dpr;
    canvas.style.width = hero.offsetWidth + 'px';
    canvas.style.height = hero.offsetHeight + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function getW() {
    return canvas.parentElement.offsetWidth;
  }

  function getH() {
    return canvas.parentElement.offsetHeight;
  }

  // Farben kommen aus dem Stylesheet: Linienfarbe als `color` des Canvas
  // (--site-topo-line), der Grund ist der Hintergrund des Heros (--cast-bg-alt).
  function lineColor() {
    return getComputedStyle(canvas).color;
  }

  function noise(x, y, seed) {
    var s = seed || 0;
    return (
      Math.sin(x * 0.012 + y * 0.009 + s) * 0.45 +
      Math.sin(x * 0.008 - y * 0.014 + s + 1.7) * 0.35 +
      Math.sin(x * 0.019 + y * 0.005 + s + 3.1) * 0.25 +
      Math.cos(x * 0.01 + y * 0.012 + s + 0.5) * 0.3 +
      Math.sin(x * 0.005 + y * 0.02 + s + 4.7) * 0.15
    );
  }

  function drawTopo() {
    resize();
    var w = getW();
    var h = getH();
    ctx.clearRect(0, 0, w, h);
    ctx.strokeStyle = lineColor();

    var levels = 22;
    var step = 2.4 / levels;
    var gridSize = 5;

    // Rauschwerte einmal pro Gitterpunkt berechnen statt für jede Höhenstufe neu:
    // gleiche Linien, aber rund 90-mal weniger Rechenarbeit beim Laden der Seite.
    var cols = Math.ceil(w / gridSize) + 1;
    var rows = Math.ceil(h / gridSize) + 1;
    var values = new Float64Array(cols * rows);
    for (var i = 0; i < cols; i++) {
      for (var j = 0; j < rows; j++) {
        values[i * rows + j] = noise(i * gridSize, j * gridSize);
      }
    }

    var edges = new Float64Array(8);
    for (var level = 0; level < levels; level++) {
      var threshold = -1.2 + level * step;
      var alpha = level % 3 === 0 ? 0.14 : (level % 3 === 1 ? 0.08 : 0.05);
      ctx.globalAlpha = alpha;
      ctx.lineWidth = level % 3 === 0 ? 1.4 : 0.9;
      ctx.beginPath();

      for (var ci = 0; ci < cols - 1; ci++) {
        var gx = ci * gridSize;
        for (var cj = 0; cj < rows - 1; cj++) {
          var gy = cj * gridSize;
          var v00 = values[ci * rows + cj];
          var v10 = values[(ci + 1) * rows + cj];
          var v01 = values[ci * rows + cj + 1];
          var v11 = values[(ci + 1) * rows + cj + 1];
          var n = 0;

          if ((v00 - threshold) * (v10 - threshold) < 0) {
            edges[n++] = gx + (threshold - v00) / (v10 - v00) * gridSize;
            edges[n++] = gy;
          }
          if ((v01 - threshold) * (v11 - threshold) < 0) {
            edges[n++] = gx + (threshold - v01) / (v11 - v01) * gridSize;
            edges[n++] = gy + gridSize;
          }
          if ((v00 - threshold) * (v01 - threshold) < 0) {
            edges[n++] = gx;
            edges[n++] = gy + (threshold - v00) / (v01 - v00) * gridSize;
          }
          if ((v10 - threshold) * (v11 - threshold) < 0) {
            edges[n++] = gx + gridSize;
            edges[n++] = gy + (threshold - v10) / (v11 - v10) * gridSize;
          }

          if (n >= 4) {
            ctx.moveTo(edges[0], edges[1]);
            ctx.lineTo(edges[2], edges[3]);
            if (n === 8) {
              ctx.moveTo(edges[4], edges[5]);
              ctx.lineTo(edges[6], edges[7]);
            }
          }
        }
      }
      ctx.stroke();
    }
  }

  var rafId = 0;
  function scheduleRedraw() {
    cancelAnimationFrame(rafId);
    rafId = requestAnimationFrame(drawTopo);
  }

  drawTopo();
  window.addEventListener('resize', scheduleRedraw);
  new MutationObserver(scheduleRedraw)
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-bs-theme'] });
})();
