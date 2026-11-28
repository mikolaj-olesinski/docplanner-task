<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { favoriteIds, epoch, start } from "../account";
import { getFavorites, getRecommendations, type ListingSummary, type Recommendation } from "../api";
import ListingCard from "../components/ListingCard.vue";

const items = ref<ListingSummary[] | null>(null);
const recommendations = ref<Recommendation[]>([]);
const error = ref("");

// A heart switched off here removes the card at once, without asking the server again.
const shown = computed(() => (items.value ?? []).filter((l) => favoriteIds.value.has(l.id)));

async function load() {
  error.value = "";
  items.value = null;
  try {
    await start();
    [items.value, recommendations.value] = await Promise.all([getFavorites(), getRecommendations()]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(() => (document.title = "Ulubione · Mieszkania Kraków"));
// Recommendations follow the favorites: reload them (without the full list) when a favorite is added or removed here.
watch(() => favoriteIds.value.size, async () => {
  if (items.value) recommendations.value = await getRecommendations().catch(() => recommendations.value);
});
watch(epoch, load, { immediate: true });
</script>

<template>
  <section class="favorites">
    <h1>Ulubione</h1>
    <p v-if="error" class="state error" role="alert">{{ error }} <button type="button" class="ghost" @click="load">Spróbuj ponownie</button></p>
    <p v-else-if="!items" class="state" role="status">Ładowanie…</p>
    <template v-else>
      <p v-if="!shown.length" class="state">
        Nie masz jeszcze ulubionych ofert. Kliknij serce na ofercie, aby ją tu zapisać. <RouterLink to="/">Przeglądaj oferty</RouterLink>
      </p>
      <div v-else class="grid"><ListingCard v-for="l in shown" :key="l.id" :listing="l" /></div>

      <section v-if="recommendations.length && shown.length" class="recommended" aria-labelledby="rec-title">
        <h2 id="rec-title">Polecane dla Ciebie</h2>
        <p class="muted">Oferty podobne do Twoich ulubionych: dzielnica, cena za m², metraż, liczba pokoi i wspólne udogodnienia.</p>
        <div class="grid">
          <ListingCard v-for="r in recommendations" :key="r.listing.id" :listing="r.listing">
            <ul class="why" :aria-label="`Dlaczego polecamy: ${r.listing.title}`">
              <li v-for="reason in r.reasons" :key="reason">{{ reason }}</li>
            </ul>
          </ListingCard>
        </div>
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
