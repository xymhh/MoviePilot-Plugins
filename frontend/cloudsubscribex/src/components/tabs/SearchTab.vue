<template>
  <div class="tab-pane search-tab">
    <!-- 3.7.6：顶部的“搜索入口”卡已删（手动添加改由工作台路放搜索页
      标题行；立即搜索只在首页底部快捷行，不再重复）。本页只留网盘搜索配置。 -->
    <!-- 3.7.5：搜索失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。 -->

    <section aria-label="网盘搜索配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">网盘搜索配置</div>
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
