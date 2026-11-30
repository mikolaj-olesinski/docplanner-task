<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch, watchEffect } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ApiError, getFilters, getListings, getMap, type Filters, type MapPoint, type Page } from "../api";
import ListingCard from "../components/ListingCard.vue";
import { formatNumber, siteName, t } from "../locale";
// Leaflet is loaded only when the map is opened.
const ListingsMap = defineAsyncComponent(() => import("../components/ListingsMap.vue"));

const route = useRoute();
const router = useRouter();

const AMENITY_FIELDS = ["balcony", "parking", "elevator", "maxFee"] as const;
const FIELDS = ["q", "city", "district", "minPrice", "maxPrice", "minArea", "maxArea", "minRooms", "maxRooms", "market", ...AMENITY_FIELDS, "sort"] as const;
type Field = (typeof FIELDS)[number];

// The URL is the single source of truth, so a search can be shared and survives a reload.
const params = computed(() => {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(route.query)) {
    if (typeof value === "string" && value !== "") out[key] = value;
  }
  return out;
});
const isMap = computed(() => params.value.view === "map");
const page = computed(() => Math.max(1, Number(params.value.page) || 1));

const form = ref<Record<Field, string>>(Object.fromEntries(FIELDS.map((f) => [f, ""])) as Record<Field, string>);
function syncForm() {
  for (const f of FIELDS) form.value[f] = params.value[f] ?? "";
}
syncForm();

const filters = ref<Filters | null>(null);
const amenityFiltersUnavailable = computed(() => filters.value?.hasAmenityFilters === false);
const amenityFiltersApplied = computed(() => AMENITY_FIELDS.some((field) => params.value[field]));
const data = ref<Page | null>(null);
const points = ref<MapPoint[] | null>(null);
const error = ref<Error | null>(null);
const loading = ref(false);
const showFilters = ref(false);

watchEffect(() => { document.title = siteName.value; });

onMounted(async () => {
  try {
    filters.value = await getFilters();
  } catch {
    /* the list works without the filter hints */
  }
});

const districts = computed(() =>
  (filters.value?.districts ?? []).filter((d) => !form.value.city || d.city === form.value.city),
);

let controller: AbortController | undefined;
async function load() {
  controller?.abort();
  const mine = new AbortController();
  controller = mine;
  loading.value = true;
  error.value = null;
  try {
    if (isMap.value) {
      // The map shows every match, so paging and sorting do not apply.
      const { page: _page, sort: _sort, view: _view, ...filtersOnly } = params.value;
      points.value = await getMap(filtersOnly, mine.signal);
    } else {
      data.value = await getListings(params.value, mine.signal);
    }
  } catch (e) {
    if ((e as Error).name === "AbortError") return;
    data.value = null;
    points.value = null;
    error.value = e as Error;
  } finally {
    if (!mine.signal.aborted) loading.value = false;
  }
}
watch(params, () => { syncForm(); load(); }, { immediate: true });

function apply(extra: Record<string, string> = {}) {
  const query: Record<string, string> = {};
  for (const f of FIELDS) {
    // v-model on a number input yields a number, not a string.
    const value = String(form.value[f] ?? "").trim();
    if (value) query[f] = value;
  }
  if (isMap.value) query.view = "map";
  Object.assign(query, extra);
  router.push({ query });
}
function goToPage(p: number) {
  router.push({ query: { ...params.value, page: String(p) } });
  window.scrollTo({ top: 0 });
}
function reset() {
  router.push({ query: isMap.value ? { view: "map" } : {} });
}
function setView(view: "list" | "map") {
  const { page: _page, view: _view, ...rest } = params.value;
  router.push({ query: view === "map" ? { ...rest, view } : rest });
}
function onCityChange() {
  if (!districts.value.some((d) => d.district === form.value.district)) form.value.district = "";
}

const activeCount = computed(() => FIELDS.filter((f) => f !== "q" && f !== "sort" && params.value[f]).length);
const sortValue = computed({
  get: () => form.value.sort,
  set: (v: string) => { form.value.sort = v; apply(); },
});
const hasQuery = computed(() => !!params.value.q);

// Window of page numbers around the current page, with the first and last always reachable.
const pageList = computed(() => {
  const total = data.value?.totalPages ?? 0;
  const set = new Set([1, total, page.value - 1, page.value, page.value + 1]);
  const pages = [...set].filter((p) => p >= 1 && p <= total).sort((a, b) => a - b);
  const out: (number | null)[] = [];
  pages.forEach((p, i) => { if (i && p - pages[i - 1] > 1) out.push(null); out.push(p); });
  return out;
});
</script>

<template>
  <section class="list-page">
    <form class="search" role="search" @submit.prevent="apply()">
      <label class="visually-hidden" for="q">{{ t("Szukaj w tytule i opisie", "Search titles and descriptions") }}</label>
      <input id="q" v-model="form.q" type="search" :placeholder="t('Szukaj: balkon, garaż, Podgórze…', 'Search listings…')" autocomplete="off" />
      <button type="submit" class="primary">{{ t("Szukaj", "Search") }}</button>
      <button type="button" class="ghost filter-toggle" :aria-expanded="showFilters" aria-controls="filters" @click="showFilters = !showFilters">
        {{ t("Filtry", "Filters") }}<span v-if="activeCount"> ({{ activeCount }})</span>
      </button>
    </form>

    <div class="layout">
      <form id="filters" class="filters" :class="{ open: showFilters }" :aria-label="t('Filtry', 'Filters')" @submit.prevent="apply()">
        <fieldset>
          <legend>{{ t("Lokalizacja", "Location") }}</legend>
          <label>{{ t("Miasto", "City") }}
            <select v-model="form.city" @change="onCityChange">
              <option value="">{{ t("Wszystkie", "All") }}</option>
              <option v-for="c in filters?.cities" :key="c" :value="c">{{ c }}</option>
            </select>
          </label>
          <label>{{ t("Dzielnica", "District") }}
            <select v-model="form.district">
              <option value="">{{ t("Wszystkie", "All") }}</option>
              <option v-for="d in districts" :key="d.city + d.district" :value="d.district">{{ d.district }}</option>
            </select>
          </label>
        </fieldset>
        <fieldset>
          <legend>{{ t("Cena (zł)", "Price (PLN)") }}</legend>
          <div class="pair">
            <input v-model="form.minPrice" type="number" min="0" inputmode="numeric" :aria-label="t('Cena od', 'Minimum price')" :placeholder="t('od', 'Min')" />
            <input v-model="form.maxPrice" type="number" min="0" inputmode="numeric" :aria-label="t('Cena do', 'Maximum price')" :placeholder="t('do', 'Max')" />
          </div>
        </fieldset>
        <fieldset>
          <legend>{{ t("Powierzchnia (m²)", "Area (m²)") }}</legend>
          <div class="pair">
            <input v-model="form.minArea" type="number" min="0" step="any" inputmode="decimal" :aria-label="t('Powierzchnia od', 'Minimum area')" :placeholder="t('od', 'Min')" />
            <input v-model="form.maxArea" type="number" min="0" step="any" inputmode="decimal" :aria-label="t('Powierzchnia do', 'Maximum area')" :placeholder="t('do', 'Max')" />
          </div>
        </fieldset>
        <fieldset>
          <legend>{{ t("Liczba pokoi", "Rooms") }}</legend>
          <div class="pair">
            <input v-model="form.minRooms" type="number" min="1" inputmode="numeric" :aria-label="t('Pokoje od', 'Minimum rooms')" :placeholder="t('od', 'Min')" />
            <input v-model="form.maxRooms" type="number" min="1" inputmode="numeric" :aria-label="t('Pokoje do', 'Maximum rooms')" :placeholder="t('do', 'Max')" />
          </div>
        </fieldset>
        <fieldset>
          <legend>{{ t("Rynek", "Market") }}</legend>
          <label>
            <select v-model="form.market" :aria-label="t('Rynek', 'Market')">
              <option value="">{{ t("Pierwotny i wtórny", "New builds and resale") }}</option>
              <option value="primary">{{ t("Pierwotny", "New builds") }}</option>
              <option value="secondary">{{ t("Wtórny", "Resale") }}</option>
            </select>
          </label>
        </fieldset>
        <fieldset :disabled="amenityFiltersUnavailable && !amenityFiltersApplied" aria-describedby="amenity-filter-hint">
          <legend>{{ t("Udogodnienia", "Amenities") }}</legend>
          <label class="check"><input v-model="form.balcony" type="checkbox" true-value="true" false-value="" /> {{ t("Balkon lub taras", "Balcony or terrace") }}</label>
          <label class="check"><input v-model="form.parking" type="checkbox" true-value="true" false-value="" /> {{ t("Parking lub garaż", "Parking or garage") }}</label>
          <label class="check"><input v-model="form.elevator" type="checkbox" true-value="true" false-value="" /> {{ t("Winda", "Elevator") }}</label>
          <label>{{ t("Czynsz do (zł)", "Maximum monthly fee (PLN)") }}
            <input v-model="form.maxFee" type="number" min="0" inputmode="numeric" :placeholder="t('np. 700', 'e.g. 700')" />
          </label>
          <p id="amenity-filter-hint" class="hint">
            <template v-if="amenityFiltersUnavailable">
              {{ t("Brak odczytanych danych o udogodnieniach i czynszu.", "No amenity or monthly fee data is available.") }}
              <template v-if="amenityFiltersApplied">{{ t("Usuń wybrane filtry udogodnień, aby zobaczyć pozostałe oferty.", "Remove the selected amenity filters to see the other listings.") }}</template>
            </template>
            <template v-else>{{ t("Te filtry pomijają oferty bez odczytanej informacji, w tym oferty dodane przez użytkowników.", "These filters exclude listings without extracted data, including listings posted by users.") }}</template>
          </p>
        </fieldset>
        <div class="actions">
          <button type="submit" class="primary">{{ t("Zastosuj", "Apply") }}</button>
          <button type="button" class="ghost" @click="reset">{{ t("Wyczyść", "Clear") }}</button>
        </div>
      </form>

      <div class="results" :aria-busy="loading">
        <div class="bar">
          <p class="count" role="status">
            <template v-if="isMap && points">{{ formatNumber(points.length) }} {{ points.length === 1 ? t("oferta na mapie", "listing on the map") : t("ofert na mapie", "listings on the map") }}</template>
            <template v-else-if="data && !isMap">{{ formatNumber(data.totalItems) }} {{ data.totalItems === 1 ? t("oferta", "listing") : t("ofert", "listings") }}</template>
            <template v-else-if="loading">{{ t("Ładowanie…", "Loading…") }}</template>
          </p>
          <div class="views" role="group" :aria-label="t('Widok wyników', 'Results view')">
            <button type="button" class="ghost" :class="{ current: !isMap }" :aria-pressed="!isMap" @click="setView('list')">{{ t("Lista", "List") }}</button>
            <button type="button" class="ghost" :class="{ current: isMap }" :aria-pressed="isMap" @click="setView('map')">{{ t("Mapa", "Map") }}</button>
          </div>
          <label v-if="!isMap" class="sort">{{ t("Sortuj", "Sort") }}
            <select v-model="sortValue">
              <option value="">{{ hasQuery ? t("Najtrafniejsze", "Most relevant") : t("Najnowsze", "Newest") }}</option>
              <option v-if="hasQuery" value="newest">{{ t("Najnowsze", "Newest") }}</option>
              <option value="priceAsc">{{ t("Cena: od najniższej", "Price: lowest first") }}</option>
              <option value="priceDesc">{{ t("Cena: od najwyższej", "Price: highest first") }}</option>
              <option value="pricePerM2Asc">{{ t("Cena za m²: od najniższej", "Price per m²: lowest first") }}</option>
              <option value="areaDesc">{{ t("Powierzchnia: od największej", "Area: largest first") }}</option>
            </select>
          </label>
        </div>

        <p v-if="error" class="state error" role="alert">
          {{ error instanceof ApiError && error.status < 500 ? error.message : t("Nie udało się pobrać ofert.", "Couldn't load the listings.") }}
          <button type="button" class="ghost" @click="load">{{ t("Spróbuj ponownie", "Try again") }}</button>
        </p>
        <template v-else-if="isMap && points">
          <p v-if="!points.length" class="state">
            {{ t("Brak ofert z lokalizacją dla tych kryteriów.", "No listings with a map location match these filters.") }}
            <button type="button" class="ghost" @click="reset">{{ t("Wyczyść filtry", "Clear filters") }}</button>
          </p>
          <ListingsMap v-else :points="points" :class="{ stale: loading }" />
        </template>
        <template v-else-if="data && !isMap">
          <p v-if="!data.items.length" class="state">
            {{ t("Brak ofert dla tych kryteriów.", "No listings match these filters.") }}
            <button type="button" class="ghost" @click="reset">{{ t("Wyczyść filtry", "Clear filters") }}</button>
          </p>
          <div v-else class="grid" :class="{ stale: loading }">
            <ListingCard v-for="l in data.items" :key="l.id" :listing="l" />
          </div>
          <nav v-if="data.totalPages > 1" class="pager" :aria-label="t('Strony wyników', 'Results pages')">
            <button type="button" class="ghost" :disabled="page <= 1" @click="goToPage(page - 1)">{{ t("Poprzednia", "Previous") }}</button>
            <template v-for="(p, i) in pageList" :key="i">
              <span v-if="p === null" class="gap" aria-hidden="true">…</span>
              <button v-else type="button" :class="['ghost', { current: p === page }]" :aria-current="p === page ? 'page' : undefined" @click="goToPage(p)">{{ p }}</button>
            </template>
            <button type="button" class="ghost" :disabled="page >= data.totalPages" @click="goToPage(page + 1)">{{ t("Następna", "Next") }}</button>
          </nav>
        </template>
        <div v-else-if="loading && !isMap" class="grid skeleton" aria-hidden="true"><div v-for="n in 6" :key="n" class="card ghosted"></div></div>
      </div>
    </div>
  </section>
</template>
