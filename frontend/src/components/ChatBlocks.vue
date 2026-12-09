<script setup lang="ts">
import { formatArea, formatPrice } from "../api";
import type { ChatBlock, CitedListing, OfferColumn } from "../chat";
import { t } from "../locale";
import ChatInline from "./ChatInline.vue";
import { inline, parseMarkdown } from "../markdown";

defineProps<{ blocks: ChatBlock[]; cited: Map<number, CitedListing> }>();

const labels: Record<OfferColumn, () => string> = {
  price: () => t("Cena", "Price"),
  area: () => t("Metraż", "Area"),
  rooms: () => t("Pokoje", "Rooms"),
  district: () => t("Dzielnica", "District"),
  price_m2: () => t("zł/m²", "PLN/m²"),
};
const cell = (row: CitedListing & { price_m2: number | null }, column: OfferColumn) =>
  ({
    price: formatPrice(row.price_pln),
    area: formatArea(row.area_m2),
    rooms: row.rooms ?? "—",
    district: row.district ?? "—",
    price_m2: row.price_m2 == null ? "—" : `${row.price_m2.toLocaleString("pl-PL")}`,
  })[column];
</script>

<template>
  <template v-for="(block, b) in blocks" :key="b">
    <!-- Everything is rendered as Vue nodes, never as HTML. -->
    <template v-if="block.type === 'text'">
      <component :is="md.list ? 'ul' : 'p'" v-for="(md, m) in parseMarkdown(block.markdown)" :key="m">
        <component :is="md.list ? 'li' : 'span'" v-for="(item, k) in md.items" :key="k">
          <ChatInline :parts="item" :cited="cited" />
        </component>
      </component>
    </template>

    <component :is="block.type === 'numbered' ? 'ol' : 'ul'" v-else-if="block.type === 'bullets' || block.type === 'numbered'">
      <li v-for="(item, k) in block.items" :key="k"><ChatInline :parts="inline(item)" :cited="cited" /></li>
    </component>

    <div v-else-if="block.type === 'table'" class="table-wrap">
      <table>
        <thead><tr><th v-for="(column, c) in block.columns" :key="c" scope="col">{{ column }}</th></tr></thead>
        <tbody>
          <tr v-for="(row, r) in block.rows" :key="r">
            <td v-for="(value, c) in row" :key="c"><div class="clip" :title="value"><ChatInline :parts="inline(value)" :cited="cited" /></div></td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">{{ t("Oferta", "Listing") }}</th>
            <th v-for="column in block.columns" :key="column" scope="col">{{ labels[column]() }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in block.rows" :key="row.id">
            <td><div class="clip" :title="row.title"><RouterLink :to="{ name: 'detail', params: { id: row.id } }" class="cite">#{{ row.id }}</RouterLink> {{ row.title }}</div></td>
            <td v-for="column in block.columns" :key="column">{{ cell(row, column) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </template>
</template>

<style scoped>
.table-wrap { overflow-x: auto; margin: 0 0 6px; }
table { border-collapse: collapse; font-size: 0.85rem; }
th, td { padding: 4px 8px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
th { font-weight: 700; white-space: nowrap; }
td:first-child { min-width: 150px; }
td:not(:first-child) { white-space: nowrap; }
/* Long titles and cells are cut after two lines; the full text is in the tooltip. */
.clip { max-width: 190px; white-space: normal; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; }
.cite { color: var(--teal-dark); font-weight: 700; text-underline-offset: 3px; white-space: nowrap; }
.cite:hover { color: var(--ink); }
</style>
