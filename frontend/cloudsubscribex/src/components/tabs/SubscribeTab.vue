<template>
  <div class="tab-pane subscribe-tab">
    <!-- #46 §6：订阅页收窄——转存统计（StatsGrid）与最近转存已移出，
      仪表盘 Dashboard.vue 已有同一份 /overview 数据，不再两处并存。
      3.7.5：订阅失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。
      3.7.6：顶部的运行中任务卡已删，运行中任务只在仪表盘「进行中任务」
      卡里看，不两处并存；停止单任务的操作随它走。
      3.9.2：订阅同步 segbar（与设置弹窗 Config.vue 同款 4 页，同一份
      SUBSCRIBE_SYNC_SUBVIEWS，默认订阅管理）——3.9.1 只在设置弹窗里
      加了 segbar，工作台订阅页签没有，真机打开订阅管理页看不到 4 页
      切换；这里补上。4 页内容复用现有组件，不另起定义：
      管理/榜单走订阅页签的分组切片（tabFields.js 的
      subscribeSyncSubSections，与 Config.vue 同一函数）；搜索渠道
      复用 SearchChannelsPage（与搜索页签同一组件）；下载转存复用
      DownloadTransferPage（6 组全在组件内，与下载页签同一组件）。
      扫码登录 / 源测试 / 榜单测试 / HDHive 授权仍需在设置页完成，
      这里经 tabConfigHandlers.settingsNotice 给提示，不静默失效；
      去频道监控切工作台渠道管理页。 -->

    <div class="subscribe-segbar">
      <AppleSegmentedControl v-model="subView" :items="SUBSCRIBE_SYNC_SUBVIEWS" />
    </div>

    <section aria-label="订阅管理配置" v-if="subView === 'manage' || subView === 'rank'" class="mt-4">
      <div class="text-subtitle-1 mb-2">{{ subSection.title }}配置</div>
      <TabConfigSection
        :api="api"
        :section="subSection"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>

    <section v-else-if="subView === 'channels'" aria-label="网盘搜索配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">网盘搜索配置</div>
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
      <!-- 3.9.4：下载转存页扁平 6 组全在 DownloadTransferPage 里；原来
        另挂的“下载管理配置”子区（标题 + TabConfigSection 后 3 组）已删，
        它是 3.9.2 漏掉的那处，3.9.3 真机判未过。 -->
      <section aria-label="下载转存" class="mt-4">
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
import AppleSegmentedControl from "../ui/AppleSegmentedControl.vue";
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
/* 3.9.2：订阅同步 segbar（顶栏之下、内容区之上独立行，与设置弹窗
   .config-segbar 同形；工作台 pane 横向留白由窗体给，这里不补）。 */
.subscribe-segbar {
  display: flex;
  justify-content: flex-start;
}
</style>
