<!-- 3.9.8：分段控件按复刻原型 .seg 重做（原滑动指示条 .csx-seg-indicator
  + ResizeObserver 同步已删——原型 active 态就是白底 + 阴影，无需量宽）：
  .seg（pill 底 + 横向滚动）+ button.active；block 时整行拉满；badge 沿用
  原型外的小蓝 pill。props/emits 与旧版一致（modelValue/items/block）。 -->
<template>
  <div class="seg" :class="{ 'seg--block': block }">
    <button
      v-for="item in items"
      :key="String(item.value)"
      type="button"
      :class="{ active: modelValue === item.value }"
      :disabled="item.disabled"
      @click="selectItem(item)">
      <v-icon v-if="item.icon" :icon="item.icon" size="16" class="seg-icon" />
      <span>{{ item.label || item.title }}</span>
      <span v-if="item.badge != null && item.badge !== ''" class="seg-count">
        {{ item.badge }}
      </span>
    </button>
  </div>
</template>

<script setup>
const props = defineProps({
  modelValue: {
    type: [String, Number, Boolean],
    required: true,
  },
  items: {
    type: Array,
    required: true,
  },
  block: {
    type: Boolean,
    default: false,
  },
})

const emit = defineEmits(["update:modelValue", "change"])

const selectItem = (item) => {
  if (item.disabled || item.value === props.modelValue) return
  emit("update:modelValue", item.value)
  emit("change", item.value)
}
</script>

<style scoped>
.seg{width:fit-content;max-width:100%;}
.seg button{flex:none;justify-content:center;}
.seg--block {
  display: flex;
  width: 100%;
}

.seg--block button {
  flex: 1 1 0;
}

.seg-icon {
  color: inherit;
}

.seg-count {
  padding: 0 6px;
  border-radius: 999px;
  font-size: 0.7rem;
  font-weight: 600;
  background: rgba(91, 207, 250, 0.18);
  color: var(--ink-blue);
}
</style>
