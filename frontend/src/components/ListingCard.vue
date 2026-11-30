<script setup lang="ts">
import { computed } from "vue";
import { formatArea, formatFloor, formatPerM2, formatPrice, formatRooms, photoUrl, type ListingSummary } from "../api";
import { t } from "../locale";
import FavoriteButton from "./FavoriteButton.vue";
import PhotoFrame from "./PhotoFrame.vue";

const props = defineProps<{ listing: ListingSummary }>();
const place = computed(() => [props.listing.district, props.listing.city].filter(Boolean).join(", "));
</script>

<template>
  <!-- The heart is a sibling of the link: a button inside a link is not valid and is hard to use. -->
  <div class="card-wrap">
  <RouterLink :to="{ name: 'detail', params: { id: listing.id } }" class="card">
    <div class="thumb"><PhotoFrame :src="photoUrl(listing.mainPhoto)" :alt="listing.title" /></div>
    <div class="body">
      <p class="price">
        {{ formatPrice(listing.pricePln) }}
        <small v-if="formatPerM2(listing.pricePerM2Pln)">{{ formatPerM2(listing.pricePerM2Pln) }}</small>
      </p>
      <h2>{{ listing.title }}</h2>
      <p class="place">{{ place || t("Lokalizacja nieznana", "Location unknown") }}</p>
      <p v-if="listing.authorName" class="place">{{ t(`Dodano przez: ${listing.authorName}`, `Posted by ${listing.authorName}`) }}</p>
      <ul class="facts">
        <li>{{ formatArea(listing.areaM2) }}</li>
        <li>{{ formatRooms(listing.rooms) }}</li>
        <li v-if="listing.floor != null">{{ formatFloor(listing.floor) }}</li>
      </ul>
    </div>
  </RouterLink>
  <FavoriteButton class="fav" :id="listing.id" :title="listing.title" />
  <slot />
  </div>
</template>

<style scoped>
.card-wrap { position: relative; display: flex; flex-direction: column; }
.card-wrap > .card { flex: 1; }
.fav { position: absolute; top: 10px; right: 10px; }
</style>
