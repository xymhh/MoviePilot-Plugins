<script setup>
import { onMounted, ref } from "vue";
import { apiGet } from "../utils/api";
import AssistXConfig from "./Config.vue";
import DownloadManager from "./DownloadManager.vue";
import TransferRecords from "./TransferRecords.vue";

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "ZhuShouX" },
  initialConfig: { type: Object, default: null },
});

const tab = ref("downloads");
const status = ref({ pansou: null, gopeed: null });
const config = ref({ ...(props.initialConfig || {}) });

async function loadStatus() {
  try {
    const res = await apiGet(props.api, props.pluginId, "status");
    if (res.success) status.value = res.data || {};
  } catch (error) {
    // 状态探测失败只显示为未连接，不打断主流程
  }
}

onMounted(loadStatus);
</script>

<template>
  <v-container fluid class="assistx-scope pa-3">
    <v-row align="center" class="mb-2" no-gutters>
      <v-col cols="auto">
        <v-icon icon="mdi-download-multiple" color="primary" size="28" />
      </v-col>
      <v-col class="pl-3">
        <div class="text-h6 font-weight-bold">助手 X</div>
        <div class="text-caption text-medium-emphasis">
          盘搜资源搜索 · Gopeed 下载 · MP 原生整理
        </div>
      </v-col>
      <v-col cols="auto">
        <v-chip
          size="small"
          :color="status.pansou?.ok ? 'success' : 'error'"
          variant="tonal"
          class="mr-1"
        >
          盘搜{{ status.pansou?.ok ? "已连接" : "未连接" }}
        </v-chip>
        <v-chip
          size="small"
          :color="status.gopeed?.ok ? 'success' : 'error'"
          variant="tonal"
        >
          Gopeed{{ status.gopeed?.ok ? "已连接" : "未连接" }}
        </v-chip>
      </v-col>
    </v-row>

    <v-card variant="outlined">
      <v-tabs v-model="tab" color="primary" density="compact" align-tabs="start" show-arrows>
        <v-tab value="downloads" prepend-icon="mdi-download">
          下载管理
        </v-tab>
        <v-tab value="records" prepend-icon="mdi-folder-move-outline">
          整理记录
        </v-tab>
        <v-tab value="settings" prepend-icon="mdi-cog-outline">
          设置
        </v-tab>
      </v-tabs>
      <v-divider />
      <v-card-text class="pa-3">
        <DownloadManager
          v-if="tab === 'downloads'"
          :api="api"
          :plugin-id="pluginId"
        />
        <TransferRecords
          v-else-if="tab === 'records'"
          :api="api"
          :plugin-id="pluginId"
        />
        <AssistXConfig
          v-else
          :api="api"
          :plugin-id="pluginId"
          :initial-config="config"
          embedded
          @saved="(cfg) => { config = cfg; loadStatus(); }"
        />
      </v-card-text>
    </v-card>
  </v-container>
</template>
