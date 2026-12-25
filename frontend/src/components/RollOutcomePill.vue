<template>
  <!-- Today's roll outcome on a completed habit (issue #177). The parent mounts
       this fresh when the habit flips to completed, with the result already set,
       so the fade runs on first render only via `appear` when `animate` is set.
       A card that loads already completed passes animate=false: no motion. -->
  <Transition name="roll-outcome" :appear="animate">
    <span
      v-if="visible"
      class="roll-outcome"
      :class="won ? 'roll-outcome--won' : 'roll-outcome--none'"
      :title="title"
      data-testid="roll-outcome"
    >
      <svg
        v-if="won"
        class="roll-outcome__icon"
        width="14"
        height="14"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
        data-testid="roll-outcome-icon"
      >
        <rect x="3" y="8" width="18" height="4" rx="1" />
        <path d="M12 8v13" />
        <path d="M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7" />
        <path d="M7.5 8a2.5 2.5 0 0 1 0-5C10 3 12 8 12 8s2-5 4.5-5a2.5 2.5 0 0 1 0 5" />
      </svg>
      <span class="roll-outcome__name" data-testid="roll-outcome-name">{{ name }}</span>
      <span class="roll-outcome__pct" data-testid="roll-outcome-pct">&nbsp;· {{ chance }}%</span>
    </span>
  </Transition>
</template>

<script setup>
import { computed } from "vue";

const props = defineProps({
  // { gotReward, rewardName, rolled } from the dashboard view, or null
  result: { type: Object, default: null },
  // the chance the roll ran at
  rewardChance: { type: Number, default: 0 },
  // fade in on mount: the habit was just completed while the page is open
  animate: { type: Boolean, default: false },
});

const chance = computed(() => Number(props.rewardChance) || 0);
const won = computed(() => !!props.result?.gotReward);

// No pill when no roll happened (0% or no rewards configured). Older payloads
// without `rolled` count a roll at a non-zero chance as a roll.
const visible = computed(() => {
  if (!props.result) return false;
  if (won.value) return true;
  if (typeof props.result.rolled === "boolean") return props.result.rolled;
  return chance.value > 0;
});

// A won reward may have been deleted since (the log keeps no name then).
const name = computed(() => (won.value ? props.result.rewardName || "Reward won" : "No reward"));

const title = computed(() => `${name.value} · ${chance.value}%`);
</script>

<style scoped>
.roll-outcome {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  max-width: 100%;
  padding: 3px 8px;
  border-radius: 6px;
  font-size: 0.75rem;
  line-height: 1rem;
  white-space: nowrap;
}

/* Calm, no red: the habit was still completed. Colours per light/dark theme in app.css. */
.roll-outcome--none {
  background: var(--roll-none-bg);
  border: 1px solid transparent;
  color: var(--roll-none-text);
}

/* Warm amber, so it does not clash with the green Done buttons. */
.roll-outcome--won {
  background: var(--roll-won-bg);
  border: 1px solid var(--roll-won-border);
  color: var(--roll-won-text);
  font-weight: 500;
}

.roll-outcome__icon {
  flex-shrink: 0;
  margin-right: 4px;
}

/* Long reward names truncate; the full name is in the pill's title. */
.roll-outcome__name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.roll-outcome__pct {
  flex-shrink: 0;
}

.roll-outcome--won .roll-outcome__pct {
  opacity: var(--roll-won-pct-opacity);
}

.roll-outcome-enter-active {
  transition:
    opacity 180ms cubic-bezier(0.23, 1, 0.32, 1),
    transform 180ms cubic-bezier(0.23, 1, 0.32, 1);
}

.roll-outcome-enter-from {
  opacity: 0;
  transform: translateY(2px);
}

@media (prefers-reduced-motion: reduce) {
  .roll-outcome-enter-active {
    transition: none;
  }

  .roll-outcome-enter-from {
    transform: none;
  }
}
</style>
