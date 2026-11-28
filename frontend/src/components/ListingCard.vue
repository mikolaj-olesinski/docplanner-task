<script setup lang="ts">
import { computed } from "vue";
import { formatArea, formatFloor, formatPerM2, formatPrice, formatRooms, photoUrl, type ListingSummary } from "../api";
import PhotoFrame from "./PhotoFrame.vue";

const props = defineProps<{ listing: ListingSummary }>();
const place = computed(() => [props.listing.district, props.listing.city].filter(Boolean).join(", "));
</script>

<template>
  <RouterLink :to="{ name: 'detail', params: { id: listing.id } }" class="card">
    <div class="thumb"><PhotoFrame :src="photoUrl(listing.mainPhoto)" :alt="listing.title" /></div>
    <div class="body">
      <p class="price">
        {{ formatPrice(listing.pricePln) }}
        <small v-if="formatPerM2(listing.pricePerM2Pln)">{{ formatPerM2(listing.pricePerM2Pln) }}</small>
      </p>
      <h2>{{ listing.title }}</h2>
      <p class="place">{{ place || "Lokalizacja nieznana" }}</p>
      <ul class="facts">
        <li>{{ formatArea(listing.areaM2) }}</li>
        <li>{{ formatRooms(listing.rooms) }}</li>
        <li v-if="listing.floor != null">{{ formatFloor(listing.floor) }}</li>
      </ul>
    </div>
  </RouterLink>
</template>
