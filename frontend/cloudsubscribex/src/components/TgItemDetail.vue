<!-- #46 三插件整合：从 Lite frontend/cloudsubscribelite/src/components/dashboard/TgItemDetail.vue
  原样移植（无插件专属引用，逻辑、样式不动）。
  3.9.8：v-chip/v-btn → 原型 .badge/.btn/.mini-btn，Vuetify 工具类
  （text-body-2/text-caption/text-medium-emphasis/flex-grow-1）与
  var(--v-theme-*) 改原型变量。props/emits 与全部 computed 不变。 -->
<template>
  <!-- v1.28.0：频道监控条目详情（列表视图与「未转存」分组视图共用） -->
  <div class="tg-detail">
    <div class="tg-detail-title">{{ item.title || "（无标题）" }}</div>
    <dl class="tg-detail-grid">
      <dt>状态</dt>
      <dd>
        <span :class="['badge', statusBadgeClass]">{{ statusLabel }}</span>
      </dd>
      <template v-if="reasonFull">
        <dt>原因</dt>
        <dd :class="reasonClass">{{ reasonFull }}</dd>
      </template>
      <dt>频道</dt>
      <dd>{{ channelText }}</dd>
      <dt>消息时间</dt>
      <dd>{{ timeText }}</dd>
      <dt>匹配订阅</dt>
      <dd>{{ subscribeText }}</dd>
      <template v-if="item.match_reason">
        <dt>匹配说明</dt>
        <dd class="tg-reason-muted">{{ item.match_reason }}</dd>
      </template>
    </dl>
    <div class="tg-detail-links">
      <div v-for="link in item.links || []" :key="link" class="tg-link-row">
        <span class="tg-link-text">{{ link }}</span>
        <button
          type="button"
          class="mini-btn"
          title="复制链接"
          @click.stop="$emit('copy', link)">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2" /><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" /></svg>
        </button>
        <a class="mini-btn" :href="link" target="_blank" title="打开链接" @click.stop>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4h6v6M20 4 11 13M9 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4" /></svg>
        </a>
      </div>
      <div v-if="!(item.links || []).length" class="tg-detail-empty">没有网盘链接</div>
    </div>
    <div class="tg-detail-actions">
      <button
        v-if="canTransfer"
        type="button"
        class="btn primary sm tg-transfer-btn"
        :disabled="busy"
        @click.stop="$emit('transfer', item)">
        {{ busy ? "处理中…" : "转存" }}
      </button>
      <span v-else-if="transferHint" class="tg-detail-hint">
        {{ transferHint }}
      </span>
      <a
        v-if="item.message_url"
        class="btn ghost sm"
        :href="item.message_url"
        target="_blank"
        @click.stop>
        TG 原消息
      </a>
      <span class="tg-detail-spacer" />
      <button
        v-if="item.status !== 'ignored'"
        type="button"
        class="btn ghost sm"
        @click.stop="$emit('ignore', item)">
        忽略
      </button>
      <button
        type="button"
        class="btn danger sm"
        @click.stop="$emit('remove', item)">
        删除
      </button>
    </div>
  </div>
</template>

<script setup>
import { computed } from "vue"

const props = defineProps({
  item: { type: Object, required: true },
  subscribeName: { type: String, default: "" },
  canTransfer: { type: Boolean, default: false },
  transferHint: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  formatTime: { type: Function, required: true },
})
defineEmits(["transfer", "ignore", "remove", "copy"])

const STATUS = {
  new: ["待处理", "primary"],
  pending: ["待处理", "primary"],
  queued: ["排队中", "primary"],
  transferring: ["转存中", "primary"],
  processing: ["转存中", "primary"],
  transferred: ["已转存", "success"],
  skipped: ["未转存", "grey"],
  ignored: ["已忽略", "grey"],
  failed: ["失败", "error"],
}

// 3.9.8：STATUS 的 Vuetify 色名 → 原型 .badge 色名。
const BADGE_CLASS = {
  primary: "blue",
  success: "green",
  grey: "neutral",
  error: "red",
}

const statusLabel = computed(() => {
  const base = STATUS[props.item.status]?.[0] || props.item.status || "未知"
  if (props.item.status === "failed" && props.item.failure_stage === "postprocess") return "后处理失败"
  if (props.item.status === "failed" && props.item.failure_stage === "subscribe") return "订阅失败"
  return base
})
const statusTone = computed(() => STATUS[props.item.status]?.[1] || "grey")
const statusBadgeClass = computed(() => BADGE_CLASS[statusTone.value] || "neutral")

// 完整原因：不压缩，排障用（列表上的短标签只是摘要）。
// skipped 条目的 skip_reason 存的是本轮完整原文；其他状态的 skip_reason
// 可能是上一轮跳过留下的旧值，只对 skipped 用它，其余仍看 auto_transfer_error。
const reasonFull = computed(() => {
  const item = props.item
  if (item.status === "skipped") {
    const full = String(item.skip_reason || "").trim().replace(/^未转存：/, "")
    if (full) return full
  }
  return String(item.auto_transfer_error || "").trim().replace(/^未转存：/, "")
})
const reasonClass = computed(() =>
  props.item.status === "failed" && props.item.failure_kind !== "interrupted"
    ? "tg-reason-error"
    : "tg-reason-muted",
)
const channelText = computed(() => {
  const title = String(props.item.channel_title || "").trim()
  const channel = String(props.item.channel || "").trim()
  if (title && channel && title !== channel) return `${title}（${channel}）`
  return title || channel || "-"
})
const timeText = computed(() => props.formatTime(props.item.published_at || props.item.created_at))
const subscribeText = computed(() => {
  const id = Number(
    props.item.manual_subscribe_id || props.item.matched_subscribe_id || props.item.subscribe_id || 0,
  )
  if (!id) return "未匹配"
  return props.subscribeName ? `${props.subscribeName}（#${id}）` : `#${id}`
})
</script>

<style scoped>
.tg-detail {
  margin: 2px 0 6px;
  padding: 10px 12px;
  border-left: 2px solid rgba(46, 184, 240, 0.35);
  background: var(--inset);
  border-radius: 0 6px 6px 0;
  min-width: 0;
}
.tg-detail-title {
  font-size: 0.88rem;
  font-weight: 600;
  line-height: 1.45;
  word-break: break-all;
  margin-bottom: 6px;
}
.tg-detail-grid {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  column-gap: 12px;
  row-gap: 4px;
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
}
.tg-detail-grid dt {
  color: var(--text2);
  white-space: nowrap;
}
.tg-detail-grid dd {
  margin: 0;
  min-width: 0;
  word-break: break-all;
}
.tg-reason-error {
  color: var(--red);
}
.tg-reason-muted {
  color: var(--text2);
}
.tg-detail-links {
  margin-top: 8px;
}
.tg-link-row {
  display: flex;
  align-items: center;
  gap: 2px;
  min-width: 0;
}
.tg-link-text {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  font-family: monospace;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tg-detail-empty {
  font-size: 12px;
  color: var(--text2);
}
.tg-detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}
.tg-detail-hint {
  padding: 0 4px;
  font-size: 12px;
  color: var(--text2);
}
.tg-detail-spacer {
  flex: 1;
}
</style>
