<!-- 3.7.0 首页重构：115STRM 式布局的 plain Vuetify 翻译（只取版式，不搬实现）。
  自上而下：账户卡 + 系统状态（7/5 分栏，≤960px 上下堆叠）→ 七模块
  导航格子（115STRM 首页 ROW 2 功能 tile 的位置，醒目在前，点格子进
  对应页签独立视图）→ 转存统计 StatsGrid（/overview 供数）→ 进行中
  任务 RuntimeCard。3.7.6：渠道摘要卡已删（Howard 手机验 3.7.5：
  这张卡可删，渠道入口在格子/页签里已有），随之整路汇总加载状态
  一并删除——ChannelManager 是独立组件，自己调汇总接口，
  不用这份数据；工作台顶栏只调本页暴露的 refreshAll/refreshing，
  刷新仍是 overview + 账户两路。
  3.7.5：最近转存（失败记录表）已删——表组件与数据层一并删除，后端
  失败记录接口亦删（洗版入口除外）；仪表盘的转存统计数（总转存 /
  成功 / 失败计数）不是记录表，留着。
  3.7.3：格子从转存表之后提到状态行之后（此前 3.7.0 的
  顺序是统计 → 进行中 → 最近转存 → 格子，入口埋得太深）；统计与进行中
  任务仍按上游节顺序放在 tile 之后。横向留白写死在自身 scoped 样式里
  （16px，≤959px 12px），不再只靠宿主 Vuetify .v-container——生产构建
  不带 vuetify/styles，3.7.2 窄屏截图上它就是 0，卡片全宽贴边。
  不搬窗口壳、不锁滚动、不设 fixed Dock，沿用 MP 宿主页面滚动
  （v-container + v-card）。数据只用已有接口：/overview、
  ui_options?scope=drive、account/refresh、sync/task/stop。
  3.7.1：embedded 模式——作为 PluginWorkbench 顶部的仪表盘区嵌入时，
  隐藏自己的标题行 + 刷新按钮；导航不再跳路由 /
  写 sessionStorage，改发 navigate 让父组件直接切页签；数据加载
  （loadOverview/loadAccount）原样保留，随工作台首屏加载。
  3.7.4：按 115STRM 视觉对照精简——行间统一 14px 一个 token（容器
  flex column gap，去掉 mb-4 混用；最大宽放宽到 1280，横向留白仍是
  16px / ≤959px 12px，一行不动）；卡片统一 outlined + 圆角 12px
  （与设置组卡片一致）、卡头 hairline + 淡 tint 底、标题 14px/600；
  卡头去 tonal 气泡改 18px 裸图标、删全部卡头副文；标题行只留 16px/600
  标题 + 刷新按钮；模块计数 chip 统一中性色；历史卡改只读列表（搜索/
  批量操作/复选框/分页器只在工作台）；频道监控与渠道摘要两张卡合并为一张摘要卡；
  底部「快捷操作」卡直接删除（入口都在格子/页签里）。
  3.7.5：首页按 115STRM 首页截图逐项对照重排——顶栏改到工作台
  （标题 + 已启用徽标 + 刷新状态 + 配置中心，删副文与版本/就绪
  chip）；功能配置概览卡头改“功能配置概览”+“已启用 n / 7”（口径
  见 enabledModuleCount）；「最近转存」历史卡与底部「重试失败」
  快捷操作随失败记录表删除（见文件头 3.7.5 失败删除注记），底部
  静态快捷行只留立即搜索 / 智能体检 / 清理缓存 3 个，不 fixed；
  统计与进行中仍按 3.7.4 的紧凑行保留，不改回大卡片。
  3.7.6：Howard 手机验 3.7.5，首页边距与格子丑——窄屏留白根因修
  （见 .dashboard-page 与 .dashboard-top-row 注释：首行 v-row/v-col
  的宿主间距链失效，顶边实测只剩约 8px；改普通 flex div，关键间距
  全部写死在 scoped 样式里，不再依赖宿主 Vuetify 默认值）；渠道摘要卡
  删除（见文件头）；格子去全部数字徽标，只展示启用状态
  （图标 + 名称 + 已启用/未启用，口径沿用 enabledModuleCount 的
  单模块逻辑）；底部快捷行加「配置中心」（新 emit open-config，工作
  台接）；进行中任务卡头加「停止全部」（activeTaskCount > 0 时显示，
  新 emit stop-all，工作台接；顶栏的停止全部由工作台路搬到这里）。 -->
<template>
  <v-container class="dashboard-page csx-scope" fluid>
    <div v-if="!props.embedded" class="d-flex align-center justify-space-between ga-2">
      <div class="min-w-0">
        <div class="dashboard-page__title">网盘订阅仪表盘</div>
      </div>
      <v-btn
        icon="mdi-refresh"
        variant="text"
        size="small"
        :loading="overviewLoading || accountLoading"
        title="刷新仪表盘"
        @click="refreshAll" />
    </div>

    <!-- 账户 + 系统状态：115STRM 首页首行 7/5 分栏。3.7.6：不用 v-row/v-col——
      v-row 横向 -12px 负边距与 v-col 12px 槽宽全是宿主 Vuetify 默认值，
      生产构建不带 vuetify/styles，窄屏实测顶边只剩约 8px（设计链应给
      容器 12px + v-col 12px = 24px）；改普通 flex div，边距/gap/分栏比
      全部写死在下方 scoped 样式里。 -->
    <div class="dashboard-top-row">
      <div class="dashboard-top-col dashboard-top-col--main">
        <AccountCard
          :account="account"
          :provider-key="providerKey"
          :loading="accountLoading"
          :refreshing="accountRefreshing"
          class="flex-grow-1"
          @refresh="refreshAccount" />
      </div>
      <div class="dashboard-top-col dashboard-top-col--side">
        <SystemStatusCard
          :plugin-enabled="true"
          :drive-connected="accountConnected"
          :drive-name="providerName"
          :task-active="activeTaskCount > 0"
          :task-text="overview.runtime?.task || ''"
          :loading="accountLoading || overviewLoading"
          class="flex-grow-1" />
      </div>
    </div>

    <!-- 七模块导航：115STRM 首页 ROW 2“功能配置概览”8 tile 的位置，
      状态行之后、统计之前，醒目在前；启用状态口径见 moduleNavItems 注释。
      3.7.5：卡头改“功能配置概览”+“已启用 n / 7”（口径见 enabledModuleCount）。 -->
    <ModuleNavCard :items="moduleNavItems" :enabled-count="enabledModuleCount" @navigate="navTo" />

    <!-- 3.8.0：路径配置拓扑（复刻原型）：本地↔网盘流水线。非 115 源下载
      到本地 /downloads/，走 MP 下载器监控 + 整理链进媒体库；115 分享
      直存转存目录，再走网盘整理进媒体库。 -->
    <v-card variant="outlined" class="csx-card">
      <v-card-item class="csx-card-head">
        <template #prepend>
          <v-icon icon="mdi-map-outline" size="18" color="primary" />
        </template>
        <v-card-title class="csx-card-title">路径配置拓扑</v-card-title>
      </v-card-item>
      <v-card-text class="csx-card-body dashboard-topology">
        <div class="csx-path-pipeline">
          <div class="csx-path-box">
            <v-icon icon="mdi-harddisk" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">本地下载目录</div>
              <div class="csx-path-box-val">/downloads/</div>
            </div>
          </div>
          <div class="csx-path-arrow"><v-icon icon="mdi-arrow-right" size="18" /></div>
          <div class="csx-path-box">
            <v-icon icon="mdi-library-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">115 媒体库（MP 下载器监控 + 整理链）</div>
              <div class="csx-path-box-val">…/媒体库/</div>
            </div>
          </div>
        </div>
        <div class="csx-path-pipeline">
          <div class="csx-path-box">
            <v-icon icon="mdi-cloud-outline" size="16" color="secondary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">115 转存目录</div>
              <div class="csx-path-box-val">/Alist/影视/moviepilot/转存/</div>
            </div>
          </div>
          <div class="csx-path-arrow"><v-icon icon="mdi-arrow-right" size="18" /></div>
          <div class="csx-path-box">
            <v-icon icon="mdi-library-outline" size="16" color="primary" />
            <div class="csx-path-box-meta">
              <div class="csx-path-box-label">115 媒体库（网盘整理）</div>
              <div class="csx-path-box-val">…/媒体库/电影 | 剧集</div>
            </div>
          </div>
        </div>
      </v-card-text>
    </v-card>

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
          <div class="dashboard-task-head-actions">
            <!-- 3.7.6：停止全部从顶栏搬到这里（顶栏的按钮由工作台路删掉），
              仅当有进行中任务时显示；点按发 stop-all，工作台接确认流程。 -->
            <v-btn
              v-if="activeTaskCount > 0"
              variant="text"
              size="small"
              color="error"
              @click="emit('stop-all')">
              停止全部
            </v-btn>
            <v-chip size="small" variant="tonal" color="default">
              {{ activeTaskCount ? `${activeTaskCount} 个进行中` : "空闲" }}
            </v-chip>
          </div>
        </template>
      </v-card-item>
      <v-card-text class="csx-card-body">
        <RuntimeCard :runtime="overview.runtime || {}" :active="activeTaskCount > 0" @stop-task="confirmStopTask" />
      </v-card-text>
    </v-card>

    <!-- 3.7.5：最近转存（失败记录表）已删，见文件头注释。 -->

    <!-- 3.7.6：渠道摘要卡已删（见文件头），渠道入口在七模块格子
      与页签栏里已有，不再占一张卡。 -->

    <!-- 3.8.0：底部 Dock（复刻原型）：手动网盘整理粉色主按钮 /
      立即搜索 / 全量生成STRM / 智能体检。 -->
    <div class="dashboard-quick-row dashboard-dock" aria-label="快捷操作">
      <v-btn color="secondary" variant="flat" class="dashboard-quick-btn dashboard-dock-primary" @click="navTo('organize')">
        <v-icon icon="mdi-folder-move-outline" size="18" class="mr-2" />
        手动网盘整理
      </v-btn>
      <v-btn variant="outlined" class="dashboard-quick-btn" @click="emit('immediate-search')">
        <v-icon icon="mdi-magnify" size="18" class="mr-2" />
        立即搜索
      </v-btn>
      <v-btn variant="outlined" class="dashboard-quick-btn" :loading="fullStrmRunning" @click="fullStrm">
        <v-icon icon="mdi-file-video-outline" size="18" class="mr-2" />
        全量生成STRM
      </v-btn>
      <v-btn variant="outlined" class="dashboard-quick-btn" @click="navTo('drive')">
        <v-icon icon="mdi-heart-pulse" size="18" class="mr-2" />
        智能体检
      </v-btn>
    </div>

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
  // 3.7.5：七模块各自已开启的开关数（工作台按 Config.vue
  // sectionSwitchCounts 同一口径，从七模块页签分组里数出），
  // 与就绪门控一起下发；未就绪时不显示「已启用 n / 7」。
  moduleSwitchCounts: { type: Object, default: () => ({}) },
  moduleCountsReady: { type: Boolean, default: false },
})

const emit = defineEmits(["navigate", "open-cache", "immediate-search", "open-config", "stop-all"])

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
// 未就绪时 enabled 为 null，ModuleNavCard 渲染中性占位 "—"（不跳
// 布局），不先给一个错误的"未启用"。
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
defineExpose({ refreshAll, refreshing })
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
     取代此前 mb-4（16px）+ 卡内 mb-4 混用；窄屏见下方 ≤959px 覆盖，
     桌面 14px 不动。
     3.7.6 窄屏留白根因（Howard 手机验 3.7.5：顶部贴边、卡片看着贴边）：
     容器 padding 是写死的 12px 没错，但首行是 v-row/v-col——v-row 横向
     -12px 负边距与 v-col 12px 槽宽全是宿主 Vuetify 默认值，生产构建不带
     vuetify/styles（vite.config 把 "vuetify/styles" 设 shared generate:
     false，node_modules/vuetify 来的整棵 CSS 由 postcss 清空，网格与
     v-card-text 的默认间距全靠宿主 MP 的 Vuetify 版本/挂载方式）。实测
     3.7.5 手机截图（390 CSS px）：顶栏底到账号卡顶只有约 8px，而设计链
     应给容器 12px + v-col 12px = 24px——v-col 的 12px 顶槽宽在真实渲染里
     没落到实处，约 16px 顶边就这么丢了；横向卡片落在约 13px，是因为
     -12px 行负边距与 +12px 列槽宽恰好抵消——一对全靠宿主的数，哪边一变
     就贴边或内缩。修法：首行改普通 flex div（见 .dashboard-top-row），
     边距/gap/分栏比全部写死在 scoped 样式里，不再经过 v-row/v-col；
     卡内 v-card-text 的 padding 也写死（见 .csx-card-body），不再靠宿主
     默认 16px；.workspace-dashboard/.workspace-body 包裹层本身没有
     padding，留白只能由本页自己保证。 */
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* 3.7.6：首行分栏——普通 flex div，不再用 v-row/v-col（根因见上）。
   桌面 7/5 并排（与原 md="7"/md="5" 同比），≤959px 上下堆叠；边距四边
   全部写死 0，不留任何宿主默认值。列本身也是 flex，让 AccountCard /
   SystemStatusCard 的 flex-grow-1 能撑满等高。 */
.dashboard-top-row {
  display: flex;
  gap: 14px;
  margin-top: 0;
  margin-bottom: 0;
  margin-left: 0;
  margin-right: 0;
  padding: 0;
}

.dashboard-top-col {
  display: flex;
  min-width: 0;
}

.dashboard-top-col--main {
  flex: 7 1 0;
}

.dashboard-top-col--side {
  flex: 5 1 0;
}

.dashboard-page__title {
  font-size: 16px;
  font-weight: 600;
  line-height: 1.4;
}

/* 3.7.5：底部快捷操作——静态行（普通 flex 行，随页面滚动，不 fixed、
   不 sticky、不抄 Dock），与模块 tile 同形的 outlined 按钮：圆角 12px、
   min-height 44px；桌面 4 个均分、窄屏 2 列 2 行。 */
.dashboard-quick-row {
  display: flex;
  gap: 9px;
}

/* 3.8.0：路径配置拓扑——两条流水线上下排布。 */
.dashboard-topology {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.dashboard-quick-btn {
  flex: 1 1 0;
  min-width: 0;
  min-height: 44px;
  border-radius: 12px;
}

.dashboard-quick-btn:hover {
  border-color: rgba(var(--v-theme-primary), 0.4);
}

@media (max-width: 599px) {
  .dashboard-quick-row {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 7px;
  }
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

/* 3.7.6：卡内 body 的 padding 写死在这里，不再靠宿主 v-card-text 默认
   16px（生产构建不带 vuetify/styles，见 .dashboard-page 根因注释）；
   此前模板里写的 pt-0 也是宿主 spacing 工具类，同样不可靠，改走这条。
   进行中任务卡用这条（上 0、左右 16px、下 16px）。 */
.csx-card-body {
  padding-top: 0;
  padding-right: 16px;
  padding-bottom: 16px;
  padding-left: 16px;
}

/* 3.7.6：进行中任务卡头右侧——「停止全部」按钮 + 状态 chip 并排，
   间距写死 8px（v-card-item #append 槽本身不给间距）。 */
.dashboard-task-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* 3.7.3：窄屏 gutter 12px（390px 下内容左右留 12px，不贴边；上游
   115STRM 窄屏 body padding 是 10px）。3.7.6：v-row/v-col 已删，12px
   不再与任何宿主槽宽配对——容器 padding 就是最终留白。
   窄屏行间 14px → 16px：390px 下两张通栏深色卡之间 14px 看着贴边，
   16px 才有明确间距；桌面 14px 不动。
   窄屏顶边呼吸感：容器 padding-top 12px + 首行 margin-top 8px = 20px
   实打实落到账号卡顶（3.7.5 实测只有约 8px，见 .dashboard-page 注释）；
   桌面仍是 padding-top 16px + margin-top 0 = 16px，不动。 */
@media (max-width: 959px) {
  .dashboard-page {
    padding: 12px 12px 20px;
    gap: 16px;
  }

  .dashboard-top-row {
    flex-direction: column;
    margin-top: 8px;
    gap: 16px;
  }

  .dashboard-top-col--main,
  .dashboard-top-col--side {
    flex: 1 1 auto;
  }

  .csx-card-body {
    padding-right: 12px;
    padding-bottom: 12px;
    padding-left: 12px;
  }
}
</style>
