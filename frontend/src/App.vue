<script setup lang="ts">
import { onMounted } from "vue";
import { notice, start } from "./account";
import { locale, t } from "./locale";
import AccountMenu from "./components/AccountMenu.vue";
import ChatPanel from "./components/ChatPanel.vue";
import CookieNotice from "./components/CookieNotice.vue";

onMounted(start);
</script>

<template>
  <header class="top">
    <RouterLink to="/" class="brand">
      <template v-if="locale === 'en'"><span>Kraków</span> Apartments</template>
      <template v-else>Mieszkania <span>Kraków</span></template>
    </RouterLink>
    <p class="note">{{ t("Oferty użytkowników, Otodom i OLX", "Listings from users, Otodom and OLX") }}</p>
    <AccountMenu />
  </header>
  <p v-if="notice" class="notice" role="alert">{{ notice }}</p>
  <main><RouterView /></main>
  <ChatPanel />
  <CookieNotice />
</template>
