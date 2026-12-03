<template>
  <div class="tab-pane search-tab">
    <!-- 3.7.6：顶部的“搜索入口”卡已删（手动添加改由工作台路放搜索页
      标题行；立即搜索只在首页底部快捷行，不再重复）。本页只留网盘搜索配置。 -->
    <!-- 3.7.5：搜索失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。 -->
    <!-- 3.8.6：复刻原型搜索页——直接挂 SearchChannelsPage（搜索缓存 /
      搜索渠道 / 搜索顺序 / 通用设置扁平 6 组，源行点开是 SHEET），
      不再走 TabConfigSection → ConfigSection 的横向 subtab 条。
      section.subtabs 数据仍保留（SearchChannelsPage 用它建源列表），
      只改渲染。扫码登录 / 源测试 / 榜单测试 / HDHive 授权仍需在设置页
      完成，这里经 tabConfigHandlers.settingsNotice 给提示，不静默失效；
      去频道监控切工作台渠道管理页。 -->

    <section aria-label="网盘搜索配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">网盘搜索配置</div>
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
