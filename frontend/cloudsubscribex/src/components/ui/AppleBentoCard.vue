<!-- 3.9.8：双层卡按复刻原型 .card + .card-in 重做（原 .csx-bezel 已删）：
  外层 .card（tray 底 + hair2 边）+ 内层 .card-in（白底 + 卡片阴影 + 内顶光）；
  卡头 .card-head（图标 .ci + 标题 h2 + actions 槽），卡体 .card-body
  （flush 时无内边距）。props/slots 与旧版一致。 -->
<template>
  <div class="card">
    <div class="card-in">
      <div v-if="title || $slots.header || $slots.actions || $slots.action" class="card-head">
        <span v-if="icon" class="ci">
          <v-icon :icon="icon" size="18" />
        </span>
        <h2>
          <slot name="header">
            <span>{{ title }}</span>
          </slot>
          <slot name="badge" />
        </h2>
        <div v-if="$slots.actions || $slots.action" class="card-head-actions">
          <slot name="actions" />
          <slot name="action" />
        </div>
      </div>
      <div :class="flush ? 'card-body flush' : 'card-body'">
        <slot />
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
  icon: {
    type: String,
    default: "",
  },
  iconColor: {
    type: String,
    default: "primary",
  },
  flush: {
    type: Boolean,
    default: false,
  },
})
</script>

<style scoped>
.card-head-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
</style>
