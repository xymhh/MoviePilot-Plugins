<!-- ShareStrmCleaner.vue —— 分享 STRM 失效清理（#46 strm，A 项）。

  待确认批次列表 + 执行/取消 + 上次摘要。
  3.9.8：卡片/按钮/徽标/表格改原型类（.card/.card-in/.card-head/
  .btn/.badge + 原生 table），不再用 v-card / v-btn / v-chip /
  v-table；图标用原型 P 对象描边 SVG。props、expose（runScan /
  runExecute / loadState）与 6 个 share_cleanup 端点调用一字未动。
-->
<template>
  <div class="card">
    <div class="card-in">
      <div class="card-head">
        <span class="ci" v-html="ico('link')" />
        <h2>分享 STRM 失效清理</h2>
        <button type="button" class="btn tonal sm" :disabled="scanning" @click="runScan">开始扫描</button>
      </div>
      <div class="card-body">
        <div class="cleaner-sub">扫描本地分享 STRM 并逐个校验分享状态；失效默认进待确认队列，确认后删除</div>
        <div v-if="error" class="banner error flat">{{ error }}</div>
        <div v-else-if="notice" class="banner info flat">{{ notice }}</div>

        <!-- 上次摘要 -->
        <div v-if="summary" class="cleaner-summary">
          上次扫描：{{ summary.scanned || 0 }} 个文件 · {{ summary.share_groups || 0 }} 个分享 · 有效
          {{ summary.valid || 0 }} · 失效 {{ summary.invalid || 0 }} · 待确认 {{ summary.pending || 0 }} · 已删
          {{ summary.deleted || 0 }}
          <span v-if="summary.duration_seconds != null">（耗时 {{ summary.duration_seconds }} 秒）</span>
        </div>
        <div v-else class="cleaner-sub">暂无扫描摘要</div>

        <!-- 待确认批次 -->
        <div v-if="pendingBatch" class="cleaner-block">
          <div class="cleaner-block-title">
            待确认批次（{{ pendingBatch.items?.length || 0 }} 项）
            <span class="badge amber nodot">{{ pendingBatch.batch_id }}</span>
          </div>
          <table class="cleaner-table">
            <thead>
              <tr>
                <th>文件</th>
                <th>分享</th>
                <th>原因</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in pendingBatch.items" :key="item.path">
                <td>{{ item.file_name || item.path }}</td>
                <td>{{ item.share_code }}</td>
                <td>{{ item.reason }}</td>
              </tr>
            </tbody>
          </table>
          <div class="cleaner-actions">
            <button type="button" class="btn danger sm" :disabled="executing" @click="runExecute">执行删除</button>
            <button type="button" class="btn subtle sm" :disabled="cancelling" @click="runCancel">取消批次</button>
          </div>
        </div>

        <!-- 缺失媒体登记 -->
        <div v-if="missingMedia.length" class="cleaner-block">
          <div class="cleaner-block-title">已登记缺失媒体（{{ missingMedia.length }}）</div>
          <table class="cleaner-table">
            <thead>
              <tr>
                <th>文件</th>
                <th>原因</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in missingMedia" :key="item.path">
                <td>{{ item.file_name || item.path }}</td>
                <td>{{ item.reason }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from "vue"

// 原型 P 对象描边 SVG，路径一字未改；本组件只用 link。
const ICONS = {
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 1 0-5.7-5.7l-1.5 1.5"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 1 0 5.7 5.7L12.5 17"/>',
}
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`
}

const props = defineProps({
  api: { type: Object, default: () => ({}) },
  pluginId: { type: String, default: "CloudSubscribeX" },
})

const scanning = ref(false)
const executing = ref(false)
const cancelling = ref(false)
const error = ref("")
const notice = ref("")
const summary = ref(null)
const pendingBatch = ref(null)
const missingMedia = ref([])

function base(path) {
  return `plugin/${props.pluginId}/${path}`
}

function readResult(result, fallback) {
  if (!result) return { ok: false, message: fallback }
  const data = result.data !== undefined ? result.data : result
  if (data && typeof data === "object" && "success" in data) {
    return { ok: !!data.success, message: data.message || "", data: data.data }
  }
  return { ok: true, message: "", data }
}

async function loadState() {
  const pending = readResult(await props.api.get(base("share_cleanup/pending")), "读取待确认批次失败")
  if (pending.ok) pendingBatch.value = pending.data || null
  const last = readResult(await props.api.get(base("share_cleanup/last_summary")), "读取摘要失败")
  if (last.ok) summary.value = last.data || null
  const missing = readResult(await props.api.get(base("share_cleanup/missing_media?limit=100")), "读取缺失媒体失败")
  if (missing.ok) missingMedia.value = Array.isArray(missing.data) ? missing.data : []
}

async function runScan() {
  scanning.value = true
  error.value = ""
  notice.value = ""
  try {
    const result = readResult(await props.api.post(base("share_cleanup/scan"), {}), "扫描失败")
    if (!result.ok) {
      error.value = result.message || "扫描失败"
      return
    }
    summary.value = result.data || null
    notice.value = result.message || "扫描完成"
    await loadState()
  } catch (err) {
    error.value = `扫描失败：${err?.message || err}`
  } finally {
    scanning.value = false
  }
}

async function runExecute() {
  if (!pendingBatch.value?.batch_id) return
  executing.value = true
  error.value = ""
  try {
    const result = readResult(
      await props.api.post(base("share_cleanup/execute"), { batch_id: pendingBatch.value.batch_id }),
      "执行失败",
    )
    if (!result.ok) {
      error.value = result.message || "执行失败"
      return
    }
    notice.value = result.message || "执行完成"
    await loadState()
  } catch (err) {
    error.value = `执行失败：${err?.message || err}`
  } finally {
    executing.value = false
  }
}

async function runCancel() {
  if (!pendingBatch.value?.batch_id) return
  cancelling.value = true
  error.value = ""
  try {
    const result = readResult(
      await props.api.post(base("share_cleanup/cancel"), { batch_id: pendingBatch.value.batch_id }),
      "取消失败",
    )
    if (!result.ok) {
      error.value = result.message || "取消失败"
      return
    }
    notice.value = result.message || "已取消"
    await loadState()
  } catch (err) {
    error.value = `取消失败：${err?.message || err}`
  } finally {
    cancelling.value = false
  }
}

// 3.9.1：供分享清理配置组（ShareCleanupSection）复用同一份扫描/
// 执行逻辑：父组件通过 ref 调 runScan/runExecute/loadState，
// 不另起一套端点调用。
defineExpose({ runScan, runExecute, loadState })

onMounted(loadState)
</script>

<style scoped>
.cleaner-sub {
  margin-bottom: 12px;
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.62));
  font-size: 0.76rem;
  line-height: 1.55;
}
.cleaner-summary {
  margin-bottom: 12px;
  font-size: 0.85rem;
  line-height: 1.6;
}
.cleaner-block {
  margin-top: 12px;
}
.cleaner-block-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  font-size: 0.875rem;
  font-weight: 620;
}
.cleaner-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
}
.cleaner-table th,
.cleaner-table td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--hair2, rgba(var(--v-border-color), var(--v-border-opacity)));
  text-align: left;
  word-break: break-all;
}
.cleaner-table th {
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.62));
  font-weight: 600;
}
.cleaner-actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}
</style>
