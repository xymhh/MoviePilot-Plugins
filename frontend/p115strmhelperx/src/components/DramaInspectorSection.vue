<template>
  <AppleBentoCard title="剧集查询" icon="mdi-television-play" class="p115-col-12">
    <template #badge>
      <span v-if="lastScan" class="p115-badge p115-badge--blue p115-tabular">
        {{ dramaCount }} 部剧
      </span>
      <span v-if="lastScan && (lastScan.missing_total ?? 0) > 0" class="p115-badge p115-badge--red p115-tabular">
        缺 {{ lastScan.missing_total }} 集
      </span>
      <span v-if="lastScan && (lastScan.duplicate_groups ?? 0) > 0" class="p115-badge p115-badge--amber p115-tabular">
        {{ lastScan.duplicate_groups }} 组重复
      </span>
    </template>

    <!-- 顶部操作栏 -->
    <div class="d-flex flex-column gap-3 mb-3">
      <div class="d-flex align-center gap-2 flex-wrap">
        <button
          type="button"
          class="p115-btn p115-btn--primary"
          :disabled="scanning || scanStarting || !scopeValue"
          @click="startScan(scopeValue)"
        >
          <v-progress-circular v-if="scanStarting" indeterminate size="14" width="2" />
          <v-icon v-else size="16" icon="mdi-play-circle-outline" />
          <span>{{ scanning ? '扫描中…' : lastScan ? '重新扫描' : '开始扫描' }}</span>
        </button>
        <span v-if="lastScan" class="text-caption opacity-70 p115-tabular">
          上次扫描：{{ lastScanTimeText || '未知' }}
        </span>
        <span v-if="lastScan?.expired" class="p115-badge p115-badge--amber">结果已过期，请重新扫描</span>
        <button
          type="button"
          class="p115-btn p115-btn--subtle p115-btn--icon ms-auto"
          :disabled="resultLoading || statusLoading"
          title="刷新结果"
          @click="reloadAll"
        >
          <v-progress-circular v-if="resultLoading" indeterminate size="13" width="2" />
          <v-icon v-else size="16" icon="mdi-refresh" />
        </button>
      </div>

      <!-- 扫描中：进度条 -->
      <div v-if="scanning">
        <div class="d-flex justify-space-between text-caption mb-1">
          <span class="text-truncate">{{ progress?.current_dir || '正在扫描…' }}</span>
          <span class="p115-tabular flex-shrink-0 ms-2">{{ progressPct }}%</span>
        </div>
        <v-progress-linear :model-value="progressPct" color="primary" height="6" rounded />
        <div v-if="progress" class="text-caption opacity-70 mt-1 p115-tabular">
          已扫 {{ progress.dirs_done ?? 0 }}/{{ progress.dirs_total ?? 0 }} 个目录 · 找到 {{ progress.files_found ?? 0 }} 个文件
        </div>
      </div>

      <div v-if="scanMessage" class="p115-callout" :class="scanMessageType === 'error' ? 'p115-callout--error' : scanMessageType === 'success' ? 'p115-callout--success' : 'p115-callout--info'">
        <span class="flex-grow-1">{{ scanMessage }}</span>
        <button type="button" class="p115-btn p115-btn--ghost p115-btn--icon" @click="scanMessage = ''">
          <v-icon size="15" icon="mdi-close" />
        </button>
      </div>

      <!-- 扫描范围 + 筛选 -->
      <div class="d-flex align-center gap-3 flex-wrap">
        <div class="d-flex align-center gap-1">
          <v-checkbox
            v-model="scopeLibrary"
            label="媒体库"
            density="compact"
            hide-details
            class="drama-scope-check"
          />
          <v-checkbox
            v-model="scopeTransfer"
            label="转存"
            density="compact"
            hide-details
            class="drama-scope-check"
          />
        </div>
        <v-select
          v-model="regionSelected"
          :items="regionItems"
          item-title="title"
          item-value="value"
          density="compact"
          hide-details
          variant="outlined"
          class="drama-filter-select"
          @update:model-value="reloadResult"
        />
        <v-select
          v-model="statusSelected"
          :items="statusItems"
          item-title="title"
          item-value="value"
          density="compact"
          hide-details
          variant="outlined"
          class="drama-filter-select"
          @update:model-value="reloadResult"
        />
      </div>
    </div>

    <div v-if="statusError" class="p115-callout p115-callout--error mb-3">
      <v-icon size="16" color="error" icon="mdi-alert-circle-outline" />
      <span>{{ statusError }}</span>
    </div>
    <div v-if="resultError" class="p115-callout p115-callout--error mb-3">
      <v-icon size="16" color="error" icon="mdi-alert-circle-outline" />
      <span>{{ resultError }}</span>
    </div>

    <div v-if="resultLoading && !result" class="text-center py-6">
      <v-progress-circular indeterminate color="primary" size="30" />
    </div>

    <div v-else-if="!lastScan && !result" class="p115-callout p115-callout--info">
      <v-icon size="16" color="primary" icon="mdi-information-outline" />
      <span>还没扫过。点“开始扫描”，查一遍媒体库和转存里的剧集缺集、重复集。</span>
    </div>

    <template v-else-if="result">
      <v-skeleton-loader v-if="resultLoading" type="card, card" class="bg-transparent mb-3" />

      <!-- 剧集列表 -->
      <div class="drama-block-title">剧集列表</div>
      <div v-if="dramas.length === 0" class="pa-4 text-center text-caption opacity-70">
        当前筛选下没有剧集
      </div>
      <div v-else class="d-flex flex-column gap-2 mb-4">
        <div
          v-for="drama in dramas"
          :id="`drama-row-${drama.id}`"
          :key="drama.id"
          class="p115-dash-row-card"
        >
          <button type="button" class="drama-row-head" @click="toggleDrama(drama.id)">
            <span class="min-w-0 text-left flex-grow-1">
              <span class="d-flex align-center gap-2 flex-wrap">
                <span class="text-body-2 font-weight-bold">{{ drama.title }}</span>
                <span v-if="drama.year" class="text-caption opacity-70 p115-tabular">{{ drama.year }}</span>
                <span v-if="drama.region" class="p115-badge p115-badge--blue">{{ drama.region }}</span>
                <span v-if="drama.status" class="p115-badge">{{ drama.status }}</span>
              </span>
              <span class="d-flex align-center gap-2 flex-wrap text-caption opacity-75 mt-1">
                <span>{{ (drama.seasons || []).length }} 季</span>
                <span class="p115-tabular">已有 {{ dramaHaveTotal(drama) }}/{{ dramaAiredTotal(drama) }} 集</span>
                <span v-if="(drama.missing_count ?? 0) > 0" class="p115-badge p115-badge--red">缺 {{ drama.missing_count }} 集</span>
                <span v-if="(drama.duplicate_count ?? 0) > 0" class="p115-badge p115-badge--amber">重复 {{ drama.duplicate_count }} 组</span>
                <span v-if="(drama.missing_count ?? 0) === 0 && (drama.duplicate_count ?? 0) === 0" class="p115-badge p115-badge--green">正常</span>
              </span>
            </span>
            <v-icon :icon="expandedDramaId === drama.id ? 'mdi-chevron-up' : 'mdi-chevron-down'" size="20" class="flex-shrink-0 opacity-70" />
          </button>

          <!-- 展开：按季列出，每集一格 -->
          <div v-if="expandedDramaId === drama.id" class="mt-3 pt-3" style="border-top: 1px dashed var(--p115-border-hairline)">
            <div v-for="season in drama.seasons || []" :key="season.season_no" class="mb-3">
              <div class="d-flex align-center gap-2 mb-2">
                <span class="text-body-2 font-weight-bold">第 {{ season.season_no }} 季</span>
                <span class="text-caption opacity-70 p115-tabular">
                  已播 {{ season.tmdb_aired_total ?? (season.episodes || []).length }} 集
                  <template v-if="season.tmdb_total"> / 共 {{ season.tmdb_total }} 集</template>
                </span>
                <span v-if="(season.missing || []).length > 0" class="p115-badge p115-badge--red">缺 {{ season.missing.length }} 集</span>
                <button
                  type="button"
                  class="p115-btn p115-btn--ghost p115-btn--icon ms-auto"
                  :disabled="refreshingDramaKey === `${drama.tmdb_id}:${season.season_no}`"
                  title="重新识别这一季"
                  @click="handleRefreshDrama(drama, season.season_no)"
                >
                  <v-progress-circular v-if="refreshingDramaKey === `${drama.tmdb_id}:${season.season_no}`" indeterminate size="13" width="2" />
                  <v-icon v-else size="15" icon="mdi-refresh" />
                </button>
              </div>
              <div class="drama-ep-grid">
                <span
                  v-for="ep in season.episodes || []"
                  :key="ep.episode_no"
                  class="drama-ep"
                  :class="`drama-ep--${ep.state || 'missing'}`"
                  :title="episodeTitle(ep)"
                >
                  E{{ String(ep.episode_no).padStart(2, '0') }}
                </span>
              </div>
              <div class="d-flex gap-3 flex-wrap text-caption opacity-70 mt-2">
                <span><span class="drama-legend drama-legend--have" />已有</span>
                <span><span class="drama-legend drama-legend--missing" />缺集</span>
                <span><span class="drama-legend drama-legend--transfer_only" />仅转存有</span>
                <span><span class="drama-legend drama-legend--unaired" />未播出</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 缺集清单 -->
      <template v-if="missingList.length > 0">
        <div class="drama-block-title">缺集清单</div>
        <div class="d-flex flex-column gap-2 mb-4">
          <div
            v-for="item in missingList"
            :key="item.drama.id"
            class="p115-dash-row-card"
          >
            <button type="button" class="drama-row-head" @click="jumpToDrama(item.drama.id)">
              <span class="min-w-0 text-left flex-grow-1">
                <span class="text-body-2 font-weight-bold">{{ item.drama.title }}</span>
                <span v-if="item.drama.year" class="text-caption opacity-70 ms-1 p115-tabular">{{ item.drama.year }}</span>
                <span class="d-block text-caption mt-1" style="line-height: 1.7">
                  <template v-for="(m, mi) in item.missing" :key="mi">
                    <span class="p115-badge p115-badge--red me-1 mb-1">缺 E{{ String(m.episode_no).padStart(2, '0') }}</span>
                    <span v-if="m.air_date" class="opacity-70 me-2 p115-tabular">{{ m.air_date }}</span>
                  </template>
                </span>
              </span>
              <v-icon icon="mdi-chevron-right" size="20" class="flex-shrink-0 opacity-70" />
            </button>
          </div>
        </div>
      </template>

      <!-- 重复组清单 -->
      <template v-if="duplicates.length > 0">
        <div class="drama-block-title">重复组清单</div>
        <div class="d-flex flex-column gap-2 mb-4">
          <div
            v-for="group in duplicates"
            :key="group.key"
            class="p115-dash-row-card"
          >
            <div class="d-flex align-center gap-2 flex-wrap mb-2">
              <span class="text-body-2 font-weight-bold">{{ group.title }}</span>
              <span class="p115-badge p115-badge--amber p115-tabular">
                S{{ String(group.season_no).padStart(2, '0') }}E{{ String(group.episode_no).padStart(2, '0') }}
              </span>
              <span v-if="group.kind === 'library'" class="p115-badge">库内重复</span>
              <span v-else-if="group.kind === 'transfer_library'" class="p115-badge p115-badge--blue">转存-库重复</span>
            </div>
            <div class="d-flex flex-column gap-2">
              <div
                v-for="file in group.files || []"
                :key="file.path"
                class="drama-dup-file"
                :class="isSmallest(group, file) ? 'drama-dup-file--smallest' : ''"
              >
                <div class="d-flex align-center gap-2 flex-wrap">
                  <span class="p115-badge" :class="file.location === 'library' ? 'p115-badge--green' : 'p115-badge--amber'">
                    {{ file.location === 'library' ? '媒体库' : '转存' }}
                  </span>
                  <span class="text-caption p115-tabular">{{ formatBytes(file.size) }}</span>
                  <span v-if="file.resolution" class="text-caption opacity-75">{{ file.resolution }}</span>
                  <span v-if="isSmallest(group, file)" class="p115-badge p115-badge--red">最小</span>
                </div>
                <div class="p115-mono drama-path mt-1">{{ file.path }}</div>
                <div v-if="file.has_success_record" class="text-caption mt-1" style="color: var(--p115-accent-amber, #b7791f)">
                  已整理成功，源未删
                </div>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- 未识别清单 -->
      <template v-if="unrecognized.length > 0">
        <div class="drama-block-title">未识别文件</div>
        <div class="d-flex flex-column gap-2">
          <div
            v-for="item in unrecognized"
            :key="item.path"
            class="p115-dash-row-card"
          >
            <div class="d-flex align-center gap-2 flex-wrap mb-1">
              <span class="p115-badge" :class="item.location === 'library' ? 'p115-badge--green' : 'p115-badge--amber'">
                {{ item.location === 'library' ? '媒体库' : '转存' }}
              </span>
              <span class="text-caption p115-tabular">{{ formatBytes(item.size) }}</span>
              <span v-if="item.reason" class="text-caption opacity-75">{{ item.reason }}</span>
            </div>
            <div class="p115-mono drama-path">{{ item.path }}</div>
          </div>
        </div>
      </template>
    </template>
  </AppleBentoCard>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue';
import AppleBentoCard from './ui/AppleBentoCard.vue';
import { useDramaInspector } from './composables/useDramaInspector.js';
import { useSizeFormatter } from './composables/useSizeFormatter.js';

const props = defineProps({
  api: {
    type: [Object, Function],
    required: true,
  },
});

const { formatBytes } = useSizeFormatter();

const {
  statusLoading,
  statusError,
  scanning,
  progress,
  progressPct,
  lastScan,
  lastScanTimeText,
  resultLoading,
  resultError,
  result,
  scanStarting,
  scanMessage,
  scanMessageType,
  loadStatus,
  startScan,
  loadResult,
  refreshDrama,
  setOnScanFinished,
} = useDramaInspector(props.api);

const scopeLibrary = ref(true);
const scopeTransfer = ref(true);
const regionSelected = ref('all');
const statusSelected = ref('all');
const expandedDramaId = ref(null);
const refreshingDramaKey = ref(null);

const regionItems = [
  { title: '全部分类', value: 'all' },
  { title: '欧美', value: '欧美' },
  { title: '国产', value: '国产' },
  { title: '日韩', value: '日韩' },
  { title: '其他', value: '其他' },
];

const statusItems = [
  { title: '全部状态', value: 'all' },
  { title: '缺集', value: 'missing' },
  { title: '重复', value: 'duplicate' },
  { title: '正常', value: 'normal' },
  { title: '未识别', value: 'unrecognized' },
];

const scopeValue = computed(() => {
  if (scopeLibrary.value && scopeTransfer.value) return 'all';
  if (scopeLibrary.value) return 'library';
  if (scopeTransfer.value) return 'transfer';
  return '';
});

const dramas = computed(() => (result.value?.dramas || []).filter(Boolean));
const duplicates = computed(() => result.value?.duplicates || []);
const unrecognized = computed(() => result.value?.unrecognized || []);
const dramaCount = computed(() => dramas.value.length);

/** 缺集清单：每部缺集的剧一行，缺的集号 + 播出日期 */
const missingList = computed(() => {
  const list = [];
  for (const drama of dramas.value) {
    const missing = [];
    for (const season of drama.seasons || []) {
      const epByNo = new Map((season.episodes || []).map((e) => [e.episode_no, e]));
      for (const no of season.missing || []) {
        const ep = epByNo.get(no);
        missing.push({ episode_no: no, air_date: ep?.air_date || '', season_no: season.season_no });
      }
    }
    if (missing.length > 0) list.push({ drama, missing });
  }
  return list;
});

function dramaHaveTotal(drama) {
  return (drama.seasons || []).reduce((n, s) => n + (s.have || []).length, 0);
}

function dramaAiredTotal(drama) {
  return (drama.seasons || []).reduce((n, s) => n + (s.tmdb_aired_total ?? (s.episodes || []).length), 0);
}

function episodeTitle(ep) {
  const stateLabel = { have: '已有', missing: '缺集', transfer_only: '仅转存有', unaired: '未播出' }[ep.state] || ep.state;
  return `E${ep.episode_no} · ${stateLabel}${ep.air_date ? ` · 播出 ${ep.air_date}` : ''}`;
}

function toggleDrama(id) {
  expandedDramaId.value = expandedDramaId.value === id ? null : id;
}

function jumpToDrama(id) {
  expandedDramaId.value = id;
  requestAnimationFrame(() => {
    const el = document.getElementById(`drama-row-${id}`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
}

function isSmallest(group, file) {
  return group.smallest_path ? file.path === group.smallest_path : false;
}

async function reloadResult() {
  await loadResult(regionSelected.value, statusSelected.value);
}

async function reloadAll() {
  await loadStatus();
  await reloadResult();
}

async function handleRefreshDrama(drama, seasonNo) {
  const key = `${drama.tmdb_id}:${seasonNo}`;
  refreshingDramaKey.value = key;
  try {
    await refreshDrama(drama.tmdb_id, seasonNo);
    await reloadResult();
  } catch (err) {
    resultError.value = err.message || '刷新失败';
  } finally {
    refreshingDramaKey.value = null;
  }
}

onMounted(async () => {
  setOnScanFinished(async () => {
    await loadStatus();
    await reloadResult();
  });
  await loadStatus();
  // 有上次扫描结果就直接展示；没扫过也不报错，等用户点开始扫描
  await reloadResult();
});
</script>

<style scoped>
.drama-block-title {
  font-weight: 700;
  font-size: 15px;
  margin-bottom: 8px;
}

.drama-filter-select {
  min-width: 120px;
  max-width: 160px;
  flex: 1 1 auto;
}

.drama-scope-check {
  flex: 0 0 auto;
}

.drama-row-head {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  text-align: left;
}

.drama-ep-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.drama-ep {
  min-width: 44px;
  padding: 5px 6px;
  border-radius: 8px;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.drama-ep--have {
  background: rgba(52, 199, 123, 0.16);
  color: #1d7a4c;
}

.drama-ep--missing {
  background: rgba(255, 59, 48, 0.14);
  color: #c81e1e;
}

.drama-ep--transfer_only {
  background: rgba(255, 204, 0, 0.2);
  color: #8a6d00;
}

.drama-ep--unaired {
  background: rgba(128, 128, 128, 0.16);
  color: #6b7280;
}

.drama-legend {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 3px;
  margin-right: 4px;
  vertical-align: -1px;
}

.drama-legend--have {
  background: #34c77b;
}

.drama-legend--missing {
  background: #ff3b30;
}

.drama-legend--transfer_only {
  background: #ffcc00;
}

.drama-legend--unaired {
  background: #9ca3af;
}

.drama-dup-file {
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--p115-surface-muted, rgba(128, 128, 128, 0.08));
}

.drama-dup-file--smallest {
  outline: 1px solid rgba(255, 59, 48, 0.45);
}

.drama-path {
  word-break: break-all;
  overflow-wrap: anywhere;
  font-size: 12px;
  line-height: 1.5;
}
</style>
