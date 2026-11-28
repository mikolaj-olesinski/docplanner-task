<script setup lang="ts">
import ChatPanel from "./components/ChatPanel.vue";
</script>

<template>
  <header class="top">
    <RouterLink to="/" class="brand">Mieszkania <span>Kraków</span></RouterLink>
    <p class="note">Oferty z Otodom i OLX, dane lokalne</p>
  </header>
  <main><RouterView /></main>
  <ChatPanel />
</template>
