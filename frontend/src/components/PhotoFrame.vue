<script setup lang="ts">
import { ref, watch } from "vue";
import { t } from "../locale";

const props = defineProps<{ src: string | null; alt: string }>();
const failed = ref(false);
watch(() => props.src, () => (failed.value = false));
</script>

<template>
  <img v-if="src && !failed" :src="src" :alt="alt" loading="lazy" @error="failed = true" />
  <div v-else class="no-photo" role="img" :aria-label="t(`Brak zdjęcia: ${alt}`, `No photo: ${alt}`)">
    <svg viewBox="0 0 120 80" aria-hidden="true">
      <path d="M10 70V34l25-14 25 14v36M60 70V44l25-10 25 10v26M4 70h112" />
      <path d="M26 46h6M26 56h6M72 54h6M92 54h6" />
    </svg>
    <span>{{ t("Brak zdjęcia", "No photo") }}</span>
  </div>
</template>
