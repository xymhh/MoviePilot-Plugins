<!-- 3.9.8：下载转存页是原型扁平 6 组（顺序即原型顺序），6 组全在本
  组件一个根 flex 容器里渲染：前 3 组（下载与直存 / 链接直达转存 /
  下载支持的网盘）手写，后 3 组（转存控制 / 本地路径与 STRM / 转存
  目录）由内层 ConfigSection 按 section（tabFields.js 下载页签）
  渲染；挂载方（工作台 DownloadTab / SubscribeTab、设置页 Config.vue）
  只挂本组件，不再另行渲染后 3 组。
  - 下载与直存：非 115 资源下载到本地 / 115 分享直存转存目录两开关，
    分别绑后端键 download_non115_to_local / share_direct_to_staging
    （默认 True；只补开关形态，后端路由定死不变）。
  - 下载支持的网盘 7 个：盘名用原型全名（115网盘/123云盘/夸克/
    阿里云盘/光鸭/天翼云盘/移动云盘），行描述用“原型 desc · 字段名”；
    各行带登录状态（只认后端 accounts[].connected，3.9.6/3.9.7 已修，
    不认 logged_in/configured/status，无条目只显示“未登录”，不编造
    “已填凭证”），点开是各自凭证页（Cookie/Token 密码框 + 扫码登录
    + 测试连接；115 标直存目标，凭证与网盘驱动页共用同一份 cookies 键；
    115 凭证页不放上传代理——代理只在网盘驱动页）。
  - 凭证键以后端 drive/<盘>/definition.py 为准（已逐盘核对）：
    115 cookies；123 p123_token；夸克 quark_cookie；阿里云盘
    alipan_access_token / alipan_refresh_token（原型 §3.4 简写
    access_token/refresh_token，后端键带 alipan_ 前缀，以后端为准）；
    光鸭 4 项（access/refresh_token + client_id + device_id）；
    天翼 3 项（cookie + access/refresh_token）；移动云盘
    yun139_authorization。
  - 链接直达转存：分享链接输入框 + 立即转存按钮，直存到转存目录
    /Alist/影视/moviepilot/转存/；走 POST plugin/{id}/transfer/share
    （share_url，wait 等终态）。
  - 扫码区按原型是 SVG 二维码占位图（qrPlaceholderSvg，21×21
    种子伪随机格 + 3 个定位方块），原型本身就是占位图，不是真码；
    点“扫码登录”走真实扫码（emit('scan') → Config.vue 的
    QrCodeDialog，GET /qrcode + POST /qrcode/check），占位图只作
    凭证页内的占位展示并明确标注，不伪造真码。
  - 测试连接：emit('refresh-account', 'drive:<盘>')，走真实
    POST /account/refresh（key=drive:<盘>，后端 _cached_account_info
    逐盘刷新）；无独立逐盘测试端点，复用账号刷新是规格 §3.6 认可
    的过渡做法。
  - 转存控制（动漫优先下载合集、跳过其他季目录、跨季路径守卫、
    媒体库已存在时跳过转存）与订阅范围整组在订阅管理页，不在本页。 -->
<template>
  <div ref="downloadTransferScopeRef" class="csx-scope download-transfer-page">
    <!-- 3.9.1：原型下载转存页第一组。两开关只绑后端键（默认 True），
      不新增字段定义；后端路由定死不变（非 115 下本地、115 直存）。 -->
    <!-- 3.9.12：一卡一组（.sgroup-card，见 csx-prototype.css 3.9.12 区）。 -->
    <div class="sgroup">
      <div class="sgroup-card">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5" /><path d="M4 19.5h16" /></svg></span>
        <h3>下载与直存</h3>
        <span class="gsub">CSX 只负责下载与分享直存，不自己上传到 115</span>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">非 115 资源下载到本地</div>
          <div class="ld">夸克等来源下载到本地 /downloads/，由 MP 下载器监控 + 整理链搬到 115 媒体库</div>
        </div>
        <div class="ctl">
          <label class="switch">
            <input
              type="checkbox"
              :checked="config.download_non115_to_local !== false"
              @change="config.download_non115_to_local = $event.target.checked" />
            <span class="tr" />
          </label>
        </div>
      </div>
      <div class="srow">
        <div class="meta">
          <div class="lt">115 分享直存转存目录</div>
          <div class="ld">115 分享直接转存到转存目录，不落本地，之后由网盘整理归入媒体库</div>
        </div>
        <div class="ctl">
          <label class="switch">
            <input
              type="checkbox"
              :checked="config.share_direct_to_staging !== false"
              @change="config.share_direct_to_staging = $event.target.checked" />
            <span class="tr" />
          </label>
        </div>
      </div>
      </div>
    </div>

    <div class="sgroup">
      <div class="sgroup-card">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 1 0-5.7-5.7l-1.5 1.5" /><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 1 0 5.7 5.7L12.5 17" /></svg></span>
        <h3>链接直达转存</h3>
        <span class="gsub">粘贴 115 分享链接，跳过搜索直接转存到转存目录</span>
      </div>
      <div class="srow wide">
        <div class="meta">
          <div class="lt">分享链接</div>
          <div class="ld">直存到转存目录 /Alist/影视/moviepilot/转存/，再走网盘整理到媒体库</div>
        </div>
        <div class="ctl">
          <input
            v-model="shareLink"
            class="field mono"
            type="text"
            placeholder="粘贴 115 分享链接，如 https://115cdn.com/s/xxxx?password=0000"
            @keyup.enter="directTransfer" />
          <button
            type="button"
            class="btn primary sm"
            :disabled="!shareLink.trim() || transferring"
            @click="directTransfer">
            {{ transferring ? "转存中…" : "立即转存" }}
          </button>
        </div>
      </div>
      <div v-if="transferMessage" :class="['banner', transferOk ? 'success' : 'error', 'flat']">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
        <span>{{ transferMessage }}</span>
      </div>
      </div>
    </div>

    <div class="sgroup">
      <div class="sgroup-card">
      <div class="sgroup-head">
        <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11m0 0l-4.5-4.5M12 15l4.5-4.5" /><path d="M4 19.5h16" /></svg></span>
        <h3>下载支持的网盘</h3>
        <span class="gsub">7 个网盘 · 点开配置各盘凭证，支持 Cookie / Token / 扫码登录</span>
      </div>
      <div
        v-for="drive in drives"
        :key="drive.value"
        class="srow src-row"
        @click="openDriveSheet(drive.value)">
        <div class="meta">
          <div class="lt">{{ drive.title }}</div>
          <div class="ld">{{ drive.note }}</div>
        </div>
        <div class="ctl">
          <span v-if="drive.value === targetDrive" class="badge pink">直存目标</span>
          <span :class="['badge', accountState(drive.value) ? 'green' : 'red']">{{ loginStatusText(drive.value) }}</span>
          <span class="chev">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
          </span>
        </div>
      </div>
      <div class="banner info flat">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
        <span>115 是分享直存目标盘，凭证与「网盘驱动」页共用同一份 115 账号，在任一处修改都会同步到另一处。</span>
      </div>
      </div>
    </div>

    <!-- 3.9.4：后 3 组（转存控制 / 本地路径与 STRM / 转存目录）由内层
      ConfigSection 按 section 下发分组渲染，与前 3 组同处本组件根
      flex 容器，6 组扁平一列；3.9.12：hide-info-card 关掉内层子页
      顶部信息卡——它若出现会落在第 3 组之后、页中而不是页顶
      （本页的说明卡见第 3 组内原有的 115 蓝 banner）；内层 3 组
      的 bezel 卡由 ConfigSection 自己包。 -->
    <ConfigSection
      v-if="section"
      :section="section"
      :config="config"
      :options="options"
      :api="api"
      :hide-info-card="true"
      v-bind="$attrs"
      @scan="reEmit('scan')"
      @notify="reEmit('notify')" />

    <!-- 网盘凭证 SHEET（原型 openDriveSheet）。Teleport 到 body，避免被
      页签滚动容器裁剪；根节点自带 csx-scope + data-csx-theme。 -->
    <Teleport to="body">
      <div
        v-if="sheetVisible && sheetDrive"
        class="overlay csx-scope"
        :data-csx-theme="themeMode"
        @click.self="sheetVisible = false">
        <div class="sheet wide" role="dialog" aria-modal="true">
          <div class="sheet-head">
            <h3>{{ sheetDrive.title }} · 凭证配置</h3>
            <span v-if="sheetDrive.value === targetDrive" class="badge pink">直存目标</span>
            <span :class="['badge', accountState(sheetDrive.value) ? 'green' : 'red']">{{ loginStatusText(sheetDrive.value) }}</span>
            <button type="button" class="btn ghost icon sm" aria-label="关闭" @click="sheetVisible = false">✕</button>
          </div>
          <div class="sheet-body">
            <div v-if="sheetDrive.value === '115'" class="banner info flat">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
              <span>分享直存走这张盘，凭证与「网盘驱动」页共用同一份 115 账号，在任一处修改都会同步到另一处。</span>
            </div>
            <div class="sgroup">
              <div class="sgroup-card">
              <div class="sgroup-head">
                <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="15" r="4.5" /><path d="M11.5 11.5L20 3m-3.5 3.5L19 9m-5-1l2.5 2.5" /></svg></span>
                <h3>凭证配置</h3>
              </div>
              <div v-for="field in sheetDrive.fields" :key="field.key" class="drive-credential-field">
                <label class="drive-credential-label" :for="`drive-field-${field.key}`">{{ field.label }}</label>
                <input
                  :id="`drive-field-${field.key}`"
                  class="field mono"
                  :value="config[field.key] || ''"
                  :type="field.type === 'password' ? 'password' : 'text'"
                  :placeholder="field.placeholder || ''"
                  autocomplete="off"
                  @input="config[field.key] = $event.target.value" />
                <div v-if="field.hint" class="drive-credential-hint">{{ field.hint }}</div>
              </div>
              <div v-if="!sheetDrive.fields.length" class="banner info flat">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5" /><circle cx="12" cy="8" r="1.1" fill="currentColor" stroke="none" /></svg>
                <span>该网盘暂无凭证字段。</span>
              </div>
              </div>
            </div>
            <div class="sgroup">
              <div class="sgroup-card">
              <div class="sgroup-head">
                <span class="gi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3" /><path d="M4 9h16M4 15h16M9 4v16M15 4v16" /></svg></span>
                <h3>扫码登录</h3>
              </div>
              <div class="srow">
                <div class="meta">
                  <div class="lt">{{ qrButtonLabel(sheetDrive.value) }}</div>
                  <div class="ld">{{ qrTip(sheetDrive.value) }}</div>
                </div>
                <div class="ctl">
                  <button type="button" class="btn tonal sm" @click="emit('scan', sheetDrive.value)">扫码登录</button>
                  <button
                    type="button"
                    class="btn subtle sm"
                    :disabled="isRefreshingDrive(sheetDrive.value)"
                    @click="testConnection(sheetDrive.value)">
                    {{ isRefreshingDrive(sheetDrive.value) ? "测试中…" : "测试连接" }}
                  </button>
                </div>
              </div>
              <div class="drive-qr-wrap">
                <!-- 3.9.1：原型 qrPlaceholderSvg 的移植（21×21 种子伪随机格 +
                  3 个定位方块，aria-label="二维码占位图"）：原型本身就是
                  占位图，不是真码；白底框保证深色主题下也能看清。真码走
                  “扫码登录”按钮打开的 QrCodeDialog（GET /qrcode）。 -->
                <div class="drive-qr" v-html="sheetQrSvg" />
                <div class="drive-qr-tip">{{ qrTip(sheetDrive.value) }}</div>
                <div class="drive-qr-sub">扫码请点上方「扫码登录」，二维码在独立弹窗中显示；登录凭证会自动回填，无需手动粘贴。</div>
              </div>
              </div>
            </div>
          </div>
          <div class="sheet-foot">
            <span class="spacer" />
            <button type="button" class="btn ghost sm" @click="sheetVisible = false">关闭</button>
            <button type="button" class="btn primary sm" :disabled="savingSheet" @click="saveSheetCredentials">{{ savingSheet ? "保存中…" : "保存" }}</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, ref, useAttrs } from "vue"
import ConfigSection from "./ConfigSection.vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

// 3.9.4：其余 ConfigSection 属性与事件经 $attrs 透传（同
// SearchChannelsPage）；本页自己发出的事件（scan / notify / save）
// 在 defineEmits 里声明，内层 ConfigSection 的 scan / notify 显式转发。
// 注意：refresh-account 不在这里声明——它要留在 $attrs 里透传给内层
// ConfigSection，同时本页 testConnection() 直接 emit 它，由挂载方
// （Config.vue / 工作台页签）的 refreshAccount 处理（真实
// POST /account/refresh，key=drive:<盘>）。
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
const emit = defineEmits(["scan", "notify", "save", "credentials-saved"])

/** 内层 ConfigSection 事件显式转发（声明的事件不再进 $attrs）。 */
function reEmit(event) {
  return (...args) => emit(event, ...args)
}

// 3.8.4：根 scope 须向主题同步注册（同 DashboardPage），否则暗色宿主
// 下本页卡片恒为浅色；themeMode 给 Teleport 出去的凭证 SHEET 带主题。
const downloadTransferScopeRef = ref(null)
const { themeMode } = useCsxHostTheme(downloadTransferScopeRef)
const attrs = useAttrs()

// 挂载方正在刷新的账号（refreshingAccounts 透传进来时）：测试连接按钮
// 据此显示“测试中…”；父级 refreshAccount 本身也有防重入守卫。
function isRefreshingDrive(value) {
  const list = Array.isArray(attrs["refreshing-accounts"]) ? attrs["refreshing-accounts"] : []
  return list.map(String).includes(`drive:${value}`)
}

// 3.9.8：测试连接——真实动作，不是演示 toast。逐盘无独立测试端点，
// 复用 POST /account/refresh（key=drive:<盘>，见规格 §3.6），由挂载方
// 的 refreshAccount 执行并回写 options.accounts（徽标随之刷新）。
function testConnection(value) {
  emit("refresh-account", `drive:${value}`)
}

// 7 个盘（原型口径：全名 + 原型 desc · 字段名）；凭证键以后端
// core/config.py 白名单与 drive/<盘>/definition.py 为准。
const DRIVES = [
  {
    value: "115",
    title: "115网盘",
    note: "分享直存目标盘 · 凭证与网盘驱动页共用 · cookies",
    fields: [{ key: "cookies", label: "115 Cookie", type: "password", hint: "可直接填写或点击右侧二维码按钮扫码登录" }],
  },
  {
    value: "123",
    title: "123云盘",
    note: "Token 登录 · 支持 App 扫码 · p123_token",
    fields: [{ key: "p123_token", label: "123 Token", type: "password" }],
  },
  {
    value: "quark",
    title: "夸克",
    note: "Cookie 登录 · 支持夸克 App 扫码 · quark_cookie",
    fields: [{ key: "quark_cookie", label: "夸克 Cookie", type: "password" }],
  },
  {
    value: "alipan",
    title: "阿里云盘",
    note: "access_token / refresh_token · 支持 App 扫码 · alipan_access_token、alipan_refresh_token",
    fields: [
      { key: "alipan_access_token", label: "Access Token", type: "password" },
      { key: "alipan_refresh_token", label: "Refresh Token", type: "password" },
    ],
  },
  {
    value: "guangya",
    title: "光鸭",
    note: "Token + 客户端标识 · 支持扫码授权 · access_token、refresh_token、client_id、device_id",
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
    note: "Cookie / Token 登录 · 多种 App 扫码 · tianyi_cookie、access_token、refresh_token",
    fields: [
      { key: "tianyi_cookie", label: "天翼 Cookie", type: "password" },
      { key: "tianyi_access_token", label: "Access Token", type: "password" },
      { key: "tianyi_refresh_token", label: "Refresh Token", type: "password" },
    ],
  },
  {
    value: "yun139",
    title: "移动云盘",
    note: "authorization 授权 · 支持 App 扫码 · yun139_authorization",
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

const savingSheet = ref(false)

function openDriveSheet(value) {
  sheetDrive.value = drives.value.find((d) => d.value === value) || null
  if (sheetDrive.value) sheetVisible.value = true
}

// 2026-12-08 第 3 项：弹窗“保存”只写本盘凭证，不触发页面级全局保存。
// 做法：读服务端已保存配置做底（不带页面里未保存的其它改动），只覆盖
// 当前盘的凭证键，再走现有 config/save；成功后关弹窗、回写本地 config。
async function saveSheetCredentials() {
  if (!sheetDrive.value || savingSheet.value) return
  const drive = sheetDrive.value
  const updates = {}
  for (const field of drive.fields || []) {
    if (field?.key) updates[field.key] = props.config[field.key]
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
      throw new Error(result.message || "保存凭证失败")
    }
    Object.assign(props.config, updates)
    // 2026-12-08：保存后必须真的验证一次登录（115 用现有 account/refresh
    // → user_my_info 链），不能只关弹窗发提示；验证失败保留弹窗。
    if (drive.value === "115") {
      try {
        // 后端 config/save 已在保存后走 account/refresh → user_my_info
        // 验证并返回 verification；旧后端无该字段时前端再补一次。
        let verification = result.verification?.[drive.value]
        if (!verification) {
          const verify = unwrapResponse(
            await props.api.post(
              `plugin/${props.pluginId}/account/refresh`,
              { key: `drive:${drive.value}` },
            ),
          )
          if (verify.success === false) {
            throw new Error(verify.message || "登录验证失败")
          }
          const verifyData = verify.data?.data || verify.data || {}
          const account = verifyData.account || {}
          verification = {
            connected: Boolean(account.connected),
            account,
            error: account.error,
          }
        }
        if (verification.connected !== true) {
          throw new Error(
            verification.error
              || verification.account?.error
              || "登录验证失败：账号未连接",
          )
        }
        const userName = verification.account?.user?.name || "已连接"
        sheetVisible.value = false
        emit("credentials-saved", Object.keys(updates))
        emit("notify", `115 凭证已保存并登录成功：${userName}`, "success")
      } catch (verifyError) {
        emit(
          "notify",
          `凭证已保存，但登录验证失败：${verifyError?.message || verifyError}`,
          "error",
        )
        return
      }
    } else {
      sheetVisible.value = false
      emit("credentials-saved", Object.keys(updates))
      emit("notify", `${drive.title} 凭证已保存`, "success")
    }
  } catch (error) {
    emit("notify", `保存凭证失败：${error?.message || error}`, "error")
  } finally {
    savingSheet.value = false
  }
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
}

/* 链接直达行：输入框占满，按钮不拉伸（原型 .srow.wide .ctl > *{flex:1}
   会把按钮也拉宽，这里只让输入框伸展）。 */
.download-transfer-page .srow.wide .ctl .btn {
  flex: none;
}

.drive-credential-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 0;
}
.drive-credential-field + .drive-credential-field {
  border-top: 1px solid var(--hair2);
}

.drive-credential-label {
  font-size: 0.81rem;
  font-weight: 600;
}

.drive-credential-hint {
  font-size: 0.76rem;
  color: var(--text2);
}
</style>
