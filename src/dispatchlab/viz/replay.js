// Replay of a simulated day on a Leaflet map, driven by a time slider.
// dispatchlab.viz.replay passes the map and the day (see _payload there):
//   places[p] = [lat, lon]; labels[p]; stops: pickups and deliveries first, then depots
//   drivers[k].frames = [[t, lat, lon, status, place], ...]: straight lines in between
//   drivers[k].plans = [[t, [place, ...]], ...]: stops planned after the committed one
//   stops[p] = [[t, status, driver], ...]; decisions; events = [[t, kind], ...]
// Text from the data only ever goes in through textContent. Open the page with #t=<seconds>
// to start at that time.
function dispatchlabReplay(map, data) {
  "use strict";
  const nStops = data.stops.length;
  const REFUSED = new Set(["rejected", "missed"]);

  // --- helpers ------------------------------------------------------------------

  function clock(t) {
    if (data.planar) return t.toFixed(1);
    const minutes = Math.floor(t / 60);
    const pad = (n) => String(n).padStart(2, "0");
    return pad(Math.floor(minutes / 60)) + ":" + pad(minutes % 60);
  }

  // Index of the last item with time <= t, or -1.
  function lastAt(items, t, time) {
    let lo = 0;
    let hi = items.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (time(items[mid]) <= t) lo = mid + 1;
      else hi = mid;
    }
    return lo - 1;
  }
  const head = (item) => item[0];

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function same(a, b) {
    return a[0] === b[0] && a[1] === b[1];
  }

  function placeName(driver, place) {
    if (place < nStops) return data.labels[place];
    return place === driver.start ? "its start depot" : "its end depot";
  }

  // --- layers -------------------------------------------------------------------

  const layers = {
    orders: L.layerGroup().addTo(map),
    plans: L.layerGroup().addTo(map),
    driven: L.layerGroup().addTo(map),
    drivers: L.layerGroup().addTo(map),
  };
  L.control
    .layers(
      null,
      {
        Drivers: layers.drivers,
        "Driven so far": layers.driven,
        Plans: layers.plans,
        Orders: layers.orders,
      },
      { collapsed: false },
    )
    .addTo(map);

  data.drivers.forEach((d) => {
    [d.start, d.end].forEach((p, i) => {
      if (i === 1 && same(data.places[d.start], data.places[d.end])) return;
      const box = el("div", "dl-depot");
      box.style.background = d.color;
      L.marker(data.places[p], { icon: L.divIcon({ className: "dl-icon", html: box, iconSize: null }) })
        .bindTooltip(el("span", "", data.labels[p]))
        .addTo(map);
    });
  });

  const stops = data.stops.map((states, p) => {
    const tip = el("span");
    const marker = L.circleMarker(data.places[p], { radius: 6, weight: 2 }).bindTooltip(tip);
    return { states, marker, tip, shown: -1, pickup: p % 2 === 0 };
  });

  const drivers = data.drivers.map((d) => {
    const box = el("div", "dl-driver", d.id);
    box.style.background = d.color;
    const tip = el("span");
    const icon = L.divIcon({ className: "dl-icon", html: box, iconSize: null });
    const marker = L.marker(data.places[d.start], { icon, zIndexOffset: 1000 })
      .bindTooltip(tip)
      .addTo(layers.drivers);
    const trail = L.polyline([], { color: d.color, weight: 3, opacity: 0.6 }).addTo(layers.driven);
    const ahead = L.polyline([], { color: d.color, weight: 3, opacity: 0.9, dashArray: "6 6" });
    ahead.addTo(layers.plans);
    return { d, box, tip, marker, trail, ahead };
  });

  // --- controls -----------------------------------------------------------------

  const panel = el("div", "dl-box dl-panel");
  const clockLine = el("div", "dl-clock");
  const decisionLine = el("div");
  const countsLine = el("div", "dl-muted");
  const driverList = el("ul", "dl-drivers");
  panel.append(
    el("h2", "", data.name),
    clockLine,
    el("div", "dl-heading", "Last decision"),
    decisionLine,
    el("div", "dl-heading", "Orders"),
    countsLine,
    el("div", "dl-heading", "Drivers"),
    driverList,
    el(
      "div",
      "dl-muted",
      "Filled: pickup \u00b7 outlined: delivery \u00b7 large: next stop \u00b7 small: " +
        "served \u00b7 gray: not planned yet \u00b7 red dashed: rejected or missed. " +
        "Solid lines: driven; dashed: planned.",
    ),
  );
  const driverLines = drivers.map((v) => {
    const swatch = el("span", "dl-swatch");
    swatch.style.background = v.d.color;
    const text = el("span");
    const item = el("li");
    item.append(swatch, el("b", "", v.d.id + ": "), text);
    driverList.append(item);
    return text;
  });

  const bar = el("div", "dl-box dl-bar");
  const prev = el("button", "", "\u23ee");
  prev.title = "Previous decision";
  const play = el("button", "", "\u25b6");
  play.title = "Play";
  const next = el("button", "", "\u23ed");
  next.title = "Next decision";
  const speed = el("select");
  [
    ["20", "day in 20 s"],
    ["60", "day in 1 min"],
    ["180", "day in 3 min"],
    ["600", "day in 10 min"],
  ].forEach(([value, text]) => {
    const option = el("option", "", text);
    option.value = value;
    speed.append(option);
  });
  speed.value = "60";
  const slider = el("input");
  slider.type = "range";
  slider.min = String(data.start);
  slider.max = String(data.end);
  slider.step = "any";
  slider.value = String(data.start);
  const ticks = el("datalist");
  ticks.id = "dl-decisions";
  const decisionTimes = [...new Set(data.decisions.map((x) => x.t))];
  decisionTimes.forEach((t) => {
    const option = el("option");
    option.value = String(t);
    ticks.append(option);
  });
  slider.setAttribute("list", ticks.id);
  const timeLabel = el("span", "dl-time");
  bar.append(prev, play, next, speed, slider, ticks, timeLabel);
  document.body.append(panel, bar);

  // --- drawing ------------------------------------------------------------------

  function where(frames, t) {
    const i = Math.max(0, lastAt(frames, t, head));
    const f = frames[i];
    let at = [f[1], f[2]];
    const g = frames[i + 1];
    if (g && g[0] > f[0] && t > f[0]) {
      const s = Math.min(1, (t - f[0]) / (g[0] - f[0]));
      at = [f[1] + (g[1] - f[1]) * s, f[2] + (g[2] - f[2]) * s];
    }
    return { i, at, status: f[3], place: f[4] };
  }

  function describe(d, pos) {
    const place = placeName(d, pos.place);
    switch (pos.status) {
      case "idle":
        return "idle at " + place;
      case "driving":
        return "driving to " + place;
      case "waiting":
        return "waiting at " + place;
      case "serving":
        return "serving " + place;
      default:
        if (same(pos.at, data.places[pos.place])) return "on a break at " + place;
        return "on a break on the way to " + place;
    }
  }

  function drawDriver(v, k, t) {
    const d = v.d;
    const pos = where(d.frames, t);
    v.marker.setLatLng(pos.at);
    v.box.classList.toggle("dl-on-break", pos.status === "break");
    const text = describe(d, pos);
    v.tip.textContent = d.id + ": " + text;
    driverLines[k].textContent = text;

    const trail = [];
    for (let j = 0; j <= pos.i; j++) trail.push([d.frames[j][1], d.frames[j][2]]);
    trail.push(pos.at);
    v.trail.setLatLngs(trail);

    const j = lastAt(d.plans, t, head);
    const plan = j >= 0 ? d.plans[j][1] : [];
    const ahead = [pos.at];
    const visit = (p) => {
      const point = data.places[p];
      if (!same(point, ahead[ahead.length - 1])) ahead.push(point);
    };
    if (pos.status === "driving" || pos.status === "break") visit(pos.place);
    plan.forEach(visit);
    if (pos.status !== "idle" || plan.length > 0) visit(d.end);
    v.ahead.setLatLngs(ahead.length > 1 ? ahead : []);
  }

  function stopText(state) {
    const who = state[2] >= 0 ? data.drivers[state[2]].id : "";
    switch (state[1]) {
      case "open":
        return "released, not planned yet";
      case "planned":
        return "planned for " + who;
      case "next":
        return "next stop of " + who;
      case "done":
        return "served by " + who;
      default:
        return state[1];
    }
  }

  function drawStop(stop, p, t) {
    const i = Math.max(0, lastAt(stop.states, t, head));
    const state = stop.states[i];
    if (i === stop.shown) return state[1];
    stop.shown = i;
    const status = state[1];
    if (status === "hidden") {
      layers.orders.removeLayer(stop.marker);
      return status;
    }
    let color = data.colors.open;
    if (REFUSED.has(status)) color = data.colors.refused;
    else if (state[2] >= 0) color = data.drivers[state[2]].color;
    const done = status === "done";
    stop.marker.setStyle({
      color,
      fillColor: stop.pickup ? color : "#ffffff",
      fillOpacity: done ? 0.4 : 0.9,
      opacity: done ? 0.5 : 1,
      weight: status === "next" ? 3 : 2,
      dashArray: REFUSED.has(status) ? "3 3" : null,
    });
    stop.marker.setRadius(status === "next" ? 8 : done ? 4 : 6);
    stop.tip.textContent = data.labels[p] + ": " + stopText(state);
    layers.orders.addLayer(stop.marker);
    return status;
  }

  function drawDecision(t) {
    const i = lastAt(data.decisions, t, (x) => x.t);
    if (i < 0) {
      decisionLine.textContent = "none yet";
      return;
    }
    const x = data.decisions[i];
    const lines = [
      clock(x.t) + " on " + (x.trigger || "decision") + (x.solver ? ", " + x.solver : "") +
        " (" + (i + 1) + " of " + data.decisions.length + ")",
    ];
    const list = (orders) =>
      orders.length > 8
        ? orders.slice(0, 8).join(", ") + " and " + (orders.length - 8) + " more"
        : orders.join(", ");
    if (x.accepted.length) lines.push("Accepted " + list(x.accepted));
    if (x.rejected.length) lines.push("Rejected " + list(x.rejected));
    decisionLine.replaceChildren(...lines.map((line) => el("div", "", line)));
  }

  function draw(t) {
    clockLine.textContent = clock(t);
    timeLabel.textContent = clock(t);
    drivers.forEach((v, k) => drawDriver(v, k, t));
    let delivered = 0;
    stops.forEach((stop, p) => {
      if (drawStop(stop, p, t) === "done" && !stop.pickup) delivered += 1;
    });
    drawDecision(t);
    const counts = { release: 0, accept: 0, reject: 0, missed: 0 };
    const upto = lastAt(data.events, t, head);
    for (let i = 0; i <= upto; i++) counts[data.events[i][1]] += 1;
    countsLine.textContent =
      counts.release + " released \u00b7 " + counts.accept + " accepted \u00b7 " +
      delivered + " delivered \u00b7 " + counts.reject + " rejected \u00b7 " +
      counts.missed + " missed";
  }

  // --- playing ------------------------------------------------------------------

  let playing = false;
  let lastFrame = 0;

  function show(t) {
    slider.value = String(t);
    draw(t);
  }

  function step(now) {
    if (!playing) return;
    const seconds = (now - lastFrame) / 1000;
    lastFrame = now;
    let t = Number(slider.value) + (seconds * (data.end - data.start)) / Number(speed.value);
    if (t >= data.end) {
      t = data.end;
      setPlaying(false);
    }
    show(t);
    if (playing) requestAnimationFrame(step);
  }

  function setPlaying(on) {
    playing = on;
    play.textContent = on ? "\u23f8" : "\u25b6";
    play.title = on ? "Pause" : "Play";
    if (on) {
      if (Number(slider.value) >= data.end) show(data.start);
      lastFrame = performance.now();
      requestAnimationFrame(step);
    }
  }

  play.addEventListener("click", () => setPlaying(!playing));
  slider.addEventListener("input", () => draw(Number(slider.value)));
  next.addEventListener("click", () => {
    const t = Number(slider.value);
    const found = decisionTimes.find((x) => x > t + 1e-6);
    show(found === undefined ? data.end : found);
  });
  prev.addEventListener("click", () => {
    const t = Number(slider.value);
    const earlier = decisionTimes.filter((x) => x < t - 1e-6);
    show(earlier.length ? earlier[earlier.length - 1] : data.start);
  });

  // Open at a given time with #t=<seconds> in the address.
  const asked = Number((/(?:^#|&)t=([-\d.]+)/.exec(location.hash) || [])[1]);
  show(Number.isFinite(asked) ? Math.min(data.end, Math.max(data.start, asked)) : data.start);
}
