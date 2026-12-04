<template>
  <div class="multi-select-dialog-field">
    <!-- 表单外层触发器：原生 .field 按钮，单行展示已选 .chip，超出用 +N 聚合 -->
    <button
      type="button"
      class="field multi-select-trigger"
      :class="{ 'has-selected': selectedList.length > 0 }"
      :disabled="disabled"
      @click="openDialog">
      <span class="trigger-chips-wrapper">
        <template v-if="selectedList.length > 0">
          <span
            v-for="item in visibleChips"
            :key="String(item.value)"
            class="chip on trigger-chip">
            {{ item.title }}
          </span>
          <span v-if="remainingCount > 0" class="badge neutral nodot remaining-chip">
            +{{ remainingCount }}
          </span>
        </template>
        <span v-else class="trigger-placeholder">{{ field.placeholder || '点击选择...' }}</span>
      </span>
      <span class="trigger-append-actions">
        <span
          v-if="selectedList.length > 0 && !disabled"
          class="echo-clear-trigger"
          title="清空已选项"
          @click.stop="clearSelection">
          <v-icon icon="mdi-close" size="13" />
        </span>
        <span v-if="selectedList.length > 0" class="badge blue nodot echo-count-pill">
          {{ selectedList.length }} 项
        </span>
        <v-icon
          icon="mdi-chevron-down"
          size="16"
          class="echo-chevron-icon"
          :class="{ 'echo-chevron-icon--open': dialogVisible }" />
      </span>
    </button>

    <!-- 弹窗多选选择器（3.9.10：原型自研弹层 Teleport + .overlay/.sheet，
      v-dialog/v-card 外壳已删；旧 max-width="620" 的等宽在 sheet 上保留） -->
    <Teleport to="body">
      <div
        v-if="dialogVisible"
        class="overlay csx-scope"
        :data-csx-theme="themeMode"
        @click.self="dialogVisible = false">
        <div class="sheet multi-select-sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <v-icon :icon="field.icon || 'mdi-checkbox-multiple-marked-outline'" size="18" />
          <h3>{{ field.label }}</h3>
          <span class="sheet-sub">{{ field.hint || (field.allowCustom ? "支持勾选与回车自定义添加" : "支持多选，点击卡片直接勾选或取消") }}</span>
          <span class="badge blue nodot dialog-count-badge">
            已选择 {{ tempSelection.length }} / {{ normalizedItems.length }} 项
          </span>
          <button type="button" class="btn ghost icon" title="关闭" @click="dialogVisible = false">
            <v-icon icon="mdi-close" size="18" />
          </button>
        </div>

        <!-- 工具栏：搜索、自定义输入与批量操作（已移除冗余的顶栏生效标签，界面清爽直接） -->
        <div class="dialog-toolbar">
          <div v-if="showSearch" class="search-box-wrapper">
            <input
              v-model="searchKeyword"
              type="text"
              class="field"
              :placeholder="searchPlaceholder"
              @keydown.enter.prevent="addCustomItem">
            <button
              v-if="canAddCustom"
              type="button"
              class="btn tonal sm"
              title="回车或点击添加为新项并自动勾选"
              @click.stop="addCustomItem">
              添加
            </button>
          </div>
          <div v-else class="dialog-toolbar-count">
            共 {{ normalizedItems.length }} 项可选
          </div>

          <div class="toolbar-actions">
            <button
              v-if="field.dynamicOptions?.refreshable"
              type="button"
              class="mini-btn"
              :disabled="Boolean(field.loading)"
              title="刷新选项列表"
              @click="refreshOptions">
              <v-icon icon="mdi-refresh" size="13" />
            </button>
            <button type="button" class="btn subtle sm action-btn" @click="selectAll">
              <v-icon icon="mdi-check-all" size="13" /> 全选
            </button>
            <button type="button" class="btn subtle sm action-btn" @click="invertSelection">
              <v-icon icon="mdi-swap-horizontal" size="13" /> 反选
            </button>
            <button type="button" class="btn subtle sm action-btn action-btn--clear" @click="clearTemp">
              <v-icon icon="mdi-trash-can-outline" size="13" /> 清空
            </button>
          </div>
        </div>

        <!-- 选项列表主体（双列卡片网格布局，消除右侧空洞感） -->
        <div class="sheet-body multi-select-body">
          <div v-if="field.loading" class="multi-select-empty">
            <v-progress-circular indeterminate color="primary" size="32" width="3" />
            <div>正在加载选项</div>
          </div>
          <div v-else-if="filteredItems.length === 0" class="multi-select-empty">
            <v-icon :icon="field.loadError ? 'mdi-alert-circle-outline' : 'mdi-file-search-outline'" size="36" />
            <div>
              {{ field.loadError || (field.allowCustom && searchKeyword ? `无匹配项，可按回车添加 "${formattedCustomInput}"` : "没有可选项") }}
            </div>
            <button
              v-if="canAddCustom"
              type="button"
              class="btn tonal sm"
              @click="addCustomItem">
              添加 "{{ formattedCustomInput }}" 并勾选
            </button>
          </div>

          <!-- 双列自适应网格 -->
          <div v-else class="options-grid-container">
            <div
              v-for="item in filteredItems"
              :key="String(item.value)"
              class="option-card"
              :class="{ 'is-selected': isTempSelected(item.value) }"
              @click="toggleItem(item.value)">
              <v-icon
                :icon="isTempSelected(item.value) ? 'mdi-checkbox-marked' : 'mdi-checkbox-blank-outline'"
                size="20"
                class="option-checkbox"
                :class="{ 'is-selected': isTempSelected(item.value) }" />

              <div class="option-info">
                <div class="option-title-row">
                  <div
                    class="option-title"
                    :class="{ 'is-selected': isTempSelected(item.value) }">
                    {{ item.title }}
                  </div>
                  <span v-if="item.isCustom" class="badge pink nodot custom-tag">
                    自定义
                  </span>
                </div>
                <div v-if="item.hint" class="option-hint">
                  {{ item.hint }}
                </div>
              </div>

              <!-- 自定义添加项支持从候选池彻底删除 -->
              <button
                v-if="item.isCustom"
                type="button"
                class="mini-btn custom-del-btn"
                title="删除此自定义项"
                @click.stop="removeCustomItem(item.value)">
                <v-icon icon="mdi-trash-can-outline" size="13" />
              </button>
            </div>
          </div>
        </div>

        <!-- 底部操作栏 -->
        <div class="sheet-foot">
          <div class="sheet-foot-note">
            已勾选 <strong>{{ tempSelection.length }}</strong> 项
          </div>
          <span class="spacer" />
          <button type="button" class="btn ghost" @click="dialogVisible = false">
            取消
          </button>
          <button type="button" class="btn primary" @click="applySelection">
            确定
          </button>
        </div>
      </div>
    </div>
  </Teleport>
  </div>
</template>

<script setup>
import {computed, ref} from "vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { themeMode } = useCsxHostTheme();

const props = defineProps({
  modelValue: {
    type: [Array, String],
    default: () => [],
  },
  field: {
    type: Object,
    default: () => ({}),
  },
  disabled: {
    type: Boolean,
    default: false,
  },
  // 3.7.5：扁平列表行内使用时不画触发框的 label/hint（行标题就是
  // label），弹窗标题仍用 field.label。
  hideLabel: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(["update:modelValue", "load-options", "refresh-options"]);

const dialogVisible = ref(false);
const searchKeyword = ref("");
const tempSelection = ref([]);
const customItems = ref([]);

// 规范化配置自带的候选项目为标准格式 [{ title, value, hint, isCustom: false }]
const baseItems = computed(() => {
  const items = props.field?.items || [];
  if (!Array.isArray(items)) return [];

  return items.map((item) => {
    if (typeof item === "string" || typeof item === "number") {
      return {title: String(item), value: item, hint: "", isCustom: false};
    }
    if (item && typeof item === "object") {
      const title = item.title ?? item.label ?? item.name ?? String(item.value ?? "");
      const value = item.value ?? item.title ?? item.label ?? "";
      const hint = item.hint ?? item.subtitle ?? item.desc ?? "";
      return {title, value, hint, isCustom: false};
    }
    return {title: String(item), value: item, hint: "", isCustom: false};
  });
});

// 合并配置候选项与用户添加的自定义项
const normalizedItems = computed(() => {
  const combined = [...baseItems.value];
  const seen = new Set(combined.map((i) => String(i.value).toLowerCase()));
  for (const item of customItems.value) {
    const key = String(item.value).toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      combined.push(item);
    }
  }
  return combined;
});

// 已选项目的对象列表
const selectedList = computed(() => {
  const current = Array.isArray(props.modelValue)
    ? props.modelValue
    : (props.modelValue ? [props.modelValue] : []);
  const map = new Map(normalizedItems.value.map((i) => [String(i.value).toLowerCase(), i]));
  return current.map((val) => {
    const s = String(val).toLowerCase();
    return map.get(s) || {title: String(val), value: val, isCustom: true};
  });
});

// 触发器中自适应单行紧凑展示（默认最多 8 个），充分利用宽屏横向空间
const maxVisible = computed(() => Number(props.field?.maxChips) || 8);
const visibleChips = computed(() => selectedList.value.slice(0, maxVisible.value));
const remainingCount = computed(() => Math.max(0, selectedList.value.length - maxVisible.value));

// 是否展示搜索/自定义输入栏
const showSearch = computed(() => {
  return (
    Boolean(props.field?.allowCustom) ||
    normalizedItems.value.length > 8 ||
    Boolean(props.field?.searchable)
  );
});

// 搜索栏 Placeholder
const searchPlaceholder = computed(() => {
  if (props.field?.customPlaceholder) return props.field.customPlaceholder;
  if (props.field?.allowCustom) {
    return props.field.isExtension
      ? "过滤选项或输入扩展名(如 .ts)回车添加..."
      : "过滤选项或输入回车直接添加自定义...";
  }
  return "快速过滤选项...";
});

// 格式化用户输入的自定义值（若是扩展名自动规范为以点开头的全小写）
function formatCustomValue(raw) {
  let val = String(raw || "").trim();
  if (props.field?.isExtension) {
    if (!val.startsWith(".")) {
      val = "." + val;
    }
    val = val.toLowerCase();
  }
  return val;
}

const formattedCustomInput = computed(() => formatCustomValue(searchKeyword.value));

// 是否可触发自定义添加
const canAddCustom = computed(() => {
  if (!props.field?.allowCustom) return false;
  const val = formattedCustomInput.value;
  if (!val || (props.field?.isExtension && val === ".")) return false;
  return true;
});

// 过滤后的候选项目
const filteredItems = computed(() => {
  const kw = String(searchKeyword.value || "").trim().toLowerCase();
  if (!kw) return normalizedItems.value;
  return normalizedItems.value.filter((item) => {
    return (
      String(item.title || "").toLowerCase().includes(kw) ||
      String(item.value || "").toLowerCase().includes(kw) ||
      String(item.hint || "").toLowerCase().includes(kw)
    );
  });
});

function openDialog() {
  if (props.disabled) return;
  const current = Array.isArray(props.modelValue)
    ? props.modelValue
    : (props.modelValue ? [props.modelValue] : []);
  tempSelection.value = [...current];
  searchKeyword.value = "";

  // 自动从当前已选值中识别不在配置 baseItems 里的自定义项，补入 customItems 中以正常显示
  if (props.field?.allowCustom) {
    const baseSet = new Set(baseItems.value.map((i) => String(i.value).toLowerCase()));
    for (const val of current) {
      const sVal = String(val).trim();
      if (sVal && !baseSet.has(sVal.toLowerCase())) {
        if (!customItems.value.some((c) => String(c.value).toLowerCase() === sVal.toLowerCase())) {
          customItems.value.push({
            title: sVal,
            value: sVal,
            hint: "自定义扩展名",
            isCustom: true,
          });
        }
      }
    }
  }

  dialogVisible.value = true;
  if (props.field?.dynamicOptions) {
    emit("load-options", props.field.dynamicOptions);
  }
}

function refreshOptions() {
  if (props.field?.dynamicOptions) {
    emit("refresh-options", props.field.dynamicOptions);
  }
}

function isTempSelected(val) {
  const target = String(val).toLowerCase();
  return tempSelection.value.some((v) => String(v).toLowerCase() === target);
}

function toggleItem(val) {
  const target = String(val).toLowerCase();
  const index = tempSelection.value.findIndex((v) => String(v).toLowerCase() === target);
  if (index !== -1) {
    tempSelection.value.splice(index, 1);
  } else {
    tempSelection.value.push(val);
  }
}

function removeTempItem(val) {
  const target = String(val).toLowerCase();
  const index = tempSelection.value.findIndex((v) => String(v).toLowerCase() === target);
  if (index !== -1) {
    tempSelection.value.splice(index, 1);
  }
}

function addCustomItem() {
  if (!canAddCustom.value) return;
  const val = formattedCustomInput.value;

  const existsInBase = baseItems.value.some((i) => String(i.value).toLowerCase() === val.toLowerCase());
  const existsInCustom = customItems.value.some((i) => String(i.value).toLowerCase() === val.toLowerCase());

  if (!existsInBase && !existsInCustom) {
    customItems.value.push({
      title: val,
      value: val,
      hint: "自定义扩展名",
      isCustom: true,
    });
  }

  if (!tempSelection.value.some((v) => String(v).toLowerCase() === val.toLowerCase())) {
    tempSelection.value.push(val);
  }

  searchKeyword.value = "";
}

function removeCustomItem(val) {
  const target = String(val).toLowerCase();
  const cIndex = customItems.value.findIndex((i) => String(i.value).toLowerCase() === target);
  if (cIndex !== -1) {
    customItems.value.splice(cIndex, 1);
  }
  removeTempItem(val);
}

function selectAll() {
  const allValues = filteredItems.value.map((i) => i.value);
  const currentSet = new Set(tempSelection.value.map((v) => String(v).toLowerCase()));
  for (const val of allValues) {
    currentSet.add(String(val).toLowerCase());
  }
  tempSelection.value = normalizedItems.value
    .filter((i) => currentSet.has(String(i.value).toLowerCase()))
    .map((i) => i.value);
}

function invertSelection() {
  const visibleValues = new Set(filteredItems.value.map((i) => String(i.value).toLowerCase()));
  const currentSet = new Set(tempSelection.value.map((v) => String(v).toLowerCase()));
  const newSet = new Set();

  for (const v of tempSelection.value) {
    if (!visibleValues.has(String(v).toLowerCase())) {
      newSet.add(String(v).toLowerCase());
    }
  }
  for (const i of filteredItems.value) {
    const key = String(i.value).toLowerCase();
    if (!currentSet.has(key)) {
      newSet.add(key);
    }
  }

  tempSelection.value = normalizedItems.value
    .filter((i) => newSet.has(String(i.value).toLowerCase()))
    .map((i) => i.value);
}

function clearTemp() {
  tempSelection.value = [];
}

function applySelection() {
  emit("update:modelValue", [...tempSelection.value]);
  dialogVisible.value = false;
}

function clearSelection() {
  if (props.disabled) return;
  emit("update:modelValue", []);
}
</script>

<style scoped>
/* 3.9.10：多选弹窗改原型自研弹层（Teleport + .overlay/.sheet；
   v-dialog/v-card 外壳已删，旧 max-width="620" 的等宽在
   .multi-select-sheet 里保留）。触发器 .field、已选 .chip、徽章
   .badge、按钮 .btn/.mini-btn。选项双列网格与全选/反选/清空、
   自定义添加与临时勾选逻辑全部保留。 */
.multi-select-sheet {
  width: min(620px, 100%);
}
.multi-select-dialog-field {
  width: 100%;
}

.multi-select-trigger {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-height: 36px;
  padding: 4px 8px;
  cursor: pointer;
  text-align: left;
}

.multi-select-trigger:disabled {
  opacity: 0.6;
  cursor: default;
}

.trigger-chips-wrapper {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  overflow: hidden;
  white-space: nowrap;
  gap: 6px;
  flex: 1 1 auto;
  min-width: 0;
}

.trigger-chip {
  max-width: 240px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex-shrink: 0;
}

.trigger-placeholder {
  color: var(--text3);
  font-size: 0.84rem;
}

.remaining-chip {
  flex-shrink: 0;
}

.trigger-append-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.echo-clear-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: none;
  background: transparent;
  color: var(--text3);
  cursor: pointer;
  padding: 0;
}

.echo-clear-trigger:hover {
  color: var(--red);
  background: rgba(255, 107, 107, 0.12);
}

.echo-count-pill {
  white-space: nowrap;
}

.echo-chevron-icon {
  color: var(--text3);
  transition: transform 0.22s ease, color 0.2s ease;
}

.echo-chevron-icon--open {
  transform: rotate(180deg);
  color: var(--ink-blue);
}

.dialog-count-badge {
  flex-shrink: 0;
}

.sheet-sub {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.76rem;
  color: var(--text2);
}

.dialog-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 16px 8px;
  flex: 0 0 auto;
}

.search-box-wrapper {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.search-box-wrapper .field {
  flex: 1 1 auto;
  min-width: 0;
}

.dialog-toolbar-count {
  font-size: 0.8rem;
  color: var(--text2);
}

.toolbar-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.action-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.action-btn--clear {
  color: var(--red);
}

.multi-select-body {
  padding-top: 4px;
  padding-bottom: 8px;
}

.multi-select-empty {
  text-align: center;
  padding: 32px 0;
  color: var(--text2);
  font-size: 0.8rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.options-grid-container {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 8px;
  max-height: 380px;
  overflow-y: auto;
  padding: 4px 2px 8px;
}

@media (max-width: 520px) {
  .options-grid-container {
    grid-template-columns: 1fr;
  }
}

.option-card {
  display: flex;
  align-items: center;
  padding: 8px 12px;
  border-radius: 12px;
  cursor: pointer;
  border: 1px solid var(--hair);
  background: var(--card);
  min-height: 42px;
  box-sizing: border-box;
  user-select: none;
}

.option-card:hover {
  border-color: rgba(46, 184, 240, 0.45);
  background: rgba(46, 184, 240, 0.03);
}

.option-card.is-selected {
  border-color: rgba(46, 184, 240, 0.75);
  background: rgba(46, 184, 240, 0.07);
}

.option-checkbox {
  margin-right: 8px;
  flex-shrink: 0;
  color: var(--text3);
}

.option-checkbox.is-selected {
  color: var(--ink-blue);
}

.option-info {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
}

.option-title-row {
  display: flex;
  align-items: center;
  gap: 4px;
}

.option-title {
  font-size: 0.85rem;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.option-title.is-selected {
  color: var(--ink-blue);
  font-weight: 700;
}

.option-hint {
  font-size: 0.76rem;
  color: var(--text2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.custom-tag {
  flex-shrink: 0;
}

.custom-del-btn {
  margin-left: 4px;
  flex-shrink: 0;
  opacity: 0.6;
}

.custom-del-btn:hover {
  opacity: 1;
}

.sheet-foot-note {
  font-size: 0.8rem;
  color: var(--text2);
}

.sheet-foot-note strong {
  color: var(--ink-blue);
}

.sheet-foot .spacer {
  flex: 1;
}
</style>
