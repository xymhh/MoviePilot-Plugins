<template>
  <section class="csx-settings-section">
    <header v-if="title || $slots.action" class="csx-settings-head">
      <div class="csx-settings-head-left">
        <v-icon v-if="icon" :icon="icon" size="16" color="primary" />
        <span class="csx-settings-head-title">{{ title }}</span>
        <span v-if="subtitle" class="csx-settings-head-sub">{{ subtitle }}</span>
      </div>
      <div v-if="$slots.action" class="csx-settings-head-right">
        <slot name="action" />
      </div>
    </header>

    <div class="csx-bezel">
      <div class="csx-bezel-core" :class="{ 'csx-settings-padded': padded }">
        <slot />
      </div>
    </div>

    <p v-if="footerNote" class="csx-settings-foot">
      {{ footerNote }}
    </p>
  </section>
</template>

<script setup>
defineProps({
  title: {
    type: String,
    default: "",
  },
  subtitle: {
    type: String,
    default: "",
  },
  icon: {
    type: String,
    default: "",
  },
  padded: {
    type: Boolean,
    default: false,
  },
  footerNote: {
    type: String,
    default: "",
  },
})
</script>

<style scoped>
.csx-settings-section {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
  max-width: 100%;
}

.csx-settings-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 4px;
  flex-wrap: wrap;
}

.csx-settings-head-left {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.csx-settings-head-title {
  font-size: 0.81rem;
  font-weight: 630;
  color: var(--csx-text-secondary);
  letter-spacing: -0.005em;
}

.csx-settings-head-sub {
  font-size: 0.75rem;
  color: var(--csx-text-tertiary);
}

.csx-settings-padded {
  padding: 14px 16px;
}

.csx-settings-foot {
  padding: 0 6px;
  margin: 0;
  font-size: 0.75rem;
  line-height: 1.45;
  color: var(--csx-text-secondary);
}
</style>
