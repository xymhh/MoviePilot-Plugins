<!-- 3.9.8：网盘整理页签——复刻原型网盘整理页（S6：启用总开关 /
  整理任务 / 待整理与未识别目录 / 整理范围 / 定时整理 5 组）。
  工作台整理台是 OrganizeWorkbench（PluginWorkbench 直接挂载）；
  本页签挂 TabConfigSection 渲染同一份 section 分组（字段定义与
  设置弹窗同一来源），标题行用原型 .sgroup-head。props/emits 不变。 -->
<template>
  <div class="tab-pane organize-tab csx-scope">
    <section aria-label="网盘整理配置">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11z" /></svg></span>
        <h3>网盘整理配置</h3>
        <span class="gsub">扫描 → 预览 → 执行，全程在本页完成</span>
      </div>
      <TabConfigSection
        :api="api"
        :section="section"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>
  </div>
</template>

<script setup>
import TabConfigSection from "./TabConfigSection.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits([
  "save",
])
</script>
