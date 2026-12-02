<template>
  <div class="tab-pane search-tab">
    <v-card variant="outlined">
      <v-card-item>
        <v-card-title class="text-subtitle-1">搜索入口</v-card-title>
        <v-card-subtitle>立即搜索全部订阅，或手动添加一条资源；下方是搜索配置</v-card-subtitle>
        <template #append>
          <v-btn
            variant="tonal"
            color="secondary"
            size="small"
            prepend-icon="mdi-link-variant-plus"
            @click="emit('manual-add')">
            手动添加
          </v-btn>
          <v-btn
            variant="flat"
            color="primary"
            size="small"
            prepend-icon="mdi-magnify"
            class="ml-2"
            @click="emit('immediate-search')">
            立即搜索
          </v-btn>
        </template>
      </v-card-item>
    </v-card>

    <!-- 3.7.5：搜索失败记录表已删（表组件与数据层一并删除，后端失败记录
      接口亦删，洗版入口除外）。 -->

    <section aria-label="搜索配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">搜索配置</div>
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
  "manual-add",
  "immediate-search",
])
</script>
