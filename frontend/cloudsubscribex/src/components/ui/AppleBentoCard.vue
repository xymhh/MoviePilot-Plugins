<template>
  <div class="csx-bezel">
    <div class="csx-bezel-core">
      <div v-if="title || $slots.header || $slots.actions || $slots.action" class="csx-card-head">
        <div class="csx-card-head-title">
          <v-icon v-if="icon" :icon="icon" :color="iconColor" size="18" />
          <slot name="header">
            <span>{{ title }}</span>
          </slot>
          <slot name="badge" />
        </div>
        <div v-if="$slots.actions || $slots.action" class="csx-card-head-actions">
          <slot name="actions" />
          <slot name="action" />
        </div>
      </div>
      <div :class="flush ? 'csx-card-body--flush' : 'csx-card-body'">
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
.csx-card-head-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
</style>
