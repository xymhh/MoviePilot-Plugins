<!-- 3.9.8：网盘搜索页签——复刻原型搜索渠道页（扁平 6 组，见
  SearchChannelsPage：搜索缓存 / 搜索渠道 / 搜索顺序 / 搜索代理 /
  搜索性能 / 故障熔断）。本页只挂 SearchChannelsPage + 保存条；
  标题行用原型 .sgroup-head。props/emits 与 tabHandlers 注入不变。
  扫码登录 / 源测试 / 榜单测试 / HDHive 授权仍需在设置页完成，这里
  经 tabConfigHandlers.settingsNotice 给提示，不静默失效；去频道
  监控切工作台渠道管理页。 -->
<template>
  <div class="tab-pane search-tab csx-scope">
    <section aria-label="网盘搜索配置">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></svg></span>
        <h3>网盘搜索配置</h3>
        <span class="gsub">15 个搜索源 · 点开任一源，设置它自己的配置</span>
      </div>
      <SearchChannelsPage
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
        @save="emit('save')"
        @goto-tg-monitor="emit('goto-tg-monitor')" />
      <TabSaveBar :dirty="dirty" :saving="saving" @save="emit('save')" />
    </section>
  </div>
</template>

<script setup>
import { inject } from "vue";
import SearchChannelsPage from "../config/SearchChannelsPage.vue";
import TabSaveBar from "./TabSaveBar.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits([
  "save",
  "goto-tg-monitor",
])

// PluginWorkbench 提供（provide/inject）：同一页签树内共享，不经 props 层层传。
// 与 TabConfigSection 同一套 handler（见其文件头注释）。
const tabHandlers = inject("tabConfigHandlers", {
  refreshingAccounts: [],
  testingProxy: false,
  testingAutoSubscribeProxy: false,
  notify: () => {},
  settingsNotice: () => {},
  browseDirectory: () => {},
  testProxy: () => {},
  testAutoSubscribeProxy: () => {},
  refreshAccount: () => {},
  copyText: () => {},
  loadOptions: () => {},
  refreshOptions: () => {},
})
</script>
