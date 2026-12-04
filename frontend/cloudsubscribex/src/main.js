import { createApp } from "vue";
import { createVuetify } from "vuetify";
import * as components from "vuetify/components";
import * as directives from "vuetify/directives";
// §8.3：静态导入全量基础样式已删除——远程组件依赖图不得导入它（宿主已提供）。
// 本地预览（vite dev server）才动态加载；生产构建时 import.meta.env.DEV 为
// false，该分支会被 tree-shake 掉。
if (import.meta.env.DEV) {
    void import("vuetify/styles");
}
// 3.3.0 阶段 0：删自研设计系统（styles/csx-theme.css 与 tokens.css 已删），
// 只留 Vuetify 原生样式。
// 3.8.0：115STRM 式 Apple 主题（复刻：styles/csx-theme.css，
// 由 frontend.v3/p115strmhelper/src/styles/apple-theme.css 改名前缀
// （p115 前缀改为 csx 前缀）而来；全部选择器带 csx 命名空间，合 §8.3 门禁）。
// 3.9.8：Tailwind 工具层（preflight 关、important 挂 .csx-scope）+ 原型 CSS。
// 引入顺序：csx-prototype.css 在前、csx-theme.css 最后，
// 不得颠倒。
// 3.9.10（D lane）：Tailwind 已下线，tailwind.css 的 import 与
// tailwind.config.js / postcss 链一并删除；自研 CSS 不依赖 Tailwind
// 提供的任何类或 apply 指令——删 import 后样式不变。
import "./styles/csx-prototype.css";
import "./styles/csx-theme.css";
import AppPage from "./components/AppPage.vue";

const vuetify = createVuetify({
  components,
  directives,
  theme: {
    // 115STRM main.js 同款 bluePinkWhite（primary #5bcffa，
    // secondary #f5abb9），浅色主题。
    defaultTheme: "bluePinkWhite",
    themes: {
      bluePinkWhite: {
        dark: false,
        colors: {
          primary: "#5bcffa",
          secondary: "#f5abb9",
          accent: "#ffb8c9",
          error: "#ff3b30",
          warning: "#ff9f0a",
          info: "#5bcffa",
          success: "#34c759",
          background: "#f6f9fc",
          surface: "#ffffff",
          "on-primary": "#05263b",
          "on-secondary": "#ffffff",
          "on-surface": "#0f172a",
          "on-background": "#0f172a",
        },
      },
    },
  },
});

const mockApi = {
  get(url) {
    if (url.includes("/doctor")) {
      return Promise.resolve({
        success: true,
        data: {
          overall: "ok",
          checked_at: "2026-12-02 12:00:00",
          elapsed_ms: 120,
          items: [{ key: "drive", name: "网盘驱动", status: "ok", ms: 100, detail: "115 已登录" }],
        },
      });
    }
    if (url.includes("/offline")) {
      return Promise.resolve({ success: true, data: { tasks: [], quota: {}, updated_at: 0 } });
    }
    if (url.includes("ui_options")) {
      return Promise.resolve({
        success: true,
        data: { driver_schemas: [], search_schemas: [], defaults: {} },
      });
    }
    if (url.includes("/overview")) {
      return Promise.resolve({
        success: true,
        data: { stats: [] },
      });
    }
    if (url.includes("plugin/form/")) {
      return Promise.resolve({ success: true, data: { model: {} } });
    }
    if (url.includes("/runtime/status") || url.includes("/runtime")) {
      return Promise.resolve({
        success: true,
        data: { status: "idle", tasks: [], sync_in_progress: false },
      });
    }
    if (url.includes("/tg/status")) {
      return Promise.resolve({
        success: true,
        data: { enabled: true, configured: true, channel_count: 8, item_count: 24, new_count: 3 },
      });
    }
    if (url.includes("/tg/items")) {
      return Promise.resolve({
        success: true,
        data: {
          items: [
            {
              id: 1,
              channel_title: "阿里云盘盘友圈",
              published_at: "2024-11-01 10:20:00",
              title: "【国创动画】凡人修仙传 第121集 4K 60帧 高码版",
              types: ["alipan"],
              links: ["https://www.alipan.com/s/sample123"],
              message_url: "https://t.me/sample/1",
              match_reason: "命中订阅《凡人修仙传》缺集 S01E121",
              status: "transferred",
            },
            {
              id: 2,
              channel_title: "夸克网盘精选",
              published_at: "2024-11-01 11:30:00",
              title: "庆余年 第二季 01-36集 全集 4K HDR",
              types: ["quark"],
              links: ["https://pan.quark.cn/s/sample456"],
              message_url: "https://t.me/sample/2",
              match_reason: "命中订阅《庆余年 第二季》洗版更优画质",
              status: "queued",
            },
            {
              id: 3,
              channel_title: "115分享大本营",
              published_at: "2024-11-01 12:00:00",
              title: "沙丘2 Dune.Part.Two.2024.2160p.HDR.Remux",
              types: ["115"],
              links: ["https://115.com/s/sample789"],
              auto_transfer_error: "分享包含提取码但未提供",
              status: "skipped",
            },
          ],
        },
      });
    }
    return Promise.resolve({ success: true, data: {} });
  },
  post(url, body) {
    console.log("Mock POST:", url, body);
    return Promise.resolve({ success: true, message: "操作成功（Mock）" });
  },
};

const app = createApp(AppPage, {
  api: mockApi,
  pluginId: "CloudSubscribeX",
});
app.use(vuetify);
app.mount("#app");
