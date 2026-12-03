<!-- 3.8.6：搜索渠道子页（订阅同步分类下，复刻原型搜索页，一模一样）。
  原型形态（搜索渠道页，6 组扁平列表，无横向 tab 条）：
  ①搜索缓存（启用搜索缓存开关）②搜索渠道（15 源各一行：源名 +
  配置组名 + “N 项配置” + 启用开关 + chevron，点行开 SHEET；
  底部“测试全部渠道”行）③搜索顺序（12 种资源类型每行带开关，
  下方附注当前参与搜索的优先级序列）④搜索代理 ⑤搜索性能
  ⑥故障熔断（④⑤⑥是三个独立扁平组，不收进“通用设置”）。
  TG 行按原型显示“TG 频道”（后端 subtab 标题是“频道监控”，
  本页显示时覆盖）。
  - 15 个搜索源：点行开 v-dialog SHEET（非行内展开）：sheet 头是
    “源名 · 搜索源配置”+ 已启用/已停用徽标，内含启用开关卡 + 该源
    各配置组（字段照各源 definition.py 的 get_config_groups 实搬，
    后端动态 schema，随 section.groups 下发，本页只按 subtab 分组
    渲染，不复制定义）+ 底部 测试搜索 / 关闭 / 保存（保存走现有
    保存链，不另起保存逻辑）。
  - 启用开关接线：源启用态在渠道库（channels.json），不是配置项；
    本页调既有渠道端点读/写（GET /channels，PUT /channels/{id}，
    无记录时 POST /channels 新建）；无记录的源按运行态视为停用。
  - 唯一例外 TG 频道：其 get_config_groups 返回空（推送型渠道），
    点行只给原型那句 toast 提示，不开 sheet；行内不放开关（TG 启用
    是逐频道，在频道监控里管），放“去频道监控”按钮。
  - “测试全部渠道”：对已启用的源逐个调既有 POST
    /channels/{id}/test 探活，汇总一次 notify；无渠道记录的源跳过。
  - 其余 ConfigSection 属性与事件经 $attrs 透传（inheritAttrs: false），
    Config.vue 挂载时按 ConfigSection 同一套写法传；本页自己从
    script 发出的事件（goto-tg-monitor / save / notify / test-source）
    在 defineEmits 里声明，并对内层 ConfigSection 显式转发
    test-source 与 notify（声明后它们不再进 $attrs）。 -->
<template>
  <div ref="searchChannelsScopeRef" class="csx-scope search-channels-page">
    <AppleSettingsGroup v-if="cacheGroups.length" title="搜索缓存" icon="mdi-cached">
      <ConfigSection
        :section="{ value: 'search-cache', title: '搜索缓存', groups: cacheGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </AppleSettingsGroup>

    <AppleSettingsGroup
      title="搜索渠道"
      icon="mdi-magnify"
      footer-note="点开每一行是该源的真实配置页；TG 频道是推送型渠道，没有配置项。">
      <AppleSettingsRow
        v-for="source in sources"
        :key="source.value"
        :title="displaySourceTitle(source.value)"
        :description="sourceDescription(source.value)"
        :no-border="source.value === sources[sources.length - 1]?.value"
        @click="openSourceRow(source.value)">
        <v-switch
          v-if="!isTgSource(source.value)"
          :model-value="isSourceEnabled(source.value)"
          color="primary"
          density="compact"
          hide-details
          :loading="togglingSource === source.value"
          :disabled="togglingSource === source.value"
          @click.stop
          @update:model-value="toggleSource(source.value, $event)" />
        <v-btn
          v-if="isTgSource(source.value)"
          variant="text"
          size="small"
          color="primary"
          @click.stop="emit('goto-tg-monitor')">
          去频道监控
        </v-btn>
        <v-icon v-if="sourceHasGroups(source.value)" icon="mdi-chevron-right" size="18" />
      </AppleSettingsRow>
      <div v-if="!sources.length" class="csx-callout csx-callout--info">
        <v-icon size="18" color="info" icon="mdi-information-outline" />
        <span>搜索渠道由后端动态下发，暂未加载到渠道列表。</span>
      </div>
      <AppleSettingsRow title="测试全部渠道" description="逐个测试已启用搜索源的连通性" :no-border="true">
        <v-btn
          variant="tonal"
          size="small"
          :loading="testingAll"
          :disabled="testingAll || !sources.length"
          @click="testAllSources">
          测试全部渠道
        </v-btn>
      </AppleSettingsRow>
    </AppleSettingsGroup>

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
          :disabled="index === 0"
          title="上移一位"
          @click="moveType(type.value, -1)" />
        <v-btn
          icon="mdi-chevron-down"
          variant="text"
          size="small"
          density="compact"
          :disabled="index === orderedTypes.length - 1"
          title="下移一位"
          @click="moveType(type.value, 1)" />
        <v-switch
          :model-value="isTypeEnabled(type.value)"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="toggleType(type.value, $event)" />
      </AppleSettingsRow>
      <div v-if="enabledCount > 0" class="csx-callout csx-callout--info">
        <span>当前参与搜索（按优先级）：{{ enabledNames.join(" → ") }}</span>
      </div>
      <div v-if="enabledCount === 0" class="csx-callout csx-callout--warn">
        <v-icon size="18" color="warning" icon="mdi-alert-circle-outline" />
        <span>请先在搜索顺序中选择至少一种资源类型</span>
      </div>
    </AppleSettingsGroup>

    <AppleSettingsGroup v-if="proxyGroups.length" title="搜索代理" icon="mdi-server-network">
      <ConfigSection
        :section="{ value: 'search-proxy', title: '搜索代理', groups: proxyGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </AppleSettingsGroup>

    <AppleSettingsGroup v-if="perfGroups.length" title="搜索性能" icon="mdi-speedometer">
      <ConfigSection
        :section="{ value: 'search-perf', title: '搜索性能', groups: perfGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </AppleSettingsGroup>

    <AppleSettingsGroup v-if="breakerGroups.length" title="故障熔断" icon="mdi-electric-switch">
      <ConfigSection
        :section="{ value: 'search-breaker', title: '故障熔断', groups: breakerGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </AppleSettingsGroup>

    <!-- 源配置 SHEET（原型 openSourceSheet）：启用开关卡 + 该源各配置组 +
      底部 测试搜索 / 关闭 / 保存。 -->
    <v-dialog
      v-model="sheetVisible"
      max-width="640"
      :content-class="dialogContentClass"
      @update:model-value="onSheetClosed">
      <v-card v-if="sheetSource" class="source-sheet-card">
        <v-card-title class="source-sheet-header d-flex align-center ga-2">
          <v-icon icon="mdi-magnify" color="primary" />
          {{ sheetSourceTitle }} · 搜索源配置
          <span :class="['csx-badge', isSourceEnabled(sheetSource) ? 'csx-badge--green' : 'csx-badge--neutral']">
            {{ isSourceEnabled(sheetSource) ? "已启用" : "已停用" }}
          </span>
          <v-spacer />
          <v-btn icon="mdi-close" size="small" variant="text" title="关闭" @click="sheetVisible = false" />
        </v-card-title>
        <v-card-text class="source-sheet-body">
          <AppleSettingsGroup title="启用开关" icon="mdi-power">
            <AppleSettingsRow
              :title="`启用 ${sheetSourceTitle}`"
              :description="sourceDescription(sheetSource)"
              :no-border="true">
              <v-switch
                :model-value="isSourceEnabled(sheetSource)"
                color="primary"
                density="compact"
                hide-details
                :loading="togglingSource === sheetSource"
                :disabled="togglingSource === sheetSource"
                @update:model-value="toggleSource(sheetSource, $event)" />
            </AppleSettingsRow>
          </AppleSettingsGroup>
          <ConfigSection
            :section="sourceSection(sheetSource)"
            :config="config"
            :options="options"
            :api="api"
            v-bind="$attrs"
            @test-source="reEmit('test-source')"
            @notify="reEmit('notify')" />
        </v-card-text>
        <v-card-actions class="source-sheet-footer">
          <v-btn variant="tonal" size="small" @click="emit('test-source', sheetSource)">测试搜索</v-btn>
          <v-spacer />
          <v-btn variant="text" size="small" @click="sheetVisible = false">关闭</v-btn>
          <v-btn color="primary" variant="flat" size="small" @click="emit('save')">保存</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from "vue"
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
const emit = defineEmits(["goto-tg-monitor", "save", "notify", "test-source"])

// 3.8.4：根 scope 须向主题同步注册（同 DashboardPage），否则暗色宿主
// 下本页卡片恒为浅色；dialogContentClass 给 SHEET 弹层兜住主题隔离。
const searchChannelsScopeRef = ref(null)
const { dialogContentClass } = useCsxHostTheme(searchChannelsScopeRef)

/** 内层 ConfigSection 事件显式转发（声明的事件不再进 $attrs）。 */
function reEmit(event) {
  return (...args) => emit(event, ...args)
}

// 12 种资源类型（原型口径；以后端 resourceTypes 下发的 items 为准，
// 未下发时用这份静态表兜底，value 与后端注册值一致，标题与后端
// RESOURCE_TYPE_DISPLAY 的 name 一致）。
const FALLBACK_TYPES = [
  { title: "115网盘", value: "115" },
  { title: "123网盘", value: "123" },
  { title: "夸克网盘", value: "quark" },
  { title: "阿里云盘", value: "alipan" },
  { title: "百度网盘", value: "baidu" },
  { title: "UC网盘", value: "uc" },
  { title: "天翼云盘", value: "tianyi" },
  { title: "移动云盘", value: "yun139" },
  { title: "光鸭网盘", value: "guangya" },
  { title: "迅雷网盘", value: "xunlei" },
  { title: "磁力链接", value: "magnet" },
  { title: "电驴链接", value: "ed2k" },
]

// 3.9.1：未配过 resource_type_order 时默认开启的 6 个（与后端
// DEFAULT_ENABLED_RESOURCE_TYPES 一致）；其余 6 个仍在顺序里占位。
const FALLBACK_ENABLED = ["115", "123", "quark", "alipan", "baidu", "magnet"]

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
  const known = new Set(allTypes.value.map((t) => t.value))
  if (!Array.isArray(raw)) return FALLBACK_ENABLED.filter((v) => known.has(v))
  return raw.map(String).filter((v) => known.has(v))
})

const enabledCount = computed(() => enabledOrder.value.length)

// 3.9.6 P0-6：会话内全表顺序（原型模型：一张 12 行定序表 + 每行开关，
// 开关原地切换、移动只禁首尾）。初始值 = 当前展示顺序（已启用序列 +
// 未参与项按 12 行定序）；后端 resource_type_order 只存已启用序列
// （成员即启用，见 search/types.py configured_resource_types），
// 全表顺序没有后端键可存，故只活在会话内。移动在全表内换位，已启用
// 序列取全表过滤出已启用项（变了才写配置）；开关回原位按本表排位
// 插回，已保存的自定义顺序不会被重置回定序。
const sortOrderRef = ref(null)
function fullOrder() {
  const canonical = allTypes.value.map((t) => t.value)
  if (!Array.isArray(sortOrderRef.value)) {
    // 初始全表：定序为骨架，已启用项按已保存顺序填进定序里属于已启用
    // 项的位置——未参与项保持定序排位，开关回原位才有据可依。
    const enabled = new Set(enabledOrder.value)
    const queue = [...enabledOrder.value]
    return canonical.map((v) => (enabled.has(v) ? queue.shift() : v))
  }
  const known = new Set(canonical)
  const kept = sortOrderRef.value.filter((v) => known.has(v))
  for (const v of canonical) if (!kept.includes(v)) kept.push(v)
  return kept
}

const orderedTypes = computed(() => {
  const enabled = new Set(enabledOrder.value)
  const byValue = new Map(allTypes.value.map((t) => [t.value, t]))
  const head = enabledOrder.value.map((v) => byValue.get(v)).filter(Boolean)
  const tail = allTypes.value.filter((t) => !enabled.has(t.value))
  // 尾部按会话内全表顺序重排；未动过时与 12 行定序一致。
  const rank = new Map(fullOrder().map((v, i) => [v, i]))
  tail.sort((a, b) => (rank.get(a.value) ?? 999) - (rank.get(b.value) ?? 999))
  return [...head, ...tail]
})

const enabledNames = computed(() => {
  const byValue = new Map(allTypes.value.map((t) => [t.value, t.title]))
  return enabledOrder.value.map((v) => byValue.get(v) || v)
})

function isTypeEnabled(value) {
  return enabledOrder.value.includes(value)
}

function writeOrder(order) {
  props.config.resource_type_order = [...order]
}

function toggleType(value, on) {
  const order = enabledOrder.value.filter((v) => v !== value)
  if (on) {
    // 回到它在全表里的位置：在已启用序列里插到第一个全表排位比它
    // 靠后的已启用项之前，没有则追加；不再掉到队尾。
    const rank = new Map(fullOrder().map((v, i) => [v, i]))
    const at = order.findIndex((v) => (rank.get(v) ?? 999) > (rank.get(value) ?? 999))
    if (at < 0) order.push(value)
    else order.splice(at, 0, value)
  }
  writeOrder(order)
}

function moveType(value, delta) {
  // 全表内换位（原型：移动只禁首尾）。已启用序列 = 全表过滤出已启用
  // 项，变了才写配置；未参与行移动时已启用序列不变，只改会话内全表
  // 顺序（resource_type_order 是已启用序列，写它改不了尾序）。
  const full = fullOrder()
  const index = full.indexOf(value)
  const target = index + delta
  if (index < 0 || target < 0 || target >= full.length) return
  ;[full[index], full[target]] = [full[target], full[index]]
  sortOrderRef.value = full
  const next = full.filter((v) => isTypeEnabled(v))
  const prev = enabledOrder.value
  if (next.length !== prev.length || next.some((v, i) => v !== prev[i])) writeOrder(next)
}

const sources = computed(() => (props.section?.subtabs || []).filter((t) => t?.value && t.value !== "common"))

function isTgSource(value) {
  return String(value || "").toLowerCase() === "tg_channel" || String(value || "").toLowerCase() === "tgchannels"
}

function sourceGroups(value) {
  return (props.section?.groups || []).filter((g) => g?.tab === value)
}

function sourceHasGroups(value) {
  return sourceGroups(value).length > 0
}

function sourceFieldCount(value) {
  return sourceGroups(value).reduce((n, g) => n + (g?.fields || []).length, 0)
}

function sourceDescription(value) {
  if (isTgSource(value)) return "推送型渠道，无配置项"
  const count = sourceFieldCount(value)
  if (!count) return "无独立配置项"
  const titles = sourceGroups(value).map((g) => g?.title).filter(Boolean)
  return titles.length ? `${titles.join("、")} · ${count} 项配置` : `${count} 项配置`
}

function sourceSection(value) {
  return { value: `search-source-${value}`, title: displaySourceTitle(value), groups: sourceGroups(value) }
}

const commonGroups = computed(() =>
  (props.section?.groups || []).filter((g) => g?.tab === "common" && g?.title !== "搜索顺序"),
)

const cacheGroups = computed(() => commonGroups.value.filter((g) => g?.title === "搜索缓存"))

// 3.9.1：原型扁平 6 组——代理/性能/熔断是三个独立组，不收进“通用设置”。
const proxyGroups = computed(() => commonGroups.value.filter((g) => g?.title === "搜索代理"))

const perfGroups = computed(() => commonGroups.value.filter((g) => g?.title === "搜索性能"))

const breakerGroups = computed(() => commonGroups.value.filter((g) => g?.title === "故障熔断"))

// -------------------------------------------------------------- 渠道库：源启用态
// 启用态唯一来源是渠道库（plugin.get_enabled_search_sources）；
// 无记录的源按运行态视为停用，打开开关时新建一条渠道记录。

async function channelRequest(method, url, body) {
  const handler = props.api?.[method]
  if (typeof handler !== "function") throw new Error(`宿主缺少 api.${method}`)
  const result = await handler.call(props.api, url, body)
  if (result && typeof result === "object" && "success" in result && result.success === false) {
    throw new Error(result.message || "请求失败")
  }
  return result?.data ?? result
}

const channelByType = ref(new Map())
const togglingSource = ref("")
const testingAll = ref(false)

async function loadChannels() {
  try {
    const data = await channelRequest("get", `plugin/${props.pluginId}/channels`)
    const map = new Map()
    for (const item of Array.isArray(data?.items) ? data.items : []) {
      const type = String(item?.type || "").toLowerCase()
      if (type && type !== "tg_channel" && !map.has(type)) {
        map.set(type, { id: item.id, enabled: Boolean(item.enabled) })
      }
    }
    channelByType.value = map
  } catch {
    // 渠道列表拉不到时开关按停用显示、点按再报错，不阻塞整页渲染。
    channelByType.value = new Map()
  }
}

function isSourceEnabled(value) {
  const record = channelByType.value.get(String(value || "").toLowerCase())
  return record ? Boolean(record.enabled) : false
}

function sourceTitle(value) {
  return (props.section?.subtabs || []).find((t) => t.value === value)?.title || value
}

// 3.9.1：行与弹层标题按原型显示“TG 频道”；后端 subtab 标题是
// “频道监控”（definition.py 的 name），只改显示，不改后端值与
// 渠道记录的 name。
function displaySourceTitle(value) {
  if (isTgSource(value)) return "TG 频道"
  return sourceTitle(value)
}

async function toggleSource(value, on) {
  const key = String(value || "").toLowerCase()
  if (!key || togglingSource.value) return
  togglingSource.value = value
  try {
    const record = channelByType.value.get(key)
    if (record?.id) {
      await channelRequest("put", `plugin/${props.pluginId}/channels/${record.id}`, { enabled: !!on })
    } else {
      await channelRequest("post", `plugin/${props.pluginId}/channels`, {
        type: key,
        name: sourceTitle(value),
        enabled: !!on,
      })
    }
    await loadChannels()
  } catch (error) {
    await loadChannels()
    emit("notify", `${displaySourceTitle(value)}${on ? "启用" : "停用"}失败：${error?.message || error}`, "error")
  } finally {
    togglingSource.value = ""
  }
}

async function testAllSources() {
  if (testingAll.value) return
  testingAll.value = true
  try {
    await loadChannels()
    const targets = sources.value.filter((s) => !isTgSource(s.value) && isSourceEnabled(s.value))
    if (!targets.length) {
      emit("notify", "没有已启用的搜索源可测试", "warning")
      return
    }
    const failed = []
    let ok = 0
    for (const target of targets) {
      const record = channelByType.value.get(String(target.value).toLowerCase())
      if (!record?.id) continue
      try {
        await channelRequest("post", `plugin/${props.pluginId}/channels/${record.id}/test`)
        ok += 1
      } catch (error) {
        failed.push(displaySourceTitle(target.value))
      }
    }
    if (failed.length) {
      emit("notify", `渠道测试完成：${ok} 个可用，${failed.length} 个失败（${failed.join("、")}）`, "error")
    } else {
      emit("notify", `渠道测试完成：${ok} 个搜索源全部可用`)
    }
  } finally {
    testingAll.value = false
  }
}

// -------------------------------------------------------------- 源 SHEET
const sheetVisible = ref(false)
const sheetSource = ref("")

const sheetSourceTitle = computed(() => (sheetSource.value ? displaySourceTitle(sheetSource.value) : ""))

function openSourceRow(value) {
  if (isTgSource(value)) {
    // 原型：TG 频道没有独立配置，频道列表在「频道监控 / TG 账号」分组维护。
    emit("notify", "TG 频道没有独立配置，频道列表在「频道监控 / TG 账号」分组维护", "info")
    return
  }
  if (!sourceHasGroups(value)) {
    emit("notify", "该源没有独立配置项", "info")
    return
  }
  sheetSource.value = value
  sheetVisible.value = true
}

function onSheetClosed(visible) {
  if (!visible) sheetSource.value = ""
}

onMounted(() => {
  void loadChannels()
})
</script>

<style scoped>
.search-channels-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.source-sheet-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.source-sheet-footer {
  padding: 12px 16px;
}
</style>
