<script setup lang="ts">
import { computed } from "vue";
import { favoriteIds, toggleFavorite } from "../account";
import { t } from "../locale";

const props = defineProps<{ id: number; title: string; label?: boolean }>();
const on = computed(() => favoriteIds.value.has(props.id));
const action = computed(() => on.value ? t("Usuń z ulubionych", "Remove from favorites") : t("Dodaj do ulubionych", "Add to favorites"));
</script>

<template>
  <button type="button" class="heart" :class="{ on, labelled: label }" :aria-pressed="on" :aria-label="`${action}: ${title}`" :title="action" @click.prevent.stop="toggleFavorite(id)">
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20.5s-7.5-4.6-9.3-9.3C1.5 7.8 3.7 4.5 7 4.5c2 0 3.6 1.1 5 3 1.4-1.9 3-3 5-3 3.3 0 5.5 3.3 4.3 6.7-1.8 4.7-9.3 9.3-9.3 9.3Z" /></svg>
    <span v-if="label">{{ on ? t("W ulubionych", "Saved to favorites") : t("Zapisz w ulubionych", "Save to favorites") }}</span>
  </button>
</template>

<style scoped>
.heart { display: inline-flex; align-items: center; gap: 8px; padding: 8px; border-radius: 99px; background: rgba(251, 252, 251, 0.94); border: 1px solid var(--line); color: var(--ink); line-height: 1; }
.heart:hover { border-color: var(--teal); }
.heart svg { width: 22px; height: 22px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linejoin: round; }
.heart.on { color: #b3402e; border-color: #b3402e; }
.heart.on svg { fill: currentColor; }
.heart.labelled { padding: 10px 16px; font-weight: 600; }
</style>
