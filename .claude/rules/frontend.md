---
paths:
  - "frontend/**"
---

# Frontend Rules

## Web UI conventions (feature 0049)

- **Reward chance on the card**: every theme shows it via `OddsChip.vue`; `habitCard.oddsStyle` picks the look (`badge` default, `chip` night_arcade, `stub` ticket_stub, `drop` quest_log; validated by `VALID_ODDS_STYLES`). `showOdds` is gone. The chip toggles an inline hint (curve + copy); it stops touch/pointer propagation so a swipe wrapper is not triggered.
- **Chance data**: the dashboard view sends page-level `chance = {curve: [round(p(1)) … round(p(30))], cap}` and per-habit `nextStreak`; the frontend never duplicates the formula and clamps days past 30 to the last entry. Rounded values: p(7)=40, p(21)=49, 50 from day 24.
- **Card layout**: title row holds only the title; meta row (streak, freeze, odds — chip last so its hint wraps under the row) uses spacing, never "·" (a spec forbids it); outcome has its own line. Completed cards are dimmed by text colour, not whole-card `opacity` (entrance animations with `fill-mode: both` override it).
- **Logout**: one handler in `Layout.vue` (`router.post("/auth/logout/", {}, { onStart, onFinish })`). Inertia's `router.post` returns void and `onError` fires only for validation errors, so there is no "failed" state. Mobile has a top bar with logout (`lg:hidden`); the bottom nav is full at 6 items.
- **Layouts**: `main.js` applies the default `Layout` only when a page leaves `layout` undefined; `layout: null` (Login) renders the bare page.
- **Rewards page order**: the view lifts ACHIEVED rewards to the top (web only). `reward_service.get_user_reward_progress` keeps its own order (ACHIEVED last), pinned by `tests/test_reward_filtering.py` and used by the bot.
- **Live regions** must be on an element that persists (`FlashMessages` container, wrapper around `UndoToast`'s `v-if`). Entrance animations honour `prefers-reduced-motion` in `cardEntranceStyle`; hover micro-interactions are wrapped in `@media (hover: hover)`.

## CSS pitfalls

### Tailwind 4 / Lightning CSS minifier strips spaces between filter functions

`filter: grayscale(1) opacity(0.5);` in source CSS minifies to `filter:grayscale()opacity(.5)` (no space) in the built bundle, which is invalid CSS — browsers silently drop the rule. Symptom: filter has no visual effect in production but works in dev (Vite serves un-minified source). Fix: split combined filter+opacity into separate properties — `filter: grayscale(1); opacity: 0.5;`. Verified with playwright/Chromium on the built bundle. (Encountered while implementing the muted streak emoji.)

Note: Vue 3's `:style` binding uses CSSOM property setting (`el.style[key] = value`), not parser-inserted `style=""` HTML attributes — so it's NOT subject to CSP `style-src-attr`. Existing `:style` bindings (progress bars, animations, transforms) work fine under our production CSP.

### CSS animation keyframes outrank static class properties on the same property

If a class sets `filter` / `opacity` / `transform` and another class on the same element runs an animation that also touches that property, the animation wins for as long as it's running (the user-agent treats `running animation` as a higher cascade origin). Symptom: `.foo { filter: grayscale(1) }` ignored because `.bar { animation: pulseGlow ... }` keyframes set `filter: brightness(...)`. Fix is to either drop the conflicting animation class on the same element (preferred) or design keyframes to not touch the property the static class needs. The streak-emoji muted state in `HabitCardContent.vue` drops `streakClass` when `completedToday` for exactly this reason — pulseGlow animates `filter` and `opacity`, which collides with `.streak-emoji-muted`.
