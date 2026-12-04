<!-- 3.9.8：字段行壳按复刻原型 .srow 重做（原 .csx-srow-* 自研类已删）：
  左 .meta（标题 .lt + 说明 .ld）右 .ctl；wideControl → 原型 .srow.wide
  （控件 flex:1 1 240px / max-width:340px，≤599px 占满，由原型 CSS 接管）；
  vertical / noBorder / subtray 是原型之外的既有用法规格，保留 props 与
  slot，用少量 scoped 样式补齐（不另起视觉体系）。 -->
<template>
  <div
    class="srow"
    :class="{ wide: wideControl, 'srow--vertical': vertical, 'srow--no-border': noBorder, 'srow--wrap': $slots.subtray }">
    <div v-if="title || description || $slots.label" class="meta">
      <div class="lt">
        <slot name="label">
          <span>{{ title }}</span>
        </slot>
        <slot name="badge" />
      </div>
      <div v-if="description || $slots.description" class="ld">
        <slot name="description">{{ description }}</slot>
      </div>
    </div>

    <div class="ctl" :class="{ 'ctl--full': vertical }">
      <slot />
    </div>

    <!-- 子托盘（原型之外，调用方既有用法保留）：展开时 0fr→1fr 平滑展开 -->
    <div v-if="$slots.subtray" class="subtray" :class="{ 'subtray--open': subtrayOpen }">
      <div class="subtray-inner">
        <div class="subtray-content">
          <slot name="subtray" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  title: {
    type: String,
    default: "",
  },
  description: {
    type: String,
    default: "",
  },
  vertical: {
    type: Boolean,
    default: false,
  },
  wideControl: {
    type: Boolean,
    default: false,
  },
  subtrayOpen: {
    type: Boolean,
    default: false,
  },
  noBorder: {
    type: Boolean,
    default: false,
  },
})
</script>

<style scoped>
/* 原型 .srow 本身不提供这三种形态，只补布局，不补视觉 token。 */
.srow--wrap {
  flex-wrap: wrap;
}

.srow--vertical {
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
}

.srow--vertical .meta {
  flex: 0 0 auto;
  width: 100%;
}

.srow--no-border {
  border-top: none;
}

.ctl--full {
  flex: 0 0 auto;
  flex-direction: column;
  align-items: stretch;
  width: 100%;
  min-width: 0;
}

.ctl--full > * {
  width: 100%;
}

.subtray {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.32s cubic-bezier(0.32, 0.72, 0, 1);
  background: var(--inset);
  flex-basis: 100%;
}

.subtray--open {
  grid-template-rows: 1fr;
  border-top: 1px solid var(--hair2);
}

.subtray-inner {
  overflow: hidden;
}

.subtray-content {
  padding: 13px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
</style>
