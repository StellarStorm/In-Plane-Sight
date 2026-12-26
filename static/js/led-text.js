(function () {
  'use strict';

  // How much dimmer the weakest LED is than the brightest (0.18 = 18%).
  const BRIGHTNESS_VARIATION = 0.18;
  const GLYPH_COLUMNS = 5;
  const CAP_ROWS = 7;
  const MIN_PITCH_PX = 3;
  // Letters fold above this row, as a hinge across the middle one would cut
  // its LEDs in half.
  const HINGE_ROW = 4;

  // Each glyph is [rows above the cap height, ...rows top to bottom];
  // rows past the seventh hang below the baseline. Accented capitals and
  // symbols come from led-glyphs.js.
  const GLYPHS = Object.assign({
    ' ': [0, '00000', '00000', '00000', '00000', '00000', '00000', '00000'],
    '-': [0, '00000', '00000', '00000', '11111', '00000', '00000', '00000'],
    '.': [0, '00000', '00000', '00000', '00000', '00000', '00100', '00100'],
    ',': [0, '00000', '00000', '00000', '00000', '00100', '00100', '01000'],
    ':': [0, '00000', '00100', '00100', '00000', '00100', '00100', '00000'],
    '+': [0, '00000', '00100', '00100', '11111', '00100', '00100', '00000'],
    '/': [0, '00001', '00010', '00100', '01000', '10000', '00000', '00000'],
    '>': [0, '10000', '01000', '00100', '00010', '00100', '01000', '10000'],
    0: [0, '01110', '10001', '10011', '10101', '11001', '10001', '01110'],
    1: [0, '00100', '01100', '00100', '00100', '00100', '00100', '01110'],
    2: [0, '01110', '10001', '00001', '00010', '00100', '01000', '11111'],
    3: [0, '11110', '00001', '00001', '01110', '00001', '00001', '11110'],
    4: [0, '00010', '00110', '01010', '10010', '11111', '00010', '00010'],
    5: [0, '11111', '10000', '10000', '11110', '00001', '00001', '11110'],
    6: [0, '01110', '10000', '10000', '11110', '10001', '10001', '01110'],
    7: [0, '11111', '00001', '00010', '00100', '01000', '01000', '01000'],
    8: [0, '01110', '10001', '10001', '01110', '10001', '10001', '01110'],
    9: [0, '01110', '10001', '10001', '01111', '00001', '00001', '01110'],
    A: [0, '01110', '10001', '10001', '11111', '10001', '10001', '10001'],
    B: [0, '11110', '10001', '10001', '11110', '10001', '10001', '11110'],
    C: [0, '01111', '10000', '10000', '10000', '10000', '10000', '01111'],
    D: [0, '11110', '10001', '10001', '10001', '10001', '10001', '11110'],
    E: [0, '11111', '10000', '10000', '11110', '10000', '10000', '11111'],
    F: [0, '11111', '10000', '10000', '11110', '10000', '10000', '10000'],
    G: [0, '01111', '10000', '10000', '10111', '10001', '10001', '01111'],
    H: [0, '10001', '10001', '10001', '11111', '10001', '10001', '10001'],
    I: [0, '11111', '00100', '00100', '00100', '00100', '00100', '11111'],
    J: [0, '00111', '00010', '00010', '00010', '10010', '10010', '01100'],
    K: [0, '10001', '10010', '10100', '11000', '10100', '10010', '10001'],
    L: [0, '10000', '10000', '10000', '10000', '10000', '10000', '11111'],
    M: [0, '10001', '11011', '10101', '10101', '10001', '10001', '10001'],
    N: [0, '10001', '11001', '10101', '10011', '10001', '10001', '10001'],
    O: [0, '01110', '10001', '10001', '10001', '10001', '10001', '01110'],
    P: [0, '11110', '10001', '10001', '11110', '10000', '10000', '10000'],
    Q: [0, '01110', '10001', '10001', '10001', '10101', '10010', '01101'],
    R: [0, '11110', '10001', '10001', '11110', '10100', '10010', '10001'],
    S: [0, '01111', '10000', '10000', '01110', '00001', '00001', '11110'],
    T: [0, '11111', '00100', '00100', '00100', '00100', '00100', '00100'],
    U: [0, '10001', '10001', '10001', '10001', '10001', '10001', '01110'],
    V: [0, '10001', '10001', '10001', '10001', '10001', '01010', '00100'],
    W: [0, '10001', '10001', '10001', '10101', '10101', '10101', '01010'],
    X: [0, '10001', '10001', '01010', '00100', '01010', '10001', '10001'],
    Y: [0, '10001', '10001', '01010', '00100', '00100', '00100', '00100'],
    Z: [0, '11111', '00001', '00010', '00100', '01000', '10000', '11111'],
  }, LED_EXTRA_GLYPHS);

  const texts = [];
  let bold = false;
  let renderPending = false;

  function setBold(value) {
    bold = value;
  }

  // Draws an element's text as LEDs on a canvas laid over it, so the browser
  // still does the layout. scale is the height of a capital relative to the
  // font size, radius the size of an LED relative to the gap between them,
  // and flicker the CSS class of the group it flickers with.
  function add(element, style) {
    const canvas = document.createElement('canvas');
    canvas.className = 'led-text-canvas';
    canvas.setAttribute('aria-hidden', 'true');
    document.body.appendChild(canvas);
    element.classList.add(style.flicker);
    canvas.classList.add(style.flicker);
    texts.push({ id: texts.length, element: element, canvas: canvas, style: style });
  }

  function scheduleRender() {
    if (renderPending) return;
    renderPending = true;
    requestAnimationFrame(function () {
      renderPending = false;
      texts.forEach(render);
    });
  }

  function glyphFor(character) {
    return GLYPHS[character] || GLYPHS[' '];
  }

  // Where the browser put each character, so text it wrapped onto several
  // lines is drawn the same way. Spaces draw nothing.
  function layoutCharacters(element, box) {
    const node = element.firstChild;
    const range = document.createRange();
    const cells = [];
    let line = 0;
    let lineTop = null;
    if (!node || node.nodeType !== Node.TEXT_NODE) return cells;
    for (let i = 0; i < node.length; i++) {
      if (/\s/.test(node.data[i])) continue;
      range.setStart(node, i);
      range.setEnd(node, i + 1);
      const rect = range.getBoundingClientRect();
      if (lineTop === null) {
        lineTop = rect.top;
      } else if (rect.top > lineTop + rect.height / 2) {
        line += 1;
        lineTop = rect.top;
      }
      cells.push({ index: i, line: line, x: rect.left - box.left });
    }
    return cells;
  }

  // The distance between LEDs, narrowed if needed to keep letters apart.
  function ledPitch(text, computed, scale) {
    const pitch = Math.max(
      MIN_PITCH_PX,
      (parseFloat(computed.fontSize) * scale) / CAP_ROWS
    );
    const context = document.createElement('canvas').getContext('2d');
    context.font = computed.font;
    const spacing = parseFloat(computed.letterSpacing) || 0;
    const width = context.measureText(text).width +
      Math.max(0, text.length - 1) * spacing;
    const advance = text.length ? width / text.length : 0;
    return advance ? Math.min(pitch, advance / (GLYPH_COLUMNS + 1)) : pitch;
  }

  function render(item) {
    const { element, canvas, style } = item;
    const computed = getComputedStyle(element);
    const box = element.getBoundingClientRect();
    if (
      computed.display === 'none' ||
      computed.visibility === 'hidden' ||
      box.width <= 0 ||
      box.height <= 0
    ) {
      canvas.style.display = 'none';
      return;
    }

    const text = element.textContent.toUpperCase();
    const pitch = ledPitch(text, computed, style.scale);
    const cells = layoutCharacters(element, box);
    const lines = cells.length ? cells[cells.length - 1].line + 1 : 1;
    const lineHeight = box.height / lines;
    let rowsAbove = 0;
    let rowsBelow = 0;
    for (let i = 0; i < text.length; i++) {
      const glyph = glyphFor(text[i]);
      rowsAbove = Math.max(rowsAbove, glyph[0]);
      rowsBelow = Math.max(rowsBelow, glyph.length - 1 - glyph[0] - CAP_ROWS);
    }

    // The cap rows stay centered on each line; accents and descenders (and
    // the minimum pitch on small text) may spill past it, so the canvas
    // grows to fit them, with 2px for the glow.
    const capTop = (lineHeight - CAP_ROWS * pitch) / 2;
    const lastCapTop = capTop + (lines - 1) * lineHeight;
    const canvasTop = Math.min(0, capTop - rowsAbove * pitch - 2);
    const height = Math.max(
      box.height,
      lastCapTop + (CAP_ROWS + rowsBelow) * pitch + 2
    ) - canvasTop;
    canvas.style.display = 'block';
    // Whole pixels, as browsers resize a canvas that starts or ends between
    // two.
    canvas.style.left = Math.round(box.left) + 'px';
    canvas.style.top = Math.round(box.top + canvasTop) + 'px';
    canvas.style.width = Math.ceil(box.width) + 'px';
    canvas.style.height = Math.ceil(height) + 'px';

    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.ceil(Math.ceil(box.width) * ratio));
    canvas.height = Math.max(1, Math.ceil(Math.ceil(height) * ratio));
    const context = canvas.getContext('2d');
    context.scale(ratio, ratio);
    context.fillStyle = 'rgb(' + style.color + ')';
    context.shadowColor = 'rgba(' + style.color + ',.26)';
    context.shadowBlur = style.glow;

    // Small text keeps a 1.25px minimum, but dots never exceed 0.36 of the
    // pitch, so tightly packed text still reads as separate LEDs.
    const radius = Math.max(
      Math.min(1.25, pitch * 0.36),
      pitch * style.radius * (bold ? 1.75 : 1)
    );
    InPlaneSightAirlines.startLeds(canvas, pitch);
    cells.forEach(function (cell) {
      const [above, ...rows] = glyphFor(text[cell.index]);
      const top = capTop - canvasTop + cell.line * lineHeight;
      rows.forEach(function (row, rowIndex) {
        const y = rowIndex - above;
        for (let x = 0; x < GLYPH_COLUMNS; x++) {
          if (row[x] !== '1') continue;
          context.globalAlpha = style.opacity * InPlaneSightAirlines.ledBrightness(
            item.id,
            cell.index * (GLYPH_COLUMNS + 1) + x,
            y,
            BRIGHTNESS_VARIATION
          );
          InPlaneSightAirlines.drawLed(
            context,
            cell.x + x * pitch + pitch / 2,
            top + y * pitch + pitch / 2,
            radius,
            cell.x,
            top + HINGE_ROW * pitch
          );
        }
      });
    });
  }

  window.LedText = {
    BRIGHTNESS_VARIATION: BRIGHTNESS_VARIATION,
    HINGE_ROW: HINGE_ROW,
    add: add,
    glyphFor: glyphFor,
    scheduleRender: scheduleRender,
    setBold: setBold
  };
}());
