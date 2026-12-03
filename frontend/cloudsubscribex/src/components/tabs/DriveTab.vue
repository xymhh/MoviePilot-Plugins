<template>
  <div class="tab-pane drive-tab">
    <!-- #46 §6：体检由「更多」菜单弹窗移到本页卡片（DoctorPanel），
      菜单入口已取消，不两处并存。 -->
    <v-card variant="outlined">
      <DoctorPanel ref="doctorRef" :api="api" :plugin-id="pluginId" :auto-run="active" collapsible default-collapsed />
    </v-card>

    <section aria-label="网盘驱动配置" class="mt-4">
      <div class="text-subtitle-1 mb-2">网盘驱动配置</div>
      <!-- 驱动 schema 是后端动态下发的（DriverRegistry.get_driver_schemas()，
        经 ui_options），只换挂载点；背压阈值等新字段由驱动实施方在
        definition.py 加 FieldSpec，本页动态渲染，不重复加。 -->
      <TabConfigSection
        :api="api"
        :section="section"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>

    <!-- 3.9.1：原型驱动页最后一组——复用顶部体检面板已有的健康检查
      与 115 登录校验（DoctorPanel.runAndExpand），不新增后端端点。 -->
    <AppleSettingsGroup title="驱动测试" icon="mdi-stethoscope" class="mt-4">
      <AppleSettingsRow title="测试驱动" description="模拟一次连通性与读写测试" :no-border="true">
        <v-btn
          variant="tonal"
          color="primary"
          size="small"
          :loading="testingDrive"
          :disabled="testingDrive"
          @click="testDrive">
          测试驱动
        </v-btn>
      </AppleSettingsRow>
    </AppleSettingsGroup>
  </div>
</template>

<script setup>
import {ref} from "vue";
import AppleSettingsGroup from "../ui/AppleSettingsGroup.vue";
import AppleSettingsRow from "../ui/AppleSettingsRow.vue";
import DoctorPanel from "../dialogs/DoctorPanel.vue";
import TabConfigSection from "./TabConfigSection.vue";

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  active: { type: Boolean, default: false },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  section: { type: Object, required: true },
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(["save"])

const doctorRef = ref(null)
const testingDrive = ref(false)

async function testDrive() {
  if (testingDrive.value) return
  testingDrive.value = true
  try {
    await doctorRef.value?.runAndExpand()
  } finally {
    testingDrive.value = false
  }
}
</script>
