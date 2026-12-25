import { describe, expect, it, vi } from "vitest";
import { computed, ref } from "vue";
import { mount } from "@vue/test-utils";

const swipe = ref(false);

vi.mock("../src/composables/useTheme.js", () => ({
  useTheme: () => ({
    themeConfig: computed(() => ({
      classes: {
        card: { bg: "bg-card", border: "border border-border", rounded: "rounded", shadow: "", extra: "", hoverBg: "" },
        badge: { base: "" },
        button: { rounded: "", padding: "", secondary: "" },
      },
      habitCard: { oddsStyle: "badge" },
      pageLayout: {},
    })),
  }),
}));

vi.mock("../src/composables/useThemeAnimation.js", () => ({
  useThemeAnimation: () => ({
    getCardEntranceStyle: () => ({}),
    getStreakFireClass: () => "",
    hoverClass: "",
  }),
}));

vi.mock("../src/composables/useThemeInteraction.js", () => ({
  useThemeInteraction: () => ({
    interactionComponent: computed(() => ({ template: '<button data-testid="action">Undo</button>' })),
    interactionProps: computed(() => ({ position: "right" })),
    isSwipeMode: swipe,
  }),
}));

const { default: HabitCard } = await import("../src/components/HabitCard.vue");

const baseHabit = { id: 1, name: "Morning walk", streak: 3, rewardChance: 25, completedToday: true };

function mountCard(habit) {
  return mount(HabitCard, { props: { habit: { ...baseHabit, ...habit } } });
}

describe("HabitCard roll outcome (issue #177)", () => {
  it("gives a won habit the warm card border", () => {
    const card = mountCard({ todayResult: { gotReward: true, rewardName: "Coffee", rolled: true } });
    expect(card.get("div").classes()).toContain("habit-card--won");
  });

  it.each([
    ["no reward won", { completedToday: true, todayResult: { gotReward: false, rewardName: null, rolled: true } }],
    ["no roll", { completedToday: true, todayResult: { gotReward: false, rewardName: null, rolled: false } }],
    ["not completed", { completedToday: false, todayResult: null }],
  ])("keeps the standard border when %s", (_label, habit) => {
    expect(mountCard(habit).get("div").classes()).not.toContain("habit-card--won");
  });

  it("keeps the action button outside the shrinking content column", () => {
    const card = mountCard({ todayResult: { gotReward: true, rewardName: "R".repeat(200), rolled: true } });
    const row = card.get("div > div.flex");
    const [content, action] = row.element.children;
    expect(content.classList).toContain("min-w-0");
    expect(content.classList).toContain("flex-1");
    expect(action.dataset.testid).toBe("action");
  });

  it("reserves room for the overlaid Undo button in swipe mode", () => {
    swipe.value = true;
    try {
      const done = mountCard({ todayResult: { gotReward: true, rewardName: "R".repeat(200), rolled: true } });
      const inner = done.get(".habit-card--won");
      expect(inner.classes()).toContain("pr-24");
      expect(mountCard({ completedToday: false }).html()).not.toContain("pr-24");
    } finally {
      swipe.value = false;
    }
  });
});
