<!-- 3.9.8：下载页签——复刻原型下载转存页（S5 扁平 6 组，全在
  DownloadTransferPage 里）+ 离线任务常驻列表（OfflineTasksPanel）。
  标题行与提示横幅用原型 .sgroup-head / .banner；props/emits 不变。
  3.9.8：凭证弹层的“测试连接”经 @refresh-account 接真实
  POST /account/refresh（key=drive:<盘>），这里把 tabHandlers
  的 refreshAccount 绑给 DownloadTransferPage。 -->
<template>
  <div class="tab-pane download-tab csx-scope">
    <OfflineTasksPanel
      v-if="offlineSupported"
      :api="api"
      :plugin-id="pluginId"
      :active="active"
      :show-close="false" />
    <div v-else class="banner info flat">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
      <span>当前网盘驱动不支持离线任务。</span>
    </div>

    <section aria-label="下载转存">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5" /><path d="M4 19.5h16" /></svg></span>
        <h3>下载转存</h3>
        <span class="gsub">CSX 只负责下载与分享直存，不自己上传到 115</span>
      </div>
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
  refreshAccount: () => {},
})
</script>

<style scoped>
.download-tab section {
  margin-top: 22px;
}
</style>
