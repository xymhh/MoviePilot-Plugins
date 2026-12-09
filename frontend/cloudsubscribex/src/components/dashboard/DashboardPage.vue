<!-- 3.9.8 首页重构：复刻原型 #view-home（移植规格 §2.2），只改呈现，
  不改数据与逻辑。自上而下（原型顺序）：账户卡 span7 + 系统状态 span5
  → 功能配置概览 span12（8 格）→ 路径配置拓扑 span12（三组流水线）
  → 提示横幅 .banner.info。底部 Dock 不在本页——它在 CsxWindow 的
  #footer slot（工作台按 mainTab==='dashboard' 时提供，独立仪表盘
  入口同款），本页只 expose navTo / fullStrm / requestImmediateSearch /
  refreshAll 供 Dock 与顶栏调用。
  按原型删掉的两张多余卡（审计 H-8）：线上“转存统计”卡（StatsGrid）
  与“进行中任务”卡（RuntimeCard）原型里没有，已删；统计与任务数据
  仍在 /overview 里，入口在系统状态卡与各页签，不丢数据。随之删掉
  本页的停止任务确认框（只服务于进行中任务卡）；“停止全部”入口
  待工作台另给位置前暂无触发点（见汇报）。
  导航按原型（审计 H7）：8 格与系统状态三行全部进配置中心对应子页
  （TILES 的 sec|page 映射），不再切工作台页签——本页发 open-config
  ({section, page})，由挂载方（PluginWorkbench / AppPageDashboard）
  经 Config 的 initial-section/initial-page 直达对应子页。
  拓扑路径按原型用完整路径（审计 H9：线上只剩尾段“…”已改）：转存
  目录取真实配置 organize_staging_path（空则默认转存目录）；媒体库
  根目录由转存目录同级推导（转存目录的父级 + /媒体库/，与 Howard
  真机目录一致）；本地下载目录 /downloads/ 暂无配置项下发，先用
  MP 默认值（见汇报）。路径值一律走配置/推导，不写死原型演示数。
  数据只用已有接口：/overview、ui_options?scope=drive、
  account/refresh、strm/full_scan。提示用原型 .toast（2600ms），
  不再用 v-snackbar。图标改原型 P 对象描边 SVG，不再用 v-icon / mdi。 -->
<template>
  <div ref="dashboardScopeRef" class="csx-scope">
    <!-- 3.9.9：首屏加载态说明——联邦 chunk 到达、组件挂载后，两路首屏
      请求完成前不再只有各卡自己的“加载中…”，顶栏先给一句正在加载；
      首屏 /overview 成功后消失，失败时也消失（失败由刷新 toast 报出，
      不留常驻假加载条）。 -->
    <div v-if="!overviewLoaded && (overviewLoading || accountLoading)" class="banner info" role="status">
      <span v-html="ico('info')" />
      <span>正在加载首页状态…</span>
    </div>
    <div class="bento">
    <AccountCard
      :account="account"
      :provider-key="providerKey"
      :loading="accountLoading"
      :refreshing="accountRefreshing" />
    <SystemStatusCard
      :plugin-enabled="pluginEnabled"
      :drive-connected="accountConnected"
      :drive-name="providerName"
      :task-active="activeTaskCount > 0"
      :task-text="overview.runtime?.task || ''"
      :loading="accountLoading || overviewLoading"
      @navigate="onSystemNavigate" />

    <!-- 3.9.15-dev.17：已暂停的下载（下载页点暂停真暂停后，Gopeed
      任务与半成品保留，点“继续下载”断点续传；MP 下载页默认只查
      下载中，已暂停的卡在这里恢复）。无已暂停任务时整张卡隐藏。 -->
    <div v-if="pausedTasks.length" class="span12 card">
      <div class="card-in">
        <div class="card-head">
          <span class="ci" v-html="ico('pause')" />
          <h2>已暂停的下载</h2>
          <span class="badge amber nodot">{{ pausedTasks.length }} 个任务</span>
        </div>
        <div class="card-body">
          <div v-for="task in pausedTasks" :key="task.id" class="paused-row">
            <span class="paused-title">{{ task.title || "未命名订阅" }}</span>
            <span class="spacer" />
            <button
              type="button"
              class="btn tonal sm"
              :disabled="resumingTaskId === task.id"
              @click="resumePausedTask(task)">
              继续下载
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 3.9.15-dev.18：STRM 可见告警（只读运行时快照
      overview.runtime.strm_health，后端 _runtime_snapshot 下发；
      alerts 为空时整张卡隐藏，不占位）。 -->
    <div v-if="strmAlerts.length" class="span12 card">
      <div class="card-in">
        <div class="card-head">
          <span class="ci" v-html="ico('info')" />
          <h2>STRM 告警</h2>
          <span :class="['badge nodot', strmAlerts.some((a) => a?.level === 'error') ? 'red' : 'amber']">
            {{ strmAlerts.length }} 条提醒
          </span>
        </div>
        <div class="card-body">
          <div v-for="(alert, index) in strmAlerts" :key="index" class="strm-alert-row">
            <span :class="['badge nodot', strmAlertBadge(alert?.level).cls]">
              {{ strmAlertBadge(alert?.level).text }}
            </span>
            <span class="strm-alert-msg">{{ alert?.message || "" }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 七模块导航：原型首页 ROW 2“功能配置概览”8 tile 的位置，
      状态行之后、拓扑之前。启用状态口径见 moduleNavItems 注释。 -->
    <ModuleNavCard :items="moduleNavItems" :enabled-count="enabledModuleCount" @navigate="navTo" />

    <!-- 3.8.0：路径配置拓扑（复刻原型）：本地↔网盘流水线。非 115 源下载
      到本地 /downloads/，走 MP 下载器监控 + 整理链进媒体库；115 分享
      直存转存目录，再走网盘整理进媒体库。 -->
    <div class="card span12">
      <div class="card-in">
        <div class="card-head">
          <span class="ci" v-html="ico('route')" />
          <h2>路径配置拓扑</h2>
          <button type="button" class="btn tonal sm" @click="navToConfig('sub', 'download')">管理路径映射</button>
        </div>
        <div class="card-body">
          <div class="pathgroup">
            <div class="pg-head">
              <h3>分享直存路径</h3>
              <span class="badge blue">115 分享</span>
            </div>
            <div class="pipe">
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">来源 · 115 分享</span><br />
                  <span class="pv mono">115 分享链接（直存）</span>
                </span>
              </div>
              <span class="parrow" v-html="ico('arrow-r')" />
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">目标 · 115网盘Plus</span><br />
                  <span class="pv mono">{{ stagingDir }}</span>
                </span>
              </div>
            </div>
          </div>
          <div class="pathgroup">
            <div class="pg-head">
              <h3>网盘整理路径</h3>
              <span class="badge pink">2 组映射</span>
            </div>
            <div class="pipe">
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">来源 · 115网盘Plus</span><br />
                  <span class="pv mono">{{ stagingDir }}电视剧</span>
                </span>
              </div>
              <span class="parrow" v-html="ico('arrow-r')" />
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">目标 · 115网盘Plus</span><br />
                  <span class="pv mono">{{ mediaRoot }}剧集</span>
                </span>
              </div>
            </div>
            <div class="pipe">
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">来源 · 115网盘Plus</span><br />
                  <span class="pv mono">{{ stagingDir }}电影</span>
                </span>
              </div>
              <span class="parrow" v-html="ico('arrow-r')" />
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">目标 · 115网盘Plus</span><br />
                  <span class="pv mono">{{ mediaRoot }}电影</span>
                </span>
              </div>
            </div>
          </div>
          <div class="pathgroup">
            <div class="pg-head">
              <h3>本地下载目录</h3>
              <span class="badge blue">2 组映射</span>
            </div>
            <div class="pipe">
              <div class="pbox">
                <span class="pi" v-html="ico('home')" />
                <span class="pcol">
                  <span class="pl">来源 · 本地</span><br />
                  <span class="pv mono">/downloads/</span>
                </span>
              </div>
              <span class="parrow" v-html="ico('arrow-r')" />
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">目标 · 115网盘Plus</span><br />
                  <span class="pv mono">{{ mediaRoot }}剧集</span>
                </span>
              </div>
            </div>
            <div class="pipe">
              <div class="pbox">
                <span class="pi" v-html="ico('home')" />
                <span class="pcol">
                  <span class="pl">来源 · 本地</span><br />
                  <span class="pv mono">/downloads/</span>
                </span>
              </div>
              <span class="parrow" v-html="ico('arrow-r')" />
              <div class="pbox">
                <span class="pi" v-html="ico('cloud')" />
                <span class="pcol">
                  <span class="pl">目标 · 115网盘Plus</span><br />
                  <span class="pv mono">{{ mediaRoot }}电影</span>
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
    </div>

    <!-- 原型 H-6 提示横幅（线上原先没有）：.scroll 内、.bento 之后。 -->
    <div class="banner info">
      <span v-html="ico('info')" />
      <span>点击底栏快捷按钮可直接触发手动整理、立即搜索与全量 STRM 生成，无需层层翻找菜单。</span>
    </div>

    <div :class="['toast', { show: noticeVisible }]" role="status">{{ noticeMessage }}</div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from "vue"
import AccountCard from "./AccountCard.vue"
import SystemStatusCard from "./SystemStatusCard.vue"
import ModuleNavCard from "./ModuleNavCard.vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

// 原型 P 对象描边 SVG，路径一字未改；本页只用 route / cloud / home /
// arrow-r / info。
const ICONS = {
  route: '<circle cx="6" cy="19" r="2.5"/><circle cx="18" cy="5" r="2.5"/><path d="M8.5 19H15a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h1"/>',
  cloud: '<path d="M7 18a4.5 4.5 0 1 1 .6-8.96A5.5 5.5 0 0 1 18.3 11 3.8 3.8 0 0 1 17.5 18H7z"/>',
  home: '<path d="M4 11l8-7 8 7"/><path d="M6 9.5V20h12V9.5"/>',
  "arrow-r": '<path d="M4 12h15m0 0l-6-6m6 6l-6 6"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none"/>',
  pause: '<path d="M9 5v14"/><path d="M15 5v14"/>',
}
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`
}

const props = defineProps({
  api: { type: [Object, Function], default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
  // 3.7.1：嵌入 PluginWorkbench 顶部仪表盘区时为 true（保留：旧调用方
  // 仍传本 prop；3.9.8 起 tile 不再按 embedded 分流——8 格一律进配置
  // 中心对应子页，见 navTo）。
  embedded: { type: Boolean, default: false },
  // 3.7.5：七模块各自已开启的开关数（工作台按 Config.vue
  // sectionSwitchCounts 同一口径，从七模块页签分组里数出），
  // 与就绪门控一起下发；未就绪时不显示「已启用 n / 8」。
  moduleSwitchCounts: { type: Object, default: () => ({}) },
  moduleCountsReady: { type: Boolean, default: false },
  // 3.8.1：待整理目录（organize_staging_path，工作台从 tabConfig 下发；
  // 空则用默认转存目录）。路径卡只展示，不参与整理逻辑。
  stagingPath: { type: String, default: "" },
  // 3.9.8：“启用插件”开关态（配置键 enabled），工作台从 tabConfig
  // 下发；独立仪表盘入口不加载 tabConfig，默认 true（插件在运行）。
  pluginEnabled: { type: Boolean, default: true },
})

// open-config(target)：{section, page}，进配置中心对应子页；
// immediate-search：Dock「立即搜索」发给挂载方弹确认框；
// stop-all：保留事件名（旧挂载方仍监听），触发点随进行中任务卡删除暂无。
const emit = defineEmits(["navigate", "open-cache", "immediate-search", "open-config", "stop-all"])

// 3.8.4：根节点自己挂 .csx-scope 并同步宿主主题，否则整页卡片拿不到
// data-csx-theme="dark"，自身重声明的浅色 token 会遮住窗口根继承来
// 的暗色值（3.8.3 真机验证：深色下卡片仍是白色，Dock 与窗口外框已变深）。
const dashboardScopeRef = ref(null)
useCsxHostTheme(dashboardScopeRef)

const api = props.api
const pluginId = props.pluginId

// 原型 TILES 的 sec|page 映射（移植规格 §3.5）：8 格进配置中心对应子页。
// value 沿用工作台页签值；checkin 属于渠道管理，进 extra|signin。
const TILE_TARGETS = {
  search: { section: "sub", page: "search" },
  subscribe: { section: "sub", page: "manage" },
  download: { section: "sub", page: "download" },
  organize: { section: "cloud", page: "organize" },
  strm: { section: "strm", page: "gen" },
  drive: { section: "cloud", page: "drive" },
  channels: { section: "extra", page: "channel" },
  checkin: { section: "extra", page: "signin" },
}
// 与 PluginWorkbench.vue 的 MAIN_TABS 同一份顺序与文案，另加第 8 格
// 签到服务（复刻原型 8 格；签到属于渠道管理）。
const mainTabs = [
  { value: "search", title: "网盘搜索" },
  { value: "subscribe", title: "订阅管理" },
  { value: "download", title: "下载管理" },
  { value: "organize", title: "网盘整理" },
  { value: "strm", title: "STRM生成" },
  { value: "drive", title: "网盘驱动" },
  { value: "channels", title: "渠道管理" },
  { value: "checkin", title: "签到服务" },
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
const stagingDir = computed(() => {
  const raw = String(props.stagingPath || "").trim() || STAGING_DEFAULT
  return raw.endsWith("/") ? raw : `${raw}/`
})
// 媒体库根目录：转存目录的同级“媒体库/”（与 Howard 真机目录一致）。
// 转存目录不以“转存/”结尾时退回原型同款默认媒体库路径。
const MEDIA_ROOT_DEFAULT = "/Alist/影视/moviepilot/媒体库/"
const mediaRoot = computed(() => {
  const dir = stagingDir.value
  if (dir.endsWith("转存/")) return `${dir.slice(0, -"转存/".length)}媒体库/`
  return MEDIA_ROOT_DEFAULT
})

// 原型 .toast（2600ms 后消失），替代 v-snackbar。
const noticeVisible = ref(false)
const noticeMessage = ref("")
let noticeTimer = null
function notify(text, type = "success") {
  noticeMessage.value = text
  noticeVisible.value = true
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => {
    noticeVisible.value = false
  }, 2600)
}

// 3.9.8：统一导航出口——8 格与系统状态行一律进配置中心对应子页
// （原型 openConfig(sec, page)），不再切工作台页签、不写
// sessionStorage。navigate 事件保留（旧挂载方仍可监听），新挂载方
// 一律走 open-config。
function navToConfig(section, page) {
  emit("open-config", { section, page })
  emit("navigate", `${section}|${page}`)
}
function navTo(value) {
  const target = TILE_TARGETS[value]
  if (target) navToConfig(target.section, target.page)
}

// 3.9.8：系统状态卡三行跳转（原型 data-goto）：插件状态 → basic、
// 网盘连接 → cloud|drive、任务状态 → cloud|organize，全部进配置中心。
function onSystemNavigate(value) {
  const [section, page] = String(value || "").split("|")
  navToConfig(section, page || null)
}

// 3.8.1：底部 Dock「立即搜索」：发给工作台弹确认框（Dock 在工作台）。
function requestImmediateSearch() {
  emit("immediate-search")
}

// 3.8.0：底部 Dock「全量生成STRM」：POST /strm/full_scan（后台线程执行）。
// 确认弹层（原型 L-6）由挂载方在调 fullStrm 前弹，本函数只做真动作。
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

// 3.9.9：进行中的请求复用同一份 promise——刷新点按不再因“已在加载”
// 被静默丢弃（旧版 early return 无任何反馈），并返回成功/失败供
// refreshAll 出 toast。两个调用方同时 await 同一份 promise 时，
// 先完成的 finally 清掉引用不影响另一方（promise 本身已决议）。
let overviewRequest = null
async function loadOverview() {
  if (!api?.get) return false
  if (overviewRequest) return overviewRequest
  overviewRequest = (async () => {
    overviewLoading.value = true
    overviewError.value = ""
    try {
      const result = await api.get(`plugin/${pluginId}/overview`)
      if (!result?.success) throw new Error(result?.message || "获取数据失败")
      overview.value = { ...overview.value, ...(result.data || {}) }
      overviewLoaded.value = true
      return true
    } catch (e) {
      overviewError.value = e?.message || "获取数据失败"
      return false
    } finally {
      overviewLoading.value = false
    }
  })()
  try {
    return await overviewRequest
  } finally {
    overviewRequest = null
  }
}

let accountRequest = null
async function loadAccount() {
  if (!api?.get) return false
  if (accountRequest) return accountRequest
  accountRequest = (async () => {
    accountLoading.value = true
    try {
      // ui_options?scope=drive 的 data.account：当前网盘的缓存账户快照
      //（user_my_info / 存储空间，见 AccountCard 注释）。
      const result = await api.get(`plugin/${pluginId}/ui_options?scope=drive`)
      const data = result?.data?.data || result?.data || {}
      if (result?.success === false) throw new Error(result?.message || "获取账户信息失败")
      account.value = data.account && typeof data.account === "object" ? data.account : {}
      return true
    } catch (e) {
      account.value = { connected: false, error: e?.message || "账户信息加载失败" }
      return false
    } finally {
      accountLoading.value = false
    }
  })()
  try {
    return await accountRequest
  } finally {
    accountRequest = null
  }
}

// 3.9.9：刷新状态必须有可见反馈——旧版 fire-and-forget（void 两路），
// 成功时数据往往不变、失败时 overviewError 只写进模板从不渲染的死状态，
// 点按后与静默失败无法区分。现 await 两路完成再出 toast：成功
// “状态已刷新”，失败报出第一条错误。返回布尔值供挂载方判断。
async function refreshAll() {
  const [overviewOk, accountOk] = await Promise.all([loadOverview(), loadAccount()])
  if (overviewOk && accountOk) {
    notify("状态已刷新")
    return true
  }
  notify(`刷新失败：${overviewError.value || account.value?.error || "请稍后重试"}`, "error")
  return false
}

const providerKey = computed(() => String(overview.value.provider?.key || "115"))
const providerName = computed(() => String(overview.value.provider?.name || providerKey.value))
const accountConnected = computed(() => Boolean(account.value?.connected))

const runtimeTasks = computed(() => overview.value.runtime?.tasks || [])
const activeTaskCount = computed(
  () =>
    runtimeTasks.value.filter((task) =>
      ["queued", "running", "stopping", "downloading", "transferring", "postprocessing"].includes(task.status),
    ).length,
)

// 3.9.15-dev.17：已暂停任务（status stopped + paused 标记）恢复入口。
// 暂停时 Gopeed 任务与半成品保留，恢复后断点续传。
const pausedTasks = computed(() =>
  runtimeTasks.value.filter((task) => task?.status === "stopped" && task?.paused),
)

// 3.9.15-dev.18：STRM 可见告警（只读运行时快照
// overview.runtime.strm_health，后端 _runtime_snapshot 下发；后端
// 未合入时为 null，告警卡隐藏）。
const strmHealth = computed(() => overview.value.runtime?.strm_health || null)
const strmAlerts = computed(() => strmHealth.value?.alerts || [])
// STRM 告警级别 → 现有 badge 颜色类 + 文案（复用原型
// .badge.red/.amber/.blue，不发明新设计系统）。
function strmAlertBadge(level) {
  if (level === "error") return { cls: "red", text: "错误" }
  if (level === "warning") return { cls: "amber", text: "警告" }
  return { cls: "blue", text: "提示" }
}
const resumingTaskId = ref("")
async function resumePausedTask(task) {
  const taskId = String(task?.id || "").trim()
  if (!taskId || resumingTaskId.value) return
  resumingTaskId.value = taskId
  try {
    const result = await api.post(`plugin/${pluginId}/sync/task/resume`, { task_id: taskId })
    if (!result?.success) throw new Error(result?.message || "恢复失败")
    notify(result?.message || "已恢复，继续下载")
    await loadOverview()
  } catch (e) {
    notify(e?.message || String(e), "error")
  } finally {
    resumingTaskId.value = ""
  }
}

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
// 已启用/未启用），数字徽标全删。启用口径与 enabledModuleCount 的
// 单模块逻辑同一份：该模块页签分组里至少一个开关开即已启用
// （moduleSwitchCounts + moduleCountsReady 下发）；未就绪
// （enabled 为 null）时 ModuleNavCard 渲染中性“加载中”徽章，加载
// 完成后必为真实状态，绝不渲染“—”占位。
const moduleNavItems = computed(() => {
  const counts = props.moduleSwitchCounts || {}
  return mainTabs.map((tab) => ({
    ...tab,
    enabled: props.moduleCountsReady ? Number(counts[countKey(tab)] || 0) > 0 : null,
  }))
})

onMounted(() => {
  loadOverview()
  loadAccount()
})

// 3.7.5：顶栏「刷新状态」按钮调 refreshAll；refreshing 供顶栏按钮
// 的 loading 状态（overview + 账户两路任一在加载即为真）。
const refreshing = computed(() => overviewLoading.value || accountLoading.value)
defineExpose({ refreshAll, refreshing, navTo, navToConfig, fullStrm, fullStrmRunning, requestImmediateSearch })
</script>

<style scoped>
/* 3.9.15-dev.17：已暂停任务行（一行一个任务 + 继续按钮）。 */
.paused-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
}

.paused-row + .paused-row {
  border-top: 1px solid var(--hair2, rgba(var(--v-border-color), var(--v-border-opacity)));
}

.paused-title {
  overflow: hidden;
  flex: 1 1 auto;
  min-width: 0;
  color: var(--text, rgb(var(--v-theme-on-surface)));
  font-size: 0.875rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.paused-row .spacer {
  flex: 0 0 auto;
}

/* 3.9.15-dev.18：STRM 告警行（一行一个级别徽章 + 告警文案）。 */
.strm-alert-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 6px 0;
}

.strm-alert-row + .strm-alert-row {
  border-top: 1px solid var(--hair2, rgba(var(--v-border-color), var(--v-border-opacity)));
}

.strm-alert-msg {
  flex: 1 1 auto;
  min-width: 0;
  color: var(--text, rgb(var(--v-theme-on-surface)));
  font-size: 0.875rem;
  overflow-wrap: anywhere;
}
</style>
