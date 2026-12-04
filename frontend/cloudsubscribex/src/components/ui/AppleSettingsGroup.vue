<!-- 3.9.12：一卡一组（115STRM AppleSettingsGroup 同款 bezel 卡）：
  原 3.9.8 注释“原型设置分组是扁平组、无卡片外框”已作废——3.9.12
  按任务书把每组包进 .sgroup-card（白卡 + 组头进卡头 + 行分隔，
  token 见 csx-prototype.css 3.9.12 区）；组头与 slot 内容不动。
  本组件唯一使用者是配置页分享清理子页（ShareCleanupSection），
  改动不扩散到工作台。 -->
<template>
  <section class="sgroup">
    <div class="sgroup-card">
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
    </div>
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
