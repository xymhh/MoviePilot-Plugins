<!-- 3.9.8：分享清理独立组按复刻原型 S9 样式重做（2 组：分享 STRM 失效清理 /
  清理设置；行全部走原型 .srow + .switch/.field/.btn，立即执行清理是 danger）。
  字段说明：
  - 启用开关与清理设置键直接绑 config（后端 core/config.py
    已有默认值与白名单；行文案取后端注释口径：清理目录空=本地资源根目录，
    删除模式 confirm 进待确认队列 / immediate 直接删，定时默认关）。
  - 原型 S9 的清理设置只有 3 行（清理范围 / 立即扫描 / 立即执行清理），
    这里的清理周期/清理目录/删除模式/4 个删除开关是后端已有的真实键，
    按“262 键不得丢”保留在同一组内渲染（原型样式，内容多于原型）。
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
        <label class="switch">
          <input
            type="checkbox"
            :checked="Boolean(config.share_strm_cleanup_enabled)"
            @change="config.share_strm_cleanup_enabled = $event.target.checked">
          <span class="tr" />
        </label>
      </AppleSettingsRow>
      <AppleSettingsRow title="立即扫描" description="立即扫描一次分享 STRM 失效情况">
        <button type="button" class="btn tonal" @click="emit('scan-cleanup')">立即扫描</button>
      </AppleSettingsRow>
      <AppleSettingsRow
        title="立即执行清理"
        description="执行待确认批次的清理（无待确认批次时不做事）"
        :no-border="true">
        <button type="button" class="btn danger" @click="emit('execute-cleanup')">立即执行清理</button>
      </AppleSettingsRow>
    </AppleSettingsGroup>

    <AppleSettingsGroup title="清理设置" icon="mdi-tune">
      <AppleSettingsRow
        title="清理周期"
        description="cron 表达式，默认每周日 05:00；清理开关关着时不定时跑。"
        :wide-control="true">
        <input
          :value="config.share_strm_cleanup_cron ?? '0 5 * * 0'"
          type="text"
          class="field mono"
          placeholder="0 5 * * 0"
          @input="config.share_strm_cleanup_cron = $event.target.value">
      </AppleSettingsRow>
      <AppleSettingsRow
        title="清理目录"
        description="留空=本地资源根目录。"
        :wide-control="true">
        <textarea
          :value="(config.share_strm_cleanup_paths || []).join('\n')"
          class="field"
          rows="2"
          placeholder="每行一个目录，留空=本地资源根目录"
          @input="updatePaths($event.target.value)" />
      </AppleSettingsRow>
      <AppleSettingsRow
        title="删除模式"
        description="confirm 进待确认队列（默认），immediate 直接删。"
        :wide-control="true">
        <select
          :value="config.share_strm_cleanup_delete_mode || 'confirm'"
          class="field"
          @change="config.share_strm_cleanup_delete_mode = $event.target.value">
          <option
            v-for="item in deleteModeItems"
            :key="item.value"
            :value="item.value">
            {{ item.title }}
          </option>
        </select>
      </AppleSettingsRow>
      <AppleSettingsRow title="删除同名 NFO" description="清理失效 STRM 时一并删除同名 .nfo">
        <label class="switch">
          <input
            type="checkbox"
            :checked="Boolean(config.share_strm_cleanup_delete_nfo)"
            @change="config.share_strm_cleanup_delete_nfo = $event.target.checked">
          <span class="tr" />
        </label>
      </AppleSettingsRow>
      <AppleSettingsRow title="删除空目录" description="清理后删掉空的分享目录">
        <label class="switch">
          <input
            type="checkbox"
            :checked="Boolean(config.share_strm_cleanup_delete_empty_dirs)"
            @change="config.share_strm_cleanup_delete_empty_dirs = $event.target.checked">
          <span class="tr" />
        </label>
      </AppleSettingsRow>
      <AppleSettingsRow title="删除整理记录" description="清理后删除对应的整理记录">
        <label class="switch">
          <input
            type="checkbox"
            :checked="Boolean(config.share_strm_cleanup_delete_organize_records)"
            @change="config.share_strm_cleanup_delete_organize_records = $event.target.checked">
          <span class="tr" />
        </label>
      </AppleSettingsRow>
      <AppleSettingsRow title="登记缺失媒体" description="清理后把缺失的媒体登记下来" :no-border="true">
        <label class="switch">
          <input
            type="checkbox"
            :checked="Boolean(config.share_strm_cleanup_register_missing_media)"
            @change="config.share_strm_cleanup_register_missing_media = $event.target.checked">
          <span class="tr" />
        </label>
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
</style>
