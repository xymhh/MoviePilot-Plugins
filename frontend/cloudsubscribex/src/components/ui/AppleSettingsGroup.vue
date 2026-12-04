<!-- 3.9.8：设置分组壳按复刻原型 .sgroup 重做（原 .csx-bezel 双层卡已删——
  原型设置分组是扁平组：组头 + 行，无卡片外框）：
  组头 .sgroup-head（图标 .gi + 标题 h3 + 副标题 .gsub + action 槽）；
  组体直接是默认 slot（行组件自己带 .srow 分隔）；footerNote 保留为组尾说明。 -->
<template>
  <section class="sgroup">
    <div v-if="title || $slots.action" class="sgroup-head">
      <span v-if="icon" class="gi">
        <v-icon :icon="icon" size="16" />
      </span>
      <h3>{{ title }}</h3>
      <span v-if="subtitle" class="gsub">{{ subtitle }}</span>
      <div v-if="$slots.action" class="sgroup-head-action">
        <slot name="action" />
      </div>
    </div>

    <div v-if="padded" class="sgroup-padded">
      <slot />
    </div>
    <slot v-else />

    <p v-if="footerNote" class="sgroup-foot">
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
.sgroup-head-action {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.sgroup-padded {
  padding: 14px 16px;
}

.sgroup-foot {
  padding: 0 6px;
  margin: 0;
  font-size: 0.75rem;
  line-height: 1.45;
  color: var(--text2);
}
</style>
