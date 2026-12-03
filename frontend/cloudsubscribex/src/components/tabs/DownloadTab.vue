<template>
  <div class="tab-pane download-tab">
    <!-- #46 §6：离线任务由「更多」菜单弹窗改为本页常驻（OfflineTasksPanel）。 -->
    <OfflineTasksPanel
      v-if="offlineSupported"
      :api="api"
      :plugin-id="pluginId"
      :active="active"
      :show-close="false" />
    <v-alert v-else type="info" variant="tonal" density="compact">
      当前网盘驱动不支持离线任务。
    </v-alert>

    <!-- 3.7.6：只读状态卡已删；阈值仍是驱动页的配置字段，不受
      影响。本页只留离线任务 + 下载管理配置。 -->

    <!-- 3.7.5：下载失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。 -->
    <!-- 3.8.6：复刻原型下载转存页——挂 DownloadTransferPage（下载支持
      的网盘 7 行点开是凭证 SHEET + 链接直达转存 + 下载到本地），
      与设置页订阅同步 → 下载转存子页同一组件；扫码登录仍需在设置页
      完成，这里经 tabConfigHandlers.settingsNotice 给提示，不静默失效。 -->
    <section aria-label="下载转存" class="mt-4">
      <DownloadTransferPage
        :api="api"
        :plugin-id="pluginId"
        :config="config"
        :options="options"
        @scan="tabHandlers.settingsNotice('scan')"
        @notify="tabHandlers.notify"
        @save="emit('save')" />
    </section>
    <section aria-label="下载管理配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">下载管理配置</div>
      <TabConfigSection
        :api="api"
        :section="section"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>
  </div>
</template>

<script setup>
import { inject } from "vue";
import OfflineTasksPanel from "../dialogs/OfflineTasksPanel.vue";
import DownloadTransferPage from "../config/DownloadTransferPage.vue";
import TabConfigSection from "./TabConfigSection.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  active: { type: Boolean, default: false },
  offlineSupported: { type: Boolean, default: false },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits([
  "save",
])

// PluginWorkbench 提供（provide/inject）：与 TabConfigSection 同一套 handler。
const tabHandlers = inject("tabConfigHandlers", {
  notify: () => {},
  settingsNotice: () => {},
})
</script>
