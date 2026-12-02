<!-- 3.7.0 首页重构：115STRM 式布局的 plain Vuetify 翻译（只取版式，不搬实现）。
  自上而下：账户卡 + 系统状态（7/5 分栏，≤960px 上下堆叠）→ 七模块
  导航格子（115STRM 首页 ROW 2 功能 tile 的位置，醒目在前，点格子进
  对应页签独立视图）→ 转存统计 StatsGrid（/overview 供数）→ 进行中
  任务 RuntimeCard → 最近转存 HistoryTable（只取前 5 条 + “查看全部”
  进工作台，照 115STRM 同步删除历史卡）→ 频道与渠道摘要。
  3.7.3：格子从转存表之后提到状态行之后（此前 3.7.0 的
  顺序是统计 → 进行中 → 最近转存 → 格子，入口埋得太深）；统计与进行中
  任务仍按上游节顺序放在 tile 之后。横向留白写死在自身 scoped 样式里
  （16px，≤959px 12px），不再只靠宿主 Vuetify .v-container——生产构建
  不带 vuetify/styles，3.7.2 窄屏截图上它就是 0，卡片全宽贴边。
  不搬窗口壳、不锁滚动、不设 fixed Dock，沿用 MP 宿主页面滚动
  （v-container + v-card）。数据只用已有接口：/overview、channels/summary、
  ui_options?scope=drive、account/refresh、history/*、sync/task/stop。
  3.7.1：embedded 模式——作为 PluginWorkbench 顶部的仪表盘区嵌入时，
  隐藏自己的标题行 + 刷新按钮；导航不再跳路由 /
  写 sessionStorage，改发 navigate 让父组件直接切页签；数据加载
  （loadOverview/loadSummary/loadAccount）原样保留，随工作台首屏加载。
  3.7.4：按 115STRM 视觉对照精简——行间统一 14px 一个 token（容器
  flex column gap，去掉 mb-4 混用；最大宽放宽到 1280，横向留白仍是
  16px / ≤959px 12px，一行不动）；卡片统一 outlined + 圆角 12px
  （与设置组卡片一致）、卡头 hairline + 淡 tint 底、标题 14px/600；
  卡头去 tonal 气泡改 18px 裸图标、删全部卡头副文；标题行只留 16px/600
  标题 + 刷新按钮；模块计数 chip 统一中性色；历史卡改只读列表（搜索/
  批量操作/复选框/分页器只在工作台）；频道与渠道两张卡合并为一张摘要卡；
  底部「快捷操作」卡直接删除（入口都在格子/页签里）。 -->
<template>
  <v-container class="dashboard-page" fluid>
    <div v-if="!props.embedded" class="d-flex align-center justify-space-between ga-2">
      <div class="min-w-0">
        <div class="dashboard-page__title">网盘订阅仪表盘</div>
      </div>
      <v-btn
        icon="mdi-refresh"
        variant="text"
        size="small"
        :loading="overviewLoading || summaryLoading || accountLoading"
        title="刷新仪表盘"
        @click="refreshAll" />
    </div>

    <!-- 账户 + 系统状态：115STRM 首页首行 7/5 分栏。 -->
    <v-row>
      <v-col cols="12" md="7" class="d-flex">
        <AccountCard
          :account="account"
          :provider-key="providerKey"
          :loading="accountLoading"
          :refreshing="accountRefreshing"
          class="flex-grow-1"
          @refresh="refreshAccount" />
      </v-col>
      <v-col cols="12" md="5" class="d-flex">
        <SystemStatusCard
          :plugin-enabled="true"
          :drive-connected="accountConnected"
          :drive-name="providerName"
          :task-active="activeTaskCount > 0"
          :task-text="overview.runtime?.task || ''"
          :loading="accountLoading || overviewLoading"
          class="flex-grow-1" />
      </v-col>
    </v-row>

    <!-- 七模块导航：115STRM 首页 ROW 2“功能配置概览”8 tile 的位置，
      状态行之后、统计之前，醒目在前；计数全部取已有状态（见 moduleNavItems 注释）。 -->
    <ModuleNavCard :items="moduleNavItems" @navigate="navTo" />

    <!-- 转存统计：复用 StatsGrid，指标口径即 /overview 的 stats
      （总转存 / 今日转存 / 成功 / 失败）。 -->
    <div>
      <v-skeleton-loader v-if="overviewLoading && !overviewLoaded" type="card" />
      <v-alert v-else-if="overviewError" type="error" variant="tonal" density="compact">
        {{ overviewError }}
      </v-alert>
      <StatsGrid v-else :stats="overview.stats || []" />
    </div>

    <!-- 进行中任务：复用 RuntimeCard，数据源是 /overview 的 runtime。 -->
    <v-card variant="outlined" class="csx-card">
      <v-card-item class="csx-card-head">
        <template #prepend>
          <v-icon icon="mdi-cog-sync-outline" size="18" color="primary" />
        </template>
        <v-card-title class="csx-card-title">进行中任务</v-card-title>
        <template #append>
          <v-chip size="small" variant="tonal" color="default">
            {{ activeTaskCount ? `${activeTaskCount} 个进行中` : "空闲" }}
          </v-chip>
        </template>
      </v-card-item>
      <v-card-text class="pt-0">
        <RuntimeCard :runtime="overview.runtime || {}" :active="activeTaskCount > 0" @stop-task="confirmStopTask" />
      </v-card-text>
    </v-card>

    <!-- 最近转存：HistoryTable 只读一览，只取前 5 条；“查看全部”进工作台
      的失败记录表（与 TabFailureTable 同一份数据），不在首页做搜索 /
      批量操作 / 分页。 -->
    <v-card variant="outlined" class="csx-card">
      <v-card-item class="csx-card-head">
        <template #prepend>
          <v-icon icon="mdi-history" size="18" color="primary" />
        </template>
        <v-card-title class="csx-card-title">最近转存</v-card-title>
        <template #append>
          <v-btn
            variant="tonal"
            size="small"
            :href="props.embedded ? undefined : '#/plugin-app/CloudSubscribeX/main'"
            @click="navTo('search')">
            查看全部
          </v-btn>
        </template>
      </v-card-item>
      <HistoryTable
        :api="api"
        :items="recentHistory"
        :loading="overviewLoading"
        :retrying-key="historyBusyKey"
        :deleting-key="historyBusyKey"
        read-only
        @retry="confirmRetryHistory"
        @delete="confirmDeleteHistory" />
    </v-card>

    <!-- 频道监控 + 渠道摘要：3.7.4 起合并为一张摘要卡（此前是 md=6/6 两张卡），
      只读摘要，详情与操作在渠道管理页；两入口本来就都进渠道管理，只留一个按钮。
      注意：CSX v3 没有 TG 状态端点（只有 v2 旧版有），这里用已有的
      channels/summary（tg_monitor_enabled / tg_total / tg_enabled）。 -->
    <v-card variant="outlined" class="csx-card">
      <v-card-item class="csx-card-head">
        <template #prepend>
          <v-icon icon="mdi-hub-outline" size="18" color="primary" />
        </template>
        <v-card-title class="csx-card-title">频道与渠道</v-card-title>
        <template #append>
          <v-btn
            variant="tonal"
            size="small"
            :href="props.embedded ? undefined : '#/plugin-app/CloudSubscribeX/channels'"
            @click="navTo('channels')">
            打开渠道管理
          </v-btn>
        </template>
      </v-card-item>
      <v-card-text class="pt-0">
        <div class="channel-summary-row">
          <span class="channel-summary-label">频道监控</span>
          <span class="channel-summary-text text-caption">
            <span v-if="summaryError" class="text-error">状态加载失败：{{ summaryError }}</span>
            <span v-else-if="summaryLoaded">
              {{ summary.tg_monitor_enabled ? "已启用" : "未启用" }} · {{ summary.tg_total || 0 }} 个频道 ·
              {{ summary.tg_enabled || 0 }} 个已启用
            </span>
            <span v-else class="text-medium-emphasis">正在加载状态…</span>
          </span>
        </div>
        <div class="channel-summary-row">
          <span class="channel-summary-label">渠道管理</span>
          <span class="channel-summary-text text-caption">
            <span v-if="summaryError" class="text-error">状态加载失败：{{ summaryError }}</span>
            <span v-else-if="summaryLoaded">
              {{ summary.total || 0 }} 个渠道 · {{ summary.enabled || 0 }} 个已启用 · 搜索源
              {{ summary.search_enabled || 0 }}/{{ summary.search_total || 0 }}
            </span>
            <span v-else class="text-medium-emphasis">正在加载状态…</span>
          </span>
        </div>
      </v-card-text>
    </v-card>

    <ConfirmDialog
      v-model="confirmVisible"
      :title="confirmTitle"
      :body="confirmBody"
      :icon="confirmIcon"
      :icon-color="confirmIconColor"
      :confirm-text="confirmText"
      :confirm-color="confirmColor"
      :loading="confirmLoading"
      @confirm="runConfirm" />
    <v-snackbar v-model="noticeVisible" :color="noticeType" location="top" timeout="3000">
      {{ noticeMessage }}
    </v-snackbar>
  </v-container>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, ref } from "vue"
import StatsGrid from "./StatsGrid.vue"
import RuntimeCard from "./RuntimeCard.vue"
import HistoryTable from "./HistoryTable.vue"
import AccountCard from "./AccountCard.vue"
import SystemStatusCard from "./SystemStatusCard.vue"
import ModuleNavCard from "./ModuleNavCard.vue"

const ConfirmDialog = defineAsyncComponent(() => import("../dialogs/ConfirmDialog.vue"))

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  // 3.7.1：嵌入 PluginWorkbench 顶部仪表盘区时为 true（隐藏标题行，
  // 导航改发 navigate 直切页签，不跳路由/不写 sessionStorage）。
  embedded: { type: Boolean, default: false },
})

const emit = defineEmits(["navigate"])

const api = props.api
const pluginId = props.pluginId

// 与 PluginWorkbench.vue 的 MAIN_TABS 同一份顺序与文案。
const mainTabs = [
  { value: "search", title: "搜索", icon: "mdi-magnify" },
  { value: "subscribe", title: "订阅", icon: "mdi-format-list-checks" },
  { value: "download", title: "下载", icon: "mdi-cloud-download-outline" },
  { value: "organize", title: "整理", icon: "mdi-folder-move-outline" },
  { value: "strm", title: "STRM", icon: "mdi-file-video-outline" },
  { value: "drive", title: "网盘驱动", icon: "mdi-cloud-cog-outline" },
  { value: "channels", title: "渠道管理", icon: "mdi-hub-outline" },
]

const overview = ref({ stats: [], runtime: {}, recent_history: [], provider: {} })
const overviewLoading = ref(false)
const overviewLoaded = ref(false)
const overviewError = ref("")
const summary = ref({
  total: 0,
  enabled: 0,
  search_total: 0,
  search_enabled: 0,
  tg_total: 0,
  tg_enabled: 0,
  tg_monitor_enabled: false,
})
const summaryLoaded = ref(false)
const summaryLoading = ref(false)
const summaryError = ref("")
const account = ref({})
const accountLoading = ref(false)
const accountRefreshing = ref(false)
const historyBusyKey = ref("")

const noticeVisible = ref(false)
const noticeMessage = ref("")
const noticeType = ref("success")

function notify(text, type = "success") {
  noticeMessage.value = text
  noticeType.value = ["success", "info", "warning", "error"].includes(type) ? type : "success"
  noticeVisible.value = true
}

function goTab(value) {
  try {
    window.sessionStorage?.setItem("csxMainTab", value)
  } catch (_) {
    // sessionStorage 不可用时忽略，仍进插件主页默认订阅页。
  }
}

// 3.7.1：统一导航出口。独立仪表盘页保持原行为（写 sessionStorage 后
// 跟随 href 跳工作台）；嵌入仪表盘区时 tile 没有 href，改发 navigate
// 让父组件直接切页签，不跳路由、不写 sessionStorage。
function navTo(value) {
  if (props.embedded) emit("navigate", value)
  else goTab(value)
}

async function loadOverview() {
  if (!api?.get || overviewLoading.value) return
  overviewLoading.value = true
  overviewError.value = ""
  try {
    // 默认 include_runtime=true：同一份数据同时喂 StatsGrid 与 RuntimeCard。
    const result = await api.get(`plugin/${pluginId}/overview`)
    if (!result?.success) throw new Error(result?.message || "获取数据失败")
    overview.value = { ...overview.value, ...(result.data || {}) }
    overviewLoaded.value = true
  } catch (e) {
    overviewError.value = e?.message || "获取数据失败"
  } finally {
    overviewLoading.value = false
  }
}

async function loadSummary() {
  if (!api?.get) {
    summaryError.value = "接口不可用"
    return
  }
  summaryLoading.value = true
  try {
    const result = await api.get(`plugin/${pluginId}/channels/summary`)
    if (result?.success) {
      summary.value = result.data || summary.value
      summaryLoaded.value = true
    } else {
      summaryError.value = result?.message || "获取数据失败"
    }
  } catch (e) {
    summaryError.value = e?.message || "获取数据失败"
  } finally {
    summaryLoading.value = false
  }
}

async function loadAccount() {
  if (!api?.get) return
  accountLoading.value = true
  try {
    // ui_options?scope=drive 的 data.account：当前网盘的缓存账户快照
    //（user_my_info / 存储空间，见 AccountCard 注释）。
    const result = await api.get(`plugin/${pluginId}/ui_options?scope=drive`)
    const data = result?.data?.data || result?.data || {}
    if (result?.success === false) throw new Error(result?.message || "获取账户信息失败")
    account.value = data.account && typeof data.account === "object" ? data.account : {}
  } catch (e) {
    account.value = { connected: false, error: e?.message || "账户信息加载失败" }
  } finally {
    accountLoading.value = false
  }
}

function refreshAll() {
  void loadOverview()
  void loadSummary()
  void loadAccount()
}

const providerKey = computed(() => String(overview.value.provider?.key || "115"))
const providerName = computed(() => String(overview.value.provider?.name || providerKey.value))
const accountConnected = computed(() => Boolean(account.value?.connected))

async function refreshAccount() {
  if (!api?.post || accountRefreshing.value) return
  accountRefreshing.value = true
  try {
    // 与 PluginWorkbench.refreshAccount 同一接口；后端刷新后会清
    // ui_options 缓存（api_vue_refresh_account），随后重拉即是新数据。
    const result = await api.post(`plugin/${pluginId}/account/refresh`, {
      key: `drive:${providerKey.value}`,
    })
    if (result?.success === false) throw new Error(result?.message || "刷新账户信息失败")
    const fresh = result?.data?.account || result?.data?.data?.account
    if (fresh && typeof fresh === "object") {
      account.value = fresh
    } else {
      await loadAccount()
    }
    notify(result?.message || "账户信息已刷新", result?.data?.limited ? "warning" : "success")
  } catch (e) {
    notify(e?.message || "刷新账户信息失败", "error")
  } finally {
    accountRefreshing.value = false
  }
}

const runtimeTasks = computed(() => overview.value.runtime?.tasks || [])
const activeTaskCount = computed(
  () =>
    runtimeTasks.value.filter((task) =>
      ["queued", "running", "stopping", "downloading", "transferring", "postprocessing"].includes(task.status),
    ).length,
)
const downloadingCount = computed(() => runtimeTasks.value.filter((task) => task.status === "downloading").length)
const postprocessingCount = computed(() => runtimeTasks.value.filter((task) => task.status === "postprocessing").length)
const recentHistory = computed(() => (overview.value.recent_history || []).slice(0, 5))

// 七模块导航 tile 的计数口径（全部取已有状态，不新增接口）：
// 搜索=启用搜索源/总数（channels/summary），订阅=进行中任务数，
// 下载=离线中任务数，整理=后处理中任务数，STRM=最近转存条数，
// 网盘驱动=登录状态，渠道管理=启用渠道/总数。
// 3.7.4：计数 chip 统一中性色（D23），同一「计数」含义不再 5 色混用；
// 只有状态类徽标（系统状态卡、历史状态 chip）才按状态着色。
const moduleNavItems = computed(() => {
  const byValue = {
    search: {
      countText: `${summary.value.search_enabled || 0}/${summary.value.search_total || 0}`,
    },
    subscribe: { countText: String(activeTaskCount.value) },
    download: { countText: String(downloadingCount.value) },
    organize: { countText: String(postprocessingCount.value) },
    strm: { countText: String(recentHistory.value.length) },
    drive: {
      countText: accountConnected.value ? "已登录" : "未登录",
    },
    channels: {
      countText: `${summary.value.enabled || 0}/${summary.value.total || 0}`,
    },
  }
  return mainTabs.map((tab) => ({
    ...tab,
    href: props.embedded
      ? undefined
      : tab.value === "channels"
        ? "#/plugin-app/CloudSubscribeX/channels"
        : "#/plugin-app/CloudSubscribeX/main",
    countText: byValue[tab.value]?.countText ?? "",
    countColor: "default",
  }))
})

// ---- 最近转存的单行重试 / 删除：与 PluginWorkbench 同一套后端
// 接口（history/retry、delete），只在本页用一个 ConfirmDialog 走确认流程。
// 批量操作（重试全部/选中、标记成功、批量删除、清空）已随首页只读化移出，
// 只在工作台的失败记录表里（PluginWorkbench）。 ----
const confirmVisible = ref(false)
const confirmTitle = ref("")
const confirmBody = ref("")
const confirmIcon = ref("mdi-replay")
const confirmIconColor = ref("primary")
const confirmText = ref("确认")
const confirmColor = ref("primary")
const confirmLoading = ref(false)
const confirmAction = ref("")
const confirmRecords = ref([])

function openConfirm(action, { title, body, icon, iconColor, confirmText: text, confirmColor: color, records = [] }) {
  confirmAction.value = action
  confirmTitle.value = title
  confirmBody.value = body
  confirmIcon.value = icon || "mdi-replay"
  confirmIconColor.value = iconColor || "primary"
  confirmText.value = text || "确认"
  confirmColor.value = color || "primary"
  confirmRecords.value = records
  confirmVisible.value = true
}

function historyKey(record) {
  return [record?.time, record?.share_url, record?.file_name].join("|")
}

function retryIdentity(record) {
  return { time: record?.time, share_url: record?.share_url, file_name: record?.file_name }
}

function fullIdentity(record) {
  return {
    record_id: record?.record_id,
    time: record?.time,
    share_url: record?.share_url,
    file_name: record?.file_name,
    tmdb_id: record?.tmdb_id,
    season: record?.season,
    episode: record?.episode,
  }
}

function confirmRetryHistory(record) {
  openConfirm("retry", {
    title: "恢复历史任务",
    body: `确认恢复“${record?.title || record?.file_name || "此记录"}”的转存任务？将重新检查目标文件、本地缓存和原分享，必要时重新执行跨盘转存及后处理。`,
    records: [record],
  })
}

function confirmDeleteHistory(record) {
  if (String(record?.status || "") === "处理中") {
    notify("任务仍在处理，完成后才能删除失败记录", "warning")
    return
  }
  openConfirm("delete", {
    title: "删除失败记录",
    icon: "mdi-delete-outline",
    iconColor: "error",
    body: `确认删除“${record?.file_name || "此记录"}”的失败记录？网盘文件和 STRM 均会保留。`,
    confirmText: "确认删除",
    confirmColor: "error",
    records: [record],
  })
}

function confirmStopTask(taskId) {
  openConfirm("stop-task", {
    title: "停止任务",
    icon: "mdi-stop-circle-outline",
    iconColor: "warning",
    body: "确认停止此任务？任务将在安全节点停止，已完成的处理不会回退。",
    confirmText: "确认停止",
    confirmColor: "warning",
    records: [{ taskId }],
  })
}

async function runConfirm() {
  if (confirmLoading.value) return
  confirmLoading.value = true
  historyBusyKey.value = "batch"
  try {
    const action = confirmAction.value
    const records = confirmRecords.value
    if (action === "retry") {
      const result = await api.post(`plugin/${pluginId}/history/retry`, retryIdentity(records[0] || {}))
      if (!result?.success) throw new Error(result?.message || "重试失败")
      notify(result.message || "已重新提交处理")
    } else if (action === "delete") {
      const result = await api.post(`plugin/${pluginId}/history/delete`, fullIdentity(records[0] || {}))
      if (!result?.success) throw new Error(result?.message || "删除失败")
      notify(result.message || "失败记录已删除")
    } else if (action === "stop-task") {
      const result = await api.post(`plugin/${pluginId}/sync/task/stop`, {
        task_id: records[0]?.taskId,
      })
      if (!result?.success) throw new Error(result?.message || "停止任务失败")
      notify(result.message || "已停止任务")
    }
    confirmVisible.value = false
    await loadOverview()
  } catch (e) {
    notify(e?.message || "操作失败", "error")
  } finally {
    confirmLoading.value = false
    historyBusyKey.value = ""
  }
}

onMounted(() => {
  loadOverview()
  loadSummary()
  loadAccount()
})
</script>

<style scoped>
.dashboard-page {
  /* 3.7.4：最大宽 960 → 1280（D01）；横向留白仍是 16px、≤959px 12px，
     一行不动（3.7.3 窄屏 gutter 保留）。 */
  max-width: 1280px;
  /* 3.7.3：横向留白写死在自身 scoped 样式里（16px），不再只靠宿主
     Vuetify .v-container 的默认 padding——生产构建不带 vuetify/styles，
     宿主版本与挂载方式都不可控，3.7.2 窄屏截图上它就是 0。独立入口
     AppPageDashboard 没有外层容器，同样靠这一条。 */
  padding: 16px 16px 24px;
  /* 3.7.4：行间统一 14px 一个 token（D02）——容器 flex column + gap，
     取代此前 mb-4（16px）+ v-row 默认槽宽 24px + 卡内 mb-4 三值混用。
     v-row 的纵向 -12px 负边距会吃掉 gap，改为只留横向 -12px（与 v-col
     的 12px 槽宽对齐，卡片仍对齐在留白内）。 */
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.dashboard-page > .v-row {
  margin-top: 0;
  margin-bottom: 0;
}

.dashboard-page__title {
  font-size: 16px;
  font-weight: 600;
  line-height: 1.4;
}

/* 3.7.4：首页统一卡片——outlined 一种样式、圆角 12px（与设置组卡片
   一致）、零阴影；卡头 hairline + 淡 tint 底；标题 14px/600（与设置组
   .group-title 同档）。 */
.csx-card {
  border-radius: 12px;
}

.csx-card-head {
  border-bottom: 1px solid rgba(var(--v-border-color), 0.12);
  background: linear-gradient(90deg, rgba(var(--v-theme-primary), 0.06), rgba(var(--v-theme-primary), 0.02));
}

.csx-card-title {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
}

/* 3.7.4：频道与渠道摘要行——标签 14px + 摘要 12px，行高 44px、行间 hairline。 */
.channel-summary-row {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 44px;
  padding: 10px 0;
}

.channel-summary-row + .channel-summary-row {
  border-top: 1px solid rgba(var(--v-border-color), 0.12);
}

.channel-summary-label {
  flex: 0 0 auto;
  font-size: 14px;
  font-weight: 500;
}

.channel-summary-text {
  flex: 1 1 auto;
  min-width: 0;
  font-variant-numeric: tabular-nums;
}

/* 3.7.3：窄屏 gutter 12px（390px 下内容左右留 12px，不贴边；上游
   115STRM 窄屏 body padding 是 10px，12px 与 v-col 的 12px 槽宽对齐，
   v-row 的 -12px 负边距正好抵消，不出血、不溢出）。 */
@media (max-width: 959px) {
  .dashboard-page {
    padding: 12px 12px 20px;
  }
}
</style>
