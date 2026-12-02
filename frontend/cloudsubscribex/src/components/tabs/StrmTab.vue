<template>
  <div class="tab-pane strm-tab">
    <!-- #46 §6：STRM 页第一版只有配置。STRM 生成/补齐状态没有聚合接口
      （现有接口只有配置字段与 strm/full_scan 执行端点），不造假数据；
      待后端补 STRM 状态聚合接口后这里再挂状态卡片。 -->
    <v-alert type="info" variant="tonal" density="compact">
      STRM 生成与补齐状态暂无聚合接口，本页先放 STRM 配置；全量校准可在下方配置里立即执行。
    </v-alert>

    <!-- #46 集成：分享 STRM 失效清理（STRM 方组件，后端 6 条 share_cleanup 端点
      已注册；props 与 DashboardPage/CheckinDashboard 同形）。 -->
    <section aria-label="分享 STRM 失效清理" class="mt-4">
      <ShareStrmCleaner :api="api" :plugin-id="pluginId" />
    </section>

    <section aria-label="STRM 配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">STRM 配置</div>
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
