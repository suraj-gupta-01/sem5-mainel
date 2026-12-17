/** Tailwind is mapped onto the DESIGN.md §2 tokens. Never add raw hex here. */
const v = (name) => `var(--${name})`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    colors: {
      transparent: "transparent",
      current: "currentColor",
      white: "#FFFFFF",
      bg: v("bg"),
      surface: v("surface"),
      "surface-2": v("surface-2"),
      border: v("border"),
      "border-strong": v("border-strong"),
      text: v("text"),
      "text-2": v("text-2"),
      "text-3": v("text-3"),
      primary: v("primary"),
      "primary-hover": v("primary-hover"),
      "primary-soft": v("primary-soft"),
      accent: v("accent"),
      "accent-soft": v("accent-soft"),
      active: v("active"),
      rule: v("rule"),
      focus: v("focus"),
      ok: v("ok"),
      "ok-soft": v("ok-soft"),
      "neutral-deny": v("neutral-deny"),
      "neutral-soft": v("neutral-soft"),
      warn: v("warn"),
      "warn-soft": v("warn-soft"),
      info: v("info"),
      "info-soft": v("info-soft"),
      quarantine: v("quarantine"),
      "quarantine-soft": v("quarantine-soft"),
      danger: v("danger"),
      "danger-soft": v("danger-soft"),
      ink: v("ink"),
      "ink-2": v("ink-2"),
      cream: v("cream"),
      "cream-2": v("cream-2"),
      "cream-3": v("cream-3"),
    },
    // §2.5: the only allowed sizes. rem-based against a 14px root so Presenter Mode (17px root) scales them.
    fontSize: {
      meta: ["0.857rem", { lineHeight: "1.143rem" }],      // 12 / 16
      mono: ["0.929rem", { lineHeight: "1.286rem" }],      // 13 / 18
      ui: ["1rem", { lineHeight: "1.429rem" }],            // 14 / 20
      section: ["1.143rem", { lineHeight: "1.714rem" }],   // 16 / 24
      page: ["1.571rem", { lineHeight: "2rem" }],          // 22 / 28
      big: ["2rem", { lineHeight: "2.286rem" }],           // 28 / 32
    },
    fontFamily: {
      sans: ["'IBM Plex Sans'", "system-ui", "sans-serif"],
      mono: ["'IBM Plex Mono'", "ui-monospace", "monospace"],
      display: ["'Newsreader Variable'", "Georgia", "serif"],
    },
    // §2.6: 4px base scale (n → n·4px), plus half steps for icon sizing.
    spacing: Object.fromEntries([
      ["0", "0"], ["px", "1px"], ["0.5", "2px"], ["1.5", "6px"], ["2.5", "10px"], ["3.5", "14px"],
      ...Array.from({ length: 121 }, (_, n) => [String(n), `${n * 4}px`]),
    ]),
    borderRadius: { none: "0", xs: "4px", sm: "6px", DEFAULT: "6px", lg: "8px", xl: "12px", sheet: "16px", full: "999px" },
    boxShadow: { none: "none", overlay: "0 8px 24px rgba(17,24,39,.12)" },
    extend: {
      transitionDuration: { DEFAULT: "150ms" },
      transitionTimingFunction: { out: "var(--ease-out)" },
      keyframes: { pulseDot: { "0%,100%": { opacity: "1" }, "50%": { opacity: ".35" } } },
      animation: { "pulse-dot": "pulseDot 1.2s ease-out infinite" },
    },
  },
  plugins: [],
};
