(function () {
  'use strict';

  var requests = new Map();

  // Icons for the services in military_branch. Going by the callsign would
  // miss most of these flights, which send none or one without a designator.
  var BRANCH_ICONS = {
    'US Air Force': 'RCH',
    'US Army': 'PAT',
    'US Coast Guard': 'USCG',
    'US Marine Corps': 'USMC',
    'US Navy': 'CNV'
  };

  function getCode(callsign) {
    if (!callsign || callsign.length < 3) {
      return null;
    }
    return callsign.slice(0, 3).toUpperCase();
  }

  function isHelicopter(category) {
    return String(category || '').trim().toUpperCase() === 'A7';
  }

  // Fetches each URL once, however many aircraft need it. A failure is not
  // remembered, so the next call tries again.
  function fetchOnce(url) {
    if (!requests.has(url)) {
      requests.set(url, InPlaneSight.fetchJson(url).catch(function (error) {
        requests.delete(url);
        throw error;
      }));
    }
    return requests.get(url);
  }

  function fetchIcon(code) {
    return fetchOnce('/static/airline-icons/' + code + '.json');
  }

  // The icon for a code, or null if there is none or it could not be loaded.
  // artworkCode names whose logo it is, which differs from code for an
  // airline that borrows another's logo by alias.
  async function load(code) {
    if (!code) {
      return null;
    }

    code = code.toUpperCase();
    try {
      var codes = await fetchOnce('/airline-icons');
      if (!codes.includes(code)) {
        return null;
      }
      var icon = await fetchIcon(code);
      var artworkCode = icon.alias || code;
      var artwork = icon.alias ? await fetchIcon(icon.alias) : icon;
      return Object.assign({}, artwork, {
        code: icon.code,
        label: icon.label,
        artworkCode: artworkCode
      });
    } catch (error) {
      return null;
    }
  }

  // majorCarrier is the airline the flight flies for, from the FAA (such as
  // AAL for a Republic Airways flight sold as American Eagle). When it names
  // another airline, that airline's logo replaces the operator's. The FAA
  // also uses codes that are not airlines, such as XAA or XXX for private
  // flights; with no icon for the code, the operator's own logo is kept.
  async function getIcon(callsign, majorCarrier) {
    var code = getCode(callsign);
    var icon = await load(code);
    // An alias already showing that airline keeps the operator's label, such
    // as "Envoy Air / American Eagle".
    if (
      !majorCarrier ||
      majorCarrier === code ||
      (icon && icon.artworkCode === majorCarrier)
    ) {
      return icon;
    }
    return await load(majorCarrier) || icon;
  }

  // The icon to show for an aircraft (null if it could not be loaded), and
  // whether it should turn to the aircraft's heading.
  async function iconFor(aircraft) {
    var militaryIcon = aircraft.description === 'BOEING VC-25A'
      ? 'VC25A'
      : BRANCH_ICONS[aircraft.military_branch];
    if (militaryIcon) {
      return { icon: await load(militaryIcon), rotates: false };
    }
    if (isHelicopter(aircraft.category)) {
      return { icon: await load('HELI'), rotates: false };
    }
    var icon = await getIcon(aircraft.callsign, aircraft.major_carrier);
    if (icon) {
      return { icon: icon, rotates: false };
    }
    return { icon: await load('GENERIC'), rotates: true };
  }

  // Real LEDs vary slightly in brightness. Returns a fixed factor in
  // [1 - amount, 1] for the LED at (panel, column, row), so a given dot is
  // always the same brightness, whatever is shown on it.
  function ledBrightness(panel, column, row, amount) {
    var h = Math.imul(panel + 1, 73856093) ^
      Math.imul(column + 1, 19349663) ^
      Math.imul(row + 1, 83492791);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    h = (h ^ (h >>> 16)) >>> 0;
    return 1 - amount * (h / 4294967296);
  }

  // Call before drawing LEDs, pitch px apart, on a cleared canvas.
  function startLeds(canvas, pitch) {
    if (canvas.leds) {
      canvas.leds = [];
      canvas.ledPitch = pitch;
    }
  }

  // Draws one LED in the context's colors. If the canvas has a list of leds,
  // which LedTransition gives it, the LED is added to that too. LEDs with the
  // same column, such as those of one letter, roll together, or fold over the
  // hinge, if they have one.
  function drawLed(context, x, y, radius, column, hinge) {
    context.beginPath();
    context.arc(x, y, radius, 0, Math.PI * 2);
    context.fill();
    if (context.canvas.leds) {
      context.canvas.leds.push({
        x: x,
        y: y,
        radius: radius,
        column: column,
        hinge: hinge,
        color: context.fillStyle,
        alpha: context.globalAlpha,
        glowColor: context.shadowColor,
        glow: context.shadowBlur
      });
    }
  }

  function render(canvas, icon, options) {
    var settings = Object.assign({
      dotScale: 0.68,
      offColor: 'rgba(14, 19, 36, 0.42)',
      showOffLeds: true,
      glow: true,
      brightnessVariation: 0
    }, options || {});

    var context = canvas.getContext('2d');
    var ratio = window.devicePixelRatio || 1;
    var width = canvas.clientWidth;
    var height = canvas.clientHeight;
    var rows = icon.rows.length;
    var columns = Math.max.apply(
      null,
      icon.rows.map(function (row) {
        return row.length;
      })
    );

    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);

    var cell = Math.min(width / columns, height / rows);
    var gridWidth = columns * cell;
    var gridHeight = rows * cell;
    var left = (width - gridWidth) / 2;
    var top = (height - gridHeight) / 2;
    var radius = cell * settings.dotScale / 2;
    startLeds(canvas, cell);

    icon.rows.forEach(function (row, rowIndex) {
      for (
        var columnIndex = 0;
        columnIndex < columns;
        columnIndex += 1
      ) {
        var key = row[columnIndex] || ' ';
        var color = icon.palette[key];

        if (!color && !settings.showOffLeds) {
          continue;
        }

        var x = left + (columnIndex + 0.5) * cell;
        var y = top + (rowIndex + 0.5) * cell;

        context.save();
        context.fillStyle = color || settings.offColor;

        if (color && settings.brightnessVariation) {
          context.globalAlpha = ledBrightness(
            -1,
            columnIndex,
            rowIndex,
            settings.brightnessVariation
          );
        }

        if (color && settings.glow) {
          context.shadowColor = color;
          context.shadowBlur = cell * 0.65;
        }

        drawLed(context, x, y, radius, 0);
        context.restore();
      }
    });
  }

  window.InPlaneSightAirlines = {
    drawLed: drawLed,
    getCode: getCode,
    iconFor: iconFor,
    isHelicopter: isHelicopter,
    ledBrightness: ledBrightness,
    load: load,
    render: render,
    startLeds: startLeds
  };
}());
