<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="emit('update:modelValue', false)">
      <div class="sheet source-preview-sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <v-icon icon="mdi-folder-open-outline" size="18" />
          <h3>资源内容预览</h3>
          <span class="source-preview-head-sub" :title="previewMeta.display_name || previewMeta.share_url">
            {{ previewMeta.display_name || previewMeta.share_url || "文件树解析" }}
          </span>
          <button
            v-if="previewMeta.share_url"
            type="button"
            class="mini-btn"
            title="复制网盘链接"
            @click="emit('copy-text', previewMeta.share_url, '网盘链接')">
            <v-icon icon="mdi-content-copy" size="13" />
          </button>
          <button type="button" class="btn ghost icon" title="关闭" @click="emit('update:modelValue', false)">
            <v-icon icon="mdi-close" size="18" />
          </button>
        </div>
        <div class="sheet-body source-preview-body">
          <div
            v-if="
              previewMeta.display_name ||
              previewMeta.info_hash ||
              previewMeta.size ||
              previewMeta.provider_name ||
              previewMeta.share_url
            "
            class="source-preview-meta">
            <span v-if="previewMeta.provider_name">
              网盘
              <strong>{{ previewMeta.provider_name }}</strong>
            </span>
            <span v-if="previewMeta.resource_type_name">
              类型
              <strong>{{ previewMeta.resource_type_name }}</strong>
            </span>
            <span v-if="previewMeta.size">
              总大小
              <strong>{{ formatPreviewSize(previewMeta.size) }}</strong>
            </span>
            <span>
              当前层
              <strong class="text-primary">{{ previewItems.length }}</strong>
              项
            </span>
          </div>
          <div v-if="previewBreadcrumbs.length > 1" class="crumbs source-preview-breadcrumbs">
            <template v-for="(breadcrumb, index) in previewBreadcrumbs" :key="`${breadcrumb.id}-${index}`">
              <span v-if="index" class="sep">/</span>
              <button
                type="button"
                :disabled="previewLoading || index === previewBreadcrumbs.length - 1"
                @click="emit('open-breadcrumb', index)">
                {{ breadcrumb.name }}
              </button>
            </template>
          </div>
          <div v-if="previewLoading" class="source-preview-loading">
            <v-progress-circular indeterminate color="primary" size="44" width="4" />
          </div>
          <div v-if="previewError" class="banner error flat">
            <v-icon icon="mdi-alert-circle-outline" size="16" />
            <span>{{ previewError }}</span>
          </div>
          <div v-else-if="!previewLoading && previewItems.length" class="source-preview-list-scroll">
            <div class="finder">
              <button
                v-for="(file, index) in previewItems"
                :key="`${file.name}-${index}`"
                type="button"
                class="frow source-preview-file"
                :disabled="!file.can_enter"
                :title="file.name"
                @click="file.can_enter && emit('open-folder', file)">
                <v-icon :icon="previewFileIcon(file)" size="17" />
                <span class="source-preview-file-name">
                  <span v-if="file.is_dir" class="source-preview-file-stem">{{ file.name }}</span>
                  <template v-else>
                    <span class="source-preview-file-stem">{{ previewFileStem(file.name) }}</span>
                    <span class="source-preview-file-extension">{{ previewFileExtension(file.name) }}</span>
                  </template>
                </span>
                <span
                  v-if="formatPreviewSize(file.size)"
                  class="source-preview-file-size">
                  {{ formatPreviewSize(file.size) }}
                </span>
                <v-icon v-if="file.can_enter" icon="mdi-chevron-right" size="14" />
              </button>
            </div>
          </div>
          <div v-else-if="!previewLoading && !previewError" class="banner info flat">
            <v-icon icon="mdi-information-outline" size="16" />
            <span>当前目录为空</span>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"
const { themeMode } = useCsxHostTheme()
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  previewMeta: { type: Object, default: () => ({}) },
  previewItems: { type: Array, default: () => [] },
  previewBreadcrumbs: { type: Array, default: () => [] },
  previewLoading: { type: Boolean, default: false },
  previewError: { type: String, default: "" },
})
const emit = defineEmits(["update:modelValue", "copy-text", "open-folder", "open-breadcrumb"])

// 以下四个纯函数原在 Config.vue，只供本弹窗模板使用，随弹窗一起搬过来。
function formatPreviewSize(value) {
  const size = Number(value || 0)
  if (!Number.isFinite(size) || size <= 0) return ""
  const units = ["B", "KB", "MB", "GB", "TB"]
  const index = Math.min(Math.floor(Math.log(size) / Math.log(1024)), units.length - 1)
  return `${(size / 1024 ** index).toFixed(index ? 1 : 0)} ${units[index]}`
}

function previewFileIcon(file) {
  if (file?.is_dir) return "mdi-folder-outline"
  const name = String(file?.name || "").toLowerCase()
  if (/\.(mkv|mp4|avi|ts|m2ts|mov|wmv|webm)$/.test(name)) return "mdi-filmstrip"
  if (/\.(srt|ass|ssa|sup|vtt)$/.test(name)) return "mdi-subtitles-outline"
  if (/\.(zip|rar|7z|tar|gz)$/.test(name)) return "mdi-archive-outline"
  return "mdi-file-outline"
}

function previewFileExtension(value) {
  const name = String(value || "未命名文件")
  const extensionMatch = name.match(/(\.[^./\\\s]{1,12})$/)
  return extensionMatch ? extensionMatch[1] : ""
}

function previewFileStem(value) {
  const name = String(value || "未命名文件")
  const extension = previewFileExtension(name)
  const slash = Math.max(name.lastIndexOf("/"), name.lastIndexOf("\\"))
  const basename = slash >= 0 ? name.slice(slash + 1) : name
  return extension ? basename.slice(0, -extension.length) : basename
}
</script>

<style scoped>
/* 3.9.10：资源预览弹窗改原型自研弹层（Teleport + .overlay/.sheet，
   v-dialog/v-card 外壳已删；旧 max-width="760" 的等宽在
   .source-preview-sheet 里保留）。文件列表与面包屑用原型
   .finder/.frow/.crumbs；Vuetify 间距工具类 mb-3 已清，改本地边距。 */
.source-preview-sheet {
  width: min(760px, 100%);
  max-height: min(78vh, 720px);
}

.source-preview-head-sub {
  flex: 1;
  min-width: 0;
  font-size: 0.76rem;
  color: var(--text2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.source-preview-body {
  display: flex;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
}

.source-preview-loading {
  min-height: 120px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.source-preview-list-scroll {
  min-height: 0;
  max-height: min(58vh, 520px);
  overflow-y: auto;
}

.source-preview-meta {
  display: flex;
  gap: 8px 18px;
  padding: 9px 12px;
  border: 1px solid var(--hair);
  border-radius: 6px;
  background: var(--inset);
  overflow-wrap: anywhere;
  line-height: 1.55;
  font-size: 0.76rem;
  color: var(--text2);
  margin-bottom: 12px;
}

.source-preview-meta > span {
  margin-right: 0;
  white-space: nowrap;
}

.source-preview-meta strong {
  color: var(--text);
}

.source-preview-breadcrumbs {
  min-height: 32px;
  padding-bottom: 6px;
  margin-bottom: 12px;
}

.source-preview-file {
  font-size: 0.86rem;
}

.source-preview-file:disabled {
  cursor: default;
}

.source-preview-file-name {
  display: flex;
  flex-direction: row;
  justify-content: flex-start;
  min-width: 0;
  flex: 1;
  overflow: hidden;
  direction: ltr;
  text-align: left;
  white-space: nowrap;
}

.source-preview-file-stem {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  direction: ltr;
  text-align: left;
}

.source-preview-file-extension {
  flex: 0 0 auto;
}

.source-preview-file-size {
  width: 76px;
  flex: 0 0 76px;
  text-align: right;
  white-space: nowrap;
  font-size: 0.76rem;
  color: var(--text2);
}
</style>
