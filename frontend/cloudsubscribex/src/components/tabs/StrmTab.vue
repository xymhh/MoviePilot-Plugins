<template>
  <div class="tab-pane strm-tab">
    <!-- 3.7.6：顶部的“暂无聚合接口”横幅已删；本页只留分享 STRM 失效
      清理 + STRM生成配置。 -->

    <!-- 3.9.1：分享清理恢复为独立组（ShareCleanupSection：分享 STRM
      失效清理 / 清理设置两组；清理卡片仍是同一个 ShareStrmCleaner，
      经 slot 挂进来，只挂一份）。 -->
    <section aria-label="分享 STRM 失效清理" class="mt-4">
      <ShareCleanupSection
        :api="api"
        :plugin-id="pluginId"
        :config="config"
        @scan-cleanup="cleanerRef?.runScan()"
        @execute-cleanup="cleanerRef?.runExecute()">
        <ShareStrmCleaner ref="cleanerRef" :api="api" :plugin-id="pluginId" />
      </ShareCleanupSection>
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
import {ref} from "vue";
import ShareCleanupSection from "../config/ShareCleanupSection.vue";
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

const cleanerRef = ref(null)
</script>
