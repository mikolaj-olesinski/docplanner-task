<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ApiError, formatArea, formatDate, formatFloor, formatMarket, formatPerM2, formatPrice, formatRooms, getListing, photoUrl, type ListingDetail } from "../api";
import PhotoFrame from "../components/PhotoFrame.vue";

const props = defineProps<{ id: string }>();
const listing = ref<ListingDetail | null>(null);
const error = ref<{ status: number; message: string } | null>(null);
const active = ref(0);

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
      document.title = `${listing.value.title} · Mieszkania Kraków`;
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      error.value = { status: e instanceof ApiError ? e.status : 0, message: (e as Error).message };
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
const sourceName = computed(() => ({ otodom: "Otodom", olx: "OLX" })[listing.value?.source ?? ""] ?? listing.value?.source);
const paragraphs = computed(() => (listing.value?.description ?? "").split(/\n{2,}/).filter((p) => p.trim()));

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
    <RouterLink to="/" class="back" @click.prevent="$router.back()">← Wróć do listy</RouterLink>

    <p v-if="error" class="state error" role="alert">
      {{ error.status === 404 ? "Nie znaleziono tej oferty." : error.message }}
      <RouterLink to="/">Przejdź do listy ofert</RouterLink>
    </p>
    <p v-else-if="!listing" class="state" role="status">Ładowanie…</p>

    <template v-else>
      <div class="detail-grid">
        <div class="gallery" tabindex="0" role="group" aria-roledescription="galeria" aria-label="Zdjęcia oferty" @keydown="onKey">
          <div class="stage">
            <PhotoFrame :src="urls[active] ?? null" :alt="listing.title" />
            <template v-if="urls.length > 1">
              <button type="button" class="nav prev" aria-label="Poprzednie zdjęcie" @click="step(-1)">‹</button>
              <button type="button" class="nav next" aria-label="Następne zdjęcie" @click="step(1)">›</button>
              <span class="counter" aria-live="polite">{{ active + 1 }} / {{ urls.length }}</span>
            </template>
          </div>
          <ul v-if="urls.length > 1" class="thumbs">
            <li v-for="(u, i) in urls" :key="u">
              <button type="button" :class="{ on: i === active }" :aria-label="`Zdjęcie ${i + 1}`" :aria-current="i === active" @click="active = i">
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
          <p class="place">{{ place || "Lokalizacja nieznana" }}</p>
          <dl class="specs">
            <div><dt>Powierzchnia</dt><dd>{{ formatArea(listing.areaM2) }}</dd></div>
            <div><dt>Pokoje</dt><dd>{{ formatRooms(listing.rooms) }}</dd></div>
            <div><dt>Piętro</dt><dd>{{ formatFloor(listing.floor) }}</dd></div>
            <div><dt>Rynek</dt><dd>{{ formatMarket(listing.market) }}</dd></div>
            <div><dt>Opublikowano</dt><dd>{{ formatDate(listing.publishedAt) }}</dd></div>
          </dl>
          <a class="primary link-button" :href="listing.sourceUrl" target="_blank" rel="noopener noreferrer">Zobacz ofertę w {{ sourceName }}</a>
        </aside>
      </div>

      <article class="description">
        <h2>Opis</h2>
        <template v-if="paragraphs.length">
          <p v-for="(p, i) in paragraphs" :key="i">{{ p }}</p>
        </template>
        <p v-else class="muted">Ogłoszeniodawca nie dodał opisu.</p>
      </article>
    </template>
  </section>
</template>
