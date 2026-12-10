<template>
  <div class="dashboard-widget dashboard-widget--drama">
    <v-card :flat="!config?.attrs?.border" class="strm-dash-card dashboard-grid-fill">
      <!-- Unified Apple Widget Header -->
      <div v-if="config?.attrs?.title || config?.attrs?.subtitle" class="p115-dash-header">
        <div class="p115-dash-header-left">
          <div class="p115-dash-icon">
            <v-icon icon="mdi-television-play" size="18" />
          </div>
          <div class="p115-dash-titles">
            <div class="p115-dash-title-row">
              <span>{{ config?.attrs?.title || "剧集查询" }}</span>
              <span v-if="scanning" class="p115-badge p115-badge--amber">
                <span class="p115-badge-dot p115-pulse-dot" />
                扫描中
              </span>
            </div>
            <div v-if="config?.attrs?.subtitle" class="p115-dash-subtitle">
              {{ config.attrs.subtitle }}
            </div>
          </div>
        </div>

        <div v-if="!allowRefresh" class="p115-dash-header-right">
          <button
            type="button"
            class="p115-btn p115-btn--subtle p115-btn--icon dashboard-grid-no-drag"
            :disabled="statusLoading"
            title="刷新"
            @click="loadStatus"
          >
            <v-progress-circular v-if="statusLoading" indeterminate size="13" width="2" />
            <v-icon v-else size="16" icon="mdi-refresh" />
          </button>
        </div>
      </div>

      <!-- Widget Body -->
      <div class="p115-dash-body p115-dash-body--auto justify-center">
        <div v-if="statusLoading && !lastScan && !statusError" class="text-center py-4">
          <v-progress-circular indeterminate color="primary" size="30" />
        </div>

        <div v-else-if="statusError" class="p115-callout p115-callout--error">
          <v-icon size="16" color="error" icon="mdi-alert-circle-outline" />
          <span>{{ statusError }}</span>
        </div>

        <template v-else>
          <div v-if="scanMessage" class="p115-callout mb-3" :class="scanMessageType === 'error' ? 'p115-callout--error' : scanMessageType === 'success' ? 'p115-callout--success' : 'p115-callout--info'">
            <span class="flex-grow-1">{{ scanMessage }}</span>
            <button type="button" class="p115-btn p115-btn--ghost p115-btn--icon" @click="scanMessage = ''">
              <v-icon size="15" icon="mdi-close" />
            </button>
          </div>

          <!-- 上次扫描汇总 -->
          <div v-if="lastScan" class="p115-stat-pills mb-3">
            <span class="p115-stat-pill p115-stat-pill--blue">
              <span>剧集</span><strong>{{ lastScan.drama_count ?? 0 }}</strong>
            </span>
            <span class="p115-stat-pill" :class="(lastScan.missing_total ?? 0) > 0 ? 'p115-stat-pill--red' : 'p115-stat-pill--muted'">
              <span>缺集</span><strong>{{ lastScan.missing_total ?? 0 }}</strong>
            </span>
            <span class="p115-stat-pill" :class="(lastScan.duplicate_groups ?? 0) > 0 ? 'p115-stat-pill--amber' : 'p115-stat-pill--muted'">
              <span>重复组</span><strong>{{ lastScan.duplicate_groups ?? 0 }}</strong>
            </span>
          </div>
          <div v-else class="p115-callout p115-callout--info mb-3">
            <v-icon size="16" color="primary" icon="mdi-information-outline" />
            <span>还没扫过，点“开始扫描”查一遍缺集和重复集</span>
          </div>

          <div v-if="lastScan" class="text-caption opacity-70 mb-3 p115-tabular">
            上次扫描：{{ lastScanTimeText || '未知' }}
            <span v-if="lastScan.expired" class="p115-badge p115-badge--amber ms-1">结果已过期，请重新扫描</span>
          </div>

          <!-- 扫描中：进度 -->
          <div v-if="scanning" class="mb-3">
            <div class="d-flex justify-space-between text-caption mb-1">
              <span class="text-truncate">{{ progress?.current_dir || '正在扫描…' }}</span>
              <span class="p115-tabular flex-shrink-0 ms-2">{{ progressPct }}%</span>
            </div>
            <v-progress-linear :model-value="progressPct" color="primary" height="6" rounded />
            <div v-if="progress" class="text-caption opacity-70 mt-1 p115-tabular">
              已扫 {{ progress.dirs_done ?? 0 }}/{{ progress.dirs_total ?? 0 }} 个目录 · 找到 {{ progress.files_found ?? 0 }} 个文件
            </div>
          </div>

          <button
            type="button"
            class="p115-btn p115-btn--primary w-100 dashboard-grid-no-drag"
            :disabled="scanning || scanStarting"
            @click="startScan('all')"
          >
            <v-progress-circular v-if="scanStarting" indeterminate size="14" width="2" />
            <v-icon v-else size="16" icon="mdi-play-circle-outline" />
            <span>{{ scanning ? '扫描中…' : lastScan ? '重新扫描' : '开始扫描' }}</span>
          </button>

          <div class="text-caption opacity-60 mt-3 text-center">
            详情请打开插件页，在「剧集查询」卡片里查看
          </div>
        </template>
      </div>

      <!-- Refresh Footer -->
      <div v-if="allowRefresh" class="p115-dash-footer">
        <span class="text-caption opacity-65 p115-tabular">{{ lastRefreshedTimeDisplay }}</span>
        <button
          type="button"
          class="p115-btn p115-btn--ghost p115-btn--icon dashboard-grid-no-drag"
          :disabled="statusLoading"
          title="刷新"
          @click="loadStatus"
        >
          <v-progress-circular v-if="statusLoading" indeterminate size="13" width="2" />
          <v-icon v-else size="15" icon="mdi-refresh" />
        </button>
      </div>
    </v-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue';
import { useDramaInspector } from '../composables/useDramaInspector.js';

const props = defineProps({
  api: {
    type: [Object, Function],
    required: true,
  },
  config: {
    type: Object,
    default: () => ({ attrs: {} }),
  },
  allowRefresh: {
    type: Boolean,
    default: false,
  },
  refreshInterval: {
    type: Number,
    default: 0,
  },
});

const {
  statusLoading,
  statusError,
  scanning,
  progress,
  progressPct,
  lastScan,
  lastScanTimeText,
  scanStarting,
  scanMessage,
  scanMessageType,
  loadStatus,
  startScan,
} = useDramaInspector(props.api);

const lastRefreshedTimestamp = ref(null);

const lastRefreshedTimeDisplay = computed(() => {
  if (!lastRefreshedTimestamp.value) return '';
  const date = new Date(lastRefreshedTimestamp.value);
  return `更新于: ${date.getHours().toString().padStart(2, '0')}:${date
    .getMinutes()
    .toString()
    .padStart(2, '0')}:${date.getSeconds().toString().padStart(2, '0')}`;
});

onMounted(async () => {
  await loadStatus();
  lastRefreshedTimestamp.value = Date.now();
});
</script>
