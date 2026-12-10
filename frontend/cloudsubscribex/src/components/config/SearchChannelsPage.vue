<!-- 3.9.8：搜索渠道子页（订阅同步分类下，复刻原型搜索页）。
  原型形态（搜索渠道页，6 组扁平列表，无横向 tab 条）：
  ①搜索缓存（启用搜索缓存开关）②搜索渠道（15 源各一行：源名 +
  原型定制描述 + “N 项配置” + 启用开关 + chevron，点行开 SHEET；
  底部“测试全部渠道”行）③搜索顺序（12 种资源类型每行带开关与
  上下移，下方附注当前参与搜索的优先级序列）④搜索代理 ⑤搜索性能
  ⑥故障熔断（④⑤⑥是三个独立扁平组，不收进“通用设置”）。
  - 源顺序按原型（§3.3 表），不按后端 order 下发；计数口径为
    “字段数（不含测试行与源自身启用开关）”；描述用原型定制文案。
  - 15 个搜索源：点行开原型 SHEET（.overlay/.sheet，非 v-dialog）：
    sheet 头是“源名 · 搜索源配置”+ 已启用/已停用徽标，内含启用开关卡 +
    该源各配置组（字段照各源 definition.py 的 get_config_groups 实搬，
    后端动态 schema，随 section.groups 下发，本页只按 subtab 分组
    渲染，不复制定义；HDHive 20 项含 query_mode 条件显示树，由内层
    ConfigSection 按 show_condition 渲染）+ 底部 测试搜索 / 关闭 /
    保存（作用域内保存：只写当前源的配置键，不触发插件全局保存；
    见 saveSheetSource，与第 4 步凭证弹窗 saveSheetCredentials 同款）。
  - 启用开关接线：源启用态在渠道库（channels.json），不是配置项；
    本页调既有渠道端点读/写（GET /channels，PUT /channels/{id}，
    无记录时 POST /channels 新建）；无记录的源按运行态视为停用。
  - TG 频道例外：其 get_config_groups 返回空（推送型渠道），点行只给
    原型那句 toast 提示，不开 sheet；行内有启用开关（开关态 = 是否有
    已启用的 TG 频道记录，切换时批量改写这些记录）+ “频道监控”按钮
    指去频道监控（定稿：TG 例外只留开关并指去频道监控）。
  - “测试全部渠道”：对已启用的源逐个调既有 POST
    /channels/{id}/test 探活，汇总一次 notify；无渠道记录的源跳过。
  - 其余 ConfigSection 属性与事件经 $attrs 透传（inheritAttrs: false），
    Config.vue 挂载时按 ConfigSection 同一套写法传；本页自己从
    script 发出的事件（goto-tg-monitor / save / notify / test-source）
    在 defineEmits 里声明，并对内层 ConfigSection 显式转发
    test-source 与 notify（声明后它们不再进 $attrs）。 -->
<template>
  <div ref="searchChannelsScopeRef" class="csx-scope search-channels-page">
    <div v-if="cacheGroups.length" class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3" /><path d="M19.8 3.8v4h-4" /></svg></span>
        <h3>搜索缓存</h3>
      </div>
      <ConfigSection
        :hide-info-card="true"
        :section="{ value: 'search-cache', title: '搜索缓存', groups: cacheGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </div>

    <!-- 3.9.12：一卡一组（.sgroup-card，见 csx-prototype.css 3.9.12 区）。 -->
    <div class="sgroup">
      <div class="sgroup-card">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></svg></span>
        <h3>搜索渠道</h3>
        <span class="gsub">15 个搜索源 · 点开任一源，设置它自己的配置</span>
      </div>
      <div
        v-for="source in sources"
        :key="source.value"
        class="srow src-row"
        @click="openSourceRow(source.value)">
        <div class="meta">
          <div class="lt">{{ displaySourceTitle(source.value) }}</div>
          <div class="ld">{{ sourceDescription(source.value) }}</div>
        </div>
        <div class="ctl">
          <label v-if="!isTgSource(source.value)" class="switch" @click.stop>
            <input
              type="checkbox"
              :checked="isSourceEnabled(source.value)"
              :disabled="togglingSource === source.value"
              @change="toggleSource(source.value, $event.target.checked)" />
            <span class="tr" />
          </label>
          <template v-if="isTgSource(source.value)">
            <label class="switch" @click.stop>
              <input
                type="checkbox"
                :checked="isTgEnabled"
                :disabled="togglingTg"
                @change="toggleTg($event.target.checked)" />
              <span class="tr" />
            </label>
            <button type="button" class="btn tonal sm" @click.stop="emit('goto-tg-monitor')">频道监控</button>
          </template>
          <span v-if="sourceHasGroups(source.value)" class="chev">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
          </span>
        </div>
      </div>
      <div v-if="!sources.length" class="banner info flat">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
        <span>搜索渠道由后端动态下发，暂未加载到渠道列表。</span>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">测试全部渠道</div>
          <div class="ld">逐个测试已启用搜索源的连通性</div>
        </div>
        <div class="ctl">
          <button
            type="button"
            class="btn tonal sm"
            :disabled="testingAll || !sources.length"
            @click="testAllSources">
            {{ testingAll ? "测试中…" : "测试全部渠道" }}
          </button>
        </div>
      </div>
      </div>
    </div>

    <div class="sgroup">
      <div class="sgroup-card">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 7h9M18 7h1.5M5 12h3M12 12h7.5M5 17h11M20 17h-.5" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="12" r="2" /><circle cx="18" cy="17" r="2" /></svg></span>
        <h3>搜索顺序</h3>
        <span class="gsub">开关选中的类型才参与搜索，序号按开启项的优先级</span>
      </div>
      <div
        v-for="(type, index) in orderedTypes"
        :key="type.value"
        :class="['sort-item', { off: !isTypeEnabled(type.value) }]">
        <span class="rank">{{ isTypeEnabled(type.value) ? enabledOrder.indexOf(type.value) + 1 : "—" }}</span>
        <span class="sn">{{ type.title }}</span>
        <button
          type="button"
          class="mini-btn"
          :disabled="index === 0"
          aria-label="上移"
          @click="moveType(type.value, -1)">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 15l7-7 7 7" /></svg>
        </button>
        <button
          type="button"
          class="mini-btn"
          :disabled="index === orderedTypes.length - 1"
          aria-label="下移"
          @click="moveType(type.value, 1)">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 9l7 7 7-7" /></svg>
        </button>
        <label class="switch">
          <input
            type="checkbox"
            :checked="isTypeEnabled(type.value)"
            @change="toggleType(type.value, $event.target.checked)" />
          <span class="tr" />
        </label>
      </div>
      <div v-if="enabledCount > 0" class="sort-note">当前参与搜索（按优先级）：{{ enabledNames.join(" → ") }}</div>
      <div v-else class="sort-note warn">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4L2.8 19.5h18.4L12 4z" /><path d="M12 10v4.2" /><circle cx="12" cy="17" r="1" fill="currentColor" stroke="none" /></svg>
        <span>请先在搜索顺序中选择至少一种资源类型</span>
      </div>
      </div>
    </div>

    <div v-if="proxyGroups.length" class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="7" rx="2" /><rect x="4" y="13" width="16" height="7" rx="2" /><circle cx="8" cy="7.5" r="1" fill="currentColor" stroke="none" /><circle cx="8" cy="16.5" r="1" fill="currentColor" stroke="none" /></svg></span>
        <h3>搜索代理</h3>
      </div>
      <ConfigSection
        :hide-info-card="true"
        :section="{ value: 'search-proxy', title: '搜索代理', groups: proxyGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </div>

    <div v-if="perfGroups.length" class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 15a8.5 8.5 0 1 1 15 0" /><path d="M12 14l4-5" /><circle cx="12" cy="14.5" r="1.2" fill="currentColor" stroke="none" /></svg></span>
        <h3>搜索性能</h3>
      </div>
      <ConfigSection
        :hide-info-card="true"
        :section="{ value: 'search-perf', title: '搜索性能', groups: perfGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </div>

    <div v-if="breakerGroups.length" class="sgroup">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3.5l7.5 3v5.5c0 4.6-3.2 7.4-7.5 8.8C7.7 19.4 4.5 16.6 4.5 12V6.5L12 3.5z" /><path d="M9 11.8l2.2 2.2 4-4.3" /></svg></span>
        <h3>故障熔断</h3>
        <span class="gsub">连续失败时暂停该渠道</span>
      </div>
      <ConfigSection
        :hide-info-card="true"
        :section="{ value: 'search-breaker', title: '故障熔断', groups: breakerGroups }"
        :config="config"
        :options="options"
        :api="api"
        v-bind="$attrs"
        @test-source="reEmit('test-source')"
        @notify="reEmit('notify')" />
    </div>

    <!-- 源配置 SHEET（原型 openSourceSheet）：启用开关卡 + 该源各配置组 +
      底部 测试搜索 / 关闭 / 保存。Teleport 到 body，避免被页签滚动容器裁剪；
      根节点自带 csx-scope + data-csx-theme，原型变量在弹层内同样生效。 -->
    <Teleport to="body">
      <div
        v-if="sheetVisible && sheetSource"
        class="overlay csx-scope"
        :data-csx-theme="themeMode"
        @click.self="sheetVisible = false">
        <div class="sheet wide" role="dialog" aria-modal="true">
          <div class="sheet-head">
            <h3>{{ sheetSourceTitle }} · 搜索源配置</h3>
            <span :class="['badge', isSourceEnabled(sheetSource) ? 'green' : 'neutral']">
              {{ isSourceEnabled(sheetSource) ? "已启用" : "已停用" }}
            </span>
            <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="sheetVisible = false">✕</button>
          </div>
          <div class="sheet-body">
            <!-- 3.9.12：一卡一组（.sgroup-card，见 csx-prototype.css 3.9.12 区）。 -->
            <div class="sgroup">
              <div class="sgroup-card">
              <div class="sgroup-head">
                <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v8" /><path d="M6.3 6.5a8 8 0 1 0 11.4 0" /></svg></span>
                <h3>启用开关</h3>
              </div>
              <div class="srow">
                <div class="meta">
                  <div class="lt">启用 {{ sheetSourceTitle }}</div>
                  <div class="ld">{{ sourceDescription(sheetSource) }}</div>
                </div>
                <div class="ctl">
                  <label class="switch">
                    <input
                      type="checkbox"
                      :checked="isSourceEnabled(sheetSource)"
                      :disabled="togglingSource === sheetSource"
                      @change="toggleSource(sheetSource, $event.target.checked)" />
                    <span class="tr" />
                  </label>
                </div>
              </div>
              </div>
            </div>
            <ConfigSection
              :hide-info-card="true"
              :section="sourceSection(sheetSource)"
              :config="config"
              :options="options"
              :api="api"
              v-bind="$attrs"
              @test-source="reEmit('test-source')"
              @notify="reEmit('notify')" />
          </div>
          <div class="sheet-foot">
            <button type="button" class="btn tonal sm" @click="emit('test-source', sheetSource)">测试搜索</button>
            <span class="spacer" />
            <button type="button" class="btn ghost sm" @click="sheetVisible = false">关闭</button>
            <button type="button" class="btn primary sm" :disabled="savingSheet" @click="saveSheetSource">{{ savingSheet ? "保存中…" : "保存" }}</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from "vue"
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
// 下本页卡片恒为浅色；themeMode 给 Teleport 出去的 SHEET 弹层带主题。
const searchChannelsScopeRef = ref(null)
const { themeMode } = useCsxHostTheme(searchChannelsScopeRef)

/** 内层 ConfigSection 事件显式转发（声明的事件不再进 $attrs）。 */
function reEmit(event) {
  return (...args) => emit(event, ...args)
}

// -------------------------------------------------------------- 原型口径
// 3.9.8：源顺序与描述按原型 §3.3 表（不按后端 order 下发；后端 order
// 里海盗湾与 TG 同为 90，顺序不稳定）。描述是原型定制文案，不是组标题拼接。
const PROTOTYPE_SOURCE_ORDER = [
  "animegarden",
  "dian115",
  "hdhaven",
  "hdhive",
  "juying",
  "mikan",
  "online_docs",
  "pansou",
  "pianku",
  "pinglian",
  "piratebay",
  "seedhub",
  "tgchannels",
  "uindex",
  "woniu",
]
const SOURCE_DESCS = {
  animegarden: "动漫磁力 · 字幕组优先级与正则过滤",
  dian115: "积分源 · 浏览器仿真 Turnstile 登录",
  hdhaven: "积分源 · 账号登录",
  hdhive: "积分源 · WebAPI / OpenAPI 双模式",
  juying: "聚影 · 网页账号登录",
  mikan: "动漫磁力 · 蜜柑计划",
  online_docs: "在线文档 · 每个文档可选资源类型",
  pansou: "聚合搜索 · 频道与插件可限定",
  pianku: "片库 · 4k.pianku.online",
  pinglian: "盘链 · 网盘分享链接解析",
  piratebay: "海盗湾 · The Pirate Bay 磁力",
  seedhub: "SeedHub · 磁力",
  tgchannels: "推送型渠道 · 本身不声明配置字段",
  uindex: "UIndex · 磁力搜索",
  woniu: "蜗牛 · wn4k.com 账号登录",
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

const sources = computed(() => {
  const list = (props.section?.subtabs || []).filter((t) => t?.value && t.value !== "common")
  // 3.9.8：按原型顺序渲染；后端 order 未覆盖的新源排在最后（保持下发顺序）。
  const rank = new Map(PROTOTYPE_SOURCE_ORDER.map((v, i) => [String(v).toLowerCase(), i]))
  return [...list].sort((a, b) => {
    const ra = rank.get(String(a.value).toLowerCase())
    const rb = rank.get(String(b.value).toLowerCase())
    if (ra == null && rb == null) return 0
    if (ra == null) return 1
    if (rb == null) return -1
    return ra - rb
  })
})

function isTgSource(value) {
  return String(value || "").toLowerCase() === "tg_channel" || String(value || "").toLowerCase() === "tgchannels"
}

function sourceGroups(value) {
  return (props.section?.groups || []).filter((g) => g?.tab === value)
}

function sourceHasGroups(value) {
  return sourceGroups(value).length > 0
}

// 3.9.8：计数口径“字段数（不含测试行）”——排除 test_* 测试行与源自身
// 启用开关键（弹层里已有独立启用开关卡，不重复计）。账号状态行
// （*_account_info）是真实字段，计入。已按后端 definition.py 逐源核对：
// HDHive 22 键 − test − 开关 = 20 项；AnimeGarden/Mikan 10 − 2 = 8 项；
// Dian115 15 − 2 = 13 项（含后端新增的 lottery_enabled/lottery_count，
// 原型成稿时还没有这两项，故原型表写 11）；其余源同理以后端为准。
function sourceFieldCount(value) {
  const skip = new Set([String(value || "").toLowerCase()])
  return sourceGroups(value).reduce(
    (n, g) =>
      n +
      (g?.fields || []).filter((f) => {
        const key = String(f?.key || "")
        return key && !key.startsWith("test_") && !skip.has(key.toLowerCase())
      }).length,
    0,
  )
}

function sourceDescription(value) {
  if (isTgSource(value)) return SOURCE_DESCS.tgchannels
  const desc = SOURCE_DESCS[String(value || "").toLowerCase()]
  const count = sourceFieldCount(value)
  if (!count) return desc || "无独立配置项"
  return desc ? `${desc} · ${count} 项配置` : `${count} 项配置`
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
// TG 频道记录（type=tg_channel）：启用态是“逐频道”，行开关态 = 是否有
// 已启用的 TG 频道；切换时批量改写这些记录（真实渠道端点）。
const tgChannels = ref([])
const togglingTg = ref(false)

const isTgEnabled = computed(() => tgChannels.value.some((c) => c.enabled))

async function loadChannels() {
  try {
    const data = await channelRequest("get", `plugin/${props.pluginId}/channels`)
    const map = new Map()
    const tg = []
    for (const item of Array.isArray(data?.items) ? data.items : []) {
      const type = String(item?.type || "").toLowerCase()
      if (type === "tg_channel") {
        if (item?.id) tg.push({ id: item.id, enabled: Boolean(item.enabled) })
        continue
      }
      if (type && !map.has(type)) {
        map.set(type, { id: item.id, enabled: Boolean(item.enabled) })
      }
    }
    channelByType.value = map
    tgChannels.value = tg
  } catch {
    // 渠道列表拉不到时开关按停用显示、点按再报错，不阻塞整页渲染。
    channelByType.value = new Map()
    tgChannels.value = []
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

async function toggleTg(on) {
  if (togglingTg.value) return
  if (!tgChannels.value.length) {
    emit("notify", "暂无 TG 频道可启用，请先在频道监控添加频道", "info")
    return
  }
  togglingTg.value = true
  try {
    for (const channel of tgChannels.value) {
      await channelRequest("put", `plugin/${props.pluginId}/channels/${channel.id}`, { enabled: !!on })
    }
    await loadChannels()
  } catch (error) {
    await loadChannels()
    emit("notify", `TG 频道${on ? "启用" : "停用"}失败：${error?.message || error}`, "error")
  } finally {
    togglingTg.value = false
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
const savingSheet = ref(false)

const sheetSourceTitle = computed(() => (sheetSource.value ? displaySourceTitle(sheetSource.value) : ""))

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) return raw.data
  return raw || {}
}

// 2026-12-09：SHEET“保存”只写当前源的配置，不触发插件全局保存。
// 之前是 @click="emit('save')"，一路冒泡到 Config.vue 的 save()，
// 存的是整份 config 还弹全局“配置已保存并生效”，与第 4 步凭证弹窗
// 是同类问题。做法与 saveSheetCredentials 同款：只收当前源的字段键
// （跳过 test_* 测试行与源自身启用键——启用态在渠道库，不在配置
// 里），读服务端已保存配置做底（不带页面里未保存的其它改动），只覆
// 盖当前源的键，再走现有 config/save；成功后只回写这些键、关弹窗。
async function saveSheetSource() {
  if (!sheetSource.value || savingSheet.value) return
  const source = sheetSource.value
  const skip = new Set([String(source || "").toLowerCase()])
  const updates = {}
  for (const group of sourceGroups(source)) {
    for (const field of group?.fields || []) {
      const key = String(field?.key || "")
      if (!key || key.startsWith("test_") || skip.has(key.toLowerCase())) continue
      updates[key] = props.config[key]
    }
  }
  if (!Object.keys(updates).length) {
    sheetVisible.value = false
    return
  }
  savingSheet.value = true
  try {
    const raw = await props.api.get(`plugin/form/${props.pluginId}`)
    const data = raw?.data?.model ? raw.data : raw
    const base = data?.model
    if (!base || typeof base !== "object") {
      throw new Error("未能读取当前插件配置")
    }
    const payload = JSON.parse(JSON.stringify(base))
    Object.assign(payload, updates)
    const result = unwrapResponse(
      await props.api.post(`plugin/${props.pluginId}/config/save`, payload),
    )
    if (result.success === false) {
      throw new Error(result.message || "保存搜索源配置失败")
    }
    Object.assign(props.config, updates)
    sheetVisible.value = false
    emit("notify", `${displaySourceTitle(source)} 配置已保存`, "success")
  } catch (error) {
    emit("notify", `保存搜索源配置失败：${error?.message || error}`, "error")
  } finally {
    savingSheet.value = false
  }
}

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

watch(sheetVisible, (visible) => {
  if (!visible) sheetSource.value = ""
})

onMounted(() => {
  void loadChannels()
})
</script>

<style scoped>
.search-channels-page {
  display: flex;
  flex-direction: column;
}

/* 搜索顺序行：原型 .sort-item（rank 方块 + 名称 + 上下移 + 开关）。 */
.search-channels-page .sort-item .switch {
  margin-left: 2px;
}
</style>
