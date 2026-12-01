import {defineConfig} from "vite";
import vue from "@vitejs/plugin-vue";
import federation from "@originjs/vite-plugin-federation";
import {resolve} from "node:path";
import {fileURLToPath} from "node:url";
import fs from "node:fs";

const currentDir = fileURLToPath(new URL(".", import.meta.url));
const outputDir = resolve(currentDir, "../../plugins.v3/cloudsubscribex/dist/assets");
// 版本唯一事实来源：plugins.v3/cloudsubscribex/version.py（VERSION = "3.0.0"），
// 其次仓库根 package.v3.json 的 CloudSubscribeX.version。
let pluginVersion = "3.0.0";
try {
    const versionPy = fs.readFileSync(
        resolve(currentDir, "../../plugins.v3/cloudsubscribex/version.py"),
        "utf-8",
    );
    const match = versionPy.match(/^VERSION\s*=\s*["']([^"']+)["']/m);
    if (match?.[1]) pluginVersion = match[1];
    else throw new Error("VERSION not found in version.py");
} catch {
    try {
        const pkgV3 = JSON.parse(fs.readFileSync(resolve(currentDir, "../../package.v3.json"), "utf-8"));
        pluginVersion = pkgV3?.CloudSubscribeX?.version || pluginVersion;
    } catch {}
}

export default defineConfig({
    base: "./",
    define: {
        __PLUGIN_VERSION__: JSON.stringify(pluginVersion),
    },
    plugins: [
        vue(),
        federation({
            name: "cloudsubscribex",
            filename: "remoteEntry.js",
            exposes: {
                "./Page": "./src/components/Page.vue",
                "./Config": "./src/components/Config.vue",
                "./Dashboard": "./src/components/Dashboard.vue",
                "./AppPage": "./src/components/AppPage.vue",
                "./AppPageHistory": "./src/components/AppPageHistory.vue",
                "./AppPageChannels": "./src/components/AppPageChannels.vue",
                "./AppPageTgMonitor": "./src/components/AppPageTgMonitor.vue",
                "./AppPageFunnel": "./src/components/AppPageFunnel.vue",
                "./AppPageDuplicates": "./src/components/AppPageDuplicates.vue",
            },
            shared: {
                vue: {requiredVersion: false, generate: false},
                vuetify: {requiredVersion: false, generate: false, singleton: true},
                "vuetify/styles": {
                    requiredVersion: false,
                    generate: false,
                    singleton: true,
                },
            },
            format: "esm",
        }),
    ],
    build: {
        target: "esnext",
        minify: "esbuild",
        cssCodeSplit: true,
        emptyOutDir: true,
        outDir: outputDir,
        assetsDir: "",
    },
});
