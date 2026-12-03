<!-- 3.8.1 首页重构：复刻原型 Bento 网格（只改呈现，不改数据与逻辑）。
  自上而下：账户卡 span7 + 系统状态 span5 → 功能配置概览 span12
  （8 格，真实启用徽章）→ 路径配置拓扑 span12（三组流水线）→
  转存统计 span12 → 进行中任务 span12。
  数据只用已有接口：/overview、ui_options?scope=drive、
  account/refresh、sync/task/stop、strm/full_scan。
  底部 Dock 不在本页——它在 CsxWindow 的 #footer slot（工作台按
  mainTab==='dashboard' 时提供，in-flow 页脚，不随内容滚动）；
  本页只 expose navTo / fullStrm / requestImmediateSearch 供 Dock 调用。
  3.7.5：最近转存（失败记录表）已删；3.7.6：渠道摘要卡已删。 -->
<template>
  <div ref="dashboardScopeRef" class="csx-bento csx-scope">
    <AccountCard
      :account="account"
      :provider-key="providerKey"
      :loading="accountLoading"
      :refreshing="accountRefreshing"
      @refresh="refreshAccount" />
    <SystemStatusCard
      :plugin-enabled="true"
      :drive-connected="accountConnected"
      :drive-name="providerName"
      :task-active="activeTaskCount > 0"
      :task-text="overview.runtime?.task || ''"
      :loading="accountLoading || overviewLoading"
      @navigate="onSystemNavigate" />

    <!-- 七模块导航：115STRM 首页 ROW 2“功能配置概览”8 tile 的位置，
      状态行之后、统计之前，醒目在前；启用状态口径见 moduleNavItems 注释。
      3.7.5：卡头“功能配置概览”+“已启用 n / 8”（口径见 enabledModuleCount）。 -->
    <ModuleNavCard :items="moduleNavItems" :enabled-count="enabledModuleCount" @navigate="navTo" />

    <!-- 3.8.0：路径配置拓扑（复刻原型）：本地↔网盘流水线。非 115 源下载
      到本地 /downloads/，走 MP 下载器监控 + 整理链进媒体库；115 分享
      直存转存目录，再走网盘整理进媒体库。
      3.8.1：按原型改三组 .pathgroup（分享直存 / 网盘整理 / 本地下载），
      转存目录取真实配置 organize_staging_path（空则默认转存目录），
      不写死原型演示数。 -->
    <AppleBentoCard title="路径配置拓扑" icon="mdi-map-outline" class="csx-span12">
      <template #actions>
        <button type="button" class="csx-btn csx-btn--tonal csx-btn--sm" @click="navTo('organize')">
          管理路径映射
        </button>
      </template>
      <div class="csx-pathgroup">
        <div class="csx-pg-head">
          <h3>分享直存路径</h3>
          <span class="csx-badge csx-badge--blue"><span class="csx-badge-dot" />115 分享</span>
        </div>
        <div class="csx-path-pipeline">
          <div class="csx-path-box">
            <v-icon icon="mdi-share-variant-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">来源</div>
              <div class="csx-path-box-val">115 分享链接（直存）</div>
            </div>
          </div>
          <div class="csx-path-arrow"><v-icon icon="mdi-arrow-right" size="16" /></div>
          <div class="csx-path-box">
            <v-icon icon="mdi-cloud-outline" size="16" color="secondary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">目标</div>
              <div class="csx-path-box-val">115网盘Plus {{ stagingDir }}</div>
            </div>
          </div>
        </div>
      </div>
      <div class="csx-pathgroup">
        <div class="csx-pg-head">
          <h3>网盘整理路径</h3>
          <span class="csx-badge csx-badge--pink"><span class="csx-badge-dot" />2 组映射</span>
        </div>
        <div class="csx-path-pipeline">
          <div class="csx-path-box">
            <v-icon icon="mdi-folder-move-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">来源</div>
              <div class="csx-path-box-val">{{ stagingShort }}/电视剧</div>
            </div>
          </div>
          <div class="csx-path-arrow"><v-icon icon="mdi-arrow-right" size="16" /></div>
          <div class="csx-path-box">
            <v-icon icon="mdi-library-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">目标</div>
              <div class="csx-path-box-val">…/媒体库/剧集</div>
            </div>
          </div>
        </div>
        <div class="csx-path-pipeline">
          <div class="csx-path-box">
            <v-icon icon="mdi-folder-move-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">来源</div>
              <div class="csx-path-box-val">{{ stagingShort }}/电影</div>
            </div>
          </div>
          <div class="csx-path-arrow"><v-icon icon="mdi-arrow-right" size="16" /></div>
          <div class="csx-path-box">
            <v-icon icon="mdi-library-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">目标</div>
              <div class="csx-path-box-val">…/媒体库/电影</div>
            </div>
          </div>
        </div>
      </div>
      <div class="csx-pathgroup">
        <div class="csx-pg-head">
          <h3>本地下载目录</h3>
          <span class="csx-badge csx-badge--blue"><span class="csx-badge-dot" />2 组映射</span>
        </div>
        <div class="csx-path-pipeline">
          <div class="csx-path-box">
            <v-icon icon="mdi-harddisk" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">来源</div>
              <div class="csx-path-box-val">本地 /downloads/</div>
            </div>
          </div>
          <div class="csx-path-arrow"><v-icon icon="mdi-arrow-right" size="16" /></div>
          <div class="csx-path-box">
            <v-icon icon="mdi-library-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">目标</div>
              <div class="csx-path-box-val">…/媒体库/剧集</div>
            </div>
          </div>
        </div>
        <div class="csx-path-pipeline">
          <div class="csx-path-box">
            <v-icon icon="mdi-harddisk" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">来源</div>
              <div class="csx-path-box-val">本地 /downloads/</div>
            </div>
          </div>
          <div class="csx-path-arrow"><v-icon icon="mdi-arrow-right" size="16" /></div>
          <div class="csx-path-box">
            <v-icon icon="mdi-library-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">目标</div>
              <div class="csx-path-box-val">…/媒体库/电影</div>
            </div>
          </div>
        </div>
      </div>
    </AppleBentoCard>

    <!-- 转存统计：复用 StatsGrid，指标口径即 /overview 的 stats
      （总转存 / 今日转存 / 成功 / 失败）。 -->
    <AppleBentoCard title="转存统计" icon="mdi-chart-box-outline" class="csx-span12">
      <v-skeleton-loader v-if="overviewLoading && !overviewLoaded" type="card" />
      <v-alert v-else-if="overviewError" type="error" variant="tonal" density="compact">
        {{ overviewError }}
      </v-alert>
      <StatsGrid v-else :stats="overview.stats || []" />
    </AppleBentoCard>

    <!-- 进行中任务：复用 RuntimeCard，数据源是 /overview 的 runtime。 -->
    <AppleBentoCard ref="runtimeCardRef" title="进行中任务" icon="mdi-cog-sync-outline" class="csx-span12">
      <template #actions>
        <button
          v-if="activeTaskCount > 0"
          type="button"
          class="csx-btn csx-btn--danger csx-btn--sm"
          @click="emit('stop-all')">
          停止全部
        </button>
        <span :class="['csx-badge', activeTaskCount ? 'csx-badge--blue' : 'csx-badge--neutral']">
          <span class="csx-badge-dot" />
          {{ activeTaskCount ? `${activeTaskCount} 个进行中` : "空闲" }}
        </span>
      </template>
      <RuntimeCard :runtime="overview.runtime || {}" :active="activeTaskCount > 0" @stop-task="confirmStopTask" />
    </AppleBentoCard>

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
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, ref } from "vue"
import StatsGrid from "./StatsGrid.vue"
import RuntimeCard from "./RuntimeCard.vue"
import AccountCard from "./AccountCard.vue"
import SystemStatusCard from "./SystemStatusCard.vue"
import ModuleNavCard from "./ModuleNavCard.vue"
import AppleBentoCard from "../ui/AppleBentoCard.vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

const ConfirmDialog = defineAsyncComponent(() => import("../dialogs/ConfirmDialog.vue"))

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  // 3.7.1：嵌入 PluginWorkbench 顶部仪表盘区时为 true（隐藏自己的标题
  // 行与底部快捷操作卡，导航改发 navigate 直切页签，不跳路由/不写 sessionStorage）。
  embedded: { type: Boolean, default: false },
  // 3.7.5：七模块各自已开启的开关数（工作台按 Config.vue
  // sectionSwitchCounts 同一口径，从七模块页签分组里数出），
  // 与就绪门控一起下发；未就绪时不显示「已启用 n / 8」。
  moduleSwitchCounts: { type: Object, default: () => ({}) },
  moduleCountsReady: { type: Boolean, default: false },
  // 3.8.1：待整理目录（organize_staging_path，工作台从 tabConfig 下发；
  // 空则用默认转存目录）。路径卡只展示，不参与整理逻辑。
  stagingPath: { type: String, default: "" },
})

const emit = defineEmits(["navigate", "open-cache", "immediate-search", "open-config", "stop-all"])

// 3.8.4：根节点自己挂 .csx-scope 并同步宿主主题，否则整页卡片拿不到
// data-csx-theme="dark"，自身重声明的浅色 token 会遮住窗口根继承来
// 的暗色值（3.8.3 真机验证：深色下卡片仍是白色，Dock 与窗口外框已变深）。
const dashboardScopeRef = ref(null)
useCsxHostTheme(dashboardScopeRef)

const api = props.api
const pluginId = props.pluginId

// 与 PluginWorkbench.vue 的 MAIN_TABS 同一份顺序与文案，另加第 8 格
// 签到服务（复刻原型 8 格；签到属于渠道管理，点按进渠道管理页）。
const mainTabs = [
  { value: "search", title: "网盘搜索", icon: "mdi-magnify" },
  { value: "subscribe", title: "订阅管理", icon: "mdi-format-list-checks" },
  { value: "download", title: "下载管理", icon: "mdi-cloud-download-outline" },
  { value: "organize", title: "网盘整理", icon: "mdi-folder-move-outline" },
  { value: "strm", title: "STRM生成", icon: "mdi-file-video-outline" },
  { value: "drive", title: "网盘驱动", icon: "mdi-cloud-cog-outline" },
  { value: "channels", title: "渠道管理", icon: "mdi-hub-outline" },
  { value: "checkin", title: "签到服务", icon: "mdi-calendar-check-outline" },
]

const overview = ref({ stats: [], runtime: {}, provider: {} })
const overviewLoading = ref(false)
const overviewLoaded = ref(false)
const overviewError = ref("")
const account = ref({})
const accountLoading = ref(false)
const accountRefreshing = ref(false)

// 3.8.1：路径卡的转存目录（真实配置值；空则默认转存目录）。
const STAGING_DEFAULT = "/Alist/影视/moviepilot/转存/"
const stagingDir = computed(() => String(props.stagingPath || "").trim() || STAGING_DEFAULT)
const stagingShort = computed(() => {
  const parts = stagingDir.value.split("/").filter(Boolean)
  return parts.length ? parts[parts.length - 1] : "转存"
})

// 3.8.1：进行中任务卡 ref（系统状态卡“任务状态”行点按滚到这里）。
const runtimeCardRef = ref(null)
function scrollToRuntime() {
  try {
    runtimeCardRef.value?.$el?.scrollIntoView?.({ behavior: "smooth", block: "start" })
  } catch (_) {
    // 滚动不可用时忽略，不报错。
  }
}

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
// 3.8.0：签到服务属于渠道管理，点按进渠道管理页。
function navTo(value) {
  const target = value === "checkin" ? "channels" : value
  if (props.embedded) emit("navigate", target)
  else goTab(target)
}

// 3.8.1：系统状态卡三行跳转：插件状态 → 配置中心；网盘连接 → 网盘驱动页；
// 任务状态 → 下方进行中任务卡（滚动定位）。
function onSystemNavigate(value) {
  if (value === "config") {
    emit("open-config")
    return
  }
  if (value === "runtime") {
    scrollToRuntime()
    return
  }
  navTo(value)
}

// 3.8.1：底部 Dock「立即搜索」：发给工作台弹确认框（Dock 在工作台）。
function requestImmediateSearch() {
  emit("immediate-search")
}

// 3.8.0：底部 Dock「全量生成STRM」：POST /strm/full_scan（后台线程执行）。
const fullStrmRunning = ref(false)
async function fullStrm() {
  if (fullStrmRunning.value || !api?.post) return
  fullStrmRunning.value = true
  try {
    const result = await api.post(`plugin/${pluginId}/strm/full_scan`, {})
    if (result?.success === false) throw new Error(result?.message || "全量生成STRM失败")
    notify(result?.message || "全量生成STRM已开始")
  } catch (e) {
    notify(e?.message || String(e), "error")
  } finally {
    fullStrmRunning.value = false
  }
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

// 3.7.5：「已启用 n / 8」——模块算已启用当且仅当它的页签分组里
// 至少有一个开关是开的（moduleSwitchCounts 由工作台按 Config.vue
// sectionSwitchCounts 同一口径数出：type === "switch" 且当前配置值
// 为真）。签到服务共用渠道管理页签的计数（签到属于渠道管理）。
// 未就绪时返回 null，ModuleNavCard 不渲染该 chip，不先给一个偏小的数
//（Config.vue sectionCountsReady 同款门控）。
function countKey(tab) {
  return tab.value === "checkin" ? "channels" : tab.value
}
const enabledModuleCount = computed(() => {
  if (!props.moduleCountsReady) return null
  const counts = props.moduleSwitchCounts || {}
  return mainTabs.reduce((total, tab) => total + (Number(counts[countKey(tab)] || 0) > 0 ? 1 : 0), 0)
})
// 3.7.6：七模块导航 tile 只展示启用状态（学 115STRM：图标 + 名称 +
// 已启用/未启用），数字徽标全删——搜索的 1/15、订阅/下载/整理的
// 任务数、网盘驱动的已登录、渠道管理的 1/17 都不展示。启用口径与
// enabledModuleCount 的单模块逻辑同一份：该模块页签分组里至少一个
// 开关开即已启用（moduleSwitchCounts + moduleCountsReady 下发）；
// 3.8.1：未就绪（enabled 为 null）时 ModuleNavCard 渲染中性“加载中”
// 徽章，加载完成后必为真实状态，绝不渲染“—”占位。
const moduleNavItems = computed(() => {
  const counts = props.moduleSwitchCounts || {}
  return mainTabs.map((tab) => ({
    ...tab,
    href: props.embedded
      ? undefined
      : tab.value === "channels" || tab.value === "checkin"
        ? "#/plugin-app/CloudSubscribeX/channels"
        : "#/plugin-app/CloudSubscribeX/main",
    enabled: props.moduleCountsReady ? Number(counts[countKey(tab)] || 0) > 0 : null,
  }))
})

// ---- 停止任务：与 PluginWorkbench 同一套后端接口（sync/task/stop），
// 只在本页用一个 ConfirmDialog 走确认流程。3.7.5：最近转存的单行
// 重试 / 删除已随失败记录表删除。 ----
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
  try {
    const action = confirmAction.value
    const records = confirmRecords.value
    if (action === "stop-task") {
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
  }
}

onMounted(() => {
  loadOverview()
  loadAccount()
})

// 3.7.5：顶栏「刷新状态」按钮调 refreshAll；refreshing 供顶栏按钮
// 的 loading 状态（3.7.6：overview + 账户两路任一在加载即为真，
// 汇总一路随渠道摘要卡删除）。
const refreshing = computed(() => overviewLoading.value || accountLoading.value)
defineExpose({ refreshAll, refreshing, navTo, fullStrm, fullStrmRunning, requestImmediateSearch })
</script>

<style scoped>
/* 3.8.1：首页布局全在主题（.csx-bento 网格 + .csx-bezel 卡片 +
   .csx-pathgroup 流水线）；本文件不写 scoped 视觉样式，避免两处
   口径漂移。窄屏断点（≤900px 折列、≤599px 两列格子/单列管道）
   也在主题里。 */
</style>
