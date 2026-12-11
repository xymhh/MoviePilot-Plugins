import { createApp } from "vue";
import { createVuetify } from "vuetify";
import * as components from "vuetify/components";
import * as directives from "vuetify/directives";

// 联邦产物不打包 Vuetify 全局样式（宿主提供）；本地预览才动态加载。
if (import.meta.env.DEV) {
  void import("vuetify/styles");
}

import AppPage from "./components/AppPage.vue";

const vuetify = createVuetify({ components, directives });

const mockApi = {
  get(url) {
    if (url.includes("/tasks") || url.includes("/downloads/active"))
      return Promise.resolve({ success: true, data: { tasks: [] } });
    if (url.includes("/transfer/ready"))
      return Promise.resolve({ success: true, data: { ready_dir: "/downloads/ready", items: [] } });
    if (url.includes("/config"))
      return Promise.resolve({ success: true, data: {} });
    if (url.includes("/status")) {
      return Promise.resolve({
        success: true,
        data: { pansou: { ok: false }, gopeed: { ok: false } },
      });
    }
    return Promise.resolve({ success: true, data: {} });
  },
  post(url, body) {
    console.log("Mock POST:", url, body);
    return Promise.resolve({ success: false, message: "本地预览：未连接后端" });
  },
};

const app = createApp(AppPage, { api: mockApi, pluginId: "ZhuShouX" });
app.use(vuetify);
app.mount("#app");
