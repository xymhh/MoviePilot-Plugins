<template>
  <div class="tab-pane subscribe-tab">
    <!-- #46 §6：订阅页收窄——转存统计（StatsGrid）与最近转存已移出，
      仪表盘 Dashboard.vue 已有同一份 /overview 数据，不再两处并存。
      这里只留运行中的订阅任务 + 榜单自动订阅配置。
      3.7.5：订阅失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。 -->
    <RuntimeCard :runtime="runtime" :active="active" @stop-task="emit('stop-task', $event)" />

    <section aria-label="订阅配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">订阅配置</div>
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
import RuntimeCard from "../dashboard/RuntimeCard.vue";
import TabConfigSection from "./TabConfigSection.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  runtime: { type: Object, required: true },
  active: { type: Boolean, default: false },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits([
  "save",
  "stop-task",
])
</script>
