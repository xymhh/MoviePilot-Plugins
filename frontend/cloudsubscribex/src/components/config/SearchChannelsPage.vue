<!-- 3.8.0：搜索渠道子页（订阅同步分类下，复刻原型）。
  - 搜索顺序：12 种资源类型每行带开关（开才参与搜索，顺序只对开着的算；
    全部关掉显示真实 CSX 提示“请先在搜索顺序中选择至少一种资源类型”）。
    状态即 config.resource_type_order（后端 list，见 registry.py）。
  - 15 个搜索源：每行点开是各自真实配置页——字段照各源 definition.py 的
    get_config_groups 实搬（后端动态 schema，随 section.groups 下发，
    本页只按 subtab 分组渲染，不复制定义）。
  - 唯一例外 TG 频道：其 get_config_groups 返回空（推送型渠道，
    create_provider 返回 None），本页只留开关位并指去频道监控。
  - 通用设置（搜索代理 / 搜索性能 / 故障熔断）照常渲染。
  - 其余 ConfigSection 属性与事件经 $attrs 透传（inheritAttrs: false），
    Config.vue 挂载时按 ConfigSection 同一套写法传。 -->
<template>
  <div ref="searchChannelsScopeRef" class="csx-scope search-channels-page">
    <AppleSettingsGroup
      title="搜索顺序"
      icon="mdi-sort"
      footer-note="只有打开的类型才参与搜索；拖动上下箭头调整优先级，顺序只对打开的类型生效。">
      <AppleSettingsRow
        v-for="(type, index) in orderedTypes"
        :key="type.value"
        :title="type.title"
        :description="index < enabledCount ? `第 ${index + 1} 位` : '未参与搜索'"
        :no-border="index === orderedTypes.length - 1">
        <v-btn
          icon="mdi-chevron-up"
          variant="text"
          size="small"
          density="compact"
          :disabled="index === 0 || index >= enabledCount"
          title="上移一位"
          @click="moveType(type.value, -1)" />
        <v-btn
          icon="mdi-chevron-down"
          variant="text"
          size="small"
          density="compact"
          :disabled="index >= enabledCount - 1"
          title="下移一位"
          @click="moveType(type.value, 1)" />
        <v-switch
          :model-value="isTypeEnabled(type.value)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="toggleType(type.value, $event)" />
      </AppleSettingsRow>
      <div v-if="enabledCount === 0" class="csx-callout csx-callout--warn">
        <v-icon size="18" color="warning" icon="mdi-alert-circle-outline" />
        <span>请先在搜索顺序中选择至少一种资源类型</span>
      </div>
    </AppleSettingsGroup>

    <AppleSettingsGroup
      title="搜索渠道"
      icon="mdi-magnify"
      footer-note="点开每一行是该源的真实配置页；TG 频道是推送型渠道，没有配置项。">
      <AppleSettingsRow
        v-for="source in sources"
        :key="source.value"
        :title="source.title"
        :description="sourceHasGroups(source.value) ? '点开查看该源配置' : '推送型渠道，无配置项'"
        :subtray-open="openSource === source.value"
        :no-border="source.value === sources[sources.length - 1]?.value">
        <v-btn
          variant="text"
          size="small"
          :prepend-icon="openSource === source.value ? 'mdi-chevron-up' : 'mdi-chevron-down'"
          @click="openSource = openSource === source.value ? '' : source.value">
          {{ openSource === source.value ? "收起" : "配置" }}
        </v-btn>
        <template #subtray>
          <div v-if="sourceHasGroups(source.value)">
            <ConfigSection
              :section="sourceSection(source.value)"
              :config="config"
              :options="options"
              :api="api"
              v-bind="$attrs" />
          </div>
          <div v-else class="csx-callout csx-callout--info">
            <v-icon size="18" color="info" icon="mdi-information-outline" />
            <span>TG 频道是推送型渠道（get_config_groups 返回空），没有配置项； 频道列表由“频道监控”分组维护。</span>
            <v-btn variant="text" size="small" color="primary" @click="emit('goto-tg-monitor')">去频道监控</v-btn>
          </div>
        </template>
      </AppleSettingsRow>
      <div v-if="!sources.length" class="csx-callout csx-callout--info">
        <v-icon size="18" color="info" icon="mdi-information-outline" />
        <span>搜索渠道由后端动态下发，暂未加载到渠道列表。</span>
      </div>
    </AppleSettingsGroup>

    <AppleSettingsGroup v-if="commonGroups.length" title="通用设置" icon="mdi-tune">
      <ConfigSection
        :section="{ value: 'search-common', title: '通用设置', groups: commonGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs" />
    </AppleSettingsGroup>
  </div>
</template>

<script setup>
import { computed, ref } from "vue"
import AppleSettingsGroup from "../ui/AppleSettingsGroup.vue"
import AppleSettingsRow from "../ui/AppleSettingsRow.vue"
import ConfigSection from "./ConfigSection.vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

defineOptions({ inheritAttrs: false })

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  // 订阅同步 section：subtabs 含 common + 各源，groups 含搜索顺序等
  // 通用组与各源动态组（group.tab === 源 subtab 值）。
  section: { type: Object, required: true },
})
const emit = defineEmits(["goto-tg-monitor"])

// 3.8.4：根 scope 须向主题同步注册（同 DashboardPage），否则暗色宿主
// 下本页卡片恒为浅色。
const searchChannelsScopeRef = ref(null)
useCsxHostTheme(searchChannelsScopeRef)

// 12 种资源类型（原型口径；以后端 resourceTypes 下发的 items 为准，
// 未下发时用这份静态表兜底，value 与后端注册值一致）。
const FALLBACK_TYPES = [
  { title: "115", value: "115" },
  { title: "123", value: "123" },
  { title: "夸克", value: "quark" },
  { title: "阿里云盘", value: "alipan" },
  { title: "百度", value: "baidu" },
  { title: "UC", value: "uc" },
  { title: "天翼", value: "tianyi" },
  { title: "移动", value: "yun139" },
  { title: "光鸭", value: "guangya" },
  { title: "迅雷", value: "xunlei" },
  { title: "磁力链接", value: "magnet" },
  { title: "电驴链接", value: "ed2k" },
]

const orderField = computed(() => {
  for (const group of props.section?.groups || []) {
    const field = (group.fields || []).find((f) => f?.key === "resource_type_order")
    if (field) return field
  }
  return null
})

const allTypes = computed(() => {
  const items = Array.isArray(orderField.value?.items) ? orderField.value.items : []
  if (items.length) return items.map((i) => ({ title: i.title || i.name || i.value, value: i.value }))
  return FALLBACK_TYPES
})

const enabledOrder = computed(() => {
  const raw = props.config.resource_type_order
  if (!Array.isArray(raw)) return allTypes.value.map((t) => t.value)
  const known = new Set(allTypes.value.map((t) => t.value))
  return raw.map(String).filter((v) => known.has(v))
})

const enabledCount = computed(() => enabledOrder.value.length)

const orderedTypes = computed(() => {
  const enabled = new Set(enabledOrder.value)
  const byValue = new Map(allTypes.value.map((t) => [t.value, t]))
  const head = enabledOrder.value.map((v) => byValue.get(v)).filter(Boolean)
  const tail = allTypes.value.filter((t) => !enabled.has(t.value))
  return [...head, ...tail]
})

function isTypeEnabled(value) {
  return enabledOrder.value.includes(value)
}

function writeOrder(order) {
  props.config.resource_type_order = [...order]
}

function toggleType(value, on) {
  const order = enabledOrder.value.filter((v) => v !== value)
  if (on) order.push(value)
  writeOrder(order)
}

function moveType(value, delta) {
  const order = [...enabledOrder.value]
  const index = order.indexOf(value)
  const target = index + delta
  if (index < 0 || target < 0 || target >= order.length) return
  ;[order[index], order[target]] = [order[target], order[index]]
  writeOrder(order)
}

const sources = computed(() => (props.section?.subtabs || []).filter((t) => t?.value && t.value !== "common"))

const openSource = ref("")

function sourceGroups(value) {
  return (props.section?.groups || []).filter((g) => g?.tab === value)
}

function sourceHasGroups(value) {
  return sourceGroups(value).length > 0
}

function sourceSection(value) {
  const tab = (props.section?.subtabs || []).find((t) => t.value === value)
  return { value: `search-source-${value}`, title: tab?.title || value, groups: sourceGroups(value) }
}

const commonGroups = computed(() =>
  (props.section?.groups || []).filter((g) => g?.tab === "common" && g?.title !== "搜索顺序"),
)
</script>

<style scoped>
.search-channels-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
