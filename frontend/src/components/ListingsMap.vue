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
const markers = new Map<MapPoint, L.Marker>();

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
    iconSize: [110, 40],
    iconAnchor: [55, 44],
  });
}

function popup(point: MapPoint) {
  // Built from DOM nodes, so an offer title is never read as HTML.
  const root = document.createElement("div");
  const link = document.createElement("a");
  const to = router.resolve({ name: "detail", params: { id: point.id } });
  link.href = to.href;
  link.textContent = point.title;
  link.addEventListener("click", (e) => {
    e.preventDefault();
    router.push(to);
  });
  const price = document.createElement("strong");
  price.textContent = formatPrice(point.pricePln);
  const facts = document.createElement("div");
  facts.textContent = [formatArea(point.areaM2), formatRooms(point.rooms)].join(" · ");
  const total = document.createElement("div");
  total.append(price);
  const perM2 = unitPrice(point);
  if (perM2) {
    const unit = document.createElement("div");
    unit.className = "map-popup-unit";
    unit.textContent = perM2;
    total.append(unit);
  }
  root.append(total, link, facts);
  return root;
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

  for (const [point, marker] of markers) {
    marker.setIcon(priceIcon(point));
    const active = marker.isPopupOpen() ? marker.getPopup() : undefined;
    if (active) {
      active.setContent(() => popup(point));
      localizePopup(active);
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
      : L.marker(at, { icon: priceIcon(point), title: point.title, riseOnHover: true })
          .bindPopup(() => popup(point))
          .on("popupopen", (event: L.PopupEvent) => localizePopup(event.popup));
    if (!props.single) markers.set(point, marker);
    marker.addTo(layer);
  }
  if (!bounds.isValid()) return;
  if (props.single) map.setView(bounds.getCenter(), 15);
  else map.fitBounds(bounds, { padding: [62, 54], maxZoom: 15 });
}

onMounted(() => {
  map = L.map(el.value!, {
    scrollWheelZoom: !props.single,
    zoomControl: false,
    // Leaflet can finish an animated zoom after switching back to the list destroys the map.
    zoomAnimation: false,
  }).setView([50.0647, 19.945], 12);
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
