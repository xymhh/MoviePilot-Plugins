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
                // 3.9.10（D lane）：Tailwind 已下线，tailwindcss() /
                // autoprefixer() 两插件与 tailwind.config.js 一并删除；
                // css.postcss 在此内联指定后 postcss.config.js 不会被加载，
                // 故不另建该文件。
                {
                    // §8.3：联邦插件不得打包/发布 Vuetify、MDI 全局基础样式。
                    // 官方文档推荐配置（Plugin_Development.md §8.3）的两段逻辑：
                    // node_modules/vuetify 或 @mdi 来的整棵 CSS 直接清空（照搬）；
                    // 其余规则只删“裸全局选择器”——判定口径与门禁脚本
                    // .github/scripts/check_federation_css.py 的
                    // GLOBAL_SELECTOR_PATTERN 完全一致（锚定选择器开头）。
                    // 与推荐 filter 的一处有意差别：推荐写法是“选择器含 .v-
                    // 或 .mdi- 就删”，会连 §8.3 第 5 条明确认可的 scoped
                    // :deep() 局部覆盖（如 [data-v-xxx] .v-icon）一并剥掉，
                    // 本仓库有 65 处此类覆盖；锚定写法只删裸 .v-/.mdi-
                    // 开头的规则（如 :global(.v-overlay__content)），
                    // scoped 覆盖保留，门禁脚本仍能通过。
                    // 另有一处编译时序细节：PostCSS 跑在 Vue SFC 的 scoped
                    // 改写之前，此时 :global(X) 还没被解包成裸 X；判定前
                    // 必须先把 :global(...) 解包，否则 :global(.v-...) 会
                    // 漏网（实测：不解包时 7 条裸 .v- 规则残留进 dist）。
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
                        // 与 check_federation_css.py 的 GLOBAL_SELECTOR_PATTERN 同义。
                        const GLOBAL_SELECTOR_RE =
                            /^(html\b|body\b|:root\b|\*\s*(?:$|[,>+~.#[:])|\.v-|\.mdi-|\.rounded(?:\b|-)|\.elevation-\d+\b)/;
                        // :global(X) 编译后就是裸 X；括号配对解包，支持 :has() 嵌套。
                        const unwrapGlobal = (selector) => {
                            let out = "";
                            let i = 0;
                            while (i < selector.length) {
                                if (selector.startsWith(":global(", i)) {
                                    i += ":global(".length;
                                    let depth = 1;
                                    const start = i;
                                    while (i < selector.length && depth > 0) {
                                        if (selector[i] === "(") depth += 1;
                                        else if (selector[i] === ")") depth -= 1;
                                        i += 1;
                                    }
                                    out += selector.slice(start, i - 1);
                                } else {
                                    out += selector[i];
                                    i += 1;
                                }
                            }
                            return out;
                        };
                        root.walkRules((rule) => {
                            if (!rule.selector) return;
                            const hit = unwrapGlobal(rule.selector)
                                .split(",")
                                .some((part) =>
                                    GLOBAL_SELECTOR_RE.test(
                                        part.trim().replace(/\s+/g, " "),
                                    ),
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
        // dev.19 教训：outDir 在 Vite root 之外时 emptyOutDir: true 不生
        // 效，旧哈希 chunk 永远不清，两次构建混代、remoteEntry 指回旧版；
        // 构建前清 dist 靠 package.json 的 build 脚本（rm -rf），不要只
        // 依赖这里。打包前另跑 scripts/check_remote_entry_consistency.py。
        emptyOutDir: true,
        outDir: outputDir,
        assetsDir: "",
    },
});
