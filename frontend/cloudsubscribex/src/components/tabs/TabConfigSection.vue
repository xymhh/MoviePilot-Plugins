<template>
  <!-- #46 §6：页签内嵌的配置段。复用 Config.vue 同款 ConfigSection，
    字段定义与设置弹窗同一来源（tabFields.js 的 TAB_LAYOUT），只换挂载点。
    特殊操作由 PluginWorkbench 通过 tabConfigHandlers 提供：
    - 代理测试 / 账户刷新 / 目录选择 / 复制 / 动态选项在页签内直接可用；
    - 扫码登录、搜索源测试、榜单测试、HDHive OAuth 仍需在设置页完成，
      这里只给提示，不静默失效。
    - 3.7.7：行高/留白不在此文件定义——ConfigSection 的 --csx-config-*
      变量是设置弹窗与七页签的唯一来源，本文件不自带行样式，两处天然一致。 -->
  <div class="tab-config-section">
    <ConfigSection
      :section="section"
      :config="config"
      :options="options"
      :api="api"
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
      @notify="tabHandlers.notify" />
    <TabSaveBar :dirty="dirty" :saving="saving" @save="emit('save')" />
  </div>
</template>

<script setup>
import {inject} from "vue";
import ConfigSection from "../config/ConfigSection.vue";
import TabSaveBar from "./TabSaveBar.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  section: { type: Object, required: true },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(["save"])

// PluginWorkbench 提供（provide/inject）：同一页签树内共享，不经 props 层层传。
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
