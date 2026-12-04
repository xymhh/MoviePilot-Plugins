<template>
  <div class="region-media-map-field">
    <div
      class="priority-echo-trigger"
      :class="{ 'priority-echo-trigger--active': dialogVisible }"
      role="button"
      tabindex="0"
      :aria-label="field.label"
      @click="dialogVisible = true"
      @keydown.enter.space="dialogVisible = true">
      <!-- 顶部轻量浮动 Label -->
      <span class="echo-legend-label">{{ field.label }}</span>

      <!-- 回显主体展示区 -->
      <div class="echo-content-wrap">
        <!-- 列表模式回显（优先级芯片胶囊 + 顺序箭头） -->
        <template v-if="isListMode">
          <div v-if="rulesList.length" class="echo-chips-row">
            <template
              v-for="(item, index) in displayRules"
              :key="item.value || item.title">
              <div class="echo-pill-chip">
                <span class="echo-pill-rank" :class="rankClass(index)">#{{ index + 1 }}</span>
                <span class="echo-pill-title">{{ item.title }}</span>
              </div>
              <v-icon
                v-if="index < displayRules.length - 1 || remainRulesCount > 0"
                icon="mdi-chevron-right"
                size="14"
                class="echo-flow-arrow" />
            </template>
            <span v-if="remainRulesCount > 0" class="echo-remain-pill">
              +{{ remainRulesCount }}
            </span>
          </div>
          <div v-else class="echo-placeholder">
            <v-icon icon="mdi-tune-variant" size="14" class="echo-placeholder-icon" />
            <span>留空表示不限制优先级（默认）</span>
          </div>
        </template>

        <!-- 字典平台映射模式回显 -->
        <template v-else>
          <div v-if="selectedRegions.length" class="echo-chips-row">
            <div
              v-for="region in selectedRegions.slice(0, 4)"
              :key="region"
              class="echo-pill-chip echo-platform-chip">
              <span class="echo-pill-title">{{ regionLabel(region) }}</span>
              <span class="echo-platform-count">{{ values(region).length }}类</span>
            </div>
            <span v-if="selectedRegions.length > 4" class="echo-remain-pill">
              +{{ selectedRegions.length - 4 }}
            </span>
          </div>
          <div v-else class="echo-placeholder">
            <v-icon icon="mdi-view-grid-plus-outline" size="14" class="echo-placeholder-icon" />
            <span>未配置（点击选择平台与媒体类型）</span>
          </div>
        </template>
      </div>

      <!-- 右侧精致操作区：极简数量文字 + 一键清空 + 纤细小箭头 -->
      <div class="echo-append-actions">
        <!-- 纯文本轻量计数，克制低调 -->
        <span v-if="currentCount > 0" class="badge blue nodot echo-count-text">
          共 {{ currentCount }} 项
        </span>

        <!-- 一键清空 x 按钮 -->
        <button
          v-if="currentCount > 0"
          type="button"
          class="echo-clear-trigger"
          title="清空配置"
          @click.stop="clearSelection">
          <v-icon icon="mdi-close" size="14" />
        </button>

        <!-- 下拉小箭头 -->
        <v-icon
          icon="mdi-chevron-down"
          size="16"
          class="echo-chevron-icon"
          :class="{ 'echo-chevron-icon--open': dialogVisible }" />
      </div>
    </div>

    <!-- 规范的底部辅助提示文本（与 Vuetify 统一位于输入框底部） -->
    <div v-if="field.hint" class="echo-field-details">
      <span class="echo-field-hint">{{ field.hint }}</span>
    </div>

    <!-- 主配置弹窗（3.9.10：原型自研弹层 Teleport + .overlay/.sheet，
      v-dialog/v-card 外壳已删；旧 max-width="560" 与原型 .sheet 默认
      560 等宽） -->
    <Teleport to="body">
      <div
        v-if="dialogVisible"
        class="overlay csx-scope"
        :data-csx-theme="themeMode"
        @click.self="dialogVisible = false">
        <div class="sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <v-icon :icon="field.icon || (isListMode ? 'mdi-sort-ascending' : 'mdi-view-grid-plus-outline')" size="18" />
          <h3>{{ field.label }}</h3>
          <span class="sheet-sub">
            {{ isListMode ? (isFansubMode ? "按优先级自上而下排列，首位最高优先" : "按优先级自上而下排列，支持拖拽调序") : "按平台选择要监听的媒体类型" }}
          </span>
          <span class="badge blue nodot dialog-header-badge">
            已配置 {{ currentCount }} 项
          </span>
          <button type="button" class="btn ghost icon" title="关闭" @click="dialogVisible = false">
            <v-icon icon="mdi-close" size="18" />
          </button>
        </div>

        <div class="sheet-body">
          <!-- 模式一：纯优先级列表模式 (List Mode - 字幕组/搜索源) -->
          <div v-if="isListMode">
            <!-- 顶部添加工具栏：从预设快速添加 + 自定义新建弹窗按钮（仅字幕组支持自定义规则） -->
            <div class="preset-toolbar">
              <select
                class="field preset-select"
                :value="presetSelected?.value || ''"
                @change="onPresetChange($event)">
                <option value="" disabled>{{ presetPlaceholder }}</option>
                <option
                  v-for="opt in unselectedOptions"
                  :key="String(opt.value)"
                  :value="String(opt.value)">
                  {{ opt.title }}
                </option>
              </select>

              <button
                v-if="isFansubMode"
                type="button"
                class="btn tonal sm"
                @click="openAddDialog">
                <v-icon icon="mdi-plus" size="14" /> 新建规则
              </button>
            </div>

            <!-- 空状态 -->
            <div v-if="rulesList.length === 0" class="region-empty-state">
              <v-icon icon="mdi-tray-remove" size="36" class="region-empty-icon" />
              <div class="text-caption">{{ emptyHint }}</div>
            </div>

            <!-- 紧凑独立的优先级滚动列表 -->
            <div v-else class="priority-list-container">
              <div
                v-for="(item, index) in rulesList"
                :key="item.title + index"
                draggable="true"
                class="priority-item-row"
                :class="{
                  'priority-item--dragging': draggingIndex === index,
                  'priority-item--dragover': dragOverIndex === index,
                }"
                @dragstart="onDragStart(index, $event)"
                @dragover="onDragOver(index, $event)"
                @dragleave="onDragLeave(index)"
                @drop="onDrop(index, $event)"
                @dragend="onDragEnd">
                <!-- 拖拽手柄 -->
                <v-icon
                  icon="mdi-drag-vertical"
                  size="18"
                  class="drag-handle"
                  title="按住拖拽调整顺序" />

                <!-- 排名微型徽章 -->
                <span
                  class="rank-badge"
                  :class="{
                    'rank-badge--first': index === 0,
                    'rank-badge--second': index === 1,
                    'rank-badge--third': index === 2,
                    'rank-badge--fourth': index === 3,
                  }">
                  #{{ index + 1 }}
                </span>

                <!-- 字幕组名称与匹配规则展示 / 选项名称展示 -->
                <div class="priority-item-main">
                  <span class="priority-item-title" :title="item.title">
                    {{ item.title }}
                  </span>
                  <span
                    v-if="isFansubMode || (item.value && item.value !== item.title)"
                    class="rule-pattern-text"
                    :title="item.value">
                    {{ item.value }}
                  </span>
                </div>

                <!-- 操作按钮组：编辑（仅字幕组）、上移、下移、删除 -->
                <div class="item-actions">
                  <button
                    v-if="isFansubMode"
                    type="button"
                    class="mini-btn action-icon-btn--edit"
                    title="编辑规则"
                    @click="openEditDialog(index)">
                    <v-icon icon="mdi-pencil-outline" size="13" />
                  </button>

                  <div class="sort-action-group">
                    <button
                      type="button"
                      class="mini-btn"
                      :disabled="index === 0"
                      title="上移"
                      @click="moveItem(index, index - 1)">
                      <v-icon icon="mdi-arrow-up" size="13" />
                    </button>
                    <button
                      type="button"
                      class="mini-btn"
                      :disabled="index === rulesList.length - 1"
                      title="下移"
                      @click="moveItem(index, index + 1)">
                      <v-icon icon="mdi-arrow-down" size="13" />
                    </button>
                  </div>

                  <button
                    type="button"
                    class="mini-btn action-icon-btn--delete"
                    title="移除"
                    @click="removeItem(index)">
                    <v-icon icon="mdi-close" size="13" />
                  </button>
                </div>
              </div>
            </div>
          </div>

          <!-- 模式二：字典映射模式 (Map Mode - 网播热度平台×类型，不改变顺序、无排序徽章) -->
          <div v-else>
            <!-- 平台选择：原型 .chips 点选切换 -->
            <div class="map-platform-label">选择要监听的平台</div>
            <div class="chips map-platform-chips">
              <button
                v-for="opt in (field.items || [])"
                :key="String(opt.value)"
                type="button"
                class="chip"
                :class="{ on: selectedRegions.includes(String(opt.value)) }"
                @click="toggleRegion(String(opt.value))">
                {{ opt.title }}
              </button>
            </div>

            <!-- 空状态 -->
            <div v-if="selectedRegions.length === 0" class="region-empty-state">
              <v-icon icon="mdi-television-off" size="36" class="region-empty-icon" />
              <div class="text-caption">未选择任何平台，请在上方选择平台</div>
            </div>

            <!-- 平台媒体类型卡片列表（不可拖拽、无序号） -->
            <div v-else class="map-cards-container">
              <div
                v-for="region in selectedRegions"
                :key="region"
                class="map-card-item">
                <div class="map-card-head">
                  <div class="map-card-title">
                    <v-icon icon="mdi-television" size="18" />
                    <span>{{ regionLabel(region) }}</span>
                  </div>
                  <button
                    type="button"
                    class="mini-btn"
                    title="移除此平台"
                    @click="removeRegion(region)">
                    <v-icon icon="mdi-close" size="13" />
                  </button>
                </div>

                <!-- 媒体类型胶囊切换 -->
                <div class="chips map-type-chips">
                  <button
                    v-for="column in field.columns || []"
                    :key="column.value"
                    type="button"
                    class="chip"
                    :class="{ on: values(region).includes(column.value) }"
                    @click="toggleValue(region, column.value)">
                    {{ column.title }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="sheet-foot">
          <button type="button" class="btn ghost sheet-foot-danger" @click="clearAll">清空全部</button>
          <span class="spacer" />
          <button type="button" class="btn primary" @click="dialogVisible = false">完成</button>
        </div>
      </div>
    </div>
  </Teleport>

    <!-- 独立的 Title 和 Value 编辑/新增规则子弹窗（仅字幕组规则模式；
      3.9.10：同样改原型自研弹层，旧 max-width="440" 的等宽在
      .edit-rule-sheet 里保留） -->
    <Teleport to="body">
      <div
        v-if="isFansubMode && editDialogVisible"
        class="overlay csx-scope"
        :data-csx-theme="themeMode"
        @click.self="editDialogVisible = false">
        <div class="sheet edit-rule-sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <v-icon :icon="editingIndex === -1 ? 'mdi-plus-circle' : 'mdi-pencil-circle'" size="18" />
          <h3>{{ editingIndex === -1 ? "新增字幕组规则" : "编辑字幕组规则" }}</h3>
          <button type="button" class="btn ghost icon" title="关闭" @click="editDialogVisible = false">
            <v-icon icon="mdi-close" size="18" />
          </button>
        </div>
        <div class="sheet-body edit-rule-body">
          <!-- 字幕组名称 (Title) -->
          <label class="edit-rule-field">
            <span class="edit-rule-field-label">字幕组名称 (Title)</span>
            <input
              v-model="editForm.title"
              type="text"
              class="field"
              placeholder="例如：喵萌奶茶屋、ANI、NC-Raws"
              @input="onEditTitleInput">
          </label>

          <!-- 匹配规则/正则表达式 (Value) -->
          <label class="edit-rule-field">
            <span class="edit-rule-field-label">匹配规则 / 正则表达式 (Value)</span>
            <input
              v-model="editForm.value"
              type="text"
              class="field"
              placeholder="例如：喵萌奶茶|Nekomoe、\bANI\b|ANi、NC-Raws">
          </label>
          <div class="edit-rule-tip">
            提示：支持正则表达式或关键词，动漫资源标题中命中即视为该字幕组。
          </div>

          <!-- 推荐规则一键填充 -->
          <div v-if="recommendedValue && recommendedValue !== editForm.value" class="edit-rule-recommend">
            <span class="edit-rule-recommend-label">推荐规则：</span>
            <button
              type="button"
              class="chip on"
              @click="editForm.value = recommendedValue">
              应用推荐：{{ recommendedValue }}
            </button>
          </div>
        </div>
        <div class="sheet-foot">
          <span class="spacer" />
          <button type="button" class="btn ghost" @click="editDialogVisible = false">取消</button>
          <button type="button" class="btn primary" @click="saveEditRule">确定</button>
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
  modelValue: {type: [Object, Array, String], default: () => []},
  field: {type: Object, required: true},
});

const emit = defineEmits(["update:modelValue"]);
const dialogVisible = ref(false);
const editDialogVisible = ref(false);
const editingIndex = ref(-1);
const presetSelected = ref(null);

const editForm = ref({
  title: "",
  value: "",
});

const draggingIndex = ref(-1);
const dragOverIndex = ref(-1);

// 判定模式：优先级排序 (List) 还是 平台映射 (Map)
const isListMode = computed(() => {
  if (props.field.type === "priority-order") return true;
  if (props.field.type === "region-media-map") return false;
  if (props.field.columns && props.field.columns.length > 0) return false;
  return Array.isArray(props.modelValue) || typeof props.modelValue === "string";
});

// 判定是否是字幕组规则模式（仅字幕组支持自定义新增正则规则与编辑）
const isFansubMode = computed(() => {
  return Boolean(
    props.field?.allowCustomRules ||
    String(props.field?.key || "").includes("fansub"),
  );
});

// 是否是单纯标识符/字符串列表（如搜索渠道、资源类型）
const isSimpleValueList = computed(() => {
  return isListMode.value && !isFansubMode.value;
});

const presetPlaceholder = computed(() => {
  if (isFansubMode.value) return "从预设字幕组选择";
  const fieldName = props.field?.label?.replace("优先级", "").trim() || "项目";
  return `从可选${fieldName}选择添加`;
});

const emptyHint = computed(() => {
  if (isFansubMode.value) return "暂无字幕组规则，请点击上方“新建规则”或从预设选择添加";
  return "暂无优先级配置，请从上方下拉列表选择添加";
});

/**
 * 强力名称提取：无论传入的是旧正则还是带反斜杠的字符串，统一返回纯净友好名称
 */
function resolveFriendlyTitle(val) {
  if (!val) return "";
  if (typeof val === "object" && val !== null) {
    if (val.title) return String(val.title).trim();
    val = val.value || "";
  }
  const s = String(val).trim();

  // 1. 在 field.items 中寻找匹配
  const items = props.field.items || [];
  const matched = items.find((item) => String(item.value) === s || String(item.title) === s);
  if (matched && matched.title) return matched.title;

  // 2. 正则特征强力匹配
  const stripped = s.replace(/[\b\\()\[\]^$*+?]/g, "").trim();
  if (/ANI/i.test(stripped)) return "ANI";
  if (/喵萌奶茶|Nekomoe/i.test(stripped)) return "喵萌奶茶屋";
  if (/VCB/i.test(stripped)) return "VCB-Studio";
  if (/LoliHouse/i.test(stripped)) return "LoliHouse";
  if (/Nix-Raws/i.test(stripped)) return "Nix-Raws";
  if (/SweetSub/i.test(stripped)) return "SweetSub";
  if (/千夏/i.test(stripped)) return "千夏字幕组";
  if (/动漫国|DMG/i.test(stripped)) return "动漫国字幕组";
  if (/极影|KTXP/i.test(stripped)) return "极影字幕社";
  if (/樱都|桜都|Sakurato/i.test(stripped)) return "樱都字幕组";
  if (/诸神|Kamigami/i.test(stripped)) return "诸神字幕组";
  if (/北宇治|Kitauji/i.test(stripped)) return "北宇治字幕组";
  if (/悠哈璃羽|UHA/i.test(stripped)) return "悠哈璃羽字幕社";
  if (/爱恋字幕|KissSub/i.test(stripped)) return "爱恋字幕社";
  if (/拨雪寻春/i.test(stripped)) return "拨雪寻春";
  if (/Haru.*Hana/i.test(stripped)) return "HaruHana";
  if (/澄空|Sumisora/i.test(stripped)) return "澄空学园";
  if (/华盟|CASO/i.test(stripped)) return "华盟字幕社";
  if (/霜庭云花|STYH/i.test(stripped)) return "霜庭云花";
  if (/豌豆|Dymy/i.test(stripped)) return "豌豆字幕组";
  if (/Lilith/i.test(stripped)) return "Lilith-Raws";
  if (/DBD/i.test(stripped)) return "DBD制作组";
  if (/NC-Raws/i.test(stripped)) return "NC-Raws";
  if (/雪飘|FLsnow/i.test(stripped)) return "雪飘工作室";
  if (/幻樱|HYSub/i.test(stripped)) return "幻樱字幕组";

  if (s.includes("|")) {
    const firstWord = s.split("|")[0].replace(/[\b\\()\[\]^$*+?]/g, "").trim();
    if (firstWord) return firstWord;
  }
  return stripped || s;
}

/**
 * 规则列表数据规范化：无论外部传入的是纯规则字符串数组，还是对象数组，
 * 均在组件内统一规范化为包含 title 和 value 的标准对象数组
 */
const rulesList = computed(() => {
  const val = props.modelValue;
  let rawList = [];
  if (Array.isArray(val)) {
    rawList = val;
  } else if (typeof val === "string" && val.trim()) {
    rawList = val.split(/[,，\n]+/).map((s) => s.trim()).filter(Boolean);
  }

  return rawList.map((item) => {
    if (item && typeof item === "object") {
      const title = item.title ? String(item.title).trim() : resolveFriendlyTitle(item.value);
      const value = item.value ? String(item.value).trim() : title;
      return {title, value};
    }
    const str = String(item || "").trim();
    const title = resolveFriendlyTitle(str);
    return {title, value: str};
  }).filter((item) => Boolean(item.title && item.value));
});

// 字典映射模式下的数据规范化
const normalizedMap = computed(() => {
  const value = props.modelValue;
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
});

const selectedRegions = computed(() => Object.keys(normalizedMap.value));

const currentCount = computed(() => (isListMode.value ? rulesList.value.length : selectedRegions.value.length));

// 未添加进优先级的预设选项（供下拉单选快速添加）
const unselectedOptions = computed(() => {
  const items = props.field.items || [];
  const selectedTitles = new Set(rulesList.value.map((r) => r.title));
  const selectedValues = new Set(rulesList.value.map((r) => r.value));

  return items
    .filter((item) => !selectedValues.has(item.value) && !selectedTitles.has(item.title))
    .map((item) => ({
      title: item.title,
      value: item.value,
    }));
});

// Summary 概览与胶囊回显
const maxDisplayCount = 4;
const displayRules = computed(() => rulesList.value.slice(0, maxDisplayCount));
const remainRulesCount = computed(() => Math.max(0, rulesList.value.length - maxDisplayCount));

function rankClass(index) {
  if (index === 0) return "rank-badge--first";
  if (index === 1) return "rank-badge--second";
  if (index === 2) return "rank-badge--third";
  if (index === 3) return "rank-badge--fourth";
  return "";
}

function regionLabel(region) {
  const match = props.field.items?.find((item) => String(item.value) === String(region));
  return match?.title || region;
}

function values(region) {
  const val = normalizedMap.value[region];
  return Array.isArray(val) ? val : [];
}

function availableValues(region) {
  const normalizedRegion = String(region);
  return (props.field.columns || [])
    .filter((column) => !Array.isArray(column.rows) || column.rows.some((row) => String(row) === normalizedRegion))
    .map((column) => column.value);
}

// 推荐规则计算
const recommendedValue = computed(() => {
  if (!editForm.value.title) return "";
  const t = editForm.value.title.trim();
  const items = props.field.items || [];
  const matched = items.find((item) => item.title === t || resolveFriendlyTitle(item.value) === t);
  return matched ? matched.value : "";
});

function onEditTitleInput() {
  if (editingIndex.value === -1 && !editForm.value.value && recommendedValue.value) {
    editForm.value.value = recommendedValue.value;
  }
}

// 打开新增规则子弹窗
function openAddDialog() {
  editingIndex.value = -1;
  editForm.value = {
    title: "",
    value: "",
  };
  editDialogVisible.value = true;
}

// 打开编辑规则子弹窗
function openEditDialog(index) {
  editingIndex.value = index;
  const current = rulesList.value[index];
  if (current) {
    editForm.value = {
      title: current.title,
      value: current.value,
    };
    editDialogVisible.value = true;
  }
}

// 保存更新列表：自动区分纯字符串数组与自定义规则对象数组
function emitListUpdate(nextList) {
  if (isSimpleValueList.value) {
    emit(
      "update:modelValue",
      nextList.map((item) => (item && typeof item === "object" ? item.value : item)),
    );
  } else {
    emit("update:modelValue", nextList);
  }
}

// 保存编辑/新增的规则
function saveEditRule() {
  const title = String(editForm.value.title || "").trim();
  const value = String(editForm.value.value || "").trim();
  if (!title || !value) return;

  const next = [...rulesList.value];
  if (editingIndex.value === -1) {
    // 新增
    next.push({title, value});
  } else if (editingIndex.value >= 0 && editingIndex.value < next.length) {
    // 编辑
    next[editingIndex.value] = {title, value};
  }

  emitListUpdate(next);
  editDialogVisible.value = false;
}

// 原生 <select> 适配：按 value 找回预设对象再调 onPresetSelect
function onPresetChange(event) {
  const value = String(event?.target?.value || "");
  const preset = unselectedOptions.value.find((item) => String(item.value) === value);
  if (preset) onPresetSelect(preset);
  if (event?.target) event.target.value = "";
}

// 地图模式平台点选切换：复用 onMapRegionsUpdate 的映射重建
function toggleRegion(region) {
  const next = selectedRegions.value.includes(region)
    ? selectedRegions.value.filter((item) => item !== region)
    : [...selectedRegions.value, region];
  onMapRegionsUpdate(next);
}

// 从预设下拉直接添加
function onPresetSelect(preset) {
  if (!preset) return;
  const title = preset.title;
  const value = preset.value;

  const already = rulesList.value.some((r) => r.title === title || r.value === value);
  if (!already) {
    emitListUpdate([...rulesList.value, {title, value}]);
  }
  presetSelected.value = null;
}

function removeItem(index) {
  const next = [...rulesList.value];
  next.splice(index, 1);
  emitListUpdate(next);
}

// 模式二：平台更新
function onMapRegionsUpdate(items) {
  const arr = Array.isArray(items) ? items : [];
  const selectedKeys = arr.map((item) => (item && typeof item === "object" ? item.value || item.title : String(item))).filter(Boolean);
  const next = {};
  for (const region of selectedKeys) {
    next[region] = Object.prototype.hasOwnProperty.call(normalizedMap.value, region)
      ? [...values(region)]
      : availableValues(region);
  }
  emit("update:modelValue", next);
}

function removeRegion(region) {
  const next = {...normalizedMap.value};
  delete next[region];
  emit("update:modelValue", next);
}

function toggleValue(region, value) {
  const selected = values(region);
  const nextValues = selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value];
  if (!nextValues.length) {
    removeRegion(region);
    return;
  }
  emit("update:modelValue", {...normalizedMap.value, [region]: nextValues});
}

function clearAll() {
  emit("update:modelValue", isListMode.value ? [] : {});
}

function clearSelection() {
  clearAll();
}

// 拖拽与移动排序
function moveItem(fromIndex, toIndex) {
  if (!isListMode.value) return;
  const list = [...rulesList.value];
  if (fromIndex < 0 || fromIndex >= list.length || toIndex < 0 || toIndex >= list.length) return;
  const [moved] = list.splice(fromIndex, 1);
  list.splice(toIndex, 0, moved);
  emitListUpdate(list);
}

function onDragStart(index, event) {
  if (!isListMode.value) return;
  draggingIndex.value = index;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", String(index));
  }
}

function onDragOver(index, event) {
  if (!isListMode.value) return;
  event.preventDefault();
  if (event.dataTransfer) {
    event.dataTransfer.dropEffect = "move";
  }
  if (dragOverIndex.value !== index) {
    dragOverIndex.value = index;
  }
}

function onDragLeave(index) {
  if (dragOverIndex.value === index) {
    dragOverIndex.value = -1;
  }
}

function onDrop(index, event) {
  if (!isListMode.value) return;
  event.preventDefault();
  const from = draggingIndex.value;
  const to = index;
  if (from !== -1 && from !== to) {
    moveItem(from, to);
  }
  draggingIndex.value = -1;
  dragOverIndex.value = -1;
}

function onDragEnd() {
  draggingIndex.value = -1;
  dragOverIndex.value = -1;
}
</script>

<style scoped>
/* 3.9.10：优先级/映射字段改原型自研弹层（Teleport + .overlay/.sheet；
   v-dialog/v-card 外壳已删）。预设原生 .field select、平台与类型
   切换用原型 .chips/.chip、操作 .mini-btn/.btn。触发器回显、拖拽调序、
   上移/下移、字幕组规则编辑与映射重建逻辑全部保留；Vuetify 间距/文字
   工具类（text-center/py-8/mb-2/mr-1/mr-2/mr-3/d-flex/flex-column/
   flex-grow-1/min-w-0/text-medium-emphasis/text-body-2/text-truncate/
   font-weight-medium/font-weight-bold/opacity-40/opacity-60/cursor-grab）
   已清，改本地类。 */
.region-media-map-field {
  min-width: 0;
}

/* 触发器回显（原型 .field 风格的边框 + 浮动 label） */
.priority-echo-trigger {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 8px 10px 6px;
  border: 1px solid var(--hair);
  border-radius: 10px;
  background: var(--card);
  cursor: pointer;
}

.priority-echo-trigger:hover {
  border-color: rgba(46, 184, 240, 0.5);
}

.priority-echo-trigger--active {
  border-color: var(--ink-blue);
  box-shadow: 0 0 0 3px rgba(46, 184, 240, 0.12);
}

.echo-legend-label {
  position: absolute;
  top: -8px;
  left: 8px;
  padding: 0 4px;
  background: var(--card);
  font-size: 0.72rem;
  font-weight: 600;
  color: var(--text2);
}

.echo-content-wrap {
  flex: 1 1 auto;
  min-width: 0;
}

.echo-chips-row {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 4px;
  overflow: hidden;
  white-space: nowrap;
}

.echo-pill-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  border-radius: 11px;
  background: rgba(46, 184, 240, 0.1);
  border: 1px solid rgba(46, 184, 240, 0.25);
  color: var(--ink-blue);
  font-size: 0.76rem;
  font-weight: 600;
  flex-shrink: 0;
}

.echo-pill-rank {
  font-weight: 700;
}

.echo-pill-rank.rank-badge--first {
  color: var(--amber);
}

.echo-pill-rank.rank-badge--second {
  color: var(--text2);
}

.echo-pill-rank.rank-badge--third {
  color: #cd7f32;
}

.echo-pill-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.echo-platform-count {
  font-weight: 500;
  opacity: 0.8;
}

.echo-flow-arrow {
  color: var(--text3);
  flex-shrink: 0;
}

.echo-remain-pill {
  flex-shrink: 0;
  height: 22px;
  padding: 0 8px;
  border-radius: 11px;
  background: var(--inset);
  color: var(--text2);
  font-size: 0.76rem;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
}

.echo-placeholder {
  display: flex;
  align-items: center;
  color: var(--text3);
  font-size: 0.84rem;
}

.echo-placeholder-icon {
  margin-right: 4px;
  opacity: 0.6;
}

.echo-append-actions {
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

.echo-chevron-icon {
  color: var(--text3);
  transition: transform 0.22s ease, color 0.2s ease;
}

.echo-chevron-icon--open {
  transform: rotate(180deg);
  color: var(--ink-blue);
}

.echo-field-details {
  margin-top: 4px;
  padding-left: 2px;
}

.echo-field-hint {
  font-size: 0.76rem;
  color: var(--text2);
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

.dialog-header-badge {
  flex-shrink: 0;
}

/* 空状态（旧 Vuetify text-center/py-8/text-medium-emphasis 的本地等价）。 */
.region-empty-state {
  text-align: center;
  padding: 32px 0;
  color: var(--text2);
}

.region-empty-icon {
  display: block;
  margin: 0 auto 8px;
  opacity: 0.4;
}

/* 预设添加工具栏 */
.preset-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.preset-select {
  flex: 1 1 auto;
  min-width: 0;
}

/* 优先级列表容器：独立滚动、限制高度 */
.priority-list-container {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 380px;
  overflow-y: auto;
  padding-right: 4px;
}

.priority-list-container::-webkit-scrollbar,
.map-cards-container::-webkit-scrollbar {
  width: 5px;
}

.priority-list-container::-webkit-scrollbar-thumb,
.map-cards-container::-webkit-scrollbar-thumb {
  background: var(--hair);
  border-radius: 3px;
}

.priority-item-row {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 10px;
  border: 1px solid var(--hair);
  border-radius: 12px;
  background: var(--card);
}

.priority-item-row:hover {
  border-color: rgba(46, 184, 240, 0.45);
}

.priority-item--dragging {
  opacity: 0.5;
}

.priority-item--dragover {
  border-color: var(--ink-blue);
  background: rgba(46, 184, 240, 0.06);
}

.drag-handle {
  cursor: grab;
  color: var(--text3);
  flex-shrink: 0;
  margin-right: 4px;
}

.drag-handle:active {
  cursor: grabbing;
}

.rank-badge {
  flex-shrink: 0;
  font-size: 0.78rem;
  font-weight: 700;
  color: var(--text2);
  margin-right: 8px;
}

.rank-badge--first {
  color: var(--amber);
}

.rank-badge--second {
  color: var(--text2);
}

.rank-badge--third {
  color: #cd7f32;
}

.rank-badge--fourth {
  color: var(--text3);
}

/* 优先级行主列（旧 Vuetify d-flex/flex-column/flex-grow-1/min-w-0/mr-3 的本地等价）。 */
.priority-item-main {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  min-width: 0;
  margin-right: 12px;
}

.priority-item-title {
  font-weight: 500;
  font-size: 0.85rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rule-pattern-text {
  font-size: 0.76rem;
  color: var(--text2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
  flex-shrink: 0;
}

.sort-action-group {
  display: flex;
  align-items: center;
  gap: 4px;
}

.action-icon-btn--edit {
  color: var(--ink-blue);
}

.action-icon-btn--delete {
  color: var(--red);
}

/* 地图模式：平台 chips 与类型卡片 */
.map-platform-label {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text2);
  margin-bottom: 6px;
}

.map-platform-chips {
  margin-bottom: 12px;
}

.map-cards-container {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 380px;
  overflow-y: auto;
  padding-right: 4px;
}

.map-card-item {
  padding: 10px 12px;
  border: 1px solid var(--hair);
  border-radius: 12px;
  background: var(--card);
}

.map-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.map-card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  font-weight: 700;
  color: var(--ink-blue);
}

.map-type-chips {
  padding-top: 4px;
}

.sheet-foot-danger {
  color: var(--red);
}

.sheet-foot .spacer {
  flex: 1;
}

/* 字幕组规则编辑子弹窗（旧 v-dialog max-width="440" 的等宽）。 */
.edit-rule-sheet {
  width: min(440px, 100%);
}

.edit-rule-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.edit-rule-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.edit-rule-field-label {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--text2);
}

.edit-rule-tip {
  font-size: 0.78rem;
  color: var(--text2);
  line-height: 1.5;
}

.edit-rule-recommend {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 8px;
}

.edit-rule-recommend-label {
  font-size: 0.8rem;
  color: var(--text2);
}

/* 空状态小字（text-caption 是本文件自有定义，非 Vuetify 工具类，保留）。 */
.text-caption {
  font-size: 0.8rem;
}
</style>
