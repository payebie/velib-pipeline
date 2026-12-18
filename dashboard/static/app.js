import { Map as MapLibre, NavigationControl, Popup } from "./vendor/maplibre-gl.mjs";

/* global d3, Plot */

const C = {
  mech: "#2b8a5e",
  ebike: "#2f6bd8",
  empty: "#d6402b",
  full: "#17201c",
  station: "#7f8c86",
  closed: "#c4cbc8",
  ink: "#17201c",
  ink2: "#5b6762",
  rule: "#dce2df",
};

const nf = new Intl.NumberFormat("fr-FR");
const pct = (x, digits = 0) =>
  new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: digits, minimumFractionDigits: digits }).format(x);
const signed = (n) => (n > 0 ? `+${nf.format(n)}` : n < 0 ? `\u2212${nf.format(-n)}` : "0");
const hm = (d) => `${d.getHours()} h ${String(d.getMinutes()).padStart(2, "0")}`;
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

d3.timeFormatDefaultLocale({
  dateTime: "%A %e %B %Y à %X",
  date: "%d/%m/%Y",
  time: "%H:%M:%S",
  periods: ["", ""],
  days: ["dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"],
  shortDays: ["dim.", "lun.", "mar.", "mer.", "jeu.", "ven.", "sam."],
  months: ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
  shortMonths: ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
});
const dayLabel = d3.timeFormat("%a %e");
const longDay = d3.timeFormat("%A %e %B");
const tickTime = (d) => (d.getHours() === 0 ? dayLabel(d) : `${d.getHours()} h`);

// Écarte verticalement des étiquettes de fin de courbe trop proches (minGap en unités de l'axe).
function dodge(labels, minGap) {
  const sorted = [...labels].sort((a, b) => a.y - b.y);
  for (let i = 1; i < sorted.length; i += 1) {
    if (sorted[i].y - sorted[i - 1].y < minGap) sorted[i].y = sorted[i - 1].y + minGap;
  }
  return sorted;
}

async function api(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw new Error(`${path} : ${response.status}`);
  return response.json();
}

const state = {
  stations: [],
  byId: new globalThis.Map(),
  selected: null,
  filter: "all",
  now: null,
  network: null,
  mapReady: false,
};

/* ------------------------------------------------------------------ carte */

const tiles = ["a", "b", "c", "d"].map((s) => `https://${s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png`);
const map = new MapLibre({
  container: "map",
  style: {
    version: 8,
    sources: {
      carto: { type: "raster", tiles, tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors © CARTO" },
    },
    layers: [
      { id: "fond", type: "background", paint: { "background-color": "#e9eeeb" } },
      { id: "carto", type: "raster", source: "carto", paint: { "raster-saturation": -0.4 } },
    ],
  },
  center: [2.343, 48.861],
  zoom: 11.3,
  minZoom: 9.5,
  maxZoom: 17.5,
  attributionControl: { compact: true },
});
map.addControl(new NavigationControl({ showCompass: false }), "top-right");

const isEmpty = ["==", ["get", "state"], "empty"];
const radiusAt = (base, perSqrtBike, emptySize) => [
  "case",
  isEmpty,
  emptySize,
  ["+", base, ["*", perSqrtBike, ["sqrt", ["get", "bikes"]]]],
];

const FILTERS = {
  all: null,
  empty: ["==", ["get", "state"], "empty"],
  full: ["==", ["get", "state"], "full"],
  ebikes: [">", ["get", "ebikes"], 0],
};

function stationsGeoJSON() {
  return {
    type: "FeatureCollection",
    features: state.stations.map((s) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [s.lon, s.lat] },
      properties: { id: s.id, name: s.name, bikes: s.bikes, ebikes: s.ebikes, docks: s.docks, state: s.state },
    })),
  };
}

map.on("load", () => {
  map.addSource("stations", { type: "geojson", data: stationsGeoJSON() });
  map.addLayer({
    id: "stations",
    type: "circle",
    source: "stations",
    layout: { "circle-sort-key": ["match", ["get", "state"], "empty", 3, "full", 2, "ok", 1, 0] },
    paint: {
      "circle-color": ["match", ["get", "state"], "empty", C.empty, "full", C.full, "closed", "#ffffff", C.station],
      "circle-stroke-color": ["match", ["get", "state"], "closed", C.closed, "#ffffff"],
      "circle-stroke-width": ["match", ["get", "state"], "closed", 1.5, 0.8],
      "circle-opacity": 0.92,
      "circle-radius": [
        "interpolate", ["linear"], ["zoom"],
        10, radiusAt(1.4, 0.32, 2.4),
        13, radiusAt(2.6, 0.95, 4.6),
        16, radiusAt(5, 2.3, 9),
      ],
    },
  });
  map.addLayer({
    id: "selected",
    type: "circle",
    source: "stations",
    filter: ["==", ["get", "id"], -1],
    paint: {
      "circle-color": "rgba(0,0,0,0)",
      "circle-stroke-color": C.ink,
      "circle-stroke-width": 2.5,
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 7, 13, 11, 16, 20],
    },
  });
  state.mapReady = true;
  applyFilter();

  const popup = new Popup({ closeButton: false, closeOnClick: false, offset: 10 });
  map.on("mousemove", "stations", (e) => {
    map.getCanvas().style.cursor = "pointer";
    const s = state.byId.get(e.features[0].properties.id);
    if (!s) return;
    popup.setLngLat([s.lon, s.lat]).setHTML(popupHTML(s)).addTo(map);
  });
  map.on("mouseleave", "stations", () => {
    map.getCanvas().style.cursor = "";
    popup.remove();
  });
  map.on("click", "stations", (e) => selectStation(e.features[0].properties.id));
});

function popupHTML(s) {
  const name = `<span class="pop-name">${esc(s.name)}</span>`;
  if (s.state === "closed") return `${name}Hors service`;
  if (s.state === "empty") return `${name}<span class="pop-empty">Aucun vélo</span>, ${nf.format(s.docks)} places libres`;
  const e = s.ebikes ? `, dont <b>${nf.format(s.ebikes)}</b> électrique${s.ebikes > 1 ? "s" : ""}` : "";
  const docks = s.docks === 0 ? "aucune place libre" : `${nf.format(s.docks)} place${s.docks > 1 ? "s" : ""} libre${s.docks > 1 ? "s" : ""}`;
  return `${name}<b>${nf.format(s.bikes)}</b> vélo${s.bikes > 1 ? "s" : ""}${e}<br>${docks}`;
}

function applyFilter() {
  if (!state.mapReady) return;
  map.setFilter("stations", FILTERS[state.filter]);
  map.setFilter("selected", ["==", ["get", "id"], state.selected ?? -1]);
}

document.querySelectorAll(".filters button").forEach((button) => {
  button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    document.querySelectorAll(".filters button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    applyFilter();
  });
});

document.getElementById("search").addEventListener("change", (e) => {
  const wanted = e.target.value.trim().toLowerCase();
  const match = state.stations.find((s) => s.name.toLowerCase() === wanted)
    ?? state.stations.find((s) => s.name.toLowerCase().includes(wanted));
  if (match) selectStation(match.id, { fly: true });
});

/* ---------------------------------------------------------------- panneau */

const panel = document.getElementById("panel");

function renderNetworkPanel() {
  const { now } = state;
  if (!now?.ready) return;
  const c = now.current;
  const when = new Date(c.feed_updated_at_local);
  const weekend = [0, 6].includes(when.getDay());
  let compare = "";
  if (now.hour_ago) {
    const h = now.hour_ago;
    compare += `<dt>Depuis une heure</dt><dd>${signed(c.bikes_available - h.bikes_available)} vélos à quai, ${signed(c.stations_empty - h.stations_empty)} stations vides</dd>`;
  }
  if (now.typical) {
    const t = now.typical;
    const days = t.days_observed;
    compare += `<dt>${weekend ? "Un week-end" : "Un jour de semaine"} à ${when.getHours()} h, en moyenne</dt>`
      + `<dd>${nf.format(Math.round(t.avg_bikes_available))} vélos à quai et ${nf.format(Math.round(t.avg_stations_empty))} stations vides `
      + `<span class="muted">(${days} jour${days > 1 ? "s" : ""} observé${days > 1 ? "s" : ""})</span></dd>`;
  }
  panel.innerHTML = `
    <h2>Au relevé de ${hm(when)}</h2>
    <div class="figure">
      <span class="value">${nf.format(c.bikes_available)}</span>
      <span class="label">vélos à quai</span>
      <span class="note">dont ${nf.format(c.ebike_available)} électriques (${pct(c.ebike_available / c.bikes_available)})</span>
    </div>
    <div class="pair">
      <div class="empty"><span class="value">${nf.format(c.stations_empty)}</span><span class="label">stations vides</span></div>
      <div><span class="value">${nf.format(c.stations_full)}</span><span class="label">stations pleines</span></div>
    </div>
    <p class="of">sur ${nf.format(c.stations_operational)} stations en service</p>
    ${compare ? `<dl class="compare">${compare}</dl>` : ""}
    <p class="hint">Choisissez une station sur la carte, ou cherchez-la par son nom, pour voir ses dernières heures et sa journée type.</p>`;
}

async function selectStation(id, { fly = false } = {}) {
  state.selected = id;
  applyFilter();
  const s = state.byId.get(id);
  if (s && fly) map.flyTo({ center: [s.lon, s.lat], zoom: Math.max(map.getZoom(), 14.5), duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 900 });
  panel.innerHTML = `<p class="hint">Chargement de la station…</p>`;
  try {
    renderStationPanel(s, await api(`/api/station/${id}`));
  } catch {
    panel.innerHTML = `<p class="hint">Impossible de charger cette station.</p>`;
  }
}

function renderStationPanel(live, data) {
  const st = data.summary;
  const cap = st.capacity || 0;
  const s = live ?? { bikes: 0, mechanical: 0, ebikes: 0, docks: 0, state: "closed" };
  const width = (n) => (cap ? `${Math.max(0, (100 * n) / cap)}%` : "0");
  let status;
  if (s.state === "closed") status = `<p class="st-state">Hors service en ce moment</p>`;
  else if (s.state === "empty") status = `<p class="st-state empty">Vide en ce moment</p>`;
  else if (s.state === "full") status = `<p class="st-state">Pleine en ce moment : aucune place pour rendre un vélo</p>`;
  else status = `<p class="st-state">${nf.format(s.bikes)} vélo${s.bikes > 1 ? "s" : ""} et ${nf.format(s.docks)} place${s.docks > 1 ? "s" : ""} libre${s.docks > 1 ? "s" : ""}</p>`;
  const period = st.share_empty == null
    ? ""
    : `<p class="st-meta period">Depuis le début de la collecte : vide ${pct(st.share_empty)} du temps, pleine ${pct(st.share_full)}.</p>`;
  const weekdayDays = d3.max(data.profile.filter((p) => !p.is_weekend), (p) => p.days_observed) ?? 0;

  panel.innerHTML = `
    <div class="st-head">
      <div>
        <p class="st-name">${esc(st.station_name)}</p>
        <p class="st-meta">Station ${esc(st.station_code ?? "")}, ${nf.format(cap)} bornettes</p>
      </div>
      <button type="button" class="back">Retour au réseau</button>
    </div>
    <div>
      ${status}
      <div class="dock-bar" role="img" aria-label="${s.mechanical} mécaniques, ${s.ebikes} électriques, ${s.docks} places libres sur ${cap} bornettes">
        <span class="m" style="width:${width(s.mechanical)}"></span><span class="e" style="width:${width(s.ebikes)}"></span><span class="d" style="width:${width(s.docks)}"></span>
      </div>
      <ul class="dock-legend">
        <li><i class="dock-m"></i><b>${nf.format(s.mechanical ?? 0)}</b> mécaniques</li>
        <li><i class="dock-e"></i><b>${nf.format(s.ebikes ?? 0)}</b> électriques</li>
        <li><i class="dock-free"></i><b>${nf.format(s.docks ?? 0)}</b> places libres</li>
      </ul>
    </div>
    ${period}
    <div class="mini"><h3>Les dernières 48 heures</h3><p>Vélos à quai ; la capacité de la station en pointillés.</p><div id="st-recent"></div></div>
    <div class="mini"><h3>Risque de la trouver vide, un jour de semaine</h3>
      <p>Part des relevés où elle était vide, heure par heure (${weekdayDays} jour${weekdayDays > 1 ? "s" : ""} observé${weekdayDays > 1 ? "s" : ""}).</p>
      <div id="st-profile"></div></div>`;
  panel.querySelector(".back").addEventListener("click", () => {
    state.selected = null;
    applyFilter();
    renderNetworkPanel();
  });
  drawStationRecent(data.recent, cap);
  drawStationProfile(data.profile.filter((p) => !p.is_weekend));
}

function drawStationRecent(rows, cap) {
  const el = document.getElementById("st-recent");
  if (!rows.length) return;
  const long = rows.flatMap((d) => {
    const t = new Date(d.t);
    return [
      { t, type: "mécaniques", n: d.operational ? d.mechanical : 0 },
      { t, type: "électriques", n: d.operational ? d.ebikes : 0 },
    ];
  });
  el.replaceChildren(
    Plot.plot({
      width: el.clientWidth || 350,
      height: 150,
      marginLeft: 30,
      marginBottom: 24,
      style: { fontFamily: "inherit", fontSize: "12px" },
      x: { type: "time", label: null, ticks: 4, tickFormat: tickTime },
      y: { label: null, grid: true, domain: [0, Math.max(cap, d3.max(rows, (d) => d.bikes) ?? 0)], ticks: 4 },
      color: { domain: ["mécaniques", "électriques"], range: [C.mech, C.ebike] },
      marks: [
        Plot.areaY(long, { x: "t", y: "n", fill: "type", curve: "step-after" }),
        Plot.ruleY([cap], { stroke: C.ink2, strokeDasharray: "3,3" }),
        Plot.ruleY([0], { stroke: C.rule }),
        Plot.tip(rows, Plot.pointerX({
          x: (d) => new Date(d.t),
          y: "bikes",
          title: (d) => `${dayLabel(new Date(d.t))}, ${hm(new Date(d.t))}\n${d.bikes} vélos (${d.ebikes} électriques)\n${d.docks} places libres`,
        })),
      ],
    }),
  );
}

function drawStationProfile(rows) {
  const el = document.getElementById("st-profile");
  if (!rows.length) {
    el.innerHTML = `<p class="hint">Pas encore assez de relevés en semaine.</p>`;
    return;
  }
  el.replaceChildren(
    Plot.plot({
      width: el.clientWidth || 350,
      height: 130,
      marginLeft: 44,
      marginBottom: 24,
      style: { fontFamily: "inherit", fontSize: "12px" },
      x: { label: null, domain: d3.range(24), tickFormat: (h) => (h % 6 === 0 ? `${h} h` : ""), tickSize: 0 },
      y: { label: null, domain: [0, 1], tickFormat: (d) => pct(d), ticks: 2, grid: true },
      marks: [
        Plot.barY(rows, { x: "local_hour", y: "share_empty", fill: C.empty, inset: 1, rx: 2 }),
        Plot.ruleY([0], { stroke: C.rule }),
        Plot.tip(rows, Plot.pointerX({
          x: "local_hour",
          y: "share_empty",
          title: (d) => `${d.local_hour} h : vide ${pct(d.share_empty)} du temps\n${d.avg_bikes_available} vélos en moyenne`,
        })),
      ],
    }),
  );
}

/* ------------------------------------------------------------- graphiques */

function drawPeriod() {
  const snaps = state.network?.snapshots ?? [];
  const lead = document.getElementById("period-lead");
  if (snaps.length < 2) {
    lead.textContent = "Les courbes apparaîtront après quelques relevés.";
    return;
  }
  const rows = snaps.map((d) => ({ ...d, t: new Date(d.t) }));
  const lo = d3.least(rows, (d) => d.bikes);
  const hi = d3.greatest(rows, (d) => d.bikes);
  const peakEmpty = d3.greatest(rows, (d) => d.empty);
  lead.innerHTML = `${nf.format(rows.length)} relevés, du ${longDay(rows[0].t)} à ${hm(rows[0].t)} au ${longDay(rows.at(-1).t)} à ${hm(rows.at(-1).t)}. `
    + `Au plus haut, ${nf.format(hi.bikes)} vélos à quai (${dayLabel(hi.t)}, ${hm(hi.t)}) ; au plus bas, ${nf.format(lo.bikes)} (${dayLabel(lo.t)}, ${hm(lo.t)}). `
    + `Les stations vides ont culminé à ${nf.format(peakEmpty.empty)} (${dayLabel(peakEmpty.t)}, ${hm(peakEmpty.t)}).`;

  const width = document.getElementById("chart-bikes").clientWidth || 900;
  const long = rows.flatMap((d) => [
    { t: d.t, type: "mécaniques", n: d.mechanical },
    { t: d.t, type: "électriques", n: d.ebikes },
  ]);
  const last = rows.at(-1);
  const xTicks = width < 600 ? d3.timeHour.every(12) : d3.timeHour.every(6);
  document.getElementById("chart-bikes").replaceChildren(
    Plot.plot({
      width,
      height: 300,
      marginLeft: 54,
      marginRight: 96,
      style: { fontFamily: "inherit", fontSize: "13px" },
      x: { type: "time", label: null, ticks: xTicks, tickFormat: tickTime },
      y: { label: "Vélos à quai", grid: true, tickFormat: (d) => nf.format(d) },
      color: { domain: ["mécaniques", "électriques"], range: [C.mech, C.ebike] },
      marks: [
        Plot.areaY(long, { x: "t", y: "n", fill: "type" }),
        Plot.ruleY([0], { stroke: C.ink2 }),
        Plot.text(
          [
            { t: last.t, y: last.mechanical / 2, label: "mécaniques" },
            { t: last.t, y: last.mechanical + last.ebikes / 2, label: "électriques" },
          ],
          { x: "t", y: "y", text: "label", textAnchor: "start", dx: 8, fill: C.ink, fontWeight: 600 },
        ),
        Plot.ruleX(rows, Plot.pointerX({ x: "t", stroke: C.ink, strokeOpacity: 0.35 })),
        Plot.tip(rows, Plot.pointerX({
          x: "t",
          y: "bikes",
          title: (d) => `${dayLabel(d.t)}, ${hm(d.t)}\n${nf.format(d.bikes)} vélos à quai\ndont ${nf.format(d.ebikes)} électriques`,
        })),
      ],
    }),
  );

  const long2 = rows.flatMap((d) => [
    { t: d.t, type: "vides", n: d.empty },
    { t: d.t, type: "pleines", n: d.full },
  ]);
  document.getElementById("chart-stations").replaceChildren(
    Plot.plot({
      width,
      height: 190,
      marginLeft: 54,
      marginRight: 96,
      style: { fontFamily: "inherit", fontSize: "13px" },
      x: { type: "time", label: null, ticks: xTicks, tickFormat: tickTime },
      y: { label: "Stations", grid: true },
      color: { domain: ["vides", "pleines"], range: [C.empty, C.full] },
      marks: [
        Plot.lineY(long2, { x: "t", y: "n", stroke: "type", strokeWidth: 1.6 }),
        Plot.ruleY([0], { stroke: C.ink2 }),
        Plot.text(
          dodge(
            [
              { t: last.t, y: last.empty, label: "vides" },
              { t: last.t, y: last.full, label: "pleines" },
            ],
            (d3.max(rows, (d) => Math.max(d.empty, d.full)) * 16) / 140,
          ),
          { x: "t", y: "y", text: "label", textAnchor: "start", dx: 8, fill: C.ink, fontWeight: 600 },
        ),
        Plot.ruleX(rows, Plot.pointerX({ x: "t", stroke: C.ink, strokeOpacity: 0.35 })),
        Plot.tip(rows, Plot.pointerX({
          x: "t",
          y: "empty",
          title: (d) => `${dayLabel(d.t)}, ${hm(d.t)}\n${d.empty} stations vides\n${d.full} stations pleines`,
        })),
      ],
    }),
  );
}

function drawTypical() {
  const rows = state.network?.hour_of_day ?? [];
  const el = document.getElementById("chart-typical");
  const lead = document.getElementById("typical-lead");
  if (!rows.length) {
    lead.textContent = "La journée type se dessine après une journée de collecte.";
    el.replaceChildren();
    return;
  }
  const series = d3.groups(rows, (d) => d.is_weekend).map(([weekend, values]) => ({
    weekend,
    values,
    days: d3.max(values, (d) => d.days_observed),
    label: weekend ? "week-end" : "en semaine",
  }));
  const weekday = series.find((s) => !s.weekend);
  if (weekday) {
    const top = d3.greatest(weekday.values, (d) => d.avg_stations_empty);
    const low = d3.least(weekday.values, (d) => d.avg_stations_empty);
    lead.textContent = `En semaine, les stations vides sont les plus nombreuses vers ${top.local_hour} h `
      + `(${nf.format(Math.round(top.avg_stations_empty))} en moyenne) et les moins nombreuses vers ${low.local_hour} h `
      + `(${nf.format(Math.round(low.avg_stations_empty))}). Moyenne de ${weekday.days} jour${weekday.days > 1 ? "s" : ""} observé${weekday.days > 1 ? "s" : ""}`
      + `${series.some((s) => s.weekend) ? "" : " ; le week-end apparaîtra après un samedi de collecte"}.`;
  }
  const flat = series.flatMap((s) => s.values.map((v) => ({ ...v, label: `${s.label} (${s.days} j)` })));
  const ends = dodge(
    series.map((s) => ({ local_hour: s.values.at(-1).local_hour, y: s.values.at(-1).avg_stations_empty, label: `${s.label} (${s.days} j)` })),
    (d3.max(flat, (d) => d.avg_stations_empty) * 16) / 200,
  );
  el.replaceChildren(
    Plot.plot({
      width: el.clientWidth || 600,
      height: 260,
      marginLeft: 44,
      marginRight: 110,
      style: { fontFamily: "inherit", fontSize: "13px" },
      x: { label: null, domain: [0, 23], ticks: (el.clientWidth || 600) < 500 ? [0, 6, 12, 18] : [0, 3, 6, 9, 12, 15, 18, 21], tickFormat: (h) => `${h} h` },
      y: { label: "Stations vides", grid: true },
      marks: [
        ...series.map((s) => Plot.lineY(s.values, {
          x: "local_hour",
          y: "avg_stations_empty",
          stroke: s.weekend ? C.ink2 : C.empty,
          strokeWidth: 2,
          strokeDasharray: s.weekend ? "5,4" : null,
        })),
        Plot.ruleY([0], { stroke: C.ink2 }),
        Plot.text(ends, { x: "local_hour", y: "y", text: "label", textAnchor: "start", dx: 8, fill: C.ink, fontWeight: 600 }),
        Plot.tip(flat, Plot.pointer({
          x: "local_hour",
          y: "avg_stations_empty",
          title: (d) => `${d.label}, ${d.local_hour} h\n${nf.format(Math.round(d.avg_stations_empty))} stations vides\n${nf.format(Math.round(d.avg_bikes_available))} vélos à quai`,
        })),
      ],
    }),
  );
}

function drawRankings(data) {
  const fill = (id, rows, key) => {
    const max = d3.max(rows, (d) => d[key]) || 1;
    const ol = document.getElementById(id);
    ol.innerHTML = rows.length
      ? rows.map((d) => `<li><button type="button" data-id="${d.id}"><span class="rname">${esc(d.name)}</span>`
        + `<span class="rval">${pct(d[key])}</span><span class="rbar"><span style="width:${(100 * d[key]) / max}%"></span></span></button></li>`).join("")
      : `<li class="hint">Aucune station sur la période.</li>`;
  };
  fill("rank-empty", data.empty, "share_empty");
  fill("rank-full", data.full, "share_full");
  document.querySelectorAll(".rank button").forEach((b) => b.addEventListener("click", () => {
    selectStation(Number(b.dataset.id), { fly: true });
    document.querySelector(".live").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }));
}

function drawQuality(q) {
  const t = q.totals;
  const completeness = t.expected ? t.runs_capped / t.expected : null;
  const pub = q.publications[0];
  const pubNote = pub
    ? `La dernière : ${dayLabel(new Date(pub.published_at))} à ${hm(new Date(pub.published_at))}, `
      + `${[pub.missing_station_code && "code", pub.missing_station_name && "nom", pub.missing_capacity && "capacité", pub.missing_coordinates && "position"].filter(Boolean).join(", ")} manquant pour ${nf.format(Math.max(pub.missing_station_code, pub.missing_station_name, pub.missing_capacity, pub.missing_coordinates))} stations.`
    : "Aucune publication incomplète.";
  document.getElementById("quality").innerHTML = `
    <div><span class="value">${completeness == null ? "–" : pct(completeness, 1)}</span><span class="label">des collectes prévues ont eu lieu</span>
      <span class="note">${nf.format(t.runs ?? 0)} collectes, sur les heures complètes.</span></div>
    <div><span class="value">${nf.format(q.now.stale)}</span><span class="label">stations installées muettes depuis plus de 2 h</span>
      <span class="note">Dernier signal trop ancien au relevé le plus récent.</span></div>
    <div><span class="value">${nf.format(q.now.over_capacity)}</span><span class="label">stations au-delà de leur capacité</span>
      <span class="note">Plus de vélos et de places libres que la capacité publiée.</span></div>
    <div><span class="value">${nf.format(q.publications.length)}</span><span class="label">publications incomplètes de la liste des stations</span>
      <span class="note">${pubNote}</span></div>`;

  const el = document.getElementById("chart-runs");
  const rows = q.hourly.map((d) => ({ ...d, hour: new Date(d.hour) }));
  if (!rows.length) return;
  el.replaceChildren(
    Plot.plot({
      width: el.clientWidth || 900,
      height: 150,
      marginLeft: 54,
      marginRight: 96,
      style: { fontFamily: "inherit", fontSize: "13px" },
      x: { type: "time", label: null, ticks: (el.clientWidth || 900) < 600 ? d3.timeHour.every(12) : d3.timeHour.every(6), tickFormat: tickTime },
      y: { label: "Collectes par heure", domain: [0, 13], ticks: [0, 6, 12] },
      marks: [
        Plot.rectY(rows, {
          x1: "hour",
          x2: (d) => d3.timeHour.offset(d.hour, 1),
          y: "collection_runs",
          fill: (d) => (d.collection_runs < d.collection_runs_expected ? C.ink2 : C.mech),
          inset: 1,
        }),
        Plot.ruleY([12], { stroke: C.ink, strokeDasharray: "3,3" }),
        Plot.text([{ x: d3.timeHour.offset(rows.at(-1).hour, 1), y: 12 }], { x: "x", y: "y", text: () => "12 attendues", textAnchor: "start", dx: 6, fill: C.ink2 }),
        Plot.tip(rows, Plot.pointerX({
          x: "hour",
          y: "collection_runs",
          title: (d) => `${dayLabel(d.hour)}, ${d.hour.getHours()} h\n${d.collection_runs} collectes sur ${d.collection_runs_expected}\n${d.stale_installed_rows} états de stations muettes`,
        })),
      ],
    }),
  );
}

/* -------------------------------------------------------------- données */

function renderFreshness() {
  const el = document.getElementById("fresh");
  const text = document.getElementById("fresh-text");
  const now = state.now;
  if (!now?.ready) {
    text.textContent = "En attente du premier relevé transformé";
    el.classList.add("stale");
    return;
  }
  const loaded = new Date(now.last_loaded_at);
  const minutes = Math.max(0, Math.round((Date.now() - loaded.getTime()) / 60000));
  const relevé = new Date(now.current.feed_updated_at_local);
  const age = minutes < 1 ? "à l'instant" : minutes < 120 ? `il y a ${minutes} min` : `le ${dayLabel(loaded)} à ${hm(loaded)}`;
  text.textContent = minutes > 15
    ? `Pas de nouvelle collecte depuis ${minutes < 120 ? `${minutes} min` : `le ${dayLabel(loaded)} à ${hm(loaded)}`} : collecte arrêtée ?`
    : `Relevé de ${hm(relevé)}, collecté ${age}`;
  el.classList.toggle("stale", minutes > 15);
}

function showWaiting(message) {
  let box = document.querySelector(".waiting");
  if (!box) {
    box = document.createElement("div");
    box.className = "waiting";
    document.querySelector(".mapwrap").append(box);
  }
  box.innerHTML = `<p>${message}</p>`;
}

async function refreshLive() {
  try {
    const [now, stations] = await Promise.all([api("/api/now"), api("/api/stations")]);
    state.now = now;
    renderFreshness();
    if (!now.ready) {
      showWaiting("Les tables n'existent pas encore. Elles apparaissent après la première transformation dbt, au plus tard quinze minutes après le démarrage.");
      return;
    }
    document.querySelector(".waiting")?.remove();
    state.stations = stations.stations;
    state.byId = new globalThis.Map(state.stations.map((s) => [s.id, s]));
    document.getElementById("station-names").innerHTML = state.stations
      .map((s) => s.name).sort((a, b) => a.localeCompare(b, "fr")).map((n) => `<option value="${esc(n)}">`).join("");
    if (state.mapReady) map.getSource("stations").setData(stationsGeoJSON());
    else map.once("load", () => map.getSource("stations").setData(stationsGeoJSON()));
    if (state.selected == null) renderNetworkPanel();
  } catch (error) {
    showWaiting("Le tableau de bord n'arrive pas à joindre l'API. La base est peut-être en train de démarrer : la page réessaie toutes les minutes.");
    console.error(error);
  }
}

async function refreshAnalysis() {
  try {
    const [network, rankings, quality] = await Promise.all([api("/api/network"), api("/api/rankings"), api("/api/quality")]);
    state.network = network;
    drawPeriod();
    drawTypical();
    drawRankings(rankings);
    drawQuality(quality);
    state.quality = quality;
  } catch (error) {
    console.error(error);
  }
}

let resizeTimer;
addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    drawPeriod();
    drawTypical();
    if (state.quality) drawQuality(state.quality);
  }, 200);
});

await refreshLive();
await refreshAnalysis();
setInterval(refreshLive, 60_000);
setInterval(refreshAnalysis, 5 * 60_000);
setInterval(renderFreshness, 30_000);
