import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        chassis: {
          950: "#0b0b0c",
          900: "#111113",
          850: "#161619",
          800: "#1c1c20",
          700: "#27272d",
          600: "#36363f",
        },
        signal: {
          DEFAULT: "#f97316",
          dim: "#c2530d",
          soft: "rgba(249, 115, 22, 0.12)",
        },
      },
      fontFamily: {
        sans: [
          "Segoe UI Variable Display",
          "Segoe UI Variable",
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "sans-serif",
        ],
        mono: [
          "Cascadia Mono",
          "JetBrains Mono",
          "SFMono-Regular",
          "Consolas",
          "ui-monospace",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
