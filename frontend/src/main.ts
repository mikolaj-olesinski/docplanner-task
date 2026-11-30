import "@fontsource-variable/figtree";
import { createApp } from "vue";
import { createRouter, createWebHistory } from "vue-router";
import App from "./App.vue";
import "./style.css";
import DetailView from "./views/DetailView.vue";
import FavoritesView from "./views/FavoritesView.vue";
import ListView from "./views/ListView.vue";
import OwnListingsView from "./views/OwnListingsView.vue";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "list", component: ListView },
    { path: "/moje-oferty", name: "own-listings", component: OwnListingsView },
    { path: "/ulubione", name: "favorites", component: FavoritesView },
    { path: "/oferty/:id(\\d+)", name: "detail", component: DetailView, props: true },
    { path: "/:rest(.*)*", redirect: "/" },
  ],
  scrollBehavior: (to, from, saved) => saved ?? (to.name === from.name ? undefined : { top: 0 }),
});

createApp(App).use(router).mount("#app");
