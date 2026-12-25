<template>
  <!-- Swipe mode: the swipe component wraps everything -->
  <HabitDoneSwipe
    v-if="isSwipeMode"
    :habit="habit"
    :loading="loading"
    @complete="$emit('complete', $event)"
    @revert="$emit('revert', $event)"
  >
    <div
      ref="cardRef"
      class="transition-opacity transition-shadow duration-200"
      :class="[
        densityPadding,
        tc.card.bg,
        tc.card.extra,
        // the overlaid Undo button: keep long reward names from running under it
        habit.completedToday ? 'pr-24' : '',
        { 'habit-card--won': wonToday },
      ]"
      :style="entranceStyle"
    >
      <HabitCardContent :habit="habit" :tc="tc" :streakClass="streakClass" :chance="chance" />
    </div>
  </HabitDoneSwipe>

  <!-- Standard mode: card with interaction component on left/right -->
  <div
    v-else
    ref="cardRef"
    class="transition-opacity transition-shadow duration-200"
    :class="[
      densityPadding,
      tc.card.rounded,
      tc.card.shadow,
      tc.card.border,
      tc.card.bg,
      tc.card.extra,
      habit.completedToday ? '' : tc.card.hoverBg,
      habit.completedToday ? '' : hoverClass,
      { 'habit-card--won': wonToday },
    ]"
    :style="entranceStyle"
  >
    <div class="flex items-center justify-between">
      <!-- Left interaction (checkbox) -->
      <component
        v-if="interactionProps.position === 'left'"
        :is="interactionComponent"
        :habit="habit"
        :loading="loading"
        v-bind="interactionProps"
        @complete="$emit('complete', $event)"
        @revert="$emit('revert', $event)"
      />

      <HabitCardContent :habit="habit" :tc="tc" :streakClass="streakClass" :chance="chance" />

      <!-- Right interaction (button, toggle) -->
      <component
        v-if="interactionProps.position === 'right'"
        :is="interactionComponent"
        :habit="habit"
        :loading="loading"
        v-bind="interactionProps"
        @complete="$emit('complete', $event)"
        @revert="$emit('revert', $event)"
      />
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from "vue";
import { useTheme } from "../composables/useTheme.js";
import { useThemeAnimation } from "../composables/useThemeAnimation.js";
import { useThemeInteraction } from "../composables/useThemeInteraction.js";
import HabitDoneSwipe from "./interactions/HabitDoneSwipe.vue";
import HabitCardContent from "./HabitCardContent.vue";

const props = defineProps({
  habit: { type: Object, required: true },
  loading: { type: Boolean, default: false },
  index: { type: Number, default: 0 },
  // { curve, cap } reward-chance curve from the dashboard view (feature 0049)
  chance: { type: Object, default: null },
});

defineEmits(["complete", "revert"]);

const cardRef = ref(null);
defineExpose({ cardRef });

const { themeConfig } = useTheme();
const tc = computed(() => themeConfig.value.classes);

const { getCardEntranceStyle, getStreakFireClass, hoverClass } = useThemeAnimation();
const { interactionComponent, interactionProps, isSwipeMode } = useThemeInteraction();

const entranceStyle = computed(() => getCardEntranceStyle(props.index));
const streakClass = computed(() => getStreakFireClass(props.habit.streak));

// Won a reward on today's roll: subtle warm border, no glow (issue #177).
const wonToday = computed(() => !!(props.habit.completedToday && props.habit.todayResult?.gotReward));

const densityPadding = computed(() => {
  const density = themeConfig.value.pageLayout?.density;
  if (density === 'spacious') return 'p-5';
  if (density === 'compact') return 'p-3';
  return 'p-4';
});
</script>

<style scoped>
/* Scoped selector (class + data attribute) outranks the theme's Tailwind border colour. */
.habit-card--won {
  border-color: var(--roll-won-card-border); /* light/dark values in app.css */
}
</style>
