<template>
  <div class="csx-srow-wrap" :class="{ 'csx-srow-wrap--no-border': noBorder }">
    <div class="csx-srow" :class="{ 'csx-srow--vertical': vertical, 'csx-srow--wide-control': wideControl }">
      <div v-if="title || description || $slots.label" class="csx-srow-meta">
        <div class="csx-srow-title">
          <slot name="label">
            <span>{{ title }}</span>
          </slot>
          <slot name="badge" />
        </div>
        <div v-if="description || $slots.description" class="csx-srow-desc">
          <slot name="description">{{ description }}</slot>
        </div>
      </div>

      <div class="csx-srow-control" :class="{ 'csx-srow-control--full': vertical }">
        <slot />
      </div>
    </div>

    <!-- Smooth Spring Expandable Child Sub-Tray -->
    <div v-if="$slots.subtray" class="csx-subtray" :class="{ 'csx-subtray--open': subtrayOpen }">
      <div class="csx-subtray-inner">
        <div class="csx-subtray-content">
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
.csx-srow-wrap {
  min-width: 0;
  max-width: 100%;
  border-bottom: 1px solid var(--csx-border-hairline);
}

.csx-srow-wrap:last-child,
.csx-srow-wrap--no-border {
  border-bottom: none;
}

.csx-srow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 16px;
  min-height: 52px;
}

.csx-srow--vertical {
  flex-direction: column;
  align-items: stretch;
  justify-content: flex-start;
  gap: 10px;
}

.csx-srow-meta {
  flex: 1 1 0%;
  min-width: 0;
}

.csx-srow--vertical .csx-srow-meta {
  flex: 0 0 auto;
  width: 100%;
}

.csx-srow-title {
  font-size: 0.875rem;
  font-weight: 560;
  color: var(--csx-text-primary);
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  line-height: 1.35;
}

.csx-srow-desc {
  font-size: 0.76rem;
  color: var(--csx-text-secondary);
  margin-top: 3px;
  line-height: 1.45;
}

.csx-srow-control {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.csx-srow--wide-control .csx-srow-control {
  flex: 0 1 340px;
  min-width: 220px;
}

.csx-srow--wide-control .csx-srow-control > * {
  width: 100%;
}

.csx-srow-control--full {
  flex: 0 0 auto;
  flex-direction: column;
  align-items: stretch;
  justify-content: flex-start;
  width: 100%;
  min-width: 0;
  gap: 10px;
}

.csx-srow-control--full > * {
  width: 100%;
}

/* Smooth CSS Grid 0fr -> 1fr Spring Sub-Tray */
.csx-subtray {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.32s var(--csx-spring);
  background: var(--csx-bg-inset);
}

.csx-subtray--open {
  grid-template-rows: 1fr;
  border-top: 1px solid var(--csx-border-hairline);
}

.csx-subtray-inner {
  overflow: hidden;
}

.csx-subtray-content {
  padding: 13px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

@media (max-width: 680px) {
  .csx-srow {
    padding: 11px 13px;
    gap: 10px;
  }

  .csx-srow--wide-control {
    flex-direction: column;
    align-items: stretch;
  }

  .csx-srow--wide-control .csx-srow-meta {
    flex: 0 0 auto;
  }

  .csx-srow--wide-control .csx-srow-control {
    flex: 0 0 auto;
    min-width: 0;
    width: 100%;
  }

  .csx-subtray-content {
    padding: 11px 13px;
  }
}
</style>
