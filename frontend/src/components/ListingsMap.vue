<script setup lang="ts">
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { formatArea, formatPerM2, formatPrice, formatRooms, type MapPoint } from "../api";
import { locale, t } from "../locale";

// With `single` the map shows one place (the offer page): no popup and no scroll zoom.
const props = defineProps<{ points: MapPoint[]; single?: boolean }>();
const router = useRouter();
const el = ref<HTMLDivElement>();
let map: L.Map | undefined;
let layer: L.LayerGroup | undefined;
let zoom: L.Control.Zoom | undefined;
const markers = new Map<MapPoint, { marker: L.Marker; showPrice: boolean }>();
const priceSize: L.PointTuple = [112, 42];
const priceAnchor: L.PointTuple = [56, 49];
const dotIcon = L.divIcon({ className: "pin pin-dot", iconSize: [24, 24], popupAnchor: [0, -8] });

function unitPrice(point: MapPoint) {
  const { pricePln, areaM2 } = point;
  return pricePln !== null && pricePln > 0 && areaM2 !== null && areaM2 > 0
    ? formatPerM2(pricePln / areaM2)
    : null;
}

function priceIcon(point: MapPoint) {
  const label = document.createElement("div");
  const price = document.createElement("strong");
  price.textContent = formatPrice(point.pricePln);
  label.append(price);

  const perM2 = unitPrice(point);
  if (perM2) {
    const unit = document.createElement("span");
    unit.className = "pin-unit";
    unit.textContent = perM2;
    label.append(unit);
  }

  return L.divIcon({
    className: "pin pin-price",
    html: label,
    iconSize: priceSize,
    iconAnchor: priceAnchor,
    popupAnchor: [0, -priceAnchor[1]],
  });
}

function popup(point: MapPoint) {
  // Built from DOM nodes, so an offer title is never read as HTML.
  const root = document.createElement("div");
  root.className = "map-popup-body";

  const title = document.createElement("h2");
  title.className = "map-popup-title";
  title.textContent = point.title;
  const price = document.createElement("strong");
  price.className = "map-popup-price";
  price.textContent = formatPrice(point.pricePln);
  root.append(title, price);

  const perM2 = unitPrice(point);
  if (perM2) {
    const unit = document.createElement("div");
    unit.className = "map-popup-unit";
    unit.textContent = perM2;
    root.append(unit);
  }

  const facts = [];
  if (point.areaM2 != null) facts.push(formatArea(point.areaM2));
  if (point.rooms != null) facts.push(formatRooms(point.rooms));
  if (facts.length) {
    const summary = document.createElement("div");
    summary.className = "map-popup-facts";
    summary.textContent = facts.join(" · ");
    root.append(summary);
  }

  const link = document.createElement("a");
  const to = router.resolve({ name: "detail", params: { id: point.id } });
  link.className = "primary map-popup-link";
  link.href = to.href;
  link.textContent = t("Zobacz ofertę", "View listing");
  link.addEventListener("click", (e) => {
    if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    router.push(to);
  });
  root.append(link);
  return root;
}

function updatePinLabel(point: MapPoint, marker: L.Marker) {
  const label = [point.title, formatPrice(point.pricePln), unitPrice(point)].filter(Boolean).join(" · ");
  marker.getElement()?.setAttribute("aria-label", label);
}

function arrangePins() {
  if (!map) return;
  const placed: L.Bounds[] = [];

  for (const [point, entry] of markers) {
    const at = map.latLngToLayerPoint(entry.marker.getLatLng());
    const left = at.x - priceAnchor[0] - 4;
    const top = at.y - priceAnchor[1] - 4;
    const bounds = L.bounds([left, top], [left + priceSize[0] + 8, top + priceSize[1] + 8]);
    const showPrice = !placed.some((label) => label.intersects(bounds));
    if (showPrice) placed.push(bounds);
    if (showPrice === entry.showPrice) continue;

    entry.showPrice = showPrice;
    entry.marker.setIcon(showPrice ? priceIcon(point) : dotIcon);
    updatePinLabel(point, entry.marker);
    entry.marker.getElement()?.classList.toggle("pin-active", entry.marker.isPopupOpen());
  }
}

function localizePopup(popup: L.Popup) {
  popup.getElement()?.querySelector(".leaflet-popup-close-button")
    ?.setAttribute("aria-label", t("Zamknij okno mapy", "Close map popup"));
}

function updateLabels() {
  if (!map) return;
  zoom?.remove();
  zoom = L.control.zoom({
    zoomInTitle: t("Powiększ", "Zoom in"),
    zoomOutTitle: t("Pomniejsz", "Zoom out"),
  }).addTo(map);

  for (const [point, { marker, showPrice }] of markers) {
    if (showPrice) marker.setIcon(priceIcon(point));
    updatePinLabel(point, marker);
    const active = marker.isPopupOpen() ? marker.getPopup() : undefined;
    if (active) {
      active.setContent(() => popup(point));
      localizePopup(active);
      marker.getElement()?.classList.add("pin-active");
    }
  }
}

function draw() {
  if (!map || !layer) return;
  layer.clearLayers();
  markers.clear();
  const bounds = L.latLngBounds([]);
  for (const point of props.points) {
    const at = L.latLng(point.latitude, point.longitude);
    bounds.extend(at);
    const marker = props.single
      ? L.marker(at, { icon: L.divIcon({ className: "pin pin-single", iconSize: [22, 22] }), keyboard: false })
      : L.marker(at, { icon: dotIcon, title: point.title, riseOnHover: true })
          .bindPopup(() => popup(point), {
            className: "listing-map-popup",
            minWidth: 194,
            maxWidth: 226,
            autoPanPadding: [14, 14],
          })
          .on("popupopen", (event: L.PopupEvent) => {
            localizePopup(event.popup);
            marker.getElement()?.classList.add("pin-active");
          })
          .on("popupclose", () => marker.getElement()?.classList.remove("pin-active"));
    marker.addTo(layer);
    if (!props.single) {
      markers.set(point, { marker, showPrice: false });
      updatePinLabel(point, marker);
    }
  }
  if (!bounds.isValid()) return;
  if (props.single) map.setView(bounds.getCenter(), 15);
  else {
    map.fitBounds(bounds, { padding: [62, 54], maxZoom: 15 });
    arrangePins();
  }
}

onMounted(() => {
  map = L.map(el.value!, {
    scrollWheelZoom: !props.single,
    zoomControl: false,
    // Leaflet can finish an animated zoom after switching back to the list destroys the map.
    zoomAnimation: false,
  }).setView([50.0647, 19.945], 12);
  map.on("zoomend resize", arrangePins);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  layer = L.layerGroup().addTo(map);
  updateLabels();
  draw();
});
onBeforeUnmount(() => map?.remove());
watch(() => props.points, draw);
watch(locale, updateLabels);
</script>

<template>
  <div ref="el" class="map" :class="{ single }" role="region" :aria-label="single ? t('Mapa lokalizacji oferty', 'Listing location map') : t('Mapa ofert', 'Listings map')"></div>
</template>
