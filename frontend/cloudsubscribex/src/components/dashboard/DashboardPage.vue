<template>
  <v-container class="dashboard-page" fluid>
    <div class="dashboard-page__header">
      <div class="text-h6">网盘订阅仪表盘</div>
      <div class="text-caption text-medium-emphasis">转存概览与频道监控状态</div>
    </div>

    <!-- 转存概览：复用已有的 Dashboard 卡片。 -->
    <div class="dashboard-page__overview">
      <Dashboard :api="api" :allow-refresh="true" />
    </div>

    <!-- 频道监控状态：只读摘要，详情与操作在渠道管理页。
      注意：CSX v3 没有 TG 状态端点（只有 v2 旧版有），这里用已有的
      channels/summary（tg_monitor_enabled / tg_total / tg_enabled）。 -->
    <v-card class="dashboard-page__tg" variant="outlined">
      <v-card-item>
        <template #prepend>
          <v-avatar color="primary" variant="tonal" size="36">
            <v-icon icon="mdi-telegram" size="20" />
          </v-avatar>
        </template>
        <v-card-title class="text-subtitle-1">频道监控</v-card-title>
        <v-card-subtitle>
          <span v-if="summaryError" class="text-error text-caption">状态加载失败：{{ summaryError }}</span>
          <span v-else-if="summaryLoaded">
            {{ summary.tg_monitor_enabled ? "已启用" : "未启用" }} · {{ summary.tg_total || 0 }} 个频道 ·
            {{ summary.tg_enabled || 0 }} 个已启用
          </span>
          <span v-else class="text-caption">正在加载状态…</span>
        </v-card-subtitle>
        <template #append>
          <v-btn
            variant="tonal"
            size="small"
            href="#/plugin-app/CloudSubscribeX/channels">
            打开渠道管理
          </v-btn>
        </template>
      </v-card-item>
    </v-card>

    <!-- 渠道状态摘要：只读，详情与操作在渠道管理页。 -->
    <v-card class="dashboard-page__channels" variant="outlined">
      <v-card-item>
        <template #prepend>
          <v-avatar color="primary" variant="tonal" size="36">
            <v-icon icon="mdi-hub-outline" size="20" />
          </v-avatar>
        </template>
        <v-card-title class="text-subtitle-1">渠道管理</v-card-title>
        <v-card-subtitle>
          <span v-if="summaryError" class="text-error text-caption">状态加载失败：{{ summaryError }}</span>
          <span v-else-if="summaryLoaded">
            {{ summary.total || 0 }} 个渠道 · {{ summary.enabled || 0 }} 个已启用 ·
            搜索源 {{ summary.search_enabled || 0 }}/{{ summary.search_total || 0 }}
          </span>
          <span v-else class="text-caption">正在加载状态…</span>
        </v-card-subtitle>
        <template #append>
          <v-btn
            variant="tonal"
            size="small"
            href="#/plugin-app/CloudSubscribeX/channels">
            打开渠道管理
          </v-btn>
        </template>
      </v-card-item>
    </v-card>

    <!-- 七页签快捷入口：只做链接，不做任何操作。页签是插件主页内的
      Tab，没有独立路由；点按后经 sessionStorage（csxMainTab）指名
      首屏页签，PluginWorkbench 挂载时读取一次（见 PluginWorkbench.vue）。 -->
    <div class="dashboard-page__links">
      <v-btn variant="outlined" href="#/plugin-app/CloudSubscribeX/main" @click="goTab('subscribe')">
        打开网盘订阅
      </v-btn>
      <v-btn variant="outlined" href="#/plugin-app/CloudSubscribeX/channels">
        打开渠道管理
      </v-btn>
    </div>

    <v-card class="dashboard-page__tabs mt-4" variant="outlined">
      <v-card-item>
        <v-card-title class="text-subtitle-1">七个页签</v-card-title>
        <v-card-subtitle>插件主页的七个模块页签</v-card-subtitle>
      </v-card-item>
      <v-card-text>
        <div class="dashboard-page__tab-links">
          <v-btn
            v-for="tab in mainTabs"
            :key="tab.value"
            variant="outlined"
            size="small"
            :prepend-icon="tab.icon"
            href="#/plugin-app/CloudSubscribeX/main"
            @click="goTab(tab.value)">
            {{ tab.title }}
          </v-btn>
        </div>
      </v-card-text>
    </v-card>
  </v-container>
</template>

<script setup>
import { onMounted, ref } from "vue";
import Dashboard from "../Dashboard.vue";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
});

const api = props.api;
const pluginId = props.pluginId;

const summary = ref({ total: 0, enabled: 0, search_total: 0, search_enabled: 0, tg_total: 0, tg_enabled: 0, tg_monitor_enabled: false });
const summaryLoaded = ref(false);
const summaryError = ref("");

// 与 PluginWorkbench.vue 的 MAIN_TABS 同一份顺序与文案。
const mainTabs = [
  { value: "search", title: "搜索", icon: "mdi-magnify" },
  { value: "subscribe", title: "订阅", icon: "mdi-format-list-checks" },
  { value: "download", title: "下载", icon: "mdi-cloud-download-outline" },
  { value: "organize", title: "整理", icon: "mdi-folder-move-outline" },
  { value: "strm", title: "STRM", icon: "mdi-file-video-outline" },
  { value: "drive", title: "网盘驱动", icon: "mdi-cloud-cog-outline" },
  { value: "channels", title: "渠道管理", icon: "mdi-hub-outline" },
];

function goTab(value) {
  try {
    window.sessionStorage?.setItem("csxMainTab", value);
  } catch (_) {
    // sessionStorage 不可用时忽略，仍进插件主页默认订阅页。
  }
}

async function loadSummary() {
  if (!api?.get) {
    summaryError.value = "接口不可用";
    return;
  }
  try {
    const result = await api.get(`plugin/${pluginId}/channels/summary`);
    if (result?.success) {
      summary.value = result.data || summary.value;
      summaryLoaded.value = true;
    } else {
      summaryError.value = result?.message || "获取数据失败";
    }
  } catch (e) {
    summaryError.value = e?.message || "获取数据失败";
  }
}

onMounted(() => {
  loadSummary();
});
</script>

<style scoped>
.dashboard-page {
  max-width: 960px;
  padding-top: 16px;
  padding-bottom: 24px;
}

.dashboard-page__header {
  margin-bottom: 16px;
}

.dashboard-page__overview {
  margin-bottom: 16px;
}

.dashboard-page__tg {
  margin-bottom: 16px;
}

.dashboard-page__channels {
  margin-bottom: 16px;
}

.dashboard-page__links {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.dashboard-page__tab-links {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
