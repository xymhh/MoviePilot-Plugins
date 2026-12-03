<!-- 3.9.1：分享清理独立组（复刻原型分享清理页：分享 STRM 失效清理 /
  清理设置）。工作台 STRM 页与设置弹窗 STRM 生成共用同一份。
  - 启用开关与 7 个清理设置键直接绑 config（后端 core/config.py
    已有默认值与白名单；本轮不新增 FieldSpec 定义，行文案取后端
    注释口径：清理目录空=本地资源根目录，删除模式 confirm 进待
    确认队列 / immediate 直接删，定时默认关）。
  - 扫描/执行不另起端点调用：立即扫描 / 立即执行清理只发事件，
    由挂载方调它自己挂的 ShareStrmCleaner（slot 里，见 StrmTab /
    Config.vue）暴露的 runScan / runExecute；清理卡片只挂一份，
    不在组里再包一个。
  - 根 scope 向主题同步注册（同 SearchChannelsPage），否则暗色宿主
    下本页卡片恒为浅色；新增的 csx-scope 根计入主题测试的总数
    （tests/test_csx_theme_3_8_4.py 的 EXPECTED_SCOPE_ROOT_COUNT
    11→12，见最终报告）。 -->
<template>
  <div ref="shareCleanupScopeRef" class="csx-scope share-cleanup-section">
    <AppleSettingsGroup title="分享 STRM 失效清理" icon="mdi-broom">
      <AppleSettingsRow title="启用分享 STRM 失效清理" description="定期扫描分享 STRM，失效的按清理设置处理">
        <v-switch
          :model-value="Boolean(config.share_strm_cleanup_enabled)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.share_strm_cleanup_enabled = $event" />
      </AppleSettingsRow>
      <AppleSettingsRow title="立即扫描" description="立即扫描一次分享 STRM 失效情况">
        <v-btn variant="tonal" size="small" @click="emit('scan-cleanup')">立即扫描</v-btn>
      </AppleSettingsRow>
      <AppleSettingsRow
        title="立即执行清理"
        description="执行待确认批次的清理（无待确认批次时不做事）"
        :no-border="true">
        <v-btn variant="tonal" size="small" @click="emit('execute-cleanup')">立即执行清理</v-btn>
      </AppleSettingsRow>
    </AppleSettingsGroup>

    <AppleSettingsGroup title="清理设置" icon="mdi-tune">
      <div class="cleanup-field">
        <label class="cleanup-label">清理周期</label>
        <v-text-field
          :model-value="config.share_strm_cleanup_cron ?? '0 5 * * 0'"
          placeholder="0 5 * * 0"
          variant="outlined"
          density="compact"
          hide-details
          @update:model-value="config.share_strm_cleanup_cron = $event" />
        <div class="cleanup-hint">cron 表达式，默认每周日 05:00；清理开关关着时不定时跑。</div>
      </div>
      <div class="cleanup-field">
        <label class="cleanup-label">清理目录</label>
        <v-textarea
          :model-value="(config.share_strm_cleanup_paths || []).join('\n')"
          placeholder="每行一个目录，留空=本地资源根目录"
          variant="outlined"
          density="compact"
          hide-details
          rows="2"
          auto-grow
          @update:model-value="updatePaths($event)" />
        <div class="cleanup-hint">留空=本地资源根目录。</div>
      </div>
      <div class="cleanup-field">
        <label class="cleanup-label">删除模式</label>
        <v-select
          :model-value="config.share_strm_cleanup_delete_mode || 'confirm'"
          :items="deleteModeItems"
          variant="outlined"
          density="compact"
          hide-details
          @update:model-value="config.share_strm_cleanup_delete_mode = $event" />
        <div class="cleanup-hint">confirm 进待确认队列（默认），immediate 直接删。</div>
      </div>
      <AppleSettingsRow title="删除同名 NFO" description="清理失效 STRM 时一并删除同名 .nfo" :no-border="false">
        <v-switch
          :model-value="Boolean(config.share_strm_cleanup_delete_nfo)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.share_strm_cleanup_delete_nfo = $event" />
      </AppleSettingsRow>
      <AppleSettingsRow title="删除空目录" description="清理后删掉空的分享目录">
        <v-switch
          :model-value="Boolean(config.share_strm_cleanup_delete_empty_dirs)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.share_strm_cleanup_delete_empty_dirs = $event" />
      </AppleSettingsRow>
      <AppleSettingsRow title="删除整理记录" description="清理后删除对应的整理记录">
        <v-switch
          :model-value="Boolean(config.share_strm_cleanup_delete_organize_records)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.share_strm_cleanup_delete_organize_records = $event" />
      </AppleSettingsRow>
      <AppleSettingsRow title="登记缺失媒体" description="清理后把缺失的媒体登记下来" :no-border="true">
        <v-switch
          :model-value="Boolean(config.share_strm_cleanup_register_missing_media)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.share_strm_cleanup_register_missing_media = $event" />
      </AppleSettingsRow>
    </AppleSettingsGroup>

    <slot />
  </div>
</template>

<script setup>
import { ref } from "vue"
import AppleSettingsGroup from "../ui/AppleSettingsGroup.vue"
import AppleSettingsRow from "../ui/AppleSettingsRow.vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
})
const emit = defineEmits(["scan-cleanup", "execute-cleanup"])

// 3.8.4：根 scope 须向主题同步注册（同 SearchChannelsPage），否则暗色宿主
// 下本页卡片恒为浅色。
const shareCleanupScopeRef = ref(null)
useCsxHostTheme(shareCleanupScopeRef)

const deleteModeItems = [
  { title: "进待确认队列", value: "confirm" },
  { title: "直接删除", value: "immediate" },
]

function updatePaths(value) {
  props.config.share_strm_cleanup_paths = String(value || "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
}
</script>

<style scoped>
.share-cleanup-section {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.cleanup-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 16px;
}

.cleanup-label {
  font-size: 0.81rem;
  font-weight: 600;
}

.cleanup-hint {
  font-size: 0.76rem;
  color: var(--csx-text-secondary);
}
</style>
