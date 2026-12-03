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
      影响。本页只留离线任务 + 下载转存（原型扁平 6 组）。 -->

    <!-- 3.7.5：下载失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。 -->
    <!-- 3.9.2：原型下载转存页扁平 6 组——前 3 组（下载与直存 / 链接直达
      转存 / 下载支持的网盘）在 DownloadTransferPage 里，后 3 组（转存
      控制 / 本地路径与 STRM / 转存目录）由下面 TabConfigSection 按
      tabFields.js 下载页签分组扁平渲染；“下载管理配置”子区外壳已删，
      不再有二级分组容器。 -->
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
    <TabConfigSection
      :api="api"
      :section="section"
      :config="config"
      :options="options"
      :dirty="dirty"
      :saving="saving"
      @save="emit('save')" />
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
