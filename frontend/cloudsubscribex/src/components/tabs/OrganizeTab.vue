<template>
  <div class="tab-pane organize-tab">
    <!-- 3.7.5：整理失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。
      3.7.6：顶部的“暂无聚合接口”横幅已删；本页只放网盘整理配置。
      3.7.9：模块改名，与 115STRM 的 manual_transfer（网盘整理）同名。 -->

    <section aria-label="网盘整理配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">网盘整理配置</div>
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
