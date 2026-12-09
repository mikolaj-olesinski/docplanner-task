<script setup lang="ts">
import { splitCitations, type CitedListing } from "../chat";
import type { Inline } from "../markdown";

defineProps<{ parts: Inline[]; cited: Map<number, CitedListing> }>();
</script>

<template>
  <component :is="part.bold ? 'strong' : 'span'" v-for="(part, p) in parts" :key="p">
    <template v-for="(piece, q) in splitCitations(part.text)" :key="q">
      <template v-if="'text' in piece">{{ piece.text }}</template>
      <!-- Only offers that a tool really returned become links; any other [#id] is dropped. -->
      <RouterLink v-else-if="cited.has(piece.id)" :to="{ name: 'detail', params: { id: piece.id } }" class="cite" :title="cited.get(piece.id)?.title">#{{ piece.id }}</RouterLink>
    </template>
  </component>
</template>

<style scoped>
.cite { color: var(--teal-dark); font-weight: 700; text-underline-offset: 3px; white-space: nowrap; }
.cite:hover { color: var(--ink); }
</style>
