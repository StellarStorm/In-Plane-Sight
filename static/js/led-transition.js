(function () {
  'use strict';

  // Animates the board from one flight to the next, LED by LED. The board
  // still draws everything itself: its canvases are hidden while the LEDs
  // they recorded (see InPlaneSightAirlines.drawLed) move on one laid over
  // them.
  const STYLES = {
    swarm: { seconds: 1.8, draw: drawSwarm },
    roll: { seconds: 1.5, draw: drawRoll },
    flip: { seconds: 1.8, draw: drawFlip }
  };
  // How far the LEDs of each part stray on the way, relative to the window.
  const SWARM_SPREAD = { logo: 0.07, summary: 0.07, telemetry: 0.015 };
  const LOGO_TILES = 6;
  const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';

  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const overlay = document.createElement('canvas');
  const context = overlay.getContext('2d');
  const sprites = new Map();
  let style = null;
  let canvases = [];
  let before = null;
  let animationFrame = null;

  function enable(name, boardCanvases) {
    style = STYLES[name] || null;
    if (!style) return;
    canvases = boardCanvases;
    canvases.forEach(function (canvas) {
      canvas.leds = [];
    });
    overlay.id = 'led-transition';
    overlay.setAttribute('aria-hidden', 'true');
    document.body.appendChild(overlay);
  }

  function partOf(canvas) {
    if (canvas.id === 'airline-logo') return 'logo';
    return canvas.classList.contains('flicker-telemetry')
      ? 'telemetry'
      : 'summary';
  }

  // The lit LEDs of each visible canvas, at their places in the window.
  function capture() {
    const layers = new Map();
    canvases.forEach(function (canvas) {
      const isText = canvas.classList.contains('led-text-canvas');
      // LedText places its own on whole pixels.
      if (!isText) canvas.style.left = canvas.style.top = '0';
      const box = canvas.getBoundingClientRect();
      const computed = getComputedStyle(canvas);
      if (!box.width || computed.visibility === 'hidden') return;
      // The generic plane is turned to its heading, about its center.
      const turn = new DOMMatrix(computed.transform);
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      // On whole pixels, so that the LEDs do not shift when the board's own
      // canvas takes over from the animation.
      const exactLeft = box.left + (box.width - width) / 2;
      const exactTop = box.top + (box.height - height) / 2;
      const left = Math.round(exactLeft);
      const top = Math.round(exactTop);
      if (!isText) {
        canvas.style.left = left - exactLeft + 'px';
        canvas.style.top = top - exactTop + 'px';
      }
      layers.set(canvas, {
        part: partOf(canvas),
        isText: isText,
        left: left,
        top: top,
        height: height,
        pitch: canvas.ledPitch,
        leds: canvas.leds.map(function (led) {
          const point = turn.transformPoint({
            x: led.x - width / 2,
            y: led.y - height / 2
          });
          return Object.assign({}, led, {
            x: left + width / 2 + point.x,
            y: top + height / 2 + point.y,
            column: left + led.column,
            hinge: top + led.hinge
          });
        })
      });
    });
    return layers;
  }

  // Keep showing the current flight while the board draws the next one.
  function hold() {
    cancel();
    if (!style || reducedMotion.matches || document.hidden) return;
    before = capture();
    const ratio = window.devicePixelRatio || 1;
    overlay.width = Math.ceil(window.innerWidth * ratio);
    overlay.height = Math.ceil(window.innerHeight * ratio);
    context.scale(ratio, ratio);
    sprites.clear();
    before.forEach(drawLayer);
    document.body.classList.add('led-transition-active');
  }

  // Animate to the flight the board has drawn since hold().
  function play() {
    if (!before || animationFrame) return;
    // The text is drawn in the next frame, just ahead of this.
    animationFrame = requestAnimationFrame(function (startedAt) {
      const change = compare(before, capture());
      animationFrame = requestAnimationFrame(function step(now) {
        const progress = (now - startedAt) / 1000 / style.seconds;
        if (progress >= 1) {
          cancel();
          return;
        }
        context.clearRect(0, 0, window.innerWidth, window.innerHeight);
        change.still.forEach(drawLayer);
        style.draw(change, progress);
        animationFrame = requestAnimationFrame(step);
      });
    });
  }

  function cancel() {
    cancelAnimationFrame(animationFrame);
    animationFrame = null;
    before = null;
    document.body.classList.remove('led-transition-active');
  }

  // Splits the layers into those that stay as they are, such as the ALT
  // label, and those that go, come or change.
  function compare(oldLayers, newLayers) {
    const change = { still: [], from: new Map(), to: new Map() };
    oldLayers.forEach(function (layer, canvas) {
      const next = newLayers.get(canvas);
      if (JSON.stringify(layer) === JSON.stringify(next)) {
        change.still.push(layer);
        newLayers.delete(canvas);
      } else {
        change.from.set(canvas, layer);
      }
    });
    change.to = newLayers;
    return change;
  }

  // Drawing a glow is slow, so each kind of LED is drawn once and copied. To
  // look just like the board's own, it is drawn at nearly its brightness, as
  // its glow shows through a dim LED, and at its place within a pixel.
  function spriteFor(led, alpha, offsetX, offsetY) {
    const key = [
      led.color, led.radius, led.glowColor, led.glow, alpha, offsetX, offsetY
    ].join();
    if (!sprites.has(key)) {
      const ratio = window.devicePixelRatio || 1;
      // Glows are not scaled, and fade out within 1.5 times their size.
      const half = Math.ceil(led.radius * ratio + led.glow * 1.5) + 1;
      const sprite = document.createElement('canvas');
      sprite.width = sprite.height = 2 * half;
      const pen = sprite.getContext('2d');
      pen.globalAlpha = alpha;
      pen.fillStyle = led.color;
      pen.shadowColor = led.glowColor;
      pen.shadowBlur = led.glow;
      pen.translate(half + offsetX, half + offsetY);
      pen.beginPath();
      pen.arc(0, 0, led.radius * ratio, 0, Math.PI * 2);
      pen.fill();
      sprites.set(key, sprite);
    }
    return sprites.get(key);
  }

  // Draws an LED at the given height, flattened by squash and dimmed by light.
  function drawLed(led, y, squash = 1, light = 1) {
    if (!led.alpha) return;
    const ratio = window.devicePixelRatio || 1;
    const pixelX = Math.round(led.x * ratio * 4) / 4;
    const pixelY = Math.round(y * ratio * 4) / 4;
    const offsetX = pixelX - Math.floor(pixelX);
    const offsetY = pixelY - Math.floor(pixelY);
    const alpha = Math.ceil(led.alpha * 16) / 16;
    const sprite = spriteFor(led, alpha, offsetX, offsetY);
    const half = sprite.width / 2;
    context.globalAlpha = led.alpha / alpha * light;
    context.drawImage(
      sprite,
      (pixelX - offsetX - half) / ratio,
      (pixelY - (offsetY + half) * squash) / ratio,
      sprite.width / ratio,
      sprite.height * squash / ratio
    );
  }

  function drawLayer(layer) {
    layer.leds.forEach(function (led) {
      drawLed(led, led.y);
    });
  }

  function samePlace(layer, other) {
    return layer && other && ['left', 'top', 'height'].every(function (side) {
      return Math.abs(layer[side] - other[side]) < 1;
    });
  }

  function clamp(value) {
    return Math.min(1, Math.max(0, value));
  }

  function ease(t) {
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(2 - 2 * t, 3) / 2;
  }

  // Each character rolls up and the next one follows it, starting from the
  // left. Where a line has moved, the old text leaves before the new text
  // arrives, as the two would overlap.
  function drawRoll(change, progress) {
    change.from.forEach(function (layer, canvas) {
      rollLayer(layer, change.to.get(canvas), false, progress);
    });
    change.to.forEach(function (layer, canvas) {
      rollLayer(layer, change.from.get(canvas), true, progress);
    });
  }

  function rollLayer(layer, other, arriving, progress) {
    const inPlace = samePlace(layer, other);
    layer.leds.forEach(function (led) {
      const delay = 0.4 * clamp(led.column / window.innerWidth);
      let t = clamp((progress - delay) / 0.6);
      if (!inPlace) t = clamp(arriving ? 2 * t - 1 : 2 * t);
      const distance = ((arriving ? 1 : 0) - ease(t)) * layer.height;
      // Whole LEDs at a time, as real ones cannot move.
      const y = led.y + Math.round(distance / layer.pitch) * layer.pitch;
      if (y > layer.top && y < layer.top + layer.height) drawLed(led, y);
    });
  }

  // Each letter is a card whose top half folds down over a hinge.
  function drawFlip(change, progress) {
    if (!change.turns) change.turns = planTurns(change);
    change.turns.forEach(function (turn) {
      const last = turn.faces.length - 1;
      const folds = Math.min(
        last,
        Math.max(0, (progress - turn.start) / turn.span)
      );
      const index = Math.floor(folds);
      const face = turn.faces[index];
      if (folds === 0 || index === last) {
        drawHalf(face, turn.hinge, true, 1, 1);
        drawHalf(face, turn.hinge, false, 1, 1);
        return;
      }
      const next = turn.faces[index + 1];
      const fold = Math.cos(Math.PI * Math.pow(folds - index, 1.4));
      const light = 0.45 + 0.55 * Math.abs(fold);
      drawHalf(next, turn.hinge, true, 1, 1);
      drawHalf(face, turn.hinge, false, 1, 1);
      // Past level, the back of the falling half shows: the next bottom half.
      const falling = fold > 0 ? face : next;
      drawHalf(falling, turn.hinge, fold > 0, Math.abs(fold), light);
    });
  }

  // Draws the LEDs above or below the hinge, squashed toward it.
  function drawHalf(leds, hinge, above, squash, light) {
    leds.forEach(function (led) {
      if (led.y < hinge !== above) return;
      const y = hinge + (led.y - hinge) * squash;
      drawLed(led, y, Math.max(squash, 0.12), light);
    });
  }

  // Where a line has moved, its old cards turn blank before the new ones
  // turn, as the two would overlap.
  function planTurns(change) {
    const turns = [];
    new Map([...change.from, ...change.to]).forEach(function (_, canvas) {
      const from = change.from.get(canvas);
      const to = change.to.get(canvas);
      const oldCards = cardsOf(from);
      const newCards = cardsOf(to);
      if (samePlace(from, to)) {
        new Map([...oldCards, ...newCards]).forEach(function (card, key) {
          turns.push(planTurn(oldCards.get(key), newCards.get(key), to, 0, 1));
        });
        return;
      }
      oldCards.forEach(function (card) {
        turns.push(planTurn(card, null, null, 0, 0.3));
      });
      newCards.forEach(function (card) {
        turns.push(planTurn(null, card, to, 0.3, 0.7));
      });
    });
    return turns;
  }

  // The letters of a line, the parts of the progress bar or the tiles of the
  // logo, by their place.
  function cardsOf(layer) {
    const cards = new Map();
    if (!layer) return cards;
    const size = layer.height / LOGO_TILES;
    layer.leds.forEach(function (led) {
      let x = led.column;
      let hinge = led.hinge;
      if (layer.part === 'logo') {
        x = layer.left + Math.floor((led.x - layer.left) / size) * size;
        hinge = layer.top +
          (Math.floor((led.y - layer.top) / size) + 0.5) * size;
      }
      const key = Math.round(x) + ',' + Math.round(hinge);
      if (!cards.has(key)) cards.set(key, { x: x, hinge: hinge, leds: [] });
      cards.get(key).leds.push(led);
    });
    return cards;
  }

  // The faces a card shows between two flights and when it turns them, in
  // the given part of the animation. Either card may be missing. Letters pass
  // others on the way to layer's, and stop later the further right they are.
  function planTurn(oldCard, newCard, layer, start, length) {
    const card = newCard || oldCard;
    const before = oldCard ? oldCard.leds : [];
    const after = newCard ? newCard.leds : [];
    const across = clamp(card.x / window.innerWidth);
    const chance = Math.random();
    const turn = { hinge: card.hinge, faces: [before], start: 0, span: 1 };
    if (JSON.stringify(before) === JSON.stringify(after)) return turn;
    if (layer && layer.isText) {
      const passing = Math.round(2 + across * 9 + chance * 3);
      for (let i = 0; i < passing; i++) {
        turn.faces.push(randomLetter(card, layer.pitch));
      }
      turn.start = start + length * 0.06 * chance;
      turn.span = length * 0.058;
    } else {
      turn.start = start + length * (0.55 * across + 0.12 * chance);
      turn.span = length * 0.3;
    }
    turn.faces.push(after);
    return turn;
  }

  // In the color and size of the card's own LEDs.
  function randomLetter(card, pitch) {
    const letter = LETTERS[Math.floor(Math.random() * LETTERS.length)];
    const leds = [];
    LedText.glyphFor(letter).slice(1).forEach(function (row, y) {
      [...row].forEach(function (lit, x) {
        if (lit !== '1') return;
        leds.push(Object.assign({}, card.leds[0], {
          x: card.x + (x + 0.5) * pitch,
          y: card.hinge + (y - LedText.HINGE_ROW + 0.5) * pitch
        }));
      });
    });
    return leds;
  }

  // The LEDs break apart, fly over and settle into the next flight.
  function drawSwarm(change, progress) {
    if (!change.pairs) change.pairs = pairLeds(change);
    change.pairs.forEach(function (pair) {
      const t = ease(clamp((progress - pair.delay) / 0.7));
      if (t === 0 || t === 1) {
        const led = t ? pair.to : pair.from;
        drawLed(led, led.y);
        return;
      }
      const stray = Math.sin(t * Math.PI);
      const x = between(pair.from.x, pair.to.x, t) + stray * pair.strayX;
      const y = between(pair.from.y, pair.to.y, t) + stray * pair.strayY;
      // LEDs glow at either end but not on the way, as their colors change.
      const glow = clamp(5 * Math.abs(t - 0.5) - 1.5);
      if (glow) {
        const led = t < 0.5 ? pair.from : pair.to;
        drawLed(Object.assign({}, led, { x: x }), y, 1, glow);
      }
      context.globalAlpha = (1 - glow * glow) *
        between(pair.from.alpha, pair.to.alpha, t);
      context.fillStyle = 'rgb(' + pair.fromColor.map(function (value, i) {
        return Math.round(between(value, pair.toColor[i], t));
      }) + ')';
      context.beginPath();
      context.arc(
        x,
        y,
        between(pair.from.radius, pair.to.radius, t),
        0,
        Math.PI * 2
      );
      context.fill();
    });
  }

  function between(start, end, t) {
    return start + (end - start) * t;
  }

  // Which old LED becomes which new one, at random within each part of the
  // board. Some split or merge, as the two flights rarely light as many.
  function pairLeds(change) {
    const pairs = [];
    Object.entries(SWARM_SPREAD).forEach(function ([part, spread]) {
      const from = shuffledLeds(change.from, part);
      const to = shuffledLeds(change.to, part);
      const count = Math.max(from.length, to.length);
      const reach = 2 * spread * window.innerWidth;
      for (let i = 0; i < count; i++) {
        const start = from[Math.floor(i * from.length / count)];
        const end = to[Math.floor(i * to.length / count)];
        // With nothing on one side, such as no logo, LEDs fade instead.
        const first = start || Object.assign({}, end, { alpha: 0 });
        const last = end || Object.assign({}, start, { alpha: 0 });
        pairs.push({
          from: first,
          to: last,
          fromColor: rgb(first.color),
          toColor: rgb(last.color),
          delay: 0.3 * Math.random(),
          strayX: reach * (Math.random() - 0.5),
          strayY: reach * (Math.random() - 0.5)
        });
      }
    });
    return pairs;
  }

  function shuffledLeds(layers, part) {
    const leds = [];
    layers.forEach(function (layer) {
      if (layer.part === part) leds.push(...layer.leds);
    });
    for (let i = leds.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [leds[i], leds[j]] = [leds[j], leds[i]];
    }
    return leds;
  }

  // A canvas reports its fill color as #rrggbb.
  function rgb(color) {
    return [1, 3, 5].map(function (i) {
      return parseInt(color.slice(i, i + 2), 16);
    });
  }

  window.LedTransition = {
    cancel: cancel,
    enable: enable,
    hold: hold,
    play: play
  };
}());
