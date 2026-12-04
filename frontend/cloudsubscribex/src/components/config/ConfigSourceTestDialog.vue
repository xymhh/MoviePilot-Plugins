<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="emit('update:modelValue', false)">
      <div class="sheet source-test-sheet" :class="{ 'source-test-sheet--results': tmdbSearched || testSubmitted }" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <v-icon icon="mdi-flask-outline" size="18" />
          <h3>{{ sourceNames[sourceTest.source] || "搜索渠道" }}测试</h3>
          <button type="button" class="btn ghost icon" title="关闭" @click="emit('update:modelValue', false)">
            <v-icon icon="mdi-close" size="18" />
          </button>
        </div>
        <form class="source-test-form" @submit.prevent="emit('search-tmdb')">
          <div class="sheet-body source-test-body">
            <div class="source-test-fields">
              <label class="source-test-field">
                <span class="source-test-field-label">媒体名称</span>
                <input
                  v-model="sourceTest.title"
                  type="text"
                  class="field"
                  maxlength="100"
                  autofocus
                  placeholder="输入媒体名称">
              </label>
              <label class="source-test-field source-test-field--season">
                <span class="source-test-field-label">电视剧季号</span>
                <span class="num-wrap">
                  <input
                    v-model="sourceTest.season"
                    type="number"
                    class="field"
                    min="1"
                    max="999">
                  <span class="unit">季</span>
                </span>
              </label>
            </div>
            <div v-if="testError" class="banner error flat source-test-error">
              <v-icon icon="mdi-alert-circle-outline" size="16" />
              <span>
                {{ testError }}
                <span v-if="testElapsed != null">（耗时 {{ formatElapsed(testElapsed) }}）</span>
              </span>
            </div>
            <div v-if="tmdbSearched && !testSubmitted" class="source-test-tmdb">
              <div class="source-test-caption">
                选择平台媒体条目后将一次读取完整媒体 ID，并立即测试
                {{ sourceNames[sourceTest.source] }}
              </div>
              <div v-if="testingSource" class="source-test-loading">
                <v-progress-circular indeterminate color="primary" size="42" width="4" />
                <div class="source-test-loading-line">正在读取 {{ sourceNames[sourceTest.source] }} 资源</div>
                <div class="source-test-loading-note">仅执行只读搜索，不会解锁、转存或处理文件</div>
              </div>
              <div v-else class="source-test-tmdb-scroll">
                <div v-if="tmdbCandidates.length" class="source-test-tmdb-list">
                  <button
                    v-for="item in tmdbCandidates"
                    :key="`${item.media_type}-${item.tmdb_id}`"
                    type="button"
                    class="source-test-tmdb-item"
                    :disabled="Boolean(testingSource)"
                    @click="emit('test-source', item)">
                    <span class="source-test-tmdb-poster">
                      <img v-if="item.poster" :src="item.poster" :alt="item.title">
                      <v-icon
                        v-else
                        :icon="item.media_type === 'movie' ? 'mdi-movie-open-outline' : 'mdi-television-classic'"
                        size="24" />
                    </span>
                    <span class="source-test-tmdb-main">
                      <span class="source-test-tmdb-title">{{ item.title }}</span>
                      <span class="source-test-tmdb-sub">{{ tmdbCandidateSubtitle(item) }}</span>
                    </span>
                    <v-progress-circular
                      v-if="selectedTmdbId === item.tmdb_id"
                      indeterminate
                      color="primary"
                      size="20"
                      width="2" />
                    <span v-else class="badge blue nodot">TMDB {{ item.tmdb_id }}</span>
                  </button>
                </div>
                <div v-else class="banner info flat">
                  <v-icon icon="mdi-information-outline" size="16" />
                  <span>平台未找到匹配媒体条目</span>
                </div>
              </div>
            </div>
            <div v-if="testSubmitted" class="source-test-result">
              <div class="source-test-summary">
                <div class="source-test-summary__line">
                  <span>
                    本次获取
                    <strong>{{ testResult.count || 0 }}</strong>
                    个搜索结果
                  </span>
                  <span>
                    当前展示
                    <strong>{{ testResult.displayed_count ?? (testResult.items || []).length }}</strong>
                    个
                  </span>
                  <span v-if="testResult.elapsed_seconds != null">
                    耗时
                    <strong>{{ formatElapsed(testResult.elapsed_seconds) }}</strong>
                  </span>
                </div>
              </div>
              <div class="source-test-notice">
                搜索测试固定最多展示
                {{ testResult.display_limit }}
                个候选，不受正式搜索候选上限配置影响
              </div>
              <!-- 3.9.10：资源类型/字幕组分段改原型 .seg（横向可滚 pill，
                计数用原型 .badge；旧 v-tabs/v-tab/v-badge 已删，筛选
                事件 update:selectedTestResourceType /
                update:selectedTestFansub 不变）。 -->
              <div
                v-if="testResourceTypes.length > 1"
                class="seg source-test-tabs source-test-resource-tabs">
                <button
                  v-for="resourceType in testResourceTypes"
                  :key="resourceType.value"
                  type="button"
                  :class="{ active: selectedTestResourceType === resourceType.value }"
                  @click="emit('update:selectedTestResourceType', resourceType.value)">
                  {{ resourceType.title }}
                  <span class="badge blue nodot">{{ resourceType.count }}</span>
                </button>
              </div>
              <div
                v-if="testFansubs.length > 1"
                class="seg source-test-tabs source-test-fansub-tabs">
                <button
                  type="button"
                  :class="{ active: selectedTestFansub === '' }"
                  @click="emit('update:selectedTestFansub', '')">
                  全部字幕组
                  <span class="badge neutral nodot">{{ testResult.items?.length || 0 }}</span>
                </button>
                <button
                  v-for="fansub in testFansubs"
                  :key="fansub.value"
                  type="button"
                  :class="{ active: selectedTestFansub === fansub.value }"
                  @click="emit('update:selectedTestFansub', fansub.value)">
                  {{ fansub.title }}
                  <span class="badge neutral nodot">{{ fansub.count }}</span>
                </button>
              </div>
              <div class="source-test-result-scroll">
                <div v-if="filteredTestItems.length" class="source-test-result-list">
                  <div
                    v-for="(item, index) in filteredTestItems"
                    :key="`${item.title}-${index}`"
                    class="source-test-result-item">
                    <div class="source-test-item-content">
                      <div class="source-test-item-title">{{ item.title }}</div>
                      <div class="source-test-item-meta">
                        <a
                          v-if="item.source_url"
                          class="badge blue nodot"
                          :href="item.source_url"
                          target="_blank"
                          rel="noopener noreferrer"
                          title="打开来源资源页">
                          {{ item.source_name || testResult.source_name || "未知来源" }}
                          <v-icon icon="mdi-open-in-new" size="12" />
                        </a>
                        <span v-else class="badge blue nodot">
                          {{ item.source_name || testResult.source_name || "未知来源" }}
                        </span>
                        <span class="badge neutral nodot">
                          {{ item.resource_type_name || item.resource_type || "未知类型" }}
                        </span>
                        <span
                          v-if="item.fansub"
                          class="badge pink nodot">
                          {{ item.fansub }}
                        </span>
                        <span
                          v-if="testItemStatus(item)"
                          :class="['badge', 'nodot', testItemStatus(item).color === 'success' ? 'green' : testItemStatus(item).color === 'warning' ? 'amber' : testItemStatus(item).color === 'error' ? 'red' : 'blue']">
                          {{ testItemStatus(item).label }}
                        </span>
                        <span class="source-test-item-size">
                          {{ item.size || "大小未知" }}
                        </span>
                        <span
                          v-for="tag in item.tags || []"
                          :key="`${item.title}-${tag}`"
                          class="badge neutral nodot">
                          {{ tag }}
                        </span>
                        <div class="source-test-item-actions">
                          <button
                            v-if="canPreviewResource(item)"
                            type="button"
                            class="mini-btn"
                            title="预览资源内容"
                            :disabled="Boolean(previewingUrl)"
                            @click="emit('preview-resource', item)">
                            <v-icon icon="mdi-eye-outline" size="13" />
                          </button>
                          <button
                            v-if="item.url"
                            type="button"
                            class="mini-btn"
                            title="复制资源链接"
                            @click="emit('copy-text', item.url, '资源链接')">
                            <v-icon icon="mdi-content-copy" size="13" />
                          </button>
                          <button
                            v-if="item.need_unlock"
                            type="button"
                            class="mini-btn"
                            :title="Number(item.unlock_points || 0) > 0 ? `确认消耗 ${Number(item.unlock_points || 0)} 积分解锁` : '获取免费资源链接'"
                            @click="emit('confirm-unlock', item)">
                            <v-icon icon="mdi-lock-open-outline" size="13" />
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
                <div v-else class="banner info flat">
                  <v-icon icon="mdi-information-outline" size="16" />
                  <span>当前渠道未找到候选资源</span>
                </div>
              </div>
            </div>
          </div>
          <div class="sheet-foot source-test-actions">
            <span class="spacer" />
            <button
              type="submit"
              class="btn primary"
              :disabled="Boolean(testingSource) || searchingTmdb || !String(sourceTest.title || '').trim()">
              {{ searchingTmdb ? "搜索中…" : "搜索资源" }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { formatElapsed, tmdbCandidateSubtitle, testItemStatus, canPreviewResource, previewResourceKey } from "../../utils/sourceTestHelpers.js"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"
const { themeMode } = useCsxHostTheme()

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  sourceTest: { type: Object, default: () => ({}) },
  sourceNames: { type: Object, default: () => ({}) },
  searchingTmdb: { type: Boolean, default: false },
  tmdbSearched: { type: Boolean, default: false },
  tmdbCandidates: { type: Array, default: () => [] },
  selectedTmdbId: { type: Number, default: 0 },
  testingSource: { type: String, default: "" },
  testResult: { type: Object, default: () => ({}) },
  testSubmitted: { type: Boolean, default: false },
  testError: { type: String, default: "" },
  testElapsed: { type: [Number, String], default: null },
  testResourceTypes: { type: Array, default: () => [] },
  testFansubs: { type: Array, default: () => [] },
  selectedTestResourceType: { type: String, default: "" },
  selectedTestFansub: { type: String, default: "" },
  filteredTestItems: { type: Array, default: () => [] },
  previewingUrl: { type: String, default: "" },
})
const emit = defineEmits(["update:modelValue", "search-tmdb", "test-source", "update:selectedTestResourceType", "update:selectedTestFansub", "preview-resource", "copy-text", "confirm-unlock"])
</script>

<style scoped>
/* 3.9.10：搜索测试弹窗改原型自研弹层（Teleport + .overlay/.sheet，
   v-dialog/v-card/v-form/v-tabs/v-badge 外壳已删；旧 max-width="640"
   的等宽在 .source-test-sheet 里保留）。输入 .field、徽章 .badge、
   按钮 .btn；资源类型/字幕组分段改原型 .seg + .badge。
   Vuetify 间距/文字工具类（mt-3/mt-1/mb-2/mb-3/text-caption/
   text-body-2/text-medium-emphasis）已清，改本地类。 */
.source-test-sheet {
  width: min(640px, 100%);
  max-height: min(600px, calc(100dvh - 48px));
}

.source-test-sheet--results {
  height: min(600px, calc(100dvh - 48px));
}

.source-test-form {
  min-height: 0;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.source-test-body {
  min-height: 0;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.source-test-actions {
  flex: 0 0 auto;
}

.source-test-actions .spacer {
  flex: 1;
}

.source-test-fields {
  flex: 0 0 auto;
  display: flex;
  gap: 12px;
}

.source-test-field {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.source-test-field--season {
  flex: 0 0 150px;
}

.source-test-field-label {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text2);
}

.source-test-error {
  flex: 0 0 auto;
  margin-top: 12px;
}

.source-test-tmdb {
  min-height: 0;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  margin-top: 12px;
}

.source-test-tmdb-scroll {
  min-height: 0;
  flex: 1 1 auto;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.source-test-loading {
  min-height: 220px;
  flex: 1 1 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  text-align: center;
}

.source-test-tmdb-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.source-test-tmdb-item {
  appearance: none;
  font: inherit;
  text-align: left;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--hair);
  border-radius: 12px;
  background: var(--card);
  color: var(--text);
}

.source-test-tmdb-item:hover {
  border-color: rgba(46, 184, 240, 0.5);
}

.source-test-tmdb-item:disabled {
  opacity: 0.55;
  cursor: default;
}

.source-test-tmdb-poster {
  width: 48px;
  height: 48px;
  border-radius: 9px;
  flex: none;
  background: var(--inset);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text3);
  overflow: hidden;
}

.source-test-tmdb-poster img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.source-test-tmdb-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.source-test-tmdb-title {
  font-size: 0.85rem;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-test-tmdb-sub {
  font-size: 0.76rem;
  color: var(--text2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-test-result {
  min-height: 0;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  margin-top: 8px;
}

.source-test-summary {
  flex: 0 0 auto;
  padding: 10px 12px;
  margin-bottom: 8px;
  border-left: 3px solid var(--blue-strong);
  background: rgba(46, 184, 240, 0.07);
}

.source-test-summary__line {
  display: flex;
  align-items: baseline;
  flex-wrap: nowrap;
  gap: 14px;
  overflow-x: auto;
  white-space: nowrap;
  color: var(--text);
  font-size: 0.8125rem;
  line-height: 1.45;
  scrollbar-width: none;
}

.source-test-summary__line::-webkit-scrollbar {
  display: none;
}

.source-test-summary__line strong {
  color: var(--ink-blue);
  font-size: 0.9375rem;
}

.source-test-notice {
  font-size: 0.81rem;
  line-height: 1.4;
  margin-bottom: 12px;
  color: var(--text2);
}

.source-test-caption {
  font-size: 0.8rem;
  color: var(--text2);
  margin-bottom: 8px;
}

.source-test-loading-line {
  font-size: 0.85rem;
  margin-top: 12px;
}

.source-test-loading-note {
  font-size: 0.8rem;
  color: var(--text2);
  margin-top: 4px;
}

.source-test-item-size {
  color: var(--text2);
}

/* 资源类型/字幕组分段（原型 .seg pill 横滚；计数徽章贴在按钮内）。 */
.source-test-tabs {
  flex: 0 0 auto;
  margin: 0 0 8px;
  max-width: 100%;
}

.source-test-tabs button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.source-test-fansub-tabs {
  margin-top: 4px;
}

.source-test-result-scroll {
  min-height: 0;
  flex: 1 1 auto;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.source-test-result-list {
  padding: 0;
}

.source-test-result-item {
  padding-top: 6px;
  padding-bottom: 6px;
  border-top: 1px solid var(--hair2);
}

.source-test-result-item:first-child {
  border-top: none;
}

.source-test-item-content {
  width: 100%;
  min-width: 0;
  position: relative;
  padding-right: 82px;
}

.source-test-item-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  line-height: 1.45;
}

.source-test-item-meta {
  display: flex;
  min-width: 0;
  align-items: center;
  flex-wrap: nowrap;
  gap: 6px;
  overflow: hidden;
  padding-top: 4px;
  padding-bottom: 2px;
  line-height: 1.4;
}

.source-test-item-meta > .badge,
.source-test-item-meta > span {
  flex: 0 0 auto;
}

.source-test-item-meta a.badge {
  text-decoration: none;
}

.source-test-item-actions {
  position: absolute;
  top: 22px;
  right: 0;
  display: flex;
  align-items: center;
  gap: 2px;
}
</style>
