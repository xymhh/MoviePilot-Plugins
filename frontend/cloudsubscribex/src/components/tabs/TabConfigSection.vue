<!-- 3.9.8：页签内嵌的配置段。复刻原型设置组形态——外层只留原型 .sgroup 壳，
  字段渲染仍复用 Config.vue 同款 ConfigSection（字段定义与设置弹窗同一来源，
  tabFields.js 的 TAB_LAYOUT），只换挂载点。props/emits 与 tabConfigHandlers
  注入不变；本文件不自带行样式（行样式唯一来源是 ConfigSection 的
  --csx-config-* 变量 + 原型 .srow/.switch/.field 类）。 -->
<template>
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
