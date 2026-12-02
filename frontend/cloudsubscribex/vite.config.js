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
                "./AppPageChannels": "./src/components/AppPageChannels.vue",
                // 3.3.0 阶段 1：侧栏唯一入口“网盘订阅仪表盘”（nav_key=dashboard，
                // MP 按 nav_key 拼组件名加载 ./AppPageDashboard）。
                "./AppPageDashboard": "./src/components/AppPageDashboard.vue",
                // #46 tg：频道监控页（navKey=tgmonitor，MP 按 nav_key 拼组件名
                // 加载 ./AppPageTgMonitor；入口在渠道管理页工具栏）。
                "./AppPageTgMonitor": "./src/components/AppPageTgMonitor.vue",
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
    css: {
        postcss: {
            plugins: [
                {
                    // §8.3：联邦插件不得打包/发布 Vuetify、MDI 全局基础样式。
                    // 来自官方文档推荐配置（Plugin_Development.md §8.3），原样照搬：
                    // node_modules/vuetify 或 @mdi 来的整棵 CSS 直接清空；
                    // 其余规则里选择器含 .v- 或 .mdi- 的整条删掉。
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
                        root.walkRules((rule) => {
                            if (
                                rule.selector &&
                                (rule.selector.includes(".v-") ||
                                    rule.selector.includes(".mdi-"))
                            ) {
                                rule.remove();
                            }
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
