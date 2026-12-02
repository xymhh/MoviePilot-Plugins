<template>
  <div class="tab-pane subscribe-tab">
    <!-- #46 §6：订阅页收窄——转存统计（StatsGrid）与最近转存已移出，
      仪表盘 Dashboard.vue 已有同一份 /overview 数据，不再两处并存。
      3.7.5：订阅失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。
      3.7.6：顶部的运行中任务卡已删，运行中任务只在仪表盘「进行中任务」
      卡里看，不两处并存；停止单任务的操作随它走。本页只留订阅管理配置。 -->

    <section aria-label="订阅管理配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">订阅管理配置</div>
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
