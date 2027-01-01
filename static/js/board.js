(function () {
  'use strict';

  // By CSS selector; see LedText.add for what each value means.
  const TEXT_STYLES = {
    '#callsign': {
      color: '255,255,255', scale: 0.84, radius: 0.24, glow: 1.2, opacity: 1,
      flicker: 'flicker-primary'
    },
    '#aircraft-type': {
      color: '159,170,255', scale: 0.82, radius: 0.23, glow: 1, opacity: 1,
      flicker: 'flicker-primary'
    },
    '#status-line': {
      color: '150,157,178', scale: 0.8, radius: 0.22, glow: 0.6, opacity: 0.58,
      flicker: 'flicker-primary'
    },
    '#route-line': {
      color: '255,255,255', scale: 0.84, radius: 0.24, glow: 1.2, opacity: 1,
      flicker: 'flicker-primary'
    },
    '.metric-label': {
      color: '37,103,116', scale: 0.8, radius: 0.22, glow: 0.7, opacity: 0.92,
      flicker: 'flicker-telemetry'
    },
    '.metric-value': {
      color: '93,242,255', scale: 0.8, radius: 0.22, glow: 0.9, opacity: 1,
      flicker: 'flicker-telemetry'
    }
  };
  // Below this size, one-line text would pack the LEDs edge to edge.
  const MIN_LED_TEXT_PX = 18;
  const MIN_WRAPPED_TEXT_PX = 9;
  // The logo never shrinks below this when making room for the text.
  const MIN_LOGO_PX = 96;
  // A plane seen from above, nose right: tail fins, swept wings.
  const PLANE = [
    '0010000',
    '0011000',
    '1001100',
    '1111111',
    '1001100',
    '0011000',
    '0010000'
  ];
  const TRACK_STATUSES = {
    waiting: 'WAITING',
    airborne: 'AIRBORNE',
    on_ground: 'ON GROUND',
    signal_lost: 'SIGNAL LOST',
    arrived: 'ARRIVED'
  };

  const mainDisplay = document.getElementById('main-display');
  const logoFrame = document.getElementById('logo-frame');
  const airlineLogo = document.getElementById('airline-logo');
  const planeFallback = document.getElementById('plane-fallback');
  const flightSummary = document.getElementById('flight-summary');
  const callsign = document.getElementById('callsign');
  const aircraftType = document.getElementById('aircraft-type');
  const statusLine = document.getElementById('status-line');
  const routeLine = document.getElementById('route-line');
  const progressBar = document.getElementById('progress-bar');
  const metrics = document.querySelectorAll('.metric');
  const emptyMessage = document.getElementById('empty');
  const aircraftCount = document.getElementById('aircraft-count');
  const updated = document.getElementById('updated');

  let heading = null;
  let routeProgress = null;
  // The icon on the logo canvas, or null while loading or showing the ✈.
  let logoIcon = null;
  let logoRotates = false;
  let logoKey = null;
  let logoRequestId = 0;

  function fontSize(element) {
    return parseFloat(getComputedStyle(element).fontSize);
  }

  // Shrink an element's font until its text fits on one line. Clearing the
  // inline size first lets the CSS size return when text gets shorter.
  function fitTextToWidth(element, minPx) {
    element.style.fontSize = '';
    const available = element.clientWidth;
    const needed = element.scrollWidth;
    if (!available || needed <= available) return;
    const size = Math.floor((fontSize(element) * available) / needed);
    element.style.fontSize = Math.max(minPx, size) + 'px';
  }

  // A long aircraft type wraps onto a second line rather than shrinking
  // until its LEDs run together, and shrinks only to fit two lines.
  function fitAircraftType() {
    const style = aircraftType.style;
    style.whiteSpace = '';
    style.lineHeight = '';
    fitTextToWidth(aircraftType, MIN_WRAPPED_TEXT_PX);
    if (fontSize(aircraftType) >= MIN_LED_TEXT_PX) return;

    style.whiteSpace = 'normal';
    // LED letters can be up to ~1.2em tall (3px minimum pitch), so wrapped
    // lines need more room than the usual 1.1.
    style.lineHeight = '1.5';
    style.fontSize = '';
    let size = fontSize(aircraftType);
    while (size > MIN_WRAPPED_TEXT_PX && !fitsTwoLines(aircraftType)) {
      size = Math.max(MIN_WRAPPED_TEXT_PX, Math.floor(size * 0.92));
      style.fontSize = size + 'px';
    }
  }

  function fitsTwoLines(element) {
    const lineHeight = parseFloat(getComputedStyle(element).lineHeight);
    return element.scrollHeight <= 2.5 * lineHeight &&
      element.scrollWidth <= element.clientWidth;
  }

  // If the logo and flight lines are taller than the space above the
  // telemetry (e.g. a phone, with a route showing), make them fit rather
  // than letting them overflow. A logo stacked above the text shrinks first,
  // so the LED lettering keeps its size.
  function fitSummaryHeight() {
    const previousLogoWidth = logoFrame.style.width;
    logoFrame.style.width = '';
    for (let pass = 0; pass < 4; pass++) {
      const padding = getComputedStyle(mainDisplay);
      const available = mainDisplay.clientHeight -
        parseFloat(padding.paddingTop) - parseFloat(padding.paddingBottom);
      const summary = flightSummary.getBoundingClientRect();
      const logo = logoFrame.getBoundingClientRect();
      const used = Math.max(summary.bottom, logo.bottom) -
        Math.min(summary.top, logo.top);
      const excess = used - available;
      if (excess <= 1 || summary.height <= 0) break;

      const logoWidth = Math.max(MIN_LOGO_PX, Math.floor(logo.width - excess));
      if (logo.bottom <= summary.top && logoWidth < logo.width - 1) {
        logoFrame.style.width = logoWidth + 'px';
        continue;
      }
      const ratio = Math.max(0.4, (summary.height - excess) / summary.height);
      [callsign, aircraftType, statusLine, routeLine].forEach(function (line) {
        const size = Math.floor(fontSize(line) * ratio);
        line.style.fontSize = Math.max(8, size) + 'px';
      });
    }
    if (logoFrame.style.width !== previousLogoWidth) redrawLogo();
  }

  function fitSummary() {
    fitTextToWidth(statusLine, 8);
    fitTextToWidth(callsign, 16);
    fitTextToWidth(routeLine, 16);
    fitAircraftType();
    fitSummaryHeight();
  }

  // An LED line from origin to destination with the plane on it: the flown
  // part brightens toward the plane, the rest stays dim.
  function drawProgress() {
    if (routeProgress == null) {
      progressBar.style.display = 'none';
      return;
    }
    progressBar.style.display = 'block';
    const width = progressBar.clientWidth;
    const height = progressBar.clientHeight;
    const pitch = height / PLANE.length;
    const columns = Math.floor(width / pitch);
    const halfWidth = Math.floor(PLANE[0].length / 2);
    const halfHeight = Math.floor(PLANE.length / 2);
    const planeX = halfWidth +
      Math.round(routeProgress * (columns - 1 - 2 * halfWidth));

    const ratio = window.devicePixelRatio || 1;
    progressBar.width = Math.ceil(width * ratio);
    progressBar.height = Math.ceil(height * ratio);
    const context = progressBar.getContext('2d');
    context.scale(ratio, ratio);
    InPlaneSightAirlines.startLeds(progressBar, pitch);

    function drawDot(x, y, color, alpha, radius, glow) {
      context.globalAlpha = alpha * InPlaneSightAirlines.ledBrightness(
        99, x, y, LedText.BRIGHTNESS_VARIATION
      );
      context.fillStyle = 'rgb(' + color + ')';
      context.shadowColor = 'rgba(' + color + ',.45)';
      context.shadowBlur = glow;
      InPlaneSightAirlines.drawLed(
        context,
        x * pitch + pitch / 2,
        y * pitch + pitch / 2,
        Math.max(1, pitch * radius),
        Math.floor(x / 6) * 6 * pitch,
        LedText.HINGE_ROW * pitch
      );
    }

    for (let x = 0; x < columns; x++) {
      // One dark column either side keeps the plane's outline clear.
      if (Math.abs(x - planeX) <= halfWidth + 1) continue;
      if (x < planeX) {
        drawDot(x, halfHeight, '93,242,255', 0.5 + 0.5 * (x / planeX), 0.3, 4);
      } else {
        drawDot(x, halfHeight, '60,74,115', 0.9, 0.26, 0);
      }
    }
    PLANE.forEach(function (row, y) {
      for (let x = 0; x < row.length; x++) {
        if (row[x] === '1') {
          drawDot(planeX - halfWidth + x, y, '255,255,255', 1, 0.36, 5);
        }
      }
    });
  }

  // Includes the airline codes, military branch and helicopter flag, as a
  // callsign, major carrier or category can arrive after the aircraft is
  // first seen.
  function logoKeyFor(aircraft) {
    return [
      aircraft.icao,
      InPlaneSightAirlines.getCode(aircraft.callsign) || '',
      aircraft.major_carrier || '',
      aircraft.military_branch || '',
      InPlaneSightAirlines.isHelicopter(aircraft.category)
    ].join(':');
  }

  function loadLogo(aircraft) {
    const requestId = ++logoRequestId;
    logoIcon = null;
    logoRotates = false;
    planeFallback.style.display = 'none';
    airlineLogo.style.display = 'block';
    airlineLogo.style.visibility = 'hidden';
    airlineLogo.style.transform = 'none';
    InPlaneSightAirlines.iconFor(aircraft).then(function (result) {
      if (requestId !== logoRequestId) return;
      if (result.icon) {
        logoIcon = result.icon;
        logoRotates = result.rotates;
        redrawLogo();
      } else {
        showPlaneFallback(result.rotates ? heading : 0);
      }
      LedTransition.play();
    });
  }

  function showPlaneFallback(rotation) {
    airlineLogo.style.display = 'none';
    planeFallback.style.display = 'block';
    rotatePlaneFallback(rotation);
  }

  // The ✈ character points right, which is a heading of 90°.
  function rotatePlaneFallback(rotation) {
    planeFallback.style.transform = 'rotate(' + ((rotation || 0) - 90) + 'deg)';
  }

  function rotateLogo() {
    const rotation = logoRotates ? heading || 0 : 0;
    airlineLogo.style.transform = 'rotate(' + rotation + 'deg)';
  }

  // The canvas bitmap is sized when drawn, so redraw it at the new size
  // rather than letting CSS stretch it.
  function redrawLogo() {
    if (!logoIcon) return;
    InPlaneSightAirlines.render(airlineLogo, logoIcon, {
      dotScale: 0.58,
      showOffLeds: false,
      glow: true,
      brightnessVariation: LedText.BRIGHTNESS_VARIATION
    });
    rotateLogo();
    airlineLogo.style.visibility = '';
    airlineLogo.setAttribute('aria-label', logoIcon.label);
  }

  // The logo is reloaded only when the aircraft or its airline changes.
  function updateLogo(aircraft, key) {
    if (key !== logoKey) {
      logoKey = key;
      loadLogo(aircraft);
    } else if (logoRotates) {
      rotateLogo();
    } else if (planeFallback.style.display !== 'none') {
      rotatePlaneFallback(heading);
    }
  }

  function showMetric(id, value, text) {
    document.getElementById(id).textContent = value != null ? text : '--';
  }

  function showMetrics(aircraft) {
    const altitude = aircraft.altitude_ft;
    const climb = aircraft.vertical_rate_fpm;
    showMetric('s-alt', altitude, (altitude / 1000).toFixed(1) + 'k ft');
    showMetric('s-spd', aircraft.speed_kts, aircraft.speed_kts + ' kt');
    showMetric(
      's-dist',
      aircraft.distance_nm,
      Math.round(aircraft.distance_nm) + ' nm'
    );
    showMetric('s-trk', heading, Math.round(heading) + '°');
    showMetric(
      's-vr',
      climb,
      (climb >= 0 ? '+' : '') + Math.round(climb) + ' ft/m'
    );
  }

  function showFlight(aircraft, status, key) {
    const name = aircraft.callsign || aircraft.icao.toUpperCase();
    // Only from one flight to another, not from an empty board or when the
    // same flight is updated. loadLogo plays it once the new logo is drawn.
    if (logoKey && key !== logoKey && name !== callsign.textContent) {
      LedTransition.hold();
    }

    heading = aircraft.heading;
    routeProgress = aircraft.progress;

    mainDisplay.style.visibility = 'visible';
    metrics.forEach(function (metric) {
      metric.style.display = 'flex';
    });
    emptyMessage.style.display = 'none';

    callsign.textContent = name;
    aircraftType.textContent = InPlaneSight.aircraftType(aircraft) ||
      (aircraft.icao ? 'UNKNOWN' : '----');
    // A tracked flight's status and the service flying a military aircraft,
    // either of which may be missing.
    statusLine.textContent = [status, aircraft.military_branch]
      .filter(Boolean)
      .join(' · ');
    statusLine.style.display = statusLine.textContent ? '' : 'none';
    routeLine.textContent = InPlaneSight.routeLabel(aircraft, '-');
    showMetrics(aircraft);

    drawProgress();
    fitSummary();
    LedText.scheduleRender();
    updateLogo(aircraft, key);
  }

  function showEmpty() {
    heading = null;
    routeProgress = null;
    logoIcon = null;
    logoRotates = false;
    logoKey = null;
    logoRequestId += 1;
    LedTransition.cancel();

    mainDisplay.style.visibility = 'hidden';
    metrics.forEach(function (metric) {
      metric.style.display = 'none';
    });
    emptyMessage.style.display = 'block';
    LedText.scheduleRender();
  }

  function showOverhead(aircraft) {
    if (aircraft.length) {
      showFlight(aircraft[0], '', logoKeyFor(aircraft[0]));
    } else {
      showEmpty();
    }
    aircraftCount.textContent = aircraft.length + ' AIRCRAFT IN RANGE';
  }

  function showTracked(tracked) {
    const aircraft = Object.assign({ icao: '' }, tracked.aircraft, {
      // An aircraft tracked by tail number may broadcast another callsign,
      // which is the one that identifies its airline.
      callsign: tracked.aircraft?.callsign || tracked.callsign,
      distance_nm: tracked.distance_nm,
      progress: tracked.progress
    });
    const status = tracked.status === 'airborne' && tracked.phase
      ? tracked.phase.toUpperCase()
      : TRACK_STATUSES[tracked.status] || '';
    showFlight(
      aircraft,
      status,
      'track:' + logoKeyFor(aircraft)
    );
    aircraftCount.textContent = 'TRACKING ' + tracked.callsign;
  }

  // A failed poll leaves the last view on screen; /aircraft is only needed
  // when no flight is tracked.
  async function refresh() {
    try {
      const tracked = await InPlaneSight.fetchJson('/tracking');
      if (tracked.tracking) {
        showTracked(tracked);
      } else {
        showOverhead(await InPlaneSight.fetchJson('/aircraft'));
      }
      updated.textContent = 'UPDATED ' + InPlaneSight.formatTime(new Date());
    } catch (error) {
      updated.textContent = 'FETCH FAILED';
      console.error(error);
    }
  }

  // Drops ?track= from the address so a reload doesn't restart old tracking.
  async function startTrackingFromUrl() {
    const url = new URL(location.href);
    const flight = url.searchParams.get('track');
    if (!flight) return;
    url.searchParams.delete('track');
    history.replaceState(null, '', url);
    try {
      const response = await fetch('/tracking', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ flight: flight })
      });
      if (!response.ok) {
        console.error('Could not track ' + flight, await response.json());
      }
    } catch (error) {
      console.error(error);
    }
  }

  function configureFlicker(config) {
    const root = document.documentElement;
    const strength = Math.max(0, Math.min(config.flicker_strength || 0, 1));
    root.style.setProperty('--flicker-low', String(1 - strength));
    root.style.setProperty('--flicker-mid', String(1 - strength * 0.55));
    root.style.setProperty('--flicker-soft', String(1 - strength * 0.5));
    root.classList.toggle('flicker-enabled', config.flicker_enabled === true);
  }

  async function start() {
    try {
      // Text is measured to lay out the LEDs, so its font must be loaded.
      await document.fonts.ready;
      const config = await InPlaneSight.fetchJson('/config');
      InPlaneSight.configure(config);
      configureFlicker(config);
      LedText.setBold(config.font_thickness === 'bold');
      Object.entries(TEXT_STYLES).forEach(function ([selector, style]) {
        document.querySelectorAll(selector).forEach(function (element) {
          LedText.add(element, style);
        });
      });
      LedTransition.enable(config.animate, [
        airlineLogo,
        progressBar,
        ...document.querySelectorAll('.led-text-canvas')
      ]);
      LedText.scheduleRender();
      await startTrackingFromUrl();
      refresh();
      setInterval(refresh, config.refresh_seconds * 1000);
    } catch (error) {
      updated.textContent = 'CONFIG FAILED';
      console.error(error);
    }
  }

  // Not the window's resize event: iOS can apply the safe-area insets, which
  // shrink the board, after the page is drawn and without that event.
  new ResizeObserver(function () {
    LedTransition.cancel();
    fitSummary();
    LedText.scheduleRender();
    redrawLogo();
    drawProgress();
  }).observe(document.getElementById('board'));
  start();
}());
