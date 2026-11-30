<script setup lang="ts">
import { computed, ref, watch, watchEffect } from "vue";
import { favoriteIds, epoch, start } from "../account";
import { getFavorites, getRecommendations, type ListingSummary, type Recommendation } from "../api";
import ListingCard from "../components/ListingCard.vue";
import { locale, siteName, t } from "../locale";

const items = ref<ListingSummary[] | null>(null);
const recommendations = ref<Recommendation[] | null>(null);
const recommendationsUnavailable = ref(false);
const failed = ref(false);

// A heart switched off here removes the card at once, without asking the server again.
const shown = computed(() => (items.value ?? []).filter((l) => favoriteIds.value.has(l.id)));

async function load() {
  failed.value = false;
  items.value = null;
  try {
    await start();
    items.value = await getFavorites();
  } catch {
    failed.value = true;
  }
}
watchEffect(() => { document.title = `${t("Ulubione", "Favorites")} · ${siteName.value}`; });
watch([items, favoriteIds], async ([favorites, ids], _, onCleanup) => {
  recommendations.value = null;
  recommendationsUnavailable.value = false;
  if (!favorites?.length || !ids.size) return;

  const controller = new AbortController();
  onCleanup(() => controller.abort());
  try {
    const result = await getRecommendations(controller.signal);
    if (!controller.signal.aborted) recommendations.value = result;
  } catch {
    if (!controller.signal.aborted) recommendationsUnavailable.value = true;
  }
});
watch(epoch, load, { immediate: true });

const amenityNames: Record<string, string> = { balkon: "balcony", parking: "parking", winda: "elevator" };

function localizedReason(reason: string) {
  if (locale.value === "pl") return reason;

  // The API uses the fixed Polish reason strings in Recommender.cs.
  const district = reason.match(/^ta sama dzielnica \((.+)\)$/);
  if (district) return `same district (${district[1]})`;
  const rooms = reason.match(/^tyle samo pokoi \((\d+)\)$/);
  if (rooms) return `same number of rooms (${rooms[1]})`;
  if (reason === "podobna cena za m²") return "similar price per m²";
  if (reason === "podobny metraż") return "similar area";
  const shared = reason.match(/^oba mają: (.+)$/);
  if (shared) {
    const amenities = shared[1].split(", ").map((name) => amenityNames[name] ?? name);
    return `both have ${amenities.join(", ")}`;
  }
  return reason;
}
</script>

<template>
  <section class="favorites">
    <h1>{{ t("Ulubione", "Favorites") }}</h1>
    <p v-if="failed" class="state error" role="alert">
      {{ t("Nie udało się pobrać ulubionych ofert.", "Couldn't load your favorites.") }}
      <button type="button" class="ghost" @click="load">{{ t("Spróbuj ponownie", "Try again") }}</button>
    </p>
    <p v-else-if="!items" class="state" role="status">{{ t("Ładowanie…", "Loading…") }}</p>
    <template v-else>
      <p v-if="!shown.length" class="state">
        {{ t("Nie masz jeszcze ulubionych ofert. Kliknij serce na ofercie, aby ją tu zapisać.", "You haven’t saved any favorites yet. Select the heart on a listing to save it here.") }}
        <RouterLink to="/">{{ t("Przeglądaj oferty", "Browse listings") }}</RouterLink>
      </p>
      <div v-else class="grid"><ListingCard v-for="l in shown" :key="l.id" :listing="l" /></div>

      <section v-if="shown.length && (recommendationsUnavailable || !recommendations || recommendations.length)" class="recommended" aria-labelledby="rec-title">
        <h2 id="rec-title">{{ t("Polecane dla Ciebie", "Recommended for you") }}</h2>
        <p v-if="recommendationsUnavailable" class="muted" role="status">{{ t("Nie udało się pobrać polecanych ofert.", "Couldn't load the recommendations.") }}</p>
        <p v-else-if="!recommendations" class="muted" role="status">{{ t("Ładowanie polecanych ofert…", "Loading recommendations…") }}</p>
        <template v-else>
          <p class="muted">{{ t("Oferty podobne do Twoich ulubionych: dzielnica, cena za m², metraż, liczba pokoi i wspólne udogodnienia.", "These listings are similar to your favorites in district, price per m², area, room count, or amenities.") }}</p>
          <div class="grid">
            <ListingCard v-for="r in recommendations" :key="r.listing.id" :listing="r.listing">
              <ul class="why" :aria-label="t(`Dlaczego polecamy: ${r.listing.title}`, `Why we recommend ${r.listing.title}`)">
                <li v-for="reason in r.reasons" :key="reason">{{ localizedReason(reason) }}</li>
              </ul>
            </ListingCard>
          </div>
        </template>
      </section>
    </template>
  </section>
</template>

<style scoped>
h1 { margin-bottom: 16px; }
.recommended { margin-top: 40px; }
.recommended h2 { margin-bottom: 4px; }
.recommended .muted { margin: 0 0 16px; }
.why { list-style: none; margin: 0; padding: 8px 14px 12px; background: var(--panel); border: 1px solid var(--line); border-top: 0; border-radius: 0 0 8px 8px; display: flex; flex-wrap: wrap; gap: 6px; font-size: 0.8rem; }
.why li { background: #e6ecea; border-radius: 99px; padding: 1px 10px; }
</style>
