<template>
  <div class="tab-pane strm-tab">
    <!-- 3.7.6：顶部的“暂无聚合接口”横幅已删；本页只留分享 STRM 失效
      清理 + STRM生成配置。 -->

    <!-- #46 集成：分享 STRM 失效清理（STRM 方组件，后端 6 条 share_cleanup 端点
      已注册；props 与 DashboardPage/CheckinDashboard 同形）。 -->
    <section aria-label="分享 STRM 失效清理" class="mt-4">
      <ShareStrmCleaner :api="api" :plugin-id="pluginId" />
    </section>

    <section aria-label="STRM生成配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">STRM生成配置</div>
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
import ShareStrmCleaner from "../dashboard/ShareStrmCleaner.vue";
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
const emit = defineEmits(["save"])
</script>
