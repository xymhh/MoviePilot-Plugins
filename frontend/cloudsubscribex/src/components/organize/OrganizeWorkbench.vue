<!-- 3.9.8：网盘整理工作台（复刻原型 S6，115STRM 式“目录任务”）。
  五组扁平列表（原型顺序）：
  ①网盘整理（总开关 organize_enabled）②整理任务（源目录 + 目标说明 +
  2 开关 + 扫描→预览→执行流程机）③目录对（电影/剧集各带手动整理，
  按 pair.key 分发）④待整理与未识别目录（每行 ▶ 手动整理该目录）
  ⑤定时整理（间隔 + 立即执行）。
  - 源目录选择器（只源目录，不要目标目录选择器——目标就是 MP 媒体库
    目录配置里已有的）；目录对卡片（电影/剧集，源
    /Alist/影视/moviepilot/转存/ → 目标 …/媒体库/电影|剧集，带手动
    整理按钮）。
  - 外面只留 2 个开关：随视频搬字幕（organize_include_subtitles）、
    整理后清理空目录（organize_staging_cleanup）。
  - 定时改间隔（organize_schedule_interval_hours，默认 24 小时）+
    组内立即执行按钮；执行入口只在 Dock、每目录行 ▶、手动整理入口，
    本页不另设底部“立即执行”按钮。
  - 无记录区（整理记录由 MP 自己的媒体整理历史接管；单次执行的
    成功/跳过/失败汇总照常显示）。
  - 3.9.6 P0-1：目录对按 pair.key 分发——电影只扫转存/电影、剧集只扫
    转存/电视剧（确认后调 runDir 的 /organize/scan，按 source_path
    只扫该子目录；后端 start_scan 本来就接受任意 source_path，无需加
    媒体类型过滤参数，service.py 未动）。
  - 3.9.6 P0-9：首组“启用网盘整理”总开关（organize_enabled，默认
    True）；关时手动入口前端守卫拒绝，后端 organize_staging /
    organize_scan / organize_execute 与定时入口同样返回明确错误。
  - 3.9.8：每目录行 ▶ 与目录对手动整理按原型 L-5 先开确认弹层
    （ConfirmDialog：路径 + “整理在后台执行，本弹窗不会显示实时进度。”），
    确认后才调 /organize/scan（auto_execute=true）。
  - 端点（registration.py 已核实）：扫描 /organize/scan →
    执行 /organize/execute → 状态 /organize/status（POST）、
    一键 /organize/staging（execute=true）、停止 /organize/stop。
    不调 /organize/history（无记录区）。 -->
<template>
  <div ref="organizeScopeRef" class="csx-scope organize-workbench">
    <!-- ① 网盘整理：总开关（原型第一组）。键未保存时按默认 True 计
      （config.organize_enabled !== false），与后端兜底一致。 -->
    <div class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11z" /></svg></span>
        <h3>网盘整理</h3>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">启用网盘整理</div>
          <div class="ld">把待整理目录里的文件按识别结果归入媒体库</div>
        </div>
        <div class="ctl">
          <label class="switch">
            <input
              type="checkbox"
              :checked="config.organize_enabled !== false"
              @change="config.organize_enabled = $event.target.checked" />
            <span class="tr" />
          </label>
        </div>
      </div>
    </div>

    <!-- ② 整理任务：扫描 → 预览 → 执行，全程在本组内完成。 -->
    <div class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></svg></span>
        <h3>整理任务</h3>
        <span class="gsub">扫描 → 预览 → 执行，全程在本卡内完成</span>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">源目录</div>
          <div class="ld">目标目录：媒体库（按影视分类：剧集 / 电影），沿用 MoviePilot 媒体库目录配置，无需在此选择。</div>
        </div>
      </div>
      <div class="srow">
        <div class="dir-line">
          <span class="pv mono" :title="sourceDir">{{ sourceDir }}</span>
          <button type="button" class="btn subtle sm" @click="browseSourceDir">选择目录</button>
          <button type="button" class="btn tonal sm" :disabled="scanning || running" @click="scanPreview">
            {{ scanning ? "扫描中…" : "开始扫描" }}
          </button>
        </div>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">随视频搬字幕</div>
          <div class="ld">同目录、同季集或同文件名的字幕跟视频一起改名并移动</div>
        </div>
        <div class="ctl">
          <label class="switch">
            <input
              type="checkbox"
              :checked="Boolean(config.organize_include_subtitles)"
              @change="config.organize_include_subtitles = $event.target.checked" />
            <span class="tr" />
          </label>
        </div>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">整理后清理空目录</div>
          <div class="ld">整理成功后清掉待整理目录里的空子目录</div>
        </div>
        <div class="ctl">
          <label class="switch">
            <input
              type="checkbox"
              :checked="Boolean(config.organize_staging_cleanup)"
              @change="config.organize_staging_cleanup = $event.target.checked" />
            <span class="tr" />
          </label>
        </div>
      </div>

      <!-- 流程机：scanning / preview / running / done（进度条无后端百分比时
        只作进行中指示，不编百分比数字）。 -->
      <div v-if="flowStage === 'scanning' || flowStage === 'running'" class="org-flow">
        <div class="progress"><i class="indeterminate" /></div>
        <div class="org-flow-note">{{ flowStage === "scanning" ? "正在扫描源目录…" : "正在后台执行整理…" }}</div>
      </div>
      <div v-if="preview" class="org-flow">
        <div class="org-flow-head">
          <span>扫描预览 · 待整理 {{ previewCount }} 项</span>
          <button type="button" class="btn primary sm" :disabled="executing || running" @click="executePreview">
            {{ executing ? "执行中…" : "执行整理" }}
          </button>
          <button type="button" class="btn ghost sm" @click="preview = null">重新扫描</button>
        </div>
        <div v-if="previewGroups.length" class="org-preview-groups">
          <div v-for="(group, index) in previewGroups" :key="index" class="scan-group">
            <div class="sg-t">{{ groupTitle(group) }}</div>
            <div class="sg-d">{{ groupDesc(group) }}</div>
          </div>
        </div>
        <ul v-else-if="previewItems.length" class="preview-list">
          <li v-for="(item, index) in previewItems" :key="index" class="mono">{{ itemName(item) }}</li>
        </ul>
      </div>
      <div v-if="summary" class="org-flow">
        <div class="summary-nums">
          <div class="sum-box"><div class="n">{{ summary.success ?? 0 }}</div><div class="l">成功</div></div>
          <div class="sum-box"><div class="n">{{ summary.skipped ?? 0 }}</div><div class="l">跳过</div></div>
          <div class="sum-box"><div class="n">{{ summary.failed ?? 0 }}</div><div class="l">失败</div></div>
        </div>
        <div v-if="summary.message" class="org-flow-note">{{ summary.message }}</div>
        <div v-if="running" class="org-flow-actions">
          <button type="button" class="btn danger sm" :disabled="stopping" @click="stopOrganize">
            {{ stopping ? "停止中…" : "停止" }}
          </button>
        </div>
      </div>
      <div v-if="errorMessage" class="banner error flat">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4L2.8 19.5h18.4L12 4z" /><path d="M12 10v4.2" /><circle cx="12" cy="17" r="1" fill="currentColor" stroke="none" /></svg>
        <span>{{ errorMessage }}</span>
      </div>
    </div>

    <!-- ③ 目录对：电影/剧集各带手动整理（按 pair.key 分发，3.9.6 P0-1）。 -->
    <div class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11z" /></svg></span>
        <h3>目录对</h3>
        <span class="gsub">电影只整电影目录、剧集只整剧集目录</span>
      </div>
      <div v-for="pair in dirPairs" :key="pair.key" class="srow">
        <div class="meta">
          <div class="lt">{{ pair.title }}：{{ pair.source }} → {{ pair.target }}</div>
          <div class="ld">{{ pair.note }}</div>
        </div>
        <div class="ctl">
          <button
            type="button"
            class="btn tonal sm"
            :disabled="running"
            @click="askRunPair(pair)">
            {{ runningPair === pair.key ? "整理中…" : "手动整理" }}
          </button>
        </div>
      </div>
    </div>

    <!-- ④ 待整理与未识别目录：每行右侧 ▶ 可直接手动整理该目录。 -->
    <div class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11z" /></svg></span>
        <h3>待整理与未识别目录</h3>
        <span class="gsub">每行右侧 ▶ 可直接手动整理该目录</span>
      </div>
      <div v-for="dir in pendingDirs" :key="dir" class="srow">
        <div class="meta">
          <div class="lt mono">{{ dir }}</div>
        </div>
        <div class="ctl">
          <button
            type="button"
            class="play-btn"
            :disabled="running"
            :title="`手动整理 ${dir}`"
            :aria-label="`手动整理 ${dir}`"
            @click="askRunDir(dir)">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 5.5v13l11-6.5-11-6.5z" fill="currentColor" stroke="none" /></svg>
          </button>
        </div>
      </div>
      <div class="srow">
        <button type="button" class="btn ghost sm" @click="addPendingDir">＋ 添加待整理路径</button>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">未识别目录</div>
          <div class="ld">未识别文件会先移动到未识别目录，不会直接删除。</div>
        </div>
        <div class="ctl">
          <input
            class="field"
            type="text"
            :value="quarantineDir"
            aria-label="未识别目录"
            @input="config.organize_quarantine_dir = $event.target.value" />
          <button type="button" class="btn subtle sm" @click="browseQuarantineDir">浏览网盘</button>
        </div>
      </div>
      <div class="banner info flat">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
        <span>未识别文件会先移动到未识别目录，不会直接删除。</span>
      </div>
      <div class="banner warn flat">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4L2.8 19.5h18.4L12 4z" /><path d="M12 10v4.2" /><circle cx="12" cy="17" r="1" fill="currentColor" stroke="none" /></svg>
        <span>待整理目录与媒体库目录不要重叠，重叠会造成重复扫描。</span>
      </div>
    </div>

    <!-- ⑤ 定时整理：间隔模式；组内立即执行不等定时、不走扫描预览。 -->
    <div class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></svg></span>
        <h3>定时整理</h3>
        <span class="gsub">按间隔自动跑一轮整理</span>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">启用定时整理</div>
        </div>
        <div class="ctl">
          <label class="switch">
            <input
              type="checkbox"
              :checked="Boolean(config.organize_schedule_enabled)"
              @change="config.organize_schedule_enabled = $event.target.checked" />
            <span class="tr" />
          </label>
        </div>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">执行间隔</div>
          <div class="ld">默认 24 小时；修改后需保存并重启插件生效</div>
        </div>
        <div class="ctl">
          <div class="num-wrap">
            <input
              class="field"
              type="number"
              min="1"
              max="168"
              :value="config.organize_schedule_interval_hours ?? 24"
              :disabled="!config.organize_schedule_enabled"
              aria-label="执行间隔（小时）"
              @input="config.organize_schedule_interval_hours = Number($event.target.value) || 24" />
            <span class="unit">小时</span>
          </div>
        </div>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">立即执行</div>
          <div class="ld">一键直接跑一轮，不等定时、不走扫描预览</div>
        </div>
        <div class="ctl">
          <button type="button" class="btn primary sm" :disabled="running" @click="runNow">
            {{ running ? "执行中…" : "立即执行" }}
          </button>
        </div>
      </div>
      <div v-if="scheduleNote" class="banner info flat">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
        <span>{{ scheduleNote }}</span>
      </div>
    </div>

    <!-- L-5 手动整理确认弹层（原型）：确认后才调 /organize/scan。 -->
    <ConfirmDialog
      v-model="confirmVisible"
      title="手动网盘整理"
      body="整理在后台执行，本弹窗不会显示实时进度。"
      confirm-text="确认执行"
      @confirm="confirmManualOrganize">
      <div class="dir-line"><span class="pv mono">{{ confirmPath }}</span></div>
    </ConfirmDialog>

    <CsxDirSelectorDialog
      :dir-dialog="dirDialog"
      @load-dir="loadDirContent"
      @navigate-up="navigateUp"
      @select-dir="selectDir"
      @confirm="confirmDir"
      @close="closeDir" />
  </div>
</template>

<script setup>
import { computed, ref } from "vue"
import ConfirmDialog from "../dialogs/ConfirmDialog.vue"
import CsxDirSelectorDialog from "../dialogs/CsxDirSelectorDialog.vue"
import { useDirSelector } from "../../composables/useDirSelector.js"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
})

const STAGING_DEFAULT = "/Alist/影视/moviepilot/转存/"
const sourceDir = computed(() => String(props.config.organize_staging_path || STAGING_DEFAULT))
// 3.9.6 P0-1：目录对子目录根（去尾斜杠）；电影/剧集行与待整理行共用。
const stagingBase = computed(() => sourceDir.value.replace(/\/+$/, ""))

// 3.9.6 P0-9：整理总开关前端守卫。键未保存时按默认 True 计（与后端
// config.get("organize_enabled", True) 兜底一致），只有关掉才拒绝。
function guardOrganizeEnabled() {
  if (props.config.organize_enabled !== false) return true
  errorMessage.value = "网盘整理已关闭，请先开启「启用网盘整理」开关后再手动整理。"
  return false
}

// 3.9.1：待整理目录行——转存根目录下的 电视剧 / 电影（原型 orgDirs），
// 根路径取当前待整理目录（去尾斜杠）；＋ 添加的路径只留本页会话。
const extraPendingDirs = ref([])
const pendingDirs = computed(() => {
  const base = stagingBase.value
  return [`${base}/电视剧`, `${base}/电影`, ...extraPendingDirs.value]
})
const quarantineDir = computed(() => String(props.config.organize_quarantine_dir || "_未识别"))
const runningDir = ref("")

function browseQuarantineDir() {
  const initial = quarantineDir.value.startsWith("/") ? quarantineDir.value : sourceDir.value
  open({
    isLocal: false,
    initialPath: initial,
    callback: (path) => {
      props.config.organize_quarantine_dir = path
    },
  })
}

function addPendingDir() {
  open({
    isLocal: false,
    initialPath: sourceDir.value,
    callback: (path) => {
      const value = String(path || "").replace(/\/+$/, "")
      if (value && !pendingDirs.value.includes(value)) extraPendingDirs.value.push(value)
    },
  })
}

// 3.9.8：L-5 手动整理确认（原型）。▶ / 手动整理先开确认弹层，确认后
// 才按目录调 runDir；总开关守卫在开弹层前就拦（关时不弹确认、直接报错）。
const confirmVisible = ref(false)
const confirmPath = ref("")
const confirmPairKey = ref("")

function askRunDir(dir) {
  if (!guardOrganizeEnabled()) return
  if (running.value) return
  confirmPath.value = dir
  confirmPairKey.value = ""
  confirmVisible.value = true
}

function askRunPair(pair) {
  if (!guardOrganizeEnabled()) return
  if (running.value) return
  confirmPath.value = pair.sourcePath
  confirmPairKey.value = pair.key
  confirmVisible.value = true
}

function confirmManualOrganize() {
  const path = confirmPath.value
  const pairKey = confirmPairKey.value
  confirmVisible.value = false
  confirmPath.value = ""
  confirmPairKey.value = ""
  if (!path) return
  if (pairKey) runningPair.value = pairKey
  void runDir(path).finally(() => {
    runningPair.value = ""
  })
}

async function runDir(dir) {
  if (!guardOrganizeEnabled()) return
  if (running.value) return
  running.value = true
  runningDir.value = dir
  errorMessage.value = ""
  summary.value = null
  try {
    // 每目录手动整理：/organize/scan 按 source_path 只扫该目录，
    // auto_execute=true 扫描后直接执行（不走扫描预览）。
    const result = unwrapResponse(
      await post("/organize/scan", {
        source_path: dir,
        auto_execute: true,
        include_subtitles: Boolean(props.config.organize_include_subtitles),
        max_files: props.config.organize_max_files || 500,
      }),
    )
    if (result.success === false) throw new Error(result.message || "整理失败")
    summary.value = {
      success: result.data?.success_count ?? result.success_count ?? 0,
      skipped: result.data?.skipped_count ?? result.skipped_count ?? 0,
      failed: result.data?.failed_count ?? result.failed_count ?? 0,
      message: result.message || `${dir} 手动整理已开始`,
    }
    await pollStatus()
  } catch (error) {
    errorMessage.value = error?.message || String(error)
  } finally {
    running.value = false
    runningDir.value = ""
  }
}

// 3.8.4：根 scope 须向主题同步注册（同 DashboardPage），否则暗色宿主
// 下本页卡片恒为浅色。
const organizeScopeRef = ref(null)
useCsxHostTheme(organizeScopeRef)

const dirPairs = computed(() => [
  {
    key: "movie",
    title: "电影",
    source: `${stagingBase.value}/电影`,
    sourcePath: `${stagingBase.value}/电影`,
    target: "…/媒体库/电影",
    note: "转存/电影里的电影整理到媒体库电影目录",
  },
  {
    key: "tv",
    title: "剧集",
    source: `${stagingBase.value}/电视剧`,
    sourcePath: `${stagingBase.value}/电视剧`,
    target: "…/媒体库/剧集",
    note: "转存/电视剧里的剧集整理到媒体库剧集目录",
  },
])

const { dirDialog, open, close, loadDirContent, navigateUp, selectDir, confirm } = useDirSelector(
  props.api,
  props.pluginId,
)

function browseSourceDir() {
  open({
    isLocal: false,
    initialPath: sourceDir.value,
    callback: (path) => {
      props.config.organize_staging_path = path
    },
  })
}

function closeDir() {
  close()
}

function confirmDir() {
  confirm()
}

const scanning = ref(false)
const executing = ref(false)
const running = ref(false)
const runningPair = ref("")
const stopping = ref(false)
const preview = ref(null)
const summary = ref(null)
const errorMessage = ref("")
const scheduleNote = ref("")

// 流程机阶段（原型 orgStage）：idle / scanning / preview / running / done。
const flowStage = computed(() => {
  if (scanning.value) return "scanning"
  if (preview.value) return "preview"
  if (running.value) return "running"
  if (summary.value) return "done"
  return "idle"
})

const previewCount = computed(() => {
  if (!preview.value) return 0
  const data = preview.value.data || preview.value
  if (typeof data.total === "number") return data.total
  if (Array.isArray(data.items)) return data.items.length
  if (Array.isArray(data.groups)) return data.groups.length
  return 0
})

const previewGroups = computed(() => {
  if (!preview.value) return []
  const data = preview.value.data || preview.value
  return Array.isArray(data.groups) ? data.groups.slice(0, 50) : []
})

const previewItems = computed(() => {
  if (!preview.value) return []
  const data = preview.value.data || preview.value
  if (Array.isArray(data.items)) return data.items.slice(0, 50)
  return []
})

function groupTitle(group) {
  return group?.title || group?.name || group?.target_path || group?.source_path || "一组待整理文件"
}

function groupDesc(group) {
  const count = group?.count ?? group?.total ?? (Array.isArray(group?.items) ? group.items.length : null)
  const size = group?.size || group?.total_size
  const target = group?.target_path || group?.target || ""
  const parts = []
  if (count != null) parts.push(`${count} 个文件`)
  if (size) parts.push(String(size))
  if (target) parts.push(`目标 ${target}`)
  return parts.join(" · ") || group?.desc || ""
}

function itemName(item) {
  if (typeof item === "string") return item
  return item?.target_path || item?.name || item?.source_path || JSON.stringify(item)
}

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) return raw.data
  return raw || {}
}

function post(path, body) {
  return props.api.post(`plugin/${props.pluginId}${path}`, body)
}

async function pollStatus() {
  try {
    const result = unwrapResponse(await post("/organize/status", {}))
    const data = result.data || result
    if (data && typeof data === "object") {
      summary.value = {
        success: data.success_count ?? data.success ?? summary.value?.success ?? 0,
        skipped: data.skipped_count ?? data.skipped ?? summary.value?.skipped ?? 0,
        failed: data.failed_count ?? data.failed ?? summary.value?.failed ?? 0,
        message: data.message || summary.value?.message || "",
      }
      if (data.running === false || data.status === "idle" || data.finished) running.value = false
    }
  } catch {
    // 状态轮询失败不报错，由用户在汇总里看结果。
  }
}

async function scanPreview() {
  if (!guardOrganizeEnabled()) return
  if (scanning.value) return
  scanning.value = true
  errorMessage.value = ""
  preview.value = null
  try {
    const result = unwrapResponse(
      await post("/organize/scan", {
        source_path: sourceDir.value,
        include_subtitles: Boolean(props.config.organize_include_subtitles),
        max_files: props.config.organize_max_files || 500,
      }),
    )
    if (result.success === false) throw new Error(result.message || "扫描失败")
    preview.value = result
  } catch (error) {
    errorMessage.value = error?.message || String(error)
  } finally {
    scanning.value = false
  }
}

async function executePreview() {
  if (!guardOrganizeEnabled()) return
  if (executing.value) return
  executing.value = true
  running.value = true
  errorMessage.value = ""
  try {
    const result = unwrapResponse(await post("/organize/execute", {}))
    if (result.success === false) throw new Error(result.message || "执行失败")
    summary.value = {
      success: result.data?.success_count ?? result.success_count ?? 0,
      skipped: result.data?.skipped_count ?? result.skipped_count ?? 0,
      failed: result.data?.failed_count ?? result.failed_count ?? 0,
      message: result.message || "",
    }
    preview.value = null
    await pollStatus()
  } catch (error) {
    errorMessage.value = error?.message || String(error)
  } finally {
    executing.value = false
    running.value = false
  }
}

async function runNow() {
  if (!guardOrganizeEnabled()) return
  if (running.value) return
  running.value = true
  errorMessage.value = ""
  scheduleNote.value = ""
  try {
    const result = unwrapResponse(await post("/organize/staging", { execute: true }))
    if (result.success === false) throw new Error(result.message || "立即执行失败")
    scheduleNote.value = result.message || "已开始扫描并执行（不等定时）。"
    summary.value = {
      success: result.data?.success_count ?? result.success_count ?? 0,
      skipped: result.data?.skipped_count ?? result.skipped_count ?? 0,
      failed: result.data?.failed_count ?? result.failed_count ?? 0,
      message: result.message || "",
    }
    await pollStatus()
  } catch (error) {
    errorMessage.value = error?.message || String(error)
  } finally {
    running.value = false
  }
}

async function stopOrganize() {
  if (stopping.value) return
  stopping.value = true
  try {
    await post("/organize/stop", {})
    running.value = false
    await pollStatus()
  } catch (error) {
    errorMessage.value = error?.message || String(error)
  } finally {
    stopping.value = false
  }
}
</script>

<style scoped>
.organize-workbench {
  display: flex;
  flex-direction: column;
}

/* 整理任务流程区：进度条 / 预览头 / 汇总与操作。 */
.org-flow {
  padding: 12px 16px;
  border-top: 1px solid var(--hair2);
}
.org-flow:first-child {
  border-top: none;
}
.org-flow-note {
  margin-top: 8px;
  font-size: 0.78rem;
  color: var(--text2);
  line-height: 1.55;
}
.org-flow-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 0.84rem;
  font-weight: 580;
}
.org-flow-head > span {
  flex: 1;
  min-width: 0;
}
.org-flow-actions {
  margin-top: 10px;
  display: flex;
  gap: 8px;
}
.org-preview-groups {
  margin-top: 10px;
}
.preview-list {
  margin: 10px 0 0;
  padding-left: 18px;
  max-height: 260px;
  overflow-y: auto;
  font-size: 0.81rem;
  line-height: 1.6;
}

/* 进行中指示：后端不返回百分比，不编数字；条带左右滑动表示进行中。 */
.progress > i.indeterminate {
  width: 40% !important;
  animation: csx-org-indeterminate 1.4s ease-in-out infinite alternate;
}
@keyframes csx-org-indeterminate {
  from { margin-left: 0; }
  to { margin-left: 60%; }
}
</style>
