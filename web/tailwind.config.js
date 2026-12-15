/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Warm cream instead of cold pure white, so nothing reads as a flat web panel.
        white: "#fffdf7",
        // Warm "ink" used for body copy instead of cold grey.
        ink: "#2c2519",
        paper: {
          DEFAULT: "#efe6d4",
          light: "#f7f2e6",
          deep: "#e3d7bf",
        },
        cream: "#fffdf7",
        brass: {
          100: "#f6e9bf",
          300: "#dfc267",
          400: "#cfae4a",
          500: "#c9a227",
          700: "#8f7015",
        },
        // Royal blue pulled from the Rayno logo.
        brand: {
          50: "#eef3ff",
          100: "#dbe6ff",
          200: "#b9cdfd",
          300: "#8aa9f7",
          400: "#5a80ea",
          500: "#2f5bd6",
          600: "#2453c7",
          700: "#1c3f9e",
          800: "#17337d",
          900: "#10224a",
        },
        // Warm stone replaces Tailwind's cold slate across every screen.
        slate: {
          50: "#f7f2e8",
          100: "#efe7d9",
          200: "#e0d4bf",
          300: "#cbb99c",
          400: "#a89375",
          500: "#8a7458",
          600: "#6b5944",
          700: "#514333",
          800: "#3a2f23",
          900: "#2c2519",
        },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        display: ["Fraunces", "Georgia", "ui-serif", "serif"],
      },
      borderRadius: {
        xl2: "1.15rem",
      },
      boxShadow: {
        raise: "inset 0 1px 0 rgba(255,255,255,.9), 0 1px 2px rgba(72,52,22,.14), 0 16px 28px -18px rgba(72,52,22,.55)",
        press: "inset 0 2px 6px rgba(72,52,22,.22), inset 0 -1px 0 rgba(255,255,255,.5)",
        rim: "0 0 0 1px rgba(148,120,74,.28), 0 0 0 4px rgba(201,162,39,.12)",
      },
    },
  },
  plugins: [],
};
