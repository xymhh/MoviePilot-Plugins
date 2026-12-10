<!-- 3.9.15-dev.17：仪表盘上传进度卡（只显示无法秒传的真上传）。
  数据来自 overview.runtime.uploads（/runtime + SSE 推送，见
  Dashboard.vue 的 onRuntime；不用新轮询、不用 /overview 缓存）。
  无 uploads 时整张卡隐藏；每项显示媒体名 + 进度条 + 已传/总量 +
  速度。秒传（从未出现进度快照）后端就不下发，这里不做判定。 -->
<template>
  <div v-if="uploads && uploads.length" class="card upload-progress-card">
    <div class="card-in">
      <div class="card-head">
        <span class="ci" v-html="ico('upload')" />
        <h2>正在上传</h2>
        <span class="badge blue nodot">{{ uploads.length }} 个文件</span>
      </div>
      <div class="card-body">
        <div v-for="item in uploads" :key="item.key || item.file_name" class="upload-row">
          <div class="upload-title">
            <strong>{{ item.media_title || item.file_name }}</strong>
            <span>{{ uploadPercent(item) }}%</span>
          </div>
          <div class="csx-progress-track">
            <div class="csx-progress-fill" :style="{ width: `${uploadPercent(item)}%` }" />
          </div>
          <div class="upload-meta">
            <span>{{ formatSize(item.uploaded) }} / {{ formatSize(item.total) }}</span>
            <span class="spacer" />
            <span>{{ formatSpeed(item.speed) }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { formatSize, formatSpeed } from "../../utils/taskUtils.js";

const props = defineProps({
  uploads: { type: Array, default: () => [] },
});

// 原型 P 对象描边 SVG（与 Dashboard.vue 同款画法）。
const ICONS = {
  upload: '<path d="M12 16V4"/><path d="M6 10l6-6 6 6"/><path d="M4 20h16"/>',
};
function ico(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ""}</svg>`;
}

function uploadPercent(item) {
  const total = Number(item?.total || 0);
  if (total <= 0) return 0;
  const progress = Number(item?.progress);
  if (Number.isFinite(progress)) return Math.max(0, Math.min(100, Math.round(progress)));
  return Math.max(0, Math.min(100, Math.round((Number(item?.uploaded || 0) / total) * 100)));
}
</script>

<style scoped>
.upload-progress-card {
  margin-top: 12px;
}

.upload-progress-card .card-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px 0 4px;
}

.upload-row {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
}

.upload-title {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 8px;
}

.upload-title strong {
  overflow: hidden;
  flex: 1 1 auto;
  min-width: 0;
  color: var(--text, rgb(var(--v-theme-on-surface)));
  font-size: 0.875rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-title span {
  flex: 0 0 auto;
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.62));
  font-size: 0.75rem;
}

.upload-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text2, rgba(var(--v-theme-on-surface), 0.62));
  font-size: 0.75rem;
}

.upload-meta .spacer {
  flex: 1;
}
</style>
