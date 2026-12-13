import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        surface: {
          950: "#090d16",
          900: "#0f1623",
          800: "#172033",
          700: "#22304a",
        },
      },
    },
  },
  plugins: [],
};

export default config;
