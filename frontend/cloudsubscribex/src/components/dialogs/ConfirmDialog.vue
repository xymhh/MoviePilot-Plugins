<!-- 3.9.8：通用确认弹层——复刻原型 L-5/L-6/L-7 弹层形态
  （.overlay/.sheet + .sheet-head/.sheet-body/.sheet-foot），不再用
  v-dialog/v-card。Teleport 到 body，避免被页签滚动容器裁剪；
  根节点自带 csx-scope + data-csx-theme。props/emits 与确认回传
  （confirm(map, keys) / confirm()）不变。 -->
<template>
  <Teleport to="body">
    <div
      v-if="visible"
      class="overlay csx-scope"
      :data-csx-theme="themeMode"
      @click.self="!persistent && (visible = false)">
      <div class="sheet" role="dialog" aria-modal="true">
        <div class="sheet-head">
          <h3>{{ title }}</h3>
          <button
            v-if="!persistent"
            type="button"
            class="btn ghost icon sm"
            aria-label="关闭"
            :disabled="loading"
            @click="visible = false">
            ✕
          </button>
        </div>

        <div class="sheet-body">
          <div v-if="body" class="confirm-body">{{ body }}</div>
          <slot />

          <!-- 选项列表（支持带描述、全选和自定义高亮色） -->
          <div v-if="options.length" class="confirm-options">
            <div
              v-for="opt in options"
              :key="opt.key"
              class="dialog-option-item"
              :class="isOptionActive(opt.key) ? `dialog-option-item--active-${opt.color || 'primary'}` : ''"
              @click="toggleOption(opt.key)">
              <span class="dialog-option-check">{{ isOptionActive(opt.key) ? "✓" : "" }}</span>
              <div class="dialog-option-text">
                <div class="dialog-option-label">{{ opt.label }}</div>
                <div v-if="opt.desc" class="dialog-option-desc">{{ opt.desc }}</div>
              </div>
            </div>
          </div>

          <!-- 提示信息 -->
          <div v-if="alertText" :class="['banner', alertType === 'error' ? 'error' : alertType === 'warning' ? 'warn' : alertType === 'success' ? 'success' : 'info', 'flat']">
            <span>{{ alertText }}</span>
          </div>
          <div v-if="errorText" class="banner error flat">
            <span>{{ errorText }}</span>
          </div>
        </div>

        <div class="sheet-foot">
          <button
            v-if="showSelectAll && options.length"
            type="button"
            class="btn ghost sm"
            :disabled="loading"
            @click="toggleSelectAll">
            {{ allSelected ? "取消全选" : "全选" }}
          </button>
          <span class="spacer" />
          <button type="button" class="btn ghost sm" :disabled="loading" @click="visible = false">取消</button>
          <button
            type="button"
            :class="['btn', confirmColor === 'error' ? 'danger' : 'primary', 'sm']"
            :disabled="isConfirmDisabled"
            @click="handleConfirm">
            {{ loading ? "处理中…" : displayConfirmText }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import {computed, ref, watch} from "vue";
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js";
const { themeMode } = useCsxHostTheme();

const props = defineProps({
  modelValue: Boolean,
  /** 弹窗标题 */
  title: {type: String, default: "确认"},
  /** 左侧图标 */
  icon: {type: String, default: ""},
  /** 图标颜色 */
  iconColor: {type: String, default: "primary"},
  /** 正文文字（也可用默认插槽覆盖） */
  body: {type: String, default: ""},
  /**
   * 选项列表
   * [{ key: string, label: string, desc?: string, color?: string }]
   */
  options: {type: Array, default: () => []},
  /** 默认选中的 keys 数组 */
  defaultSelected: {type: Array, default: () => []},
  /** 是否显示全选/取消全选按钮 */
  showSelectAll: {type: Boolean, default: false},
  /** 是否在确认按钮上显示选中项数量 */
  showSelectedCount: {type: Boolean, default: false},
  /** 内嵌 alert 文字 */
  alertText: {type: String, default: ""},
  /** alert 类型 */
  alertType: {type: String, default: "info"},
  /** 错误提示文字 */
  errorText: {type: String, default: ""},
  /** 确认按钮文字 */
  confirmText: {type: String, default: "确认"},
  /** 确认按钮颜色 */
  confirmColor: {type: String, default: "primary"},
  /** 强制禁用确认按钮 */
  confirmDisabled: {type: Boolean, default: false},
  /** 是否 loading */
  loading: {type: Boolean, default: false},
  /** persistent（点击外部不关闭） */
  persistent: {type: Boolean, default: false},
});

const emit = defineEmits(["update:modelValue", "confirm"]);

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit("update:modelValue", v),
});

/** 当前选中的 key 列表 */
const selectedKeys = ref([]);

function isOptionActive(key) {
  return selectedKeys.value.includes(key);
}

function toggleOption(key) {
  if (selectedKeys.value.includes(key)) {
    selectedKeys.value = selectedKeys.value.filter((k) => k !== key);
  } else {
    selectedKeys.value = [...selectedKeys.value, key];
  }
}

const allSelected = computed(() => {
  return props.options.length > 0 && selectedKeys.value.length === props.options.length;
});

function toggleSelectAll() {
  if (allSelected.value) {
    selectedKeys.value = [];
  } else {
    selectedKeys.value = props.options.map((opt) => opt.key);
  }
}

/** 弹窗打开时重置选项 */
watch(
  () => props.modelValue,
  (val) => {
    if (val) {
      selectedKeys.value = [...(props.defaultSelected || [])];
    }
  },
  {immediate: true},
);

const isConfirmDisabled = computed(() => {
  if (props.confirmDisabled) return true;
  if (props.showSelectAll && props.options.length && !selectedKeys.value.length) return true;
  return false;
});

const displayConfirmText = computed(() => {
  if (props.showSelectedCount && selectedKeys.value.length > 0) {
    return `${props.confirmText} (${selectedKeys.value.length})`;
  }
  return props.confirmText;
});

function handleConfirm() {
  if (props.options.length) {
    const map = {};
    for (const opt of props.options) {
      map[opt.key] = selectedKeys.value.includes(opt.key);
    }
    // 同时派发 map 字典和选中的 keys 数组，完美适配两类接收方式
    emit("confirm", map, [...selectedKeys.value]);
  } else {
    emit("confirm");
  }
}
</script>

<style scoped>
.confirm-body {
  font-size: 0.85rem;
  color: var(--text2);
  margin-bottom: 12px;
  line-height: 1.6;
}

.confirm-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 12px 0 8px;
}

.dialog-option-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid var(--hair);
  background: transparent;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
  user-select: none;
}

.dialog-option-item:hover {
  background: rgba(46, 184, 240, 0.06);
  border-color: rgba(46, 184, 240, 0.35);
}

.dialog-option-item--active-primary {
  background: rgba(46, 184, 240, 0.08);
  border-color: rgba(46, 184, 240, 0.45);
}

.dialog-option-item--active-error {
  background: rgba(255, 59, 48, 0.06);
  border-color: rgba(255, 59, 48, 0.4);
}

.dialog-option-item--active-warning {
  background: rgba(255, 159, 10, 0.07);
  border-color: rgba(255, 159, 10, 0.4);
}

.dialog-option-check {
  width: 20px;
  height: 20px;
  flex: none;
  border-radius: 6px;
  border: 1px solid var(--hair);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.8rem;
  color: var(--ink-blue);
  background: var(--field-bg);
}

.dialog-option-item--active-primary .dialog-option-check,
.dialog-option-item--active-error .dialog-option-check,
.dialog-option-item--active-warning .dialog-option-check {
  border-color: currentColor;
}

.dialog-option-text {
  flex: 1;
  min-width: 0;
}

.dialog-option-label {
  font-size: 0.85rem;
  font-weight: 560;
}

.dialog-option-desc {
  font-size: 0.76rem;
  color: var(--text2);
  margin-top: 2px;
  line-height: 1.5;
}
</style>
