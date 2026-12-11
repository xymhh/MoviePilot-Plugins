import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import federation from "@originjs/vite-plugin-federation";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import fs from "node:fs";

const currentDir = fileURLToPath(new URL(".", import.meta.url));
const outputDir = resolve(currentDir, "../../plugins.v3/assistx/dist/assets");

// 版本唯一事实来源：plugins.v3/assistx/version.py
let pluginVersion = "1.3.0";
try {
  const versionPy = fs.readFileSync(
    resolve(currentDir, "../../plugins.v3/assistx/version.py"),
    "utf-8",
  );
  const match = versionPy.match(/^VERSION\s*=\s*["']([^"']+)["']/m);
  if (match?.[1]) pluginVersion = match[1];
} catch {}

export default defineConfig({
  base: "./",
  define: {
    __PLUGIN_VERSION__: JSON.stringify(pluginVersion),
  },
  plugins: [
    vue(),
    federation({
      name: "zhushoux",
      filename: "remoteEntry.js",
      exposes: {
        "./Page": "./src/components/Page.vue",
        "./AppPage": "./src/components/AppPage.vue",
        "./Config": "./src/components/Config.vue",
      },
      shared: {
        vue: { requiredVersion: false, generate: false, singleton: true },
        vuetify: { requiredVersion: false, generate: false, singleton: true },
        "vuetify/styles": {
          requiredVersion: false,
          generate: false,
          singleton: true,
        },
      },
      format: "esm",
    }),
  ],
  css: {
    postcss: {
      plugins: [
        {
          // 联邦插件不得打包 Vuetify/MDI 全局基础样式（宿主已提供）。
          postcssPlugin: "vuetify-filter",
          Root(root) {
            const sourcePath =
              root.source?.input?.file?.replaceAll("\\", "/") || "";
            if (
              sourcePath.includes("/node_modules/vuetify/") ||
              sourcePath.includes("/node_modules/@mdi/")
            ) {
              root.nodes = [];
              return;
            }
            const GLOBAL_SELECTOR_RE =
              /^(html\b|body\b|:root\b|\*\s*(?:$|[,>+~.#[:])|\.v-|\.mdi-|\.rounded(?:\b|-)|\.elevation-\d+\b)/;
            root.walkRules((rule) => {
              if (!rule.selector) return;
              const hit = String(rule.selector)
                .split(",")
                .some((part) =>
                  GLOBAL_SELECTOR_RE.test(part.trim().replace(/\s+/g, " ")),
                );
              if (hit) rule.remove();
            });
          },
        },
      ],
    },
  },
  build: {
    target: "esnext",
    minify: "esbuild",
    cssCodeSplit: true,
    emptyOutDir: true,
    outDir: outputDir,
    assetsDir: "",
  },
});
