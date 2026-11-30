import { ref } from "vue";
import type { ListingSummary } from "./api";

/** Offers the visitor moved from the favorites page into the chat. The chat sends their ids with every question. */
export const MAX_ATTACHED = 5; // keep in step with MAX_ATTACHED in chat/app.py
export const DRAG_TYPE = "application/x-listing-ids";

export type AttachedOffer = Pick<ListingSummary, "id" | "title" | "pricePln" | "district">;

export const attached = ref<AttachedOffer[]>([]);
/** Raised each time something asks the chat to open (the button or a drop on the launcher). */
export const chatRequest = ref(0);
/** True while a card is being dragged, so the chat can show where to drop it. */
export const dragging = ref(false);

/** Adds offers up to the limit and opens the chat. Returns how many did not fit. */
export function attach(offers: AttachedOffer[]): number {
  let skipped = 0;
  for (const o of offers) {
    if (attached.value.some((a) => a.id === o.id)) continue;
    if (attached.value.length >= MAX_ATTACHED) skipped++;
    else attached.value = [...attached.value, { id: o.id, title: o.title, pricePln: o.pricePln, district: o.district }];
  }
  chatRequest.value++;
  return skipped;
}

export const detach = (id: number) => (attached.value = attached.value.filter((a) => a.id !== id));
export const clearAttached = () => (attached.value = []);
