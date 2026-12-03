<!-- ShareStrmCleaner.vue —— 分享 STRM 失效清理（#46 strm，A 项）。

  待确认批次列表 + 执行/取消 + 上次摘要，按现有 plain Vuetify 风格。
  只新增本文件，不改已有 Vue 文件；已由 #46 集成挂进 tabs/StrmTab.vue。

  挂载契约（供集成方）：
  - 组件名：ShareStrmCleaner（默认导出，script setup）。
  - props：api（{get, post}，与 DashboardPage/CheckinDashboard 同款）、
    pluginId（默认 "CloudSubscribeX"）。
  - 调的 API（均为插件相对路径，前缀 `plugin/${pluginId}/`）：
      POST share_cleanup/scan         body {} 或 {roots: []}，data 为扫描摘要
      GET  share_cleanup/pending      data 为待确认批次或 null
      POST share_cleanup/execute      body {batch_id}，data 为执行结果
      POST share_cleanup/cancel       body {batch_id}
      GET  share_cleanup/last_summary data 为上次摘要或 null
      GET  share_cleanup/missing_media?limit=100  data 为缺失媒体列表
  - 响应形态统一 {success, message, data}；扫描/执行进行中时可能返回
    {success: false, already_running: true}，本组件只展示 message，不重试。
-->
<template>
  <v-card variant="outlined" class="share-strm-cleaner">
    <v-card-item>
      <template #prepend>
        <v-avatar color="primary" variant="tonal" size="36">
          <v-icon icon="mdi-link-off" size="20" />
        </v-avatar>
      </template>
      <v-card-title class="text-subtitle-1">分享 STRM 失效清理</v-card-title>
      <v-card-subtitle>扫描本地分享 STRM 并逐个校验分享状态；失效默认进待确认队列，确认后删除</v-card-subtitle>
      <template #append>
        <v-btn variant="tonal" size="small" :loading="scanning" @click="runScan">开始扫描</v-btn>
      </template>
    </v-card-item>

    <v-card-text>
      <div v-if="error" class="text-error text-caption mb-2">{{ error }}</div>
      <div v-else-if="notice" class="text-caption text-medium-emphasis mb-2">{{ notice }}</div>

      <!-- 上次摘要 -->
      <div v-if="summary" class="text-body-2 mb-3">
        上次扫描：{{ summary.scanned || 0 }} 个文件 · {{ summary.share_groups || 0 }} 个分享 · 有效
        {{ summary.valid || 0 }} · 失效 {{ summary.invalid || 0 }} · 待确认 {{ summary.pending || 0 }} · 已删
        {{ summary.deleted || 0 }}
        <span v-if="summary.duration_seconds != null">（耗时 {{ summary.duration_seconds }} 秒）</span>
      </div>
      <div v-else class="text-caption text-medium-emphasis mb-3">暂无扫描摘要</div>

      <!-- 待确认批次 -->
      <div v-if="pendingBatch" class="mb-3">
        <div class="text-subtitle-2 mb-2">
          待确认批次（{{ pendingBatch.items?.length || 0 }} 项）
          <v-chip size="x-small" color="warning" variant="tonal" class="ml-1">
            {{ pendingBatch.batch_id }}
          </v-chip>
        </div>
        <v-table density="compact">
          <thead>
            <tr>
              <th>文件</th>
              <th>分享</th>
              <th>原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in pendingBatch.items" :key="item.path">
              <td class="text-caption">{{ item.file_name || item.path }}</td>
              <td class="text-caption">{{ item.share_code }}</td>
              <td class="text-caption">{{ item.reason }}</td>
            </tr>
          </tbody>
        </v-table>
        <div class="d-flex gap-2 mt-2">
          <v-btn color="error" variant="tonal" size="small" :loading="executing" @click="runExecute">执行删除</v-btn>
          <v-btn variant="outlined" size="small" :loading="cancelling" @click="runCancel">取消批次</v-btn>
        </div>
      </div>

      <!-- 缺失媒体登记 -->
      <div v-if="missingMedia.length">
        <div class="text-subtitle-2 mb-2">已登记缺失媒体（{{ missingMedia.length }}）</div>
        <v-table density="compact">
          <thead>
            <tr>
              <th>文件</th>
              <th>原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in missingMedia" :key="item.path">
              <td class="text-caption">{{ item.file_name || item.path }}</td>
              <td class="text-caption">{{ item.reason }}</td>
            </tr>
          </tbody>
        </v-table>
      </div>
    </v-card-text>
  </v-card>
</template>

<script setup>
import { onMounted, ref } from "vue"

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
.share-strm-cleaner .gap-2 {
  gap: 8px;
}
</style>
