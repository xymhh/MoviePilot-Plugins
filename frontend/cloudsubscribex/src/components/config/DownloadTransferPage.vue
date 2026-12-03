<!-- 3.9.4：下载转存页是原型扁平 6 组（顺序即原型顺序），6 组全在本
  组件一个根 flex 容器里渲染：前 3 组（下载与直存 / 链接直达转存 /
  下载支持的网盘）手写，后 3 组（转存控制 / 本地路径与 STRM / 转存
  目录）由内层 ConfigSection 按 section（tabFields.js 下载页签）
  渲染；挂载方（工作台 DownloadTab / SubscribeTab、设置页 Config.vue）
  只挂本组件，不再另行渲染后 3 组。3.9.2 的两半拼接已删——它在工作台
  订阅同步页（SubscribeTab transfer 子页）漏了“下载管理配置”子区
  标题，3.9.3 真机判未过。
  3.8.0：下载转存页（订阅同步分类下，复刻原型）。
  - 下载与直存（3.9.1 补回）：非 115 资源下载到本地 /
    115 分享直存转存目录两开关，分别绑后端键
    download_non115_to_local / share_direct_to_staging
    （默认 True；只补开关形态，后端路由定死不变）。
  - 下载支持的网盘 7 个：各行带登录状态，点开是各自凭证页
    （Cookie/Token 密码框 + 扫码登录按钮；115 标直存目标，凭证与网盘
    驱动页共用同一份 cookies 键；115 凭证页不放上传代理——代理只在
    网盘驱动页）。凭证键以后端 core/config.py 的白名单为准。
  - 链接直达转存：分享链接输入框 + 立即转存按钮，直存到转存目录
    /Alist/影视/moviepilot/转存/；走 3.8.0 新增端点
    POST plugin/{id}/transfer/share（share_url，wait 等终态）。
  - 扫码区按原型是 SVG 二维码占位图（qrPlaceholderSvg，21×21
    种子伪随机格 + 3 个定位方块），原型本身就是占位图，不是真码。
  - 转存控制（动漫优先下载合集、跳过其他季目录、跨季路径守卫、
    媒体库已存在时跳过转存）与订阅范围整组在订阅管理页，不在本页。
  - 3.8.6：凭证行从行内展开改成 v-dialog 弹层（原型 openDriveSheet，
    与搜索源 SHEET 同形）：sheet 头是“盘名 · 凭证配置”+ 直存目标/
    登录徽标，内含凭证配置组 + 扫码登录组（扫码登录按钮 + 二维码
    占位）+ 底部 关闭 / 保存（保存走现有保存链，不另起保存逻辑）。 -->
<template>
  <div ref="downloadTransferScopeRef" class="csx-scope download-transfer-page">
    <!-- 3.9.1：原型下载转存页第一组。两开关只绑后端键（默认 True），
      不新增字段定义；后端路由定死不变（非 115 下本地、115 直存）。 -->
    <AppleSettingsGroup
      title="下载与直存"
      icon="mdi-cloud-download-outline"
      footer-note="CSX 只负责下载与分享直存，不自己上传到 115">
      <AppleSettingsRow
        title="非 115 资源下载到本地"
        description="夸克等来源下载到本地 /downloads/，由 MP 下载器监控 + 整理链搬到 115 媒体库">
        <v-switch
          :model-value="config.download_non115_to_local !== false"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.download_non115_to_local = $event" />
      </AppleSettingsRow>
      <AppleSettingsRow
        title="115 分享直存转存目录"
        description="115 分享直接转存到转存目录，不落本地，之后由网盘整理归入媒体库"
        :no-border="true">
        <v-switch
          :model-value="config.share_direct_to_staging !== false"
          color="primary"
          density="compact"
          hide-details
          @update:model-value="config.share_direct_to_staging = $event" />
      </AppleSettingsRow>
    </AppleSettingsGroup>

    <AppleSettingsGroup
      title="链接直达转存"
      icon="mdi-link-variant-plus"
      footer-note="分享链接跳过搜索直接转存，直存到转存目录 /Alist/影视/moviepilot/转存/，再走网盘整理到媒体库。">
      <div class="direct-transfer">
        <v-text-field
          v-model="shareLink"
          label="分享链接"
          placeholder="粘贴 115 / 夸克 / 阿里等分享链接"
          variant="outlined"
          density="compact"
          hide-details
          clearable />
        <v-btn
          color="primary"
          variant="flat"
          :loading="transferring"
          :disabled="!shareLink.trim() || transferring"
          @click="directTransfer">
          立即转存
        </v-btn>
      </div>
      <div v-if="transferMessage" :class="['csx-callout', transferOk ? 'csx-callout--success' : 'csx-callout--error']">
        <span>{{ transferMessage }}</span>
      </div>
    </AppleSettingsGroup>

    <AppleSettingsGroup
      title="下载支持的网盘"
      icon="mdi-cloud-download-outline"
      footer-note="点开每一行填该盘凭证；115 是直存目标。">
      <AppleSettingsRow
        v-for="drive in drives"
        :key="drive.value"
        :title="drive.title"
        :description="drive.note"
        :no-border="drive.value === drives[drives.length - 1]?.value"
        @click="openDriveSheet(drive.value)">
        <template #badge>
          <span v-if="drive.value === targetDrive" class="csx-badge csx-badge--pink">直存目标</span>
        </template>
        <span :class="['csx-badge', loginBadgeClass(drive.value)]">{{ loginStatusText(drive.value) }}</span>
        <v-icon icon="mdi-chevron-right" size="18" />
      </AppleSettingsRow>
    </AppleSettingsGroup>

    <!-- 3.9.4：后 3 组（转存控制 / 本地路径与 STRM / 转存目录）由内层
      ConfigSection 按 section 下发分组渲染，与前 3 组同处本组件根
      flex 容器，6 组扁平一列；hide-fold-toolbar 关掉内层“3 组 +
      全部展开/全部收起”工具条，不让它把后 3 组标成独立小块。 -->
    <ConfigSection
      v-if="section"
      :section="section"
      :config="config"
      :options="options"
      :api="api"
      :hide-fold-toolbar="true"
      v-bind="$attrs"
      @scan="reEmit('scan')"
      @notify="reEmit('notify')" />

    <!-- 网盘凭证 SHEET（原型 openDriveSheet）。 -->
    <v-dialog v-model="sheetVisible" max-width="640" :content-class="dialogContentClass">
      <v-card v-if="sheetDrive" class="drive-sheet-card">
        <v-card-title class="drive-sheet-header d-flex align-center ga-2">
          <v-icon icon="mdi-cloud-download-outline" color="primary" />
          {{ sheetDrive.title }} · 凭证配置
          <span v-if="sheetDrive.value === targetDrive" class="csx-badge csx-badge--pink">直存目标</span>
          <span :class="['csx-badge', loginBadgeClass(sheetDrive.value)]">{{ loginStatusText(sheetDrive.value) }}</span>
          <v-spacer />
          <v-btn icon="mdi-close" size="small" variant="text" title="关闭" @click="sheetVisible = false" />
        </v-card-title>
        <v-card-text class="drive-sheet-body">
          <div v-if="sheetDrive.value === '115'" class="csx-callout csx-callout--info">
            <v-icon size="18" color="info" icon="mdi-information-outline" />
            <span>分享直存走这张盘，凭证与「网盘驱动」页共用同一份 115 账号，在任一处修改都会同步到另一处。</span>
          </div>
          <AppleSettingsGroup title="凭证配置" icon="mdi-key-outline">
            <div class="drive-credential">
              <div v-for="field in sheetDrive.fields" :key="field.key" class="drive-credential-field">
                <label class="drive-credential-label">{{ field.label }}</label>
                <v-text-field
                  :model-value="config[field.key] || ''"
                  :type="field.type === 'password' ? 'password' : 'text'"
                  :placeholder="field.placeholder || ''"
                  variant="outlined"
                  density="compact"
                  hide-details
                  autocomplete="off"
                  @update:model-value="config[field.key] = $event" />
                <div v-if="field.hint" class="drive-credential-hint">{{ field.hint }}</div>
              </div>
              <div v-if="!sheetDrive.fields.length" class="csx-callout csx-callout--info">
                <span>该网盘暂无凭证字段。</span>
              </div>
            </div>
          </AppleSettingsGroup>
          <AppleSettingsGroup title="扫码登录" icon="mdi-qrcode-scan">
            <AppleSettingsRow
              :title="qrButtonLabel(sheetDrive.value)"
              :description="qrTip(sheetDrive.value)"
              :no-border="true">
              <v-btn variant="tonal" size="small" prepend-icon="mdi-qrcode-scan" @click="emit('scan', sheetDrive.value)">
                扫码登录
              </v-btn>
            </AppleSettingsRow>
            <div class="drive-qr-placeholder">
              <!-- 3.9.1：原型 qrPlaceholderSvg 的移植（21×21 种子伪随机格 +
                3 个定位方块，aria-label="二维码占位图"）：原型本身就是
                占位图，不是真码；白底框保证深色主题下也能看清。 -->
              <div class="drive-qr" v-html="sheetQrSvg" />
              <span>二维码为原型占位图（扫码登录占位）。扫码确认后，登录凭证会自动回填到上一页的凭证字段，无需手动粘贴。</span>
            </div>
          </AppleSettingsGroup>
        </v-card-text>
        <v-card-actions class="drive-sheet-footer">
          <v-spacer />
          <v-btn variant="text" size="small" @click="sheetVisible = false">关闭</v-btn>
          <v-btn color="primary" variant="flat" size="small" @click="emit('save')">保存</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, ref } from "vue"
import AppleSettingsGroup from "../ui/AppleSettingsGroup.vue"
import AppleSettingsRow from "../ui/AppleSettingsRow.vue"
import ConfigSection from "./ConfigSection.vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

// 3.9.4：其余 ConfigSection 属性与事件经 $attrs 透传（同
// SearchChannelsPage）；本页自己发出的事件（scan / notify / save）
// 在 defineEmits 里声明，内层 ConfigSection 的 scan / notify 显式转发。
defineOptions({ inheritAttrs: false })

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
  config: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  // 下载页签 section（tabFields.js 的 download 项）：后 3 组
  // （转存控制 / 本地路径与 STRM / 转存目录）由内层 ConfigSection
  // 按它渲染；三个挂载方都传。
  section: { type: Object, default: null },
})
const emit = defineEmits(["scan", "notify", "save"])

/** 内层 ConfigSection 事件显式转发（声明的事件不再进 $attrs）。 */
function reEmit(event) {
  return (...args) => emit(event, ...args)
}

// 3.8.4：根 scope 须向主题同步注册（同 DashboardPage），否则暗色宿主
// 下本页卡片恒为浅色；dialogContentClass 给凭证 SHEET 弹层兜住主题隔离。
const downloadTransferScopeRef = ref(null)
const { dialogContentClass } = useCsxHostTheme(downloadTransferScopeRef)

// 7 个盘（原型口径）；凭证键以后端 core/config.py 白名单为准。
const DRIVES = [
  {
    value: "115",
    title: "115",
    note: "直存目标：分享直存与媒体库都在 115",
    fields: [{ key: "cookies", label: "115 Cookie", type: "password", hint: "可直接填写或点击右侧二维码按钮扫码登录" }],
  },
  {
    value: "123",
    title: "123",
    note: "123 网盘",
    fields: [{ key: "p123_token", label: "123 Token", type: "password" }],
  },
  {
    value: "quark",
    title: "夸克",
    note: "夸克网盘",
    fields: [{ key: "quark_cookie", label: "夸克 Cookie", type: "password" }],
  },
  {
    value: "alipan",
    title: "阿里云盘",
    note: "阿里云盘",
    fields: [
      { key: "alipan_access_token", label: "Access Token", type: "password" },
      { key: "alipan_refresh_token", label: "Refresh Token", type: "password" },
    ],
  },
  {
    value: "guangya",
    title: "光鸭",
    note: "光鸭网盘",
    fields: [
      { key: "guangya_access_token", label: "Access Token", type: "password" },
      { key: "guangya_refresh_token", label: "Refresh Token", type: "password" },
      { key: "guangya_client_id", label: "Client ID", placeholder: "留空使用默认客户端" },
      { key: "guangya_device_id", label: "Device ID", placeholder: "扫码登录后自动写入" },
    ],
  },
  {
    value: "tianyi",
    title: "天翼云盘",
    note: "天翼云盘",
    fields: [
      { key: "tianyi_cookie", label: "天翼 Cookie", type: "password" },
      { key: "tianyi_access_token", label: "Access Token", type: "password" },
      { key: "tianyi_refresh_token", label: "Refresh Token", type: "password" },
    ],
  },
  {
    value: "yun139",
    title: "移动",
    note: "移动云盘（139）",
    fields: [{ key: "yun139_authorization", label: "Authorization", type: "password" }],
  },
]

const drives = computed(() => {
  const known = new Set(DRIVES.map((d) => d.value))
  const fromOptions = Array.isArray(props.options.cloudDrives) ? props.options.cloudDrives : []
  const extra = fromOptions
    .filter((d) => d?.value && !known.has(d.value))
    .map((d) => ({ value: d.value, title: d.title || d.name || d.value, note: "", fields: [] }))
  return [...DRIVES, ...extra]
})

const targetDrive = computed(() => String(props.config.cloud_drive || "115"))

// 3.9.6 P0-3：后端 accounts 条目只用 connected 布尔（core/api/page.py
// drive scope 按 provider.key 键入，account.py _cached_account_info
// 缺省即 {connected: false}）；不认 logged_in / configured / status。
// 无条目或无 connected 信息时只显示“未登录”，不编造“已填凭证”/“未知”。
function accountState(value) {
  const accounts = props.options.accounts || props.options.searchAccounts || {}
  const entry = accounts?.[value]
  if (!entry || typeof entry !== "object") return false
  return entry.connected === true
}

function loginStatusText(value) {
  return accountState(value) ? "已登录" : "未登录"
}

function loginBadgeClass(value) {
  return accountState(value) ? "csx-badge--green" : "csx-badge--red"
}

// 扫码登录文案（原型 openDriveSheet 的 qrBtn / qrTip 口径）。
const QR_TEXT = {
  "115": { btn: "115客户端扫码登录", tip: "请使用 115 客户端 App 扫描二维码登录，扫码成功后凭证自动回填" },
  "123": { btn: "123云盘 App 扫码", tip: "请使用 123云盘 App 扫描二维码登录，扫码成功后凭证自动回填" },
  quark: { btn: "夸克 App 扫码", tip: "请使用夸克 App 扫描二维码登录，扫码成功后凭证自动回填" },
  alipan: { btn: "阿里云盘 App 扫码", tip: "请使用阿里云盘 App 扫描二维码登录，扫码成功后凭证自动回填" },
  guangya: { btn: "扫码授权", tip: "请使用光鸭云盘 App 扫描二维码授权，扫码成功后凭证自动回填" },
  tianyi: { btn: "小翼管家 / 支付宝 / 天翼云盘 App 扫码", tip: "请使用小翼管家 / 支付宝 / 天翼云盘 App 扫描二维码登录，扫码成功后凭证自动回填" },
  yun139: { btn: "中国移动云盘 App 扫码", tip: "请使用中国移动云盘 App 扫描二维码登录，扫码成功后凭证自动回填" },
}

function qrButtonLabel(value) {
  return QR_TEXT[value]?.btn || "扫码登录"
}

function qrTip(value) {
  return QR_TEXT[value]?.tip || "扫码成功后凭证自动回填"
}

// 3.9.1：原型 qrPlaceholderSvg 的逐行移植（种子 LCG + 21×21 格，
// 跳过 3 个 8×8 定位区；定位方块 7×7 描边 + 3×3 实心）。
// 种子取 11 + 盘序号 × 37（原型 openDriveQrSheet 同款公式），
// 同一盘每次渲染同一张占位图。不是真码，别当真码扫。
function qrPlaceholderSvg(seed) {
  let cells = ""
  let s = seed || 7
  const rnd = () => {
    s = (s * 1103515245 + 12345) % 2147483648
    return s / 2147483648
  }
  for (let y = 0; y < 21; y++) {
    for (let x = 0; x < 21; x++) {
      const inFinder = (x < 8 && y < 8) || (x > 12 && y < 8) || (x < 8 && y > 12)
      if (inFinder) continue
      if (rnd() > 0.52) cells += `<rect x="${x}" y="${y}" width="1" height="1"/>`
    }
  }
  const finder = (fx, fy) =>
    `<rect x="${fx}" y="${fy}" width="7" height="7" fill="none" stroke="#0f172a" stroke-width="1"/><rect x="${fx + 2}" y="${fy + 2}" width="3" height="3"/>`
  return `<svg viewBox="0 0 21 21" fill="#0f172a" aria-label="二维码占位图" role="img">${cells}${finder(0, 0)}${finder(14, 0)}${finder(0, 14)}</svg>`
}

const sheetQrSvg = computed(() => {
  if (!sheetDrive.value) return ""
  const index = DRIVES.findIndex((d) => d.value === sheetDrive.value.value)
  return qrPlaceholderSvg(11 + Math.max(index, 0) * 37)
})

// 3.9.3：凭证 SHEET 的状态（3.8.6 ee8d23c 引入，3.9.1 fb566f0 补
// sheetQrSvg 时误删这两行声明——此后 openDriveSheet 一点就报
// ReferenceError: sheetDrive is not defined，行点击无反应、弹层打
// 不开、占位图不见；模板的 v-model="sheetVisible" / v-if="sheetDrive"
// 同样取不到它们）。删谁都别删这两行。
const sheetVisible = ref(false)
const sheetDrive = ref(null)

function openDriveSheet(value) {
  sheetDrive.value = drives.value.find((d) => d.value === value) || null
  if (sheetDrive.value) sheetVisible.value = true
}

const shareLink = ref("")
const transferring = ref(false)
const transferMessage = ref("")
const transferOk = ref(false)

function unwrapResponse(raw) {
  if (raw?.data && typeof raw.data === "object" && "success" in raw.data) return raw.data
  return raw || {}
}

async function directTransfer() {
  const link = shareLink.value.trim()
  if (!link || transferring.value) return
  transferring.value = true
  transferMessage.value = ""
  try {
    // 链接直达转存（3.8.0 新增端点 POST /transfer/share）：
    // 分享链接跳过搜索直接转存到转存目录；wait 等终态。
    const result = unwrapResponse(
      await props.api.post(`plugin/${props.pluginId}/transfer/share`, {
        share_url: link,
        wait: true,
        wait_seconds: 120,
      }),
    )
    if (result.success === false) throw new Error(result.message || "转存失败")
    transferOk.value = true
    transferMessage.value = result.message || "已提交转存，直存到转存目录。"
    shareLink.value = ""
  } catch (error) {
    transferOk.value = false
    transferMessage.value = error?.message || String(error)
  } finally {
    transferring.value = false
  }
}
</script>

<style scoped>
.download-transfer-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.drive-credential {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.drive-credential-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.drive-credential-label {
  font-size: 0.81rem;
  font-weight: 600;
}

.drive-credential-hint {
  font-size: 0.76rem;
  color: var(--csx-text-secondary);
}

.drive-qr-placeholder {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 10px;
  padding: 14px;
  border: 1px dashed var(--csx-border-hairline);
  border-radius: 12px;
  font-size: 0.78rem;
  color: var(--csx-text-secondary);
  line-height: 1.5;
}

/* 3.9.1：占位二维码白底框（真码本就是深色块印白底，深色主题下也得是白底才看得清）。 */
.drive-qr {
  flex: 0 0 auto;
  width: 120px;
  padding: 8px;
  background: #fff;
  border-radius: 12px;
}

.drive-qr svg {
  display: block;
  width: 100%;
  height: auto;
}

.drive-sheet-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.drive-sheet-footer {
  padding: 12px 16px;
}

.direct-transfer {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.direct-transfer > :first-child {
  flex: 1 1 auto;
  min-width: 0;
}
</style>
