<!-- 3.9.8：工作台保存条——复刻原型 Dock 形态（.dock + .badge + .btn.primary）。
  原型：配置 Dock（粉“智能体检”+ tonal“全量生成STRM”+ primary“保存配置”）；
  本条是工作台页签的保存条，只留同步徽标 + 保存按钮。props/emits 不变。 -->
<template>
  <div class="dock tab-save-bar">
    <span v-if="dirty" class="badge amber">有未保存修改</span>
    <span v-else class="badge green">已同步</span>
    <span class="spacer" />
    <button
      type="button"
      class="btn primary sm"
      :disabled="!dirty || saving"
      @click="emit('save')">
      {{ saving ? "保存中…" : "保存本页配置" }}
    </button>
  </div>
</template>

<script setup>
const props = defineProps({
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(["save"])
</script>

<style scoped>
/* 工作台页签内的保存条：与上方内容留空，不贴底遮内容；移动端留 safe-area。 */
.tab-save-bar {
  margin-top: 14px;
  border: 1px solid var(--hair2);
  border-radius: 14px;
}
@media (max-width: 959px) {
  .tab-save-bar {
    padding-bottom: calc(10px + env(safe-area-inset-bottom, 0px));
  }
}
</style>
