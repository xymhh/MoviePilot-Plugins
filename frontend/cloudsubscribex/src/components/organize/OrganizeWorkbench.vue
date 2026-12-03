<!-- 3.8.0：网盘整理工作台（复刻原型，115STRM 式“目录任务”）。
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
  - 端点（registration.py 已核实）：扫描 /organize/scan →
    执行 /organize/execute → 状态 /organize/status（POST）、
    一键 /organize/staging（execute=true）、停止 /organize/stop。
    不调 /organize/history（无记录区）。 -->
<template>
  <div ref="organizeScopeRef" class="csx-scope organize-workbench">
    <AppleSettingsGroup
      title="源目录"
      icon="mdi-folder-search-outline"
      footer-note="扫描只读；执行时只重命名和移动，不删除网盘文件。目标目录就是 MP 媒体库目录配置里已有的，不另选。">
      <div class="source-dir-row">
        <v-text-field
          :model-value="sourceDir"
          label="待整理目录（115）"
          variant="outlined"
          density="compact"
          hide-details
          readonly
          @click="browseSourceDir" />
        <v-btn variant="outlined" prepend-icon="mdi-folder-search-outline" @click="browseSourceDir">浏览选择</v-btn>
        <v-btn variant="outlined" prepend-icon="mdi-magnify" :loading="scanning" @click="scanPreview">扫描预览</v-btn>
      </div>
    </AppleSettingsGroup>

    <AppleSettingsGroup
      title="目录对"
      icon="mdi-folder-move-outline"
      footer-note="源目录里的电影进媒体库/电影，剧集进媒体库/剧集；手动整理走一键整理（/organize/staging，execute=true）。">
      <AppleSettingsRow
        v-for="pair in dirPairs"
        :key="pair.key"
        :title="`${pair.title}：${pair.source} → ${pair.target}`"
        :description="pair.note"
        :no-border="pair.key === dirPairs[dirPairs.length - 1].key">
        <v-btn
          variant="tonal"
          color="primary"
          prepend-icon="mdi-play"
          :loading="runningPair === pair.key"
          :disabled="running"
          @click="runPair(pair)">
          手动整理
        </v-btn>
      </AppleSettingsRow>
    </AppleSettingsGroup>

    <AppleSettingsGroup title="整理选项" icon="mdi-tune">
      <AppleSettingsRow title="随视频搬字幕" description="同目录、同季集或同文件名的字幕跟视频一起改名并移动" no-border>
        <v-switch
          :model-value="Boolean(config.organize_include_subtitles)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.organize_include_subtitles = $event" />
      </AppleSettingsRow>
      <AppleSettingsRow title="整理后清理空目录" description="整理成功后清掉待整理目录里的空子目录" no-border>
        <v-switch
          :model-value="Boolean(config.organize_staging_cleanup)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.organize_staging_cleanup = $event" />
      </AppleSettingsRow>
    </AppleSettingsGroup>

    <AppleSettingsGroup
      title="定时整理"
      icon="mdi-calendar-clock-outline"
      footer-note="间隔模式；组内立即执行不等定时、不走扫描预览。">
      <div class="schedule-row">
        <v-switch
          :model-value="Boolean(config.organize_schedule_enabled)"
          color="primary"
          density="compact"
          hide-details
          label="启用定时整理"
          @update:model-value="config.organize_schedule_enabled = $event" />
        <v-text-field
          :model-value="config.organize_schedule_interval_hours ?? 24"
          label="执行间隔（小时）"
          type="number"
          min="1"
          max="168"
          variant="outlined"
          density="compact"
          hide-details
          :disabled="!config.organize_schedule_enabled"
          @update:model-value="config.organize_schedule_interval_hours = Number($event) || 24" />
        <v-btn color="primary" variant="flat" :loading="running" @click="runNow">立即执行</v-btn>
      </div>
      <div v-if="scheduleNote" class="csx-callout csx-callout--info">
        <span>{{ scheduleNote }}</span>
      </div>
    </AppleSettingsGroup>

    <AppleBentoCard v-if="preview" title="扫描预览" icon="mdi-magnify">
      <div class="preview-summary">
        <span>待整理 {{ previewCount }} 项</span>
        <v-btn
          variant="outlined"
          size="small"
          color="primary"
          :loading="executing"
          :disabled="running"
          @click="executePreview">
          执行整理
        </v-btn>
        <v-btn variant="text" size="small" @click="preview = null">关闭预览</v-btn>
      </div>
      <ul v-if="previewItems.length" class="preview-list">
        <li v-for="(item, index) in previewItems" :key="index" class="csx-mono">{{ itemName(item) }}</li>
      </ul>
    </AppleBentoCard>

    <AppleBentoCard v-if="summary" title="本次整理汇总" icon="mdi-check-circle-outline">
      <div class="summary-row">
        <span>成功 {{ summary.success ?? 0 }}</span>
        <span>跳过 {{ summary.skipped ?? 0 }}</span>
        <span>失败 {{ summary.failed ?? 0 }}</span>
        <v-btn v-if="running" variant="text" size="small" color="error" :loading="stopping" @click="stopOrganize">
          停止
        </v-btn>
      </div>
      <div v-if="summary.message" class="summary-message">{{ summary.message }}</div>
    </AppleBentoCard>

    <div v-if="errorMessage" class="csx-callout csx-callout--error">
      <v-icon size="18" color="error" icon="mdi-close-circle-outline" />
      <span>{{ errorMessage }}</span>
    </div>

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
import AppleBentoCard from "../ui/AppleBentoCard.vue"
import AppleSettingsGroup from "../ui/AppleSettingsGroup.vue"
import AppleSettingsRow from "../ui/AppleSettingsRow.vue"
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

// 3.8.4：根 scope 须向主题同步注册（同 DashboardPage），否则暗色宿主
// 下本页卡片恒为浅色。
const organizeScopeRef = ref(null)
useCsxHostTheme(organizeScopeRef)

const dirPairs = computed(() => [
  {
    key: "movie",
    title: "电影",
    source: sourceDir.value,
    target: "…/媒体库/电影",
    note: "源目录里的电影整理到媒体库电影目录",
  },
  {
    key: "tv",
    title: "剧集",
    source: sourceDir.value,
    target: "…/媒体库/剧集",
    note: "源目录里的剧集整理到媒体库剧集目录",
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

const previewCount = computed(() => {
  if (!preview.value) return 0
  const data = preview.value.data || preview.value
  if (typeof data.total === "number") return data.total
  if (Array.isArray(data.items)) return data.items.length
  if (Array.isArray(data.groups)) return data.groups.length
  return 0
})

const previewItems = computed(() => {
  if (!preview.value) return []
  const data = preview.value.data || preview.value
  if (Array.isArray(data.items)) return data.items.slice(0, 50)
  if (Array.isArray(data.groups)) return data.groups.slice(0, 50)
  return []
})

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

async function runPair(pair) {
  if (running.value) return
  running.value = true
  runningPair.value = pair.key
  errorMessage.value = ""
  summary.value = null
  try {
    // 一键整理待整理目录（execute=true 扫描并执行）；目录对的目标
    // 由 MP 媒体库目录配置与整理规则决定，本页不另选目标。
    const result = unwrapResponse(await post("/organize/staging", { execute: true }))
    if (result.success === false) throw new Error(result.message || "整理失败")
    summary.value = {
      success: result.data?.success_count ?? result.success_count ?? 0,
      skipped: result.data?.skipped_count ?? result.skipped_count ?? 0,
      failed: result.data?.failed_count ?? result.failed_count ?? 0,
      message: result.message || `${pair.title}手动整理已开始`,
    }
    await pollStatus()
  } catch (error) {
    errorMessage.value = error?.message || String(error)
  } finally {
    running.value = false
    runningPair.value = ""
  }
}

async function runNow() {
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
  gap: 14px;
}

.source-dir-row,
.schedule-row {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}

.source-dir-row > :first-child,
.schedule-row > :nth-child(2) {
  flex: 1 1 220px;
  min-width: 0;
}

.preview-summary,
.summary-row {
  display: flex;
  gap: 14px;
  align-items: center;
  flex-wrap: wrap;
}

.preview-list {
  margin: 10px 0 0;
  padding-left: 18px;
  max-height: 260px;
  overflow-y: auto;
  font-size: 0.81rem;
  line-height: 1.6;
}

.summary-message {
  margin-top: 8px;
  font-size: 0.81rem;
  color: var(--csx-text-secondary);
}
</style>
