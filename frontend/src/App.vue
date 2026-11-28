<script setup lang="ts">
import { onMounted } from "vue";
import { notice, start } from "./account";
import AccountMenu from "./components/AccountMenu.vue";
import ChatPanel from "./components/ChatPanel.vue";
import CookieNotice from "./components/CookieNotice.vue";

onMounted(start);
</script>

<template>
  <header class="top">
    <RouterLink to="/" class="brand">Mieszkania <span>Kraków</span></RouterLink>
    <p class="note">Oferty z Otodom i OLX, dane lokalne</p>
    <AccountMenu />
  </header>
  <p v-if="notice" class="notice" role="alert">{{ notice }}</p>
  <main><RouterView /></main>
  <ChatPanel />
  <CookieNotice />
</template>
