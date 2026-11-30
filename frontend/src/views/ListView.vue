<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { getFilters, getListings, getMap, type Filters, type MapPoint, type Page } from "../api";
import ListingCard from "../components/ListingCard.vue";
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
const error = ref<string | null>(null);
const loading = ref(false);
const showFilters = ref(false);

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
    error.value = (e as Error).message;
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
      <label class="visually-hidden" for="q">Szukaj w tytule i opisie</label>
      <input id="q" v-model="form.q" type="search" placeholder="Szukaj: balkon, garaż, Podgórze…" autocomplete="off" />
      <button type="submit" class="primary">Szukaj</button>
      <button type="button" class="ghost filter-toggle" :aria-expanded="showFilters" aria-controls="filters" @click="showFilters = !showFilters">
        Filtry<span v-if="activeCount"> ({{ activeCount }})</span>
      </button>
    </form>

    <div class="layout">
      <form id="filters" class="filters" :class="{ open: showFilters }" aria-label="Filtry" @submit.prevent="apply()">
        <fieldset>
          <legend>Lokalizacja</legend>
          <label>Miasto
            <select v-model="form.city" @change="onCityChange">
              <option value="">Wszystkie</option>
              <option v-for="c in filters?.cities" :key="c" :value="c">{{ c }}</option>
            </select>
          </label>
          <label>Dzielnica
            <select v-model="form.district">
              <option value="">Wszystkie</option>
              <option v-for="d in districts" :key="d.city + d.district" :value="d.district">{{ d.district }}</option>
            </select>
          </label>
        </fieldset>
        <fieldset>
          <legend>Cena (zł)</legend>
          <div class="pair">
            <input v-model="form.minPrice" type="number" min="0" inputmode="numeric" aria-label="Cena od" placeholder="od" />
            <input v-model="form.maxPrice" type="number" min="0" inputmode="numeric" aria-label="Cena do" placeholder="do" />
          </div>
        </fieldset>
        <fieldset>
          <legend>Powierzchnia (m²)</legend>
          <div class="pair">
            <input v-model="form.minArea" type="number" min="0" step="any" inputmode="decimal" aria-label="Powierzchnia od" placeholder="od" />
            <input v-model="form.maxArea" type="number" min="0" step="any" inputmode="decimal" aria-label="Powierzchnia do" placeholder="do" />
          </div>
        </fieldset>
        <fieldset>
          <legend>Liczba pokoi</legend>
          <div class="pair">
            <input v-model="form.minRooms" type="number" min="1" inputmode="numeric" aria-label="Pokoje od" placeholder="od" />
            <input v-model="form.maxRooms" type="number" min="1" inputmode="numeric" aria-label="Pokoje do" placeholder="do" />
          </div>
        </fieldset>
        <fieldset>
          <legend>Rynek</legend>
          <label>
            <select v-model="form.market" aria-label="Rynek">
              <option value="">Pierwotny i wtórny</option>
              <option value="primary">Pierwotny</option>
              <option value="secondary">Wtórny</option>
            </select>
          </label>
        </fieldset>
        <fieldset :disabled="amenityFiltersUnavailable && !amenityFiltersApplied" aria-describedby="amenity-filter-hint">
          <legend>Udogodnienia</legend>
          <label class="check"><input v-model="form.balcony" type="checkbox" true-value="true" false-value="" /> Balkon lub taras</label>
          <label class="check"><input v-model="form.parking" type="checkbox" true-value="true" false-value="" /> Parking lub garaż</label>
          <label class="check"><input v-model="form.elevator" type="checkbox" true-value="true" false-value="" /> Winda</label>
          <label>Czynsz do (zł)
            <input v-model="form.maxFee" type="number" min="0" inputmode="numeric" placeholder="np. 700" />
          </label>
          <p id="amenity-filter-hint" class="hint">
            <template v-if="amenityFiltersUnavailable">
              Brak odczytanych danych o udogodnieniach i czynszu.
              <template v-if="amenityFiltersApplied">Usuń wybrane filtry udogodnień, aby zobaczyć pozostałe oferty.</template>
            </template>
            <template v-else>Te filtry pomijają oferty bez odczytanej informacji, w tym oferty dodane przez użytkowników.</template>
          </p>
        </fieldset>
        <div class="actions">
          <button type="submit" class="primary">Zastosuj</button>
          <button type="button" class="ghost" @click="reset">Wyczyść</button>
        </div>
      </form>

      <div class="results" :aria-busy="loading">
        <div class="bar">
          <p class="count" role="status">
            <template v-if="isMap && points">{{ points.length }} {{ points.length === 1 ? "oferta" : "ofert" }} na mapie</template>
            <template v-else-if="data && !isMap">{{ data.totalItems }} {{ data.totalItems === 1 ? "oferta" : "ofert" }}</template>
            <template v-else-if="loading">Ładowanie…</template>
          </p>
          <div class="views" role="group" aria-label="Widok wyników">
            <button type="button" class="ghost" :class="{ current: !isMap }" :aria-pressed="!isMap" @click="setView('list')">Lista</button>
            <button type="button" class="ghost" :class="{ current: isMap }" :aria-pressed="isMap" @click="setView('map')">Mapa</button>
          </div>
          <label v-if="!isMap" class="sort">Sortuj
            <select v-model="sortValue">
              <option value="">{{ hasQuery ? "Najtrafniejsze" : "Najnowsze" }}</option>
              <option v-if="hasQuery" value="newest">Najnowsze</option>
              <option value="priceAsc">Cena: od najniższej</option>
              <option value="priceDesc">Cena: od najwyższej</option>
              <option value="pricePerM2Asc">Cena za m²: od najniższej</option>
              <option value="areaDesc">Powierzchnia: od największej</option>
            </select>
          </label>
        </div>

        <p v-if="error" class="state error" role="alert">
          {{ error }} <button type="button" class="ghost" @click="load">Spróbuj ponownie</button>
        </p>
        <template v-else-if="isMap && points">
          <p v-if="!points.length" class="state">
            Brak ofert z lokalizacją dla tych kryteriów. <button type="button" class="ghost" @click="reset">Wyczyść filtry</button>
          </p>
          <ListingsMap v-else :points="points" :class="{ stale: loading }" />
        </template>
        <template v-else-if="data && !isMap">
          <p v-if="!data.items.length" class="state">
            Brak ofert dla tych kryteriów. <button type="button" class="ghost" @click="reset">Wyczyść filtry</button>
          </p>
          <div v-else class="grid" :class="{ stale: loading }">
            <ListingCard v-for="l in data.items" :key="l.id" :listing="l" />
          </div>
          <nav v-if="data.totalPages > 1" class="pager" aria-label="Strony wyników">
            <button type="button" class="ghost" :disabled="page <= 1" @click="goToPage(page - 1)">Poprzednia</button>
            <template v-for="(p, i) in pageList" :key="i">
              <span v-if="p === null" class="gap" aria-hidden="true">…</span>
              <button v-else type="button" :class="['ghost', { current: p === page }]" :aria-current="p === page ? 'page' : undefined" @click="goToPage(p)">{{ p }}</button>
            </template>
            <button type="button" class="ghost" :disabled="page >= data.totalPages" @click="goToPage(page + 1)">Następna</button>
          </nav>
        </template>
        <div v-else-if="loading && !isMap" class="grid skeleton" aria-hidden="true"><div v-for="n in 6" :key="n" class="card ghosted"></div></div>
      </div>
    </div>
  </section>
</template>
