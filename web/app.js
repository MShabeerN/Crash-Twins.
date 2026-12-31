/* Crash Twins map. Everything it shows is in data.js, made by the model. */
(async function () {
  const D = window.CRASH_TWINS, R = D.rows, $ = id => document.getElementById(id);
  const NAMES = ["Highest", "High", "Elevated", "Typical"], COLORS = ["#a3162b", "#e2571e", "#eda71b", "#7f90a3"];
  const MEANS = ["riskiest 5% of road miles", "next 5%", "next 20%", "everything else"];
  const STREETS = "https://tiles.openfreemap.org/styles/liberty";
  const PHOTOS = "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}";
  const S = { hour: false, h: 17, end: 0, rain: false, local: false, school: "", pick: -1 };
  const esc = t => String(t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const clock = h => (h % 12 || 12) + (h < 12 ? " AM" : " PM");
  const isI95 = r => /^I-95/.test(r.n);
  const mid = D.shapes.map(s => s[s.length >> 1]);
  const miles = (a, b) => Math.hypot((a[0] - b[0]) * 54.2, (a[1] - b[1]) * 68.97);
  // Rain only changes the by-hour view. The all-week average already contains rainy hours.
  const wet = D.rain.rain_all[0], usual = 1 + (wet - 1) * D.rain.share_of_hours_with_rain;
  const weather = () => (S.rain ? wet : 1) / usual;

  // ---- risk levels -----------------------------------------------------
  const now = i => R[i].a * D.clocks[i][S.end * 24 + S.h] / 1e4 / D.boxHours[S.end * 24 + S.h] * weather();
  let level = [], shown = [];
  function grade() {
    const use = R.map((r, i) => i).filter(i => !(S.local && isI95(R[i])));
    level = R.map(() => -1);
    if (S.hour) {
      const cuts = S.local ? cutsFor(use) : D.hourCuts;
      use.forEach(i => { const v = now(i); level[i] = v >= cuts[0] ? 0 : v >= cuts[1] ? 1 : v >= cuts[2] ? 2 : 3; });
    } else {
      const order = use.slice().sort((a, b) => R[b].s - R[a].s), all = use.reduce((t, i) => t + D.len[i], 0);
      let run = 0;
      order.forEach(i => { const at = (run + D.len[i] / 2) / all; run += D.len[i]; level[i] = at <= .05 ? 0 : at <= .1 ? 1 : at <= .3 ? 2 : 3; });
    }
    const here = D.schools.find(s => s[0] === S.school);
    shown = R.map((r, i) => level[i] >= 0 && (!here || miles(mid[i], [here[2], here[1]]) <= 1.5));
  }
  const cutCache = {};
  function cutsFor(use) {
    if (cutCache.v) return cutCache.v;
    const v = [];
    let all = 0;
    use.forEach(i => D.boxHours.forEach((h, k) => { const w = D.len[i] * h; v.push([R[i].a * D.clocks[i][k] / 1e4 / h, w]); all += w; }));
    v.sort((a, b) => b[0] - a[0]);
    const out = [], want = [.05, .1, .3];
    let run = 0;
    for (const [x, w] of v) { run += w; while (out.length < 3 && run / all >= want[out.length]) out.push(x); }
    return cutCache.v = out;
  }
  D.len = D.shapes.map((s, i) => Math.max(R[i].m, .005));

  const flat = D.shapes.flat(), lon = flat.map(p => p[0]).sort((a, b) => a - b), lat = flat.map(p => p[1]).sort((a, b) => a - b);
  const HOME = { bounds: [[lon[0], lat[0]], [lon.at(-1), lat.at(-1)]],
    fitBoundsOptions: { padding: innerWidth > 760 ? { left: 360, right: 60, top: 60, bottom: 40 } : { left: 10, right: 10, top: 320, bottom: 40 } } };

  // ---- the map ---------------------------------------------------------
  let base, online = true;
  try {
    const stop = new AbortController(); setTimeout(() => stop.abort(), 7000);
    base = await (await fetch(STREETS, { signal: stop.signal })).json();
  } catch (e) {
    online = false; $("offline").hidden = false;
    base = { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#eef1f4" } }] };
  }
  const map = new maplibregl.Map({ container: "map", style: base, ...HOME, minZoom: 8.5, maxPitch: 60,
    attributionControl: { compact: true, customAttribution: "Crash and road data: Virginia Department of Transportation" } });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
  map.addControl(new maplibregl.GeolocateControl({ positionOptions: { enableHighAccuracy: true }, trackUserLocation: true }), "top-right");
  map.addControl(new maplibregl.FullscreenControl(), "top-right");
  map.addControl(new maplibregl.ScaleControl({ unit: "imperial" }), "bottom-left");
  window.crashMap = map;
  await new Promise(ok => map.isStyleLoaded() ? ok() : map.once("style.load", ok));

  // Draw our roads over the base map's roads but under its names.
  const layers = map.getStyle().layers, last = layers.map(l => l.type !== "symbol").lastIndexOf(true);
  const words = (layers[last + 1] || {}).id;
  map.addSource("photos", { type: "raster", tiles: [PHOTOS], tileSize: 256, maxzoom: 16, attribution: "Imagery: U.S. Geological Survey" });
  map.addLayer({ id: "photos", type: "raster", source: "photos", layout: { visibility: "none" } }, words);
  map.addSource("roads", { type: "geojson", tolerance: .2, data: { type: "FeatureCollection", features:
    D.shapes.map((c, i) => ({ type: "Feature", id: i, properties: {}, geometry: { type: "LineString", coordinates: c } })) } });
  const st = (k, d) => ["coalesce", ["feature-state", k], d];
  const wide = f => ["interpolate", ["exponential", 1.5], ["zoom"], 9, f(1), 13, f(2.6), 17, f(9)];
  const width = extra => wide(k => ["+", extra * Math.min(k, 3), ["match", st("l", 3), 0, 2.6 * k, 1, 2.3 * k, 2, 1.9 * k, 1.1 * k]]);
  const fade = ["case", ["==", st("on", 1), 1], 1, 0];
  const line = { "line-cap": "round", "line-join": "round" };
  map.addLayer({ id: "edge", type: "line", source: "roads", layout: line, paint: { "line-color": "#fff", "line-width": width(1), "line-opacity": ["*", .85, fade] } }, words);
  map.addLayer({ id: "roads", type: "line", source: "roads", layout: line, paint: {
    "line-color": ["match", st("l", 3), 0, COLORS[0], 1, COLORS[1], 2, COLORS[2], COLORS[3]], "line-width": width(0), "line-opacity": fade } }, words);
  map.addSource("pick", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addLayer({ id: "link", type: "line", source: "pick", filter: ["==", ["get", "k"], "link"], paint: { "line-color": "#1760c4", "line-width": 2, "line-dasharray": [2, 2] } });
  map.addLayer({ id: "pick", type: "line", source: "pick", filter: ["!=", ["get", "k"], "link"], layout: line, paint: {
    "line-color": ["match", ["get", "k"], "twin", "#1760c4", "#111a26"], "line-width": wide(k => 3.2 * k), "line-opacity": .85 } });
  map.addSource("dots", { type: "geojson", data: { type: "FeatureCollection", features:
    D.serious.map(p => ({ type: "Feature", properties: { y: p[2] }, geometry: { type: "Point", coordinates: [p[0], p[1]] } })) } });
  map.addLayer({ id: "dots", type: "circle", source: "dots", layout: { visibility: "none" }, paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 2.2, 15, 7],
    "circle-color": "#1c2530", "circle-stroke-color": "#fff", "circle-stroke-width": 1.2 } });
  D.schools.forEach(s => {
    const e = document.createElement("div"); e.className = "school"; e.textContent = s[0].replace(/ High$/, "");
    new maplibregl.Marker({ element: e }).setLngLat([s[2], s[1]]).addTo(map);
  });

  function paint() {
    grade();
    R.forEach((r, i) => map.setFeatureState({ source: "roads", id: i }, { l: Math.max(level[i], 0), on: shown[i] ? 1 : 0 }));
    const bh = D.byHour[S.end * 24 + S.h];
    $("clock").textContent = clock(S.h);
    $("hourNote").textContent = `Around this hour, ${Math.round(bh[0] * 100)}% of crashes involve alcohol or drugs (all-day average: ${Math.round(D.impaired * 100)}%).`
      + (S.rain ? ` Rain makes crashes about ${wet.toFixed(1)} times as frequent.` : "");
    $("legend").innerHTML = NAMES.map((n, i) => `<li><i style="--c:${COLORS[i]};height:${[8, 7, 6, 4][i]}px"></i><span><b>${n}</b> ${S.hour ? ["far above average for crashes", "well above average", "above average", "average or lower"][i] : MEANS[i]}</span></li>`).join("");
    const val = i => S.hour ? now(i) : R[i].s, seen = new Set(), top = [];
    R.map((r, i) => i).filter(i => shown[i] && R[i].m > .05 && !/ramp/i.test(R[i].n)).sort((a, b) => val(b) - val(a)).some(i => {
      if (!seen.has(R[i].n)) { seen.add(R[i].n); top.push(i); } return top.length === 8; });
    $("listTitle").textContent = S.school ? `Riskiest roads near ${S.school}` : "Riskiest roads";
    $("listNote").textContent = `The worst half mile of each${S.hour ? " at " + clock(S.h) : ""}, with its serious crashes since 2017`;
    $("list").innerHTML = top.map(i => `<li><button data-i="${i}"><span class="dot" style="--c:${COLORS[level[i]]}"></span><span>${esc(R[i].n)}</span><span>${R[i].k} serious</span></button></li>`).join("");
    if (S.pick >= 0) card(S.pick);
  }

  // ---- one road --------------------------------------------------------
  const plural = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? "" : "s"}`;
  function card(i) {
    const r = R[i], t = R[r.z], c = D.clocks[i], day = Array.from({ length: 24 }, (_, h) => c[S.end * 24 + h]), top = Math.max(...day);
    const lv = Math.max(level[i], 0), nearby = r.w.length && r.w[0].where === "nearby";
    let h = `<h2>${esc(r.n)}</h2><p class="soft">${r.m.toFixed(2)}-mile stretch</p><span class="tag l${lv}" style="--c:${COLORS[lv]}">${NAMES[lv]} ${S.hour ? "at " + clock(S.h) : "risk"}</span>`;
    h += `<div class="facts"><div><b>${r.k}</b><span>serious ${r.k === 1 ? "crash" : "crashes"} since 2017</span></div><div><b>${r.t.toLocaleString()}</b><span>${r.t === 1 ? "crash" : "crashes"} in all</span></div><div><b>${r.c.toLocaleString()}</b><span>cars a day${r.vk ? `, ${r.v} mph` : ""}</span></div></div>`;
    h += `<h3>Why</h3>`;
    if (r.w.length) {
      h += `<p class="soft">${nearby ? "Too few crashes here to tell, so this is from roads within 0.75 miles. More common than on similar roads:" : "More common here than on similar roads:"}</p><ul>`
        + r.w.map(w => `<li><b>${esc(w.text)}</b>, ${w.times} times the usual share (${w.count} of ${w.of})</li>`).join("") + "</ul>";
    } else if (r.t >= 8) {
      h += `<p>No kind of crash stands out from similar roads. Risk here comes mostly from ${r.c >= 10000 ? "heavy traffic and " : ""}its overall record. Most often: ${r.y.map(y => `${esc(y[0])} (${y[1]})`).join(", ")}.</p>`;
    } else h += `<p>Too few crashes here to name a cause.</p>`;
    if (r.f.length) h += `<h3>What could fix it</h3><ul>` + r.f.map(f => `<li><b>${esc(f.fix)}</b>. ${esc(f.effect[0].toUpperCase() + f.effect.slice(1))}. <a href="${esc(f.source)}" target="_blank" rel="noopener">Source</a></li>`).join("") + `</ul><p class="soft">Results from other places. An engineer would need to check this road.</p>`;
    h += `<h3>When crashes happen, ${S.end ? "weekends" : "weekdays"}</h3><div class="bars" role="img" aria-label="Crashes peak around ${clock(day.indexOf(top))}">${day.map((v, k) => `<i class="${S.hour ? (k === S.h ? "on" : "") : (v > .85 * top ? "on" : "")}" style="height:${100 * v / top}%" title="${clock(k)}"></i>`).join("")}</div><div class="axis"><span>12 AM</span><span>6 AM</span><span>12 PM</span><span>6 PM</span><span>11 PM</span></div>`;
    if (t && t.k > r.k && r.zd < .8) h += `<h3>Its dangerous twin</h3><button class="twin" data-i="${r.z}"><b>${esc(t.n)}</b><br>${r.zd < .35 ? "A very close match" : "A fair match"} in traffic, speed and curves, with ${plural(t.k, "serious crash").replace("crashs", "crashes")} since 2017. Show it</button>`;
    $("body").innerHTML = h; $("card").hidden = false;
  }
  function pick(i, fly = true) {
    S.pick = i; const r = R[i], f = [{ type: "Feature", properties: { k: "me" }, geometry: { type: "LineString", coordinates: D.shapes[i] } }];
    if (r.z >= 0 && R[r.z].k > r.k && r.zd < .8) f.push({ type: "Feature", properties: { k: "twin" }, geometry: { type: "LineString", coordinates: D.shapes[r.z] } },
      { type: "Feature", properties: { k: "link" }, geometry: { type: "LineString", coordinates: [mid[i], mid[r.z]] } });
    map.getSource("pick").setData({ type: "FeatureCollection", features: f });
    card(i); $("card").scrollTop = 0;
    const phone = innerWidth <= 760;
    if (fly) map.flyTo({ center: mid[i], zoom: Math.max(map.getZoom(), 14), padding: phone ? { bottom: innerHeight * .45 } : { left: 330, right: 380 } });
  }
  const drop = () => { S.pick = -1; $("card").hidden = true; map.getSource("pick").setData({ type: "FeatureCollection", features: [] }); };

  map.on("click", e => {
    const b = 7, p = e.point, f = map.queryRenderedFeatures([[p.x - b, p.y - b], [p.x + b, p.y + b]], { layers: ["roads"] }).filter(q => shown[q.id]);
    if (!f.length) return drop();
    pick(f.sort((a, c) => level[a.id] - level[c.id])[0].id, false);
  });
  map.on("mousemove", "roads", () => map.getCanvas().style.cursor = "pointer");
  map.on("mouseleave", "roads", () => map.getCanvas().style.cursor = "");
  document.addEventListener("click", e => { const b = e.target.closest("[data-i]"); if (b) { $("hits").hidden = true; pick(+b.dataset.i); } });
  $("close").onclick = drop;

  // ---- controls --------------------------------------------------------
  const press = (on, off) => { $(on).setAttribute("aria-pressed", true); $(off).setAttribute("aria-pressed", false); };
  $("mSerious").onclick = () => { S.hour = false; $("time").hidden = true; press("mSerious", "mHour"); paint(); };
  $("mHour").onclick = () => { S.hour = true; $("time").hidden = false; press("mHour", "mSerious"); paint(); };
  $("dWeek").onclick = () => { S.end = 0; press("dWeek", "dEnd"); paint(); };
  $("dEnd").onclick = () => { S.end = 1; press("dEnd", "dWeek"); paint(); };
  let wait; $("hour").oninput = e => { S.h = +e.target.value; $("clock").textContent = clock(S.h); cancelAnimationFrame(wait); wait = requestAnimationFrame(paint); };
  $("rain").onchange = e => { S.rain = e.target.checked; paint(); };
  $("local").onchange = e => { S.local = e.target.checked; paint(); };
  D.schools.forEach(s => $("school").add(new Option(s[0], s[0])));
  $("school").onchange = e => {
    S.school = e.target.value; paint();
    const s = D.schools.find(x => x[0] === S.school);
    if (s) { $("listBox").open = true; map.flyTo({ center: [s[2], s[1]], zoom: 13 }); } else map.fitBounds(HOME.bounds, HOME.fitBoundsOptions);
  };
  const sat = on => { map.setLayoutProperty("photos", "visibility", on ? "visible" : "none"); on ? press("vSat", "vMap") : press("vMap", "vSat"); };
  $("vMap").onclick = () => sat(false); $("vSat").onclick = () => sat(true);
  $("vDots").onclick = e => { const on = e.target.getAttribute("aria-pressed") !== "true"; e.target.setAttribute("aria-pressed", on); map.setLayoutProperty("dots", "visibility", on ? "visible" : "none"); };
  const roads = {}; R.forEach((r, i) => { if (!(r.n in roads) || R[roads[r.n]].s < r.s) roads[r.n] = i; });
  const plain = t => t.toLowerCase().replace(/\broad\b/g, "rd").replace(/\bstreet\b/g, "st").replace(/\bdrive\b/g, "dr").replace(/\blane\b/g, "ln").replace(/\bhighway\b/g, "hwy").replace(/\bparkway\b/g, "pkwy").replace(/\bcourt\b/g, "ct");
  $("q").oninput = e => {
    const q = plain(e.target.value.trim()), hit = q ? Object.keys(roads).filter(n => plain(n).includes(q)).sort((a, b) => plain(a).indexOf(q) - plain(b).indexOf(q) || R[roads[b]].s - R[roads[a]].s).slice(0, 8) : [];
    $("hits").hidden = !q;
    $("hits").innerHTML = hit.length ? hit.map(n => `<li><button data-i="${roads[n]}">${esc(n)}</button></li>`).join("") : `<li class="soft" style="padding:7px 8px">No road by that name in the state’s traffic data</li>`;
  };
  $("q").onkeydown = e => { if (e.key === "Enter") { const b = $("hits").querySelector("button"); if (b) b.click(); } if (e.key === "Escape") $("hits").hidden = true; };
  $("offline").onclick = () => $("offline").hidden = true;
  if (innerWidth > 760) $("listBox").open = true;
  paint();
  document.body.dataset.ready = 1;
})();
