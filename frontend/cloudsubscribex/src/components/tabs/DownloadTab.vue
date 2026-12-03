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
    <!-- 3.9.4：下载转存页扁平 6 组全在 DownloadTransferPage 里（内层
      ConfigSection 渲染后 3 组），本页只挂它 + 保存栏；原来另挂的
      TabConfigSection（后 3 组）已收进组件内，不再两处拼接。 -->
    <section aria-label="下载转存" class="mt-4">
      <DownloadTransferPage
        :api="api"
        :plugin-id="pluginId"
        :config="config"
        :options="options"
        :section="section"
        :refreshing-accounts="tabHandlers.refreshingAccounts"
        :testing-proxy="tabHandlers.testingProxy"
        :testing-auto-subscribe-proxy="tabHandlers.testingAutoSubscribeProxy"
        @scan="tabHandlers.settingsNotice('scan')"
        @browse-directory="tabHandlers.browseDirectory"
        @test-source="tabHandlers.settingsNotice('test-source')"
        @test-auto-subscribe="tabHandlers.settingsNotice('test-auto-subscribe')"
        @test-proxy="tabHandlers.testProxy"
        @test-auto-subscribe-proxy="tabHandlers.testAutoSubscribeProxy"
        @refresh-account="tabHandlers.refreshAccount"
        @hdhive-oauth-start="tabHandlers.settingsNotice('hdhive-oauth')"
        @hdhive-oauth-exchange="tabHandlers.settingsNotice('hdhive-oauth')"
        @checkin-result="tabHandlers.notify"
        @copy-text="tabHandlers.copyText"
        @load-options="tabHandlers.loadOptions"
        @refresh-options="tabHandlers.refreshOptions"
        @notify="tabHandlers.notify"
        @save="emit('save')" />
    </section>
    <TabSaveBar :dirty="dirty" :saving="saving" @save="emit('save')" />
  </div>
</template>

<script setup>
import { inject } from "vue";
import OfflineTasksPanel from "../dialogs/OfflineTasksPanel.vue";
import DownloadTransferPage from "../config/DownloadTransferPage.vue";
import TabSaveBar from "./TabSaveBar.vue";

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

// PluginWorkbench 提供（provide/inject）：内层 ConfigSection 用的同一套 handler。
const tabHandlers = inject("tabConfigHandlers", {
  notify: () => {},
  settingsNotice: () => {},
})
</script>
