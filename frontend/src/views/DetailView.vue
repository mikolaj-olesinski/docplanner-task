<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch, watchEffect } from "vue";
import { useRouter } from "vue-router";
import { ApiError, formatArea, formatDate, formatCondition, formatFact, formatFloor, formatMarket, formatPerM2, formatPrice, formatRooms, getListing, photoUrl, type ListingDetail } from "../api";
import { parseMarkdown } from "../markdown";
import { formatNumber, siteName, t } from "../locale";
import FavoriteButton from "../components/FavoriteButton.vue";
import PhotoFrame from "../components/PhotoFrame.vue";
// Leaflet is loaded only when the page has a map to show.
const ListingsMap = defineAsyncComponent(() => import("../components/ListingsMap.vue"));

const props = defineProps<{ id: string }>();
const listing = ref<ListingDetail | null>(null);
const error = ref<Error | null>(null);
const active = ref(0);
const router = useRouter();
// A shared link has no history to go back to, so fall back to the list.
const goBack = () => (window.history.state?.back ? router.back() : router.push("/"));

watchEffect(() => {
  const title = listing.value?.title ?? t("Oferta", "Listing");
  document.title = `${title} · ${siteName.value}`;
});

watch(
  () => props.id,
  async (id, _old, onCleanup) => {
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    listing.value = null;
    error.value = null;
    active.value = 0;
    try {
      listing.value = await getListing(id, controller.signal);
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      error.value = e as Error;
    }
  },
  { immediate: true },
);

// Fall back to the main photo when the offer has no gallery.
const urls = computed(() => {
  const l = listing.value;
  if (!l) return [];
  const fromGallery = l.photos.map((p) => photoUrl(p)).filter((u): u is string => !!u);
  const main = photoUrl(l.mainPhoto);
  return fromGallery.length ? fromGallery : main ? [main] : [];
});
const place = computed(() => [listing.value?.district, listing.value?.city].filter(Boolean).join(", "));
// Only web links are shown: a stored "javascript:" URL must never become a clickable link.
const sourceHref = computed(() => {
  try {
    const url = new URL(listing.value?.sourceUrl ?? "");
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
});
const sourceName = computed(() => ({ otodom: "Otodom", olx: "OLX" })[listing.value?.source ?? ""] ?? listing.value?.source);
// Tidy Markdown when the offer was processed, otherwise the original text in paragraphs.
const blocks = computed(() => {
  const l = listing.value;
  if (l?.descriptionMarkdown) return parseMarkdown(l.descriptionMarkdown);
  return (l?.description ?? "").split(/\n{2,}/).filter((p) => p.trim()).map((p) => ({ list: false, items: [[{ text: p, bold: false }]] }));
});
// The page's own offer as the only point of the map; offers without coordinates have no map.
const mapPoints = computed(() => {
  const l = listing.value;
  return l && l.latitude != null && l.longitude != null
    ? [{ id: l.id, title: l.title, latitude: l.latitude, longitude: l.longitude, pricePln: l.pricePln, areaM2: l.areaM2, rooms: l.rooms }]
    : [];
});
const facts = computed(() => {
  const f = listing.value?.features;
  if (!f) return [];
  const rows = [
    [t("Balkon / taras", "Balcony / terrace"), formatFact(f.balcony)],
    [t("Parking / garaż", "Parking / garage"), formatFact(f.parking)],
    [t("Winda", "Elevator"), formatFact(f.elevator)],
  ];
  if (f.monthlyFeePln != null) {
    const fee = formatNumber(f.monthlyFeePln, { maximumFractionDigits: 2 });
    rows.push([t("Czynsz", "Monthly fee"), t(`${fee} zł / mies.`, `${fee} PLN / month`)]);
  }
  const condition = formatCondition(f.condition);
  if (condition) rows.push([t("Stan", "Condition"), condition]);
  return [...rows, ...f.highlights.map((h) => [h.label, h.value])];
});

function step(delta: number) {
  const n = urls.value.length;
  if (n) active.value = (active.value + delta + n) % n;
}
function onKey(e: KeyboardEvent) {
  if (e.key === "ArrowLeft") step(-1);
  else if (e.key === "ArrowRight") step(1);
}
</script>

<template>
  <section class="detail">
    <RouterLink to="/" class="back" @click.prevent="goBack">← {{ t("Wróć do listy", "Back to listings") }}</RouterLink>

    <p v-if="error" class="state error" role="alert">
      {{ error instanceof ApiError && error.status === 404 ? t("Nie znaleziono tej oferty.", "Listing not found.") : t("Nie udało się pobrać oferty.", "Couldn't load the listing.") }}
      <RouterLink to="/">{{ t("Przejdź do listy ofert", "Browse listings") }}</RouterLink>
    </p>
    <p v-else-if="!listing" class="state" role="status">{{ t("Ładowanie…", "Loading…") }}</p>

    <template v-else>
      <div class="detail-grid">
        <div class="gallery" tabindex="0" role="group" :aria-roledescription="t('galeria', 'gallery')" :aria-label="t('Zdjęcia oferty', 'Listing photos')" @keydown="onKey">
          <div class="stage">
            <PhotoFrame :src="urls[active] ?? null" :alt="listing.title" />
            <template v-if="urls.length > 1">
              <button type="button" class="nav prev" :aria-label="t('Poprzednie zdjęcie', 'Previous photo')" @click="step(-1)">‹</button>
              <button type="button" class="nav next" :aria-label="t('Następne zdjęcie', 'Next photo')" @click="step(1)">›</button>
              <span class="counter" aria-live="polite">{{ active + 1 }} / {{ urls.length }}</span>
            </template>
          </div>
          <ul v-if="urls.length > 1" class="thumbs">
            <li v-for="(u, i) in urls" :key="u">
              <button type="button" :class="{ on: i === active }" :aria-label="t(`Zdjęcie ${i + 1}`, `Photo ${i + 1}`)" :aria-current="i === active" @click="active = i">
                <img :src="u" alt="" loading="lazy" />
              </button>
            </li>
          </ul>
        </div>

        <aside class="summary">
          <p class="price">
            {{ formatPrice(listing.pricePln) }}
            <small v-if="formatPerM2(listing.pricePerM2Pln)">{{ formatPerM2(listing.pricePerM2Pln) }}</small>
          </p>
          <h1>{{ listing.title }}</h1>
          <p class="place">{{ place || t("Lokalizacja nieznana", "Location unknown") }}</p>
          <p v-if="listing.authorName" class="place">{{ t(`Dodano przez: ${listing.authorName}`, `Posted by ${listing.authorName}`) }}</p>
          <dl class="specs">
            <div><dt>{{ t("Powierzchnia", "Area") }}</dt><dd>{{ formatArea(listing.areaM2) }}</dd></div>
            <div><dt>{{ t("Pokoje", "Rooms") }}</dt><dd>{{ formatRooms(listing.rooms) }}</dd></div>
            <div><dt>{{ t("Piętro", "Floor") }}</dt><dd>{{ formatFloor(listing.floor) }}</dd></div>
            <div><dt>{{ t("Rynek", "Market") }}</dt><dd>{{ formatMarket(listing.market) }}</dd></div>
            <div><dt>{{ t("Opublikowano", "Published") }}</dt><dd>{{ formatDate(listing.publishedAt) }}</dd></div>
          </dl>
          <FavoriteButton :id="listing.id" :title="listing.title" label />
          <a v-if="sourceHref" class="primary link-button" :href="sourceHref" target="_blank" rel="noopener noreferrer">{{ t(`Zobacz ofertę w ${sourceName}`, `View listing on ${sourceName}`) }}</a>
        </aside>
      </div>

      <section v-if="facts.length" class="features" aria-labelledby="features-title">
        <h2 id="features-title">{{ t("Najważniejsze cechy", "Key features") }}</h2>
        <p class="muted note">{{ t("Odczytane z opisu oferty przez model językowy. „Brak informacji” znaczy, że opis o tym nie mówi.", 'A language model extracted these facts from the listing description. “Unknown” means the description did not mention it.') }}</p>
        <dl class="specs">
          <div v-for="[label, value] in facts" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
        </dl>
      </section>

      <section v-if="mapPoints.length" class="location" aria-labelledby="location-title">
        <h2 id="location-title">{{ t("Lokalizacja", "Location") }}</h2>
        <p class="muted note">{{ t("Portale podają przybliżone położenie, więc pinezka może być oddalona od budynku.", "Listing sites provide approximate locations, so the pin may be some distance from the building.") }}</p>
        <ListingsMap :points="mapPoints" single />
      </section>

      <article class="description">
        <h2>{{ t("Opis", "Description") }}</h2>
        <template v-if="blocks.length">
          <template v-for="(b, i) in blocks" :key="i">
            <ul v-if="b.list">
              <li v-for="(item, j) in b.items" :key="j"><template v-for="(part, k) in item" :key="k"><strong v-if="part.bold">{{ part.text }}</strong><template v-else>{{ part.text }}</template></template></li>
            </ul>
            <p v-else><template v-for="(part, k) in b.items[0]" :key="k"><strong v-if="part.bold">{{ part.text }}</strong><template v-else>{{ part.text }}</template></template></p>
          </template>
        </template>
        <p v-else class="muted">{{ t("Ogłoszeniodawca nie dodał opisu.", "The poster did not provide a description.") }}</p>
      </article>
    </template>
  </section>
</template>
