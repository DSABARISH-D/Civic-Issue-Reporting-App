"use strict";

const byId = id => document.getElementById(id);
const api = document.querySelector("main").dataset;
const words = {
  en: {
    mapUnavailable: "Map unavailable. Enter coordinates or search by address.",
    streetUnavailable: "Street map unavailable. Coordinates still work.",
    copy: "Copy coordinates",
    move: "Move pin to confirm changes",
    outside: "Outside the demo street map. You can still use these coordinates.",
    checking: "Checking location…",
    near: "Near ",
    pin: "Map pin",
    unknown: "Unknown ward · Municipal review needed",
    lookupUnavailable: "Lookup unavailable",
    selectedStillWorks: "You can still use the selected coordinates.",
    copied: "Copied ",
    denied: "Permission denied.",
    locationUnavailable: "Location unavailable.",
    enter: " Enter coordinates or choose a point on the map.",
    waiting: "Waiting for your device…",
    accuracy: "Device accuracy about ",
    searching: "Searching…",
    noMatch: "No match. Try another landmark or enter coordinates.",
    searchUnavailable: "Search unavailable. Enter coordinates below.",
    loading: "Loading nearby reports…",
    oneReport: "1 public report nearby",
    reports: " public reports nearby",
    more: " · More available",
    nearbyUnavailable: "Nearby reports unavailable. Change a filter to retry.",
  },
  ta: {
    mapUnavailable: "வரைபடம் கிடைக்கவில்லை. ஆயங்கள் அல்லது முகவரியை உள்ளிடவும்.",
    streetUnavailable: "தெரு வரைபடம் கிடைக்கவில்லை. ஆயங்கள் இன்னும் செயல்படும்.",
    copy: "ஆயங்களை நகலெடுக்கவும்",
    move: "மாற்றத்தை உறுதிப்படுத்த குறியை நகர்த்தவும்",
    outside: "மாதிரி வரைபடத்திற்கு வெளியே உள்ளது. இந்த ஆயங்களைப் பயன்படுத்தலாம்.",
    checking: "இடம் சரிபார்க்கப்படுகிறது…",
    near: "அருகில் ",
    pin: "வரைபடக் குறி",
    unknown: "வார்டு தெரியவில்லை · நகராட்சி பரிசீலனை தேவை",
    lookupUnavailable: "இட விவரம் கிடைக்கவில்லை",
    selectedStillWorks: "தேர்ந்தெடுத்த ஆயங்களைப் பயன்படுத்தலாம்.",
    copied: "நகலெடுக்கப்பட்டது ",
    denied: "இட அனுமதி மறுக்கப்பட்டது.",
    locationUnavailable: "இடம் கிடைக்கவில்லை.",
    enter: " ஆயங்களை உள்ளிடவும் அல்லது வரைபடத்தில் தேர்ந்தெடுக்கவும்.",
    waiting: "உங்கள் சாதனத்திற்காக காத்திருக்கிறது…",
    accuracy: "சாதனத் துல்லியம் சுமார் ",
    searching: "தேடுகிறது…",
    noMatch: "இடம் கிடைக்கவில்லை. வேறு அடையாளம் அல்லது ஆயங்களை முயலவும்.",
    searchUnavailable: "தேடல் கிடைக்கவில்லை. ஆயங்களை உள்ளிடவும்.",
    loading: "அருகிலுள்ள புகார்கள் ஏற்றப்படுகின்றன…",
    oneReport: "அருகில் 1 பொது புகார்",
    reports: " பொது புகார்கள் அருகில்",
    more: " · மேலும் உள்ளன",
    nearbyUnavailable: "அருகிலுள்ள புகார்கள் கிடைக்கவில்லை. வடிகட்டியை மாற்றி முயலவும்.",
  },
}[api.language];
const town = {latitude: 11.51, longitude: 77.245};
const bounds = [[11.49, 77.22], [11.53, 77.27]];
const csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;
const usePin = byId("report-here");
let selected, map, pin, markers;
let hasStreets = true;
let groups = [];
let page = 1;
let requestNumber = 0;
let gpsRequest = 0;
let searchNumber = 0;

async function request(url, data) {
  const options = {signal: AbortSignal.timeout(10000), mode: "same-origin"};
  if (data) {
    options.method = "POST";
    options.headers = {"Content-Type": "application/json", "X-CSRFToken": csrf};
    options.body = JSON.stringify(data);
  }
  const response = await fetch(url, options);
  if (!response.ok) throw new Error("Request failed");
  return response.json();
}

function townZoom() {
  return byId("map").clientWidth < 490 ? 14 : 15;
}

function setupMap() {
  if (!window.L) {
    byId("map-status").textContent = words.mapUnavailable;
    document.querySelector(".map-frame").hidden = true;
    document.querySelector(".legend").hidden = true;
    return;
  }
  map = L.map("map", {minZoom: 13, maxZoom: 18, attributionControl: false});
  map.setView([town.latitude, town.longitude], townZoom());
  L.control.scale({imperial: false}).addTo(map);
  L.imageOverlay(byId("map").dataset.image, bounds)
    .on("error", () => {
      hasStreets = false;
      byId("map-status").textContent = words.streetUnavailable;
    }).addTo(map);
  markers = L.layerGroup().addTo(map);
  pin = L.marker(map.getCenter(), {
    draggable: true, autoPan: true, title: "Selected location", zIndexOffset: 1000,
    icon: L.divIcon({
      className: "pin-icon", html: '<div class="location-pin"></div>',
      iconSize: [34, 40], iconAnchor: [17, 39],
    }),
  }).addTo(map);
  map.on("click", event => placePin(event.latlng));
  pin.on("dragend", () => placePin(pin.getLatLng()));
  map.on("zoomend", drawGroups);
  new ResizeObserver(() => map.invalidateSize()).observe(byId("map"));
}

function placePin(position) {
  const point = position.wrap();
  selectPoint(point.lat, point.lng);
}

function selectPoint(latitude, longitude) {
  gpsRequest++;
  searchNumber++;
  byId("gps").disabled = false;
  byId("gps-status").textContent = "";
  byId("matches").replaceChildren();
  byId("address").value = "";
  byId("copy").textContent = words.copy;
  byId("copy").disabled = false;
  byId("latitude").value = latitude.toFixed(6);
  byId("longitude").value = longitude.toFixed(6);
  selected = {
    latitude: byId("latitude").valueAsNumber,
    longitude: byId("longitude").valueAsNumber,
  };
  if (usePin) usePin.disabled = false;
  if (map) {
    pin.setLatLng([selected.latitude, selected.longitude]);
    map.setView(pin.getLatLng(), map.getZoom(), {animate: false});
    if (hasStreets) {
      byId("map-status").textContent = L.latLngBounds(bounds).contains(pin.getLatLng())
        ? "" : words.outside;
    }
  }
  describePoint(selected);
  loadGroups();
}

async function describePoint(point) {
  byId("landmark").textContent = words.checking;
  byId("street").textContent = "";
  byId("ward").textContent = "";
  try {
    const place = await request(api.lookup, point);
    if (selected !== point) return;
    byId("landmark").textContent = place.landmark ? words.near + place.landmark : words.pin;
    byId("street").textContent = place.address || "";
    byId("ward").textContent = place.ward || words.unknown;
  } catch {
    if (selected === point) {
      byId("landmark").textContent = words.lookupUnavailable;
      byId("ward").textContent = words.selectedStillWorks;
    }
  }
}

usePin?.addEventListener("click", () => {
  window.parent.postMessage({
    type: "civic-pin", ...selected, address: byId("street").textContent,
  }, location.origin);
});

byId("coordinates").oninput = () => {
  if (usePin) usePin.disabled = true;
  byId("copy").disabled = true;
  byId("copy").textContent = words.move;
};
byId("coordinates").onsubmit = event => {
  event.preventDefault();
  selectPoint(byId("latitude").valueAsNumber, byId("longitude").valueAsNumber);
};

byId("copy").onclick = async () => {
  const point = selected;
  const text = point.latitude + ", " + point.longitude;
  try {
    await navigator.clipboard.writeText(text);
    if (selected === point) byId("copy").textContent = words.copied + text;
  } catch {
    if (selected === point) byId("copy").textContent = text;
  }
};

byId("gps").onclick = () => {
  const number = ++gpsRequest;
  const status = byId("gps-status");
  function failed(error) {
    if (number !== gpsRequest) return;
    byId("gps").disabled = false;
    const reason = error?.code === 1 ? words.denied : words.locationUnavailable;
    status.textContent = reason + words.enter;
  }
  if (!navigator.geolocation) return failed();
  byId("gps").disabled = true;
  status.textContent = words.waiting;
  navigator.geolocation.getCurrentPosition(({coords}) => {
    if (number !== gpsRequest) return;
    selectPoint(coords.latitude, coords.longitude);
    status.textContent = words.accuracy + Math.round(coords.accuracy) + " m.";
  }, failed, {enableHighAccuracy: true, timeout: 10000});
};

byId("address").oninput = () => {
  searchNumber++;
  byId("matches").replaceChildren();
};
byId("search").onsubmit = async event => {
  event.preventDefault();
  const number = ++searchNumber;
  const matches = byId("matches");
  matches.textContent = words.searching;
  try {
    const places = await request(api.search, {address: byId("address").value.trim()});
    if (number !== searchNumber) return;
    matches.textContent = places.length ? "" : words.noMatch;
    for (const place of places) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = place.name + " · " + place.address;
      button.onclick = () => selectPoint(place.latitude, place.longitude);
      matches.append(button);
    }
  } catch {
    if (number === searchNumber) matches.textContent = words.searchUnavailable;
  }
};

function label(id, value) {
  return Array.from(byId(id).options).find(item => item.value === value)?.text || value;
}

function reportList(rows, showLocation) {
  const list = document.createElement("ul");
  for (const row of rows) {
    const item = document.createElement("li");
    const category = label("category", row.category);
    const status = label("status", row.status);
    item.textContent = category + " (" + row.count + ") · " + status;
    if (showLocation) item.textContent += " · " + row.latitude + ", " + row.longitude;
    list.append(item);
  }
  return list;
}

function drawGroups() {
  if (!map) return;
  markers.clearLayers();
  const clusters = [];
  for (const row of groups) {
    const position = L.latLng(row.latitude, row.longitude);
    const pixel = map.latLngToLayerPoint(position);
    let cluster = clusters.find(item => item.pixel.distanceTo(pixel) < 46);
    if (!cluster) {
      cluster = {position, pixel, count: 0, rows: []};
      clusters.push(cluster);
    }
    cluster.count += row.count;
    cluster.rows.push(row);
  }
  for (const cluster of clusters) {
    const count = cluster.count;
    const icon = L.divIcon({className: "cluster", html: String(count), iconSize: [36, 36]});
    const marker = L.marker(cluster.position, {
      icon, title: count === 1 ? "1 public report" : count + " public reports",
    }).addTo(markers);
    const positions = cluster.rows.map(row => [row.latitude, row.longitude]);
    const extent = L.latLngBounds(positions);
    if (!extent.getNorthEast().equals(extent.getSouthWest()) && map.getZoom() < map.getMaxZoom()) {
      marker.on("click", () => map.fitBounds(extent, {padding: [50, 50]}));
    } else {
      marker.bindPopup(reportList(cluster.rows, false));
    }
  }
}

async function loadGroups(nextPage = false) {
  const number = ++requestNumber;
  const total = byId("total");
  const more = byId("more");
  if (!nextPage) {
    groups = [];
    page = 1;
    byId("groups").replaceChildren();
    drawGroups();
  }
  total.textContent = words.loading;
  more.hidden = true;
  // Keep the precise pin out of URLs, including pagination links.
  const snap = value => (Math.round(value * 500) / 500).toFixed(3);
  const params = new URLSearchParams({
    latitude: snap(selected.latitude), longitude: snap(selected.longitude),
    radius_m: byId("radius").value, page, page_size: 100,
  });
  for (const filter of ["category", "status"]) {
    if (byId(filter).value) params.set(filter, byId(filter).value);
  }
  try {
    const result = await request(api.nearby + "?" + params);
    if (number !== requestNumber) return;
    groups.push(...result.results);
    drawGroups();
    byId("groups").replaceChildren(...reportList(groups, true).children);
    const count = groups.reduce((sum, row) => sum + row.count, 0);
    total.textContent = count === 1 ? words.oneReport : count + words.reports;
    if (result.next) {
      total.textContent += words.more;
      more.hidden = false;
      page++;
    }
  } catch {
    if (number !== requestNumber) return;
    total.textContent = words.nearbyUnavailable;
    more.hidden = !nextPage;
  }
}

byId("filters").onchange = () => loadGroups();
byId("more").onclick = () => loadGroups(true);
byId("reset").onclick = () => {
  map.setZoom(townZoom(), {animate: false});
  selectPoint(town.latitude, town.longitude);
};

setupMap();
selectPoint(town.latitude, town.longitude);
