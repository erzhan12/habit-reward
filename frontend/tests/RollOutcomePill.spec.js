import { describe, expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import RollOutcomePill from "../src/components/RollOutcomePill.vue";

function mountPill(result, rewardChance = 25) {
  return mount(RollOutcomePill, { props: { result, rewardChance } });
}

const pillOf = (wrapper) => wrapper.find('[data-testid="roll-outcome"]');
// The chance is joined with a non-breaking space; compare as plain text.
const textOf = (node) => node.text().replace(/\u00a0/g, " ");

describe("RollOutcomePill", () => {
  it("shows the won reward name with a gift icon and the muted chance", () => {
    const pill = pillOf(mountPill({ gotReward: true, rewardName: "Coffee", rolled: true }));
    expect(textOf(pill)).toBe("Coffee · 25%");
    expect(pill.classes()).toContain("roll-outcome--won");
    expect(pill.classes()).not.toContain("roll-outcome--none");
    expect(pill.find('[data-testid="roll-outcome-icon"]').exists()).toBe(true);
    expect(pill.get('[data-testid="roll-outcome-icon"]').attributes("width")).toBe("14");
    expect(pill.get('[data-testid="roll-outcome-pct"]').text()).toBe("· 25%");
  });

  it("shows 'No reward · X%' in the muted style when the roll won nothing", () => {
    const pill = pillOf(mountPill({ gotReward: false, rewardName: null, rolled: true }, 33));
    expect(textOf(pill)).toBe("No reward · 33%");
    expect(pill.classes()).toContain("roll-outcome--none");
    expect(pill.classes()).not.toContain("roll-outcome--won");
    expect(pill.find('[data-testid="roll-outcome-icon"]').exists()).toBe(false);
  });

  it.each([
    ["no reward configured", { gotReward: false, rewardName: null, rolled: false }, 25],
    ["0% chance", { gotReward: false, rewardName: null, rolled: false }, 0],
    ["no result", null, 25],
  ])("renders nothing when no roll happened (%s)", (_label, result, chance) => {
    expect(pillOf(mountPill(result, chance)).exists()).toBe(false);
  });

  it("falls back to the chance when the payload has no rolled flag", () => {
    expect(textOf(pillOf(mountPill({ gotReward: false, rewardName: null }, 25)))).toBe("No reward · 25%");
    expect(pillOf(mountPill({ gotReward: false, rewardName: null }, 0)).exists()).toBe(false);
  });

  it("labels a won reward whose name is gone", () => {
    expect(textOf(pillOf(mountPill({ gotReward: true, rewardName: null, rolled: true })))).toBe(
      "Reward won · 25%",
    );
  });

  it("keeps a long reward name whole in the DOM and title, in its own truncating span", () => {
    const longName = "A very long reward name that would never fit on a phone screen ".repeat(4).trim();
    const pill = pillOf(mountPill({ gotReward: true, rewardName: longName, rolled: true }));
    const name = pill.get('[data-testid="roll-outcome-name"]');
    expect(name.text()).toBe(longName);
    expect(name.classes()).toContain("roll-outcome__name");
    expect(pill.attributes("title")).toBe(`${longName} · 25%`);
    // the chance stays outside the truncating span so it is never cut off
    expect(name.find('[data-testid="roll-outcome-pct"]').exists()).toBe(false);
  });

  it("fades in when the habit gets completed, but not on first render", async () => {
    const wrapper = mount(RollOutcomePill, {
      props: { result: null, rewardChance: 25 },
      global: { stubs: { transition: false } },
    });
    expect(pillOf(wrapper).exists()).toBe(false);

    await wrapper.setProps({ result: { gotReward: false, rewardName: null, rolled: true } });
    expect(pillOf(wrapper).classes()).toContain("roll-outcome-enter-from");

    const loaded = mount(RollOutcomePill, {
      props: { result: { gotReward: false, rewardName: null, rolled: true }, rewardChance: 25 },
      global: { stubs: { transition: false } },
    });
    expect(pillOf(loaded).classes()).not.toContain("roll-outcome-enter-from");
  });
  it("fades in on mount when animate is set (habit just completed)", () => {
    const wrapper = mount(RollOutcomePill, {
      props: { result: { gotReward: true, rewardName: "Coffee", rolled: true }, rewardChance: 25, animate: true },
      global: { stubs: { transition: false } },
    });
    expect(pillOf(wrapper).classes()).toContain("roll-outcome-enter-from");
  });
});
