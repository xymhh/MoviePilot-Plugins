<template>
  <div class="tab-pane organize-tab">
    <!-- 3.7.5：整理失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。整理扫描/定时状态没有聚合接口
      （现有接口只有配置字段），不造假数据；待后端补整理状态聚合接口
      后这里再挂状态卡片。 -->
    <v-alert type="info" variant="tonal" density="compact">
      整理状态（扫描进度、定时任务）暂无聚合接口，本页先放整理配置。
    </v-alert>

    <section aria-label="整理配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">整理配置</div>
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
