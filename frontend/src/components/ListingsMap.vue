<script setup lang="ts">
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { formatArea, formatPrice, formatRooms, type MapPoint } from "../api";

// With `single` the map shows one place (the offer page): no popup and no scroll zoom.
const props = defineProps<{ points: MapPoint[]; single?: boolean }>();
const router = useRouter();
const el = ref<HTMLDivElement>();
let map: L.Map | undefined;
let layer: L.LayerGroup | undefined;

// "620 tys." on the pin; the exact price is in the popup.
const shortPrice = (v: number | null) => (v == null ? "?" : v >= 1_000_000 ? `${(v / 1_000_000).toFixed(2).replace(/\.?0+$/, "")} mln` : `${Math.round(v / 1000)} tys.`);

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
  root.append(price, document.createElement("br"), link, facts);
  return root;
}

function draw() {
  if (!map || !layer) return;
  layer.clearLayers();
  const bounds = L.latLngBounds([]);
  for (const point of props.points) {
    const at = L.latLng(point.latitude, point.longitude);
    bounds.extend(at);
    const marker = props.single
      ? L.marker(at, { icon: L.divIcon({ className: "pin pin-single", iconSize: [22, 22] }), keyboard: false })
      : L.marker(at, {
          icon: L.divIcon({ className: "pin", html: shortPrice(point.pricePln), iconSize: [76, 26], iconAnchor: [38, 26] }),
          title: point.title,
        }).bindPopup(() => popup(point));
    marker.addTo(layer);
  }
  if (!bounds.isValid()) return;
  if (props.single) map.setView(bounds.getCenter(), 15);
  else map.fitBounds(bounds, { padding: [32, 32], maxZoom: 15 });
}

onMounted(() => {
  map = L.map(el.value!, { scrollWheelZoom: !props.single }).setView([50.0647, 19.945], 12);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  layer = L.layerGroup().addTo(map);
  draw();
});
onBeforeUnmount(() => map?.remove());
watch(() => props.points, draw);
</script>

<template>
  <div ref="el" class="map" :class="{ single }" role="region" :aria-label="single ? 'Mapa lokalizacji oferty' : 'Mapa ofert'"></div>
</template>
