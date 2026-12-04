<!-- 3.9.8：订阅页签——复刻原型订阅同步 segbar（与设置弹窗 Config.vue
  同款 4 页，同一份 SUBSCRIBE_SYNC_SUBVIEWS，默认订阅管理）。
  子页切换用原型 .segbar/.seg（pill 底 + active 白底阴影），不再用
  AppleSegmentedControl。4 页内容复用现有组件，不另起定义：
  管理/榜单走订阅页签的分组切片（tabFields.js 的
  subscribeSyncSubSections，与 Config.vue 同一函数）；搜索渠道
  复用 SearchChannelsPage（与搜索页签同一组件）；下载转存复用
  DownloadTransferPage（6 组全在组件内，与下载页签同一组件）。
  扫码登录 / 源测试 / 榜单测试 / HDHive 授权仍需在设置页完成，
  这里经 tabConfigHandlers.settingsNotice 给提示，不静默失效；
  去频道监控切工作台渠道管理页。props/emits 不变。 -->
<template>
  <div class="tab-pane subscribe-tab csx-scope">
    <div class="segbar">
      <div class="seg" role="tablist">
        <button
          v-for="item in SUBSCRIBE_SYNC_SUBVIEWS"
          :key="item.value"
          type="button"
          role="tab"
          :class="{ active: subView === item.value }"
          @click="subView = item.value">
          {{ item.title }}
        </button>
      </div>
    </div>

    <section aria-label="订阅管理配置" v-if="subView === 'manage' || subView === 'rank'">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 11a8 8 0 0 1 8 8M5 4a15 15 0 0 1 15 15" /><circle cx="6" cy="18" r="1.4" fill="currentColor" stroke="none" /></svg></span>
        <h3>{{ subSection.title }}配置</h3>
      </div>
      <TabConfigSection
        :api="api"
        :section="subSection"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>

    <section v-else-if="subView === 'channels'" aria-label="网盘搜索配置">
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
        :section="searchSection"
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

    <template v-else-if="subView === 'transfer'">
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
          :section="downloadSection"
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
    </template>
  </div>
</template>

<script setup>
import { computed, inject, ref } from "vue";
import SearchChannelsPage from "../config/SearchChannelsPage.vue";
import DownloadTransferPage from "../config/DownloadTransferPage.vue";
import TabConfigSection from "./TabConfigSection.vue";
import TabSaveBar from "./TabSaveBar.vue";
import { SUBSCRIBE_SYNC_SUBVIEWS, subscribeSyncSubSections } from "../../config/tabFields.js";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  // 3.9.2：搜索渠道 / 下载转存两页复用的页签 section（与搜索页签 /
  // 下载页签挂的是同一份 tabSection，不另起定义）。
  searchSection: { type: Object, required: true },
  downloadSection: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits([
  "save",
  "goto-tg-monitor",
])

// PluginWorkbench 提供（provide/inject）：同一页签树内共享，不经 props 层层传。
// 与 TabConfigSection / SearchTab 同一套 handler（见其文件头注释）。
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

// 3.9.2：默认页订阅管理（与设置弹窗 configSubView 同值）；与
// Config.vue 共用 SUBSCRIBE_SYNC_SUBVIEWS，不两处手抄。
const subView = ref("manage")

// 管理/榜单两页是订阅页签的分组切片——与 Config.vue 的
// subscribeSubSections 同一函数、同一份 6 组标题，只把输入换成
// 本页签已有的 section（不再全量渲染订阅页签，榜单组不再混进管理页）。
const subSections = computed(() =>
  subscribeSyncSubSections([{ value: "subscribe", groups: props.section?.groups || [] }]),
)
const subSection = computed(() =>
  subView.value === "rank" ? subSections.value.rank : subSections.value.manage,
)
</script>

<style scoped>
/* 原型 .segbar 自带 padding；页签内 segbar 与内容区之间留 14px。 */
.subscribe-segbar {
  display: flex;
  justify-content: flex-start;
}
.subscribe-tab .segbar {
  padding-left: 0;
  padding-right: 0;
}
.subscribe-tab section {
  margin-top: 14px;
}
</style>
