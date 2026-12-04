<!-- 3.9.8：网盘驱动页签——复刻原型网盘驱动页（S7：115 账号 /
  上传引擎 / 上传调参 / 熔断与退避 / 上传代理 / 驱动测试 6 组）。
  体检卡（DoctorPanel）用原型双层卡 .card/.card-in 包起来；
  驱动配置走 TabConfigSection（字段定义与设置弹窗同一来源）；
  最后一组“驱动测试”用原型 .sgroup/.srow + .btn tonal，
  点按复用顶部体检面板的健康检查与 115 登录校验
  （DoctorPanel.runAndExpand，GET /doctor；独立 POST /drive/test
  端点不存在，见移植规格 §3.6 缺口 1）。props/emits 不变。 -->
<template>
  <div class="tab-pane drive-tab csx-scope">
    <div class="card">
      <div class="card-in">
        <DoctorPanel ref="doctorRef" :api="api" :plugin-id="pluginId" :auto-run="active" collapsible default-collapsed />
      </div>
    </div>

    <section aria-label="网盘驱动配置">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="14" rx="3" /><circle cx="16.8" cy="15.5" r="1.3" fill="currentColor" stroke="none" /><path d="M7 9.5h6" /></svg></span>
        <h3>网盘驱动配置</h3>
        <span class="gsub">115 账号 · 上传引擎 · 熔断与退避</span>
      </div>
      <TabConfigSection
        :api="api"
        :section="section"
        :config="config"
        :options="options"
        :dirty="dirty"
        :saving="saving"
        @save="emit('save')" />
    </section>

    <div class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 15a8.5 8.5 0 1 1 15 0" /><path d="M12 14l4-5" /><circle cx="12" cy="14.5" r="1.2" fill="currentColor" stroke="none" /></svg></span>
        <h3>驱动测试</h3>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">测试驱动</div>
          <div class="ld">模拟一次连通性与读写测试（复用智能体检）</div>
        </div>
        <div class="ctl">
          <button
            type="button"
            class="btn tonal sm"
            :disabled="testingDrive"
            @click="testDrive">
            {{ testingDrive ? "测试中…" : "测试驱动" }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import {ref} from "vue";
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

<style scoped>
.drive-tab section {
  margin-top: 22px;
}
.drive-tab .sgroup {
  margin-top: 22px;
}
</style>
