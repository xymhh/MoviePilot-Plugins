<template>
<div ref="tabContentRef" class="config-tab-content">
<!-- 二级子页切换：复刻原型.seg（pill 分段器）。原子页签条的左右箭头/
渐变遮罩/“更多”下拉已删——原型 segbar 就是一条可横滚的 pill。 -->
<div v-if="section.subtabs?.length" class="subtab-seg">
<div class="seg">
<button
v-for="tab in section.subtabs"
:key="tab.value"
type="button"
:class="{ active: activeSubtab === tab.value}"
@click="onSubtabClick(tab.value, $event)">
<v-icon v-if="tab.icon":icon="tab.icon" size="15" />
<span>{{ tab.title}}</span>
</button>
</div>
</div>
<!-- 3.9.12：子页顶部固定信息卡（115STRM .p115-callout--info 同款蓝卡：
  原型 .banner.info，图标 + 说明文字）。文案只取现成说明，不编新功能
  说明：section.description 优先，否则取本子页第一组第一个字段的
  hint，再取该组 group 的 hint，仍没有则不渲染（见 pageDescription）。
  卡片在滚动体之外（.config-section-scroll 之上），切页不滚动走。 -->
<div v-if="pageDescription" class="banner info flat page-info-card">
<v-icon icon="mdi-information-outline" size="16" />
<span>{{ pageDescription }}</span>
</div>
<div class="config-section-scroll">
<transition name="tab-fade" mode="out-in">
<div :key="activeSubtab || 'main'" class="subtab-pane">
<!-- 3.9.12：group-fold-toolbar 已删（原型之外，115STRM 没有它）；
  每组仍可点组头单独折叠（折叠记忆与“有修改”圆点不动）。 -->
<template v-for="(group, index) in visibleGroups" :key="group.title">
<!-- 高级组（defaultCollapsed）：复刻原型 details.adv——默认折叠，
summary“标题 · 高级选项”，展开态 summary 带蓝粉渐变底、chev 旋转。 -->
<details
v-if="group.defaultCollapsed"
class="adv"
:open="isGroupExpanded(group)">
<summary @click.prevent="toggleGroup(group)">
<span>{{ group.title}} · 高级选项</span>
<span class="chev">
<v-icon icon="mdi-chevron-down" size="15" />
</span>
</summary>
<div class="adv-body">
        <template v-for="field in group.fields" :key="field.key">
          <template v-if="isFieldVisible(group, field)">
            <!-- 行字段：标题左、控件右（原型 .srow；AppleSettingsRow 已按原型重做）。
              3.9.8：全部 Vuetify 输入组件（v-switch/v-select/v-text-field/
              v-textarea/v-combobox/v-autocomplete）改原生控件 + 原型类，
              绑定/事件/条件逻辑不变。 -->
            <AppleSettingsRow
              v-if="isRowField(field)"
              :title="field.label"
              :description="field.hint"
              :wide-control="isWideField(field)">
              <!-- 存储模块：原型是分段选择（S15），定义文件是 select 类型——
                这里按 key 特判渲染 .seg，不改定义文件。 -->
              <AppleSegmentedControl
                v-if="field.key === 'storage_module'"
                v-model="config[field.key]"
                :items="selectItems(field)" />
              <label
                v-else-if="field.type === 'switch'"
                class="switch">
                <input
                  type="checkbox"
                  v-model="config[field.key]"
                  :disabled="Boolean(field.disabled?.(config))">
                <span class="tr" />
              </label>
              <CronPicker
                v-else-if="field.type === 'cron'"
                v-model="config[field.key]"
                :disabled="Boolean(field.disabled?.(config))" />
              <MultiSelectDialogField
                v-else-if="(field.type === 'select' || field.type === 'multi-select') && field.multiple"
                hide-label
                v-model="config[field.key]"
                :field="field"
                :disabled="Boolean(field.disabled?.(config))"
                @load-options="emit('load-options', $event)"
                @refresh-options="emit('refresh-options', $event)" />
              <select
                v-else-if="field.type === 'select'"
                v-model="config[field.key]"
                class="field"
                :disabled="Boolean(field.disabled?.(config))">
                <option
                  v-if="!selectItems(field).length"
                  disabled>
                  无可用选项，请先在网盘管理中配置驱动
                </option>
                <option
                  v-for="opt in selectItems(field)"
                  :key="String(opt.value)"
                  :value="opt.value">
                  {{ opt.title }}
                </option>
              </select>
              <textarea
                v-else-if="field.type === 'textarea-list'"
                :value="listLinesText(config[field.key])"
                class="field"
                :rows="field.rows || 2"
                :placeholder="field.placeholder"
                :disabled="Boolean(field.disabled?.(config))"
                @input="config[field.key] = splitListLines($event.target.value)" />
              <textarea
                v-else-if="field.type === 'textarea-list'"
                :value="listLinesText(config[field.key])"
                class="field"
                :rows="field.rows || 2"
                :placeholder="field.placeholder"
                :disabled="Boolean(field.disabled?.(config))"
                @input="config[field.key] = splitListLines($event.target.value)" />
              <textarea
                v-else-if="field.type === 'textarea'"
                v-model="config[field.key]"
                class="field"
                rows="2"
                :placeholder="field.placeholder"
                :disabled="Boolean(field.disabled?.(config))" />
              <div v-else-if="field.type === 'combobox'" class="chips-wrap">
                <div class="chips">
                  <button
                    v-for="option in comboOptions(field)"
                    :key="option"
                    type="button"
                    class="chip"
                    :class="{ on: isChipOn(field, option) }"
                    @click="toggleChip(field, option)">
                    {{ option }}
                  </button>
                </div>
                <input
                  v-model="chipDraft[field.key]"
                  type="text"
                  class="field chip-add"
                  placeholder="输入后回车添加"
                  @keyup.enter="addChip(field)">
              </div>
              <div
                v-else-if="field.type === 'cloud-directory' || field.type === 'local-directory'"
                class="field-with-actions">
                <input
                  v-model="config[field.key]"
                  type="text"
                  class="field"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))">
                <button
                  type="button"
                  class="btn subtle sm"
                  @click="emit(
                    'browse-directory',
                    field.key,
                    field.driveProvider,
                    field.type === 'local-directory',
                    field.directoryDefaultPath,
                  )">
                  {{ field.type === 'local-directory' ? '选择' : '浏览网盘' }}
                </button>
              </div>
              <div v-else-if="field.type === 'proxy'" class="field-with-actions">
                <input
                  v-model="config[field.key]"
                  type="text"
                  :name="field.key"
                  autocomplete="off"
                  class="field"
                  :placeholder="field.placeholder">
                <button
                  type="button"
                  class="mini-btn"
                  title="测试代理连通性、延迟和出口"
                  :disabled="testingProxy || !hasText(config[field.key])"
                  @click="emit('test-proxy')">
                  <v-icon icon="mdi-lan-connect" size="13" />
                </button>
              </div>
              <div v-else-if="field.type === 'auto-subscribe-proxy'" class="field-with-actions">
                <input
                  v-model="config[field.key]"
                  type="text"
                  :name="field.key"
                  autocomplete="off"
                  class="field"
                  :placeholder="field.placeholder">
                <button
                  type="button"
                  class="mini-btn"
                  title="测试榜单代理连通性和延迟"
                  :disabled="testingAutoSubscribeProxy || !hasText(config[field.key])"
                  @click="emit('test-auto-subscribe-proxy')">
                  <v-icon icon="mdi-lan-connect" size="13" />
                </button>
              </div>
              <div v-else-if="field.type === 'number'" class="num-wrap">
                <input
                  v-model.number="config[field.key]"
                  type="number"
                  class="field"
                  :min="field.min"
                  :max="field.max"
                  :step="field.step"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))">
                <span v-if="field.suffix || field.unit" class="unit">{{ field.suffix || field.unit }}</span>
              </div>
              <div v-else class="field-with-actions">
                <textarea
                  v-if="field.type === 'text' && (field.key?.endsWith('_re') || String(field.label || '').includes('正则'))"
                  v-model="config[field.key]"
                  class="field"
                  rows="2"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))" />
                <input
                  v-else
                  v-model="config[field.key]"
                  :type="field.type === 'password' ? 'password' : field.type === 'time' ? 'time' : 'text'"
                  :name="field.key"
                  :autocomplete="field.type === 'password' ? 'new-password' : field.autocomplete || 'off'"
                  class="field"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))">
                <button
                  v-if="field.scanProvider"
                  type="button"
                  class="mini-btn"
                  title="扫码登录"
                  @click="emit('scan', field.scanProvider)">
                  <v-icon icon="mdi-qrcode-scan" size="13" />
                </button>
                <button
                  v-if="getAssociatedTestSource(group, field)"
                  type="button"
                  class="mini-btn"
                  :disabled="
                    !isTestSourceConfigured(getAssociatedTestSource(group, field).source) ||
                    (Boolean(testingSource) && testingSource !== getAssociatedTestSource(group, field).source)
                  "
                  :title="testSourceTitle(getAssociatedTestSource(group, field).source) || '测试搜索'"
                  @click="emit('test-source', getAssociatedTestSource(group, field).source)">
                  <v-icon icon="mdi-flask-outline" size="13" />
                </button>
              </div>
            </AppleSettingsRow>
            <AccountInfo
              v-else-if="field.type === 'account'"
              :account="getAccountInfo(field)"
              :compact="Boolean(field.compact)"
              :loading="refreshingAccounts.includes(field.accountKey)"
              :refreshable="Boolean(field.accountKey)"
              @refresh="emit('refresh-account', field.accountKey)" />
            <div v-else-if="field.type === 'info'" class="banner info flat">
              <v-icon icon="mdi-information-outline" size="16" />
              <div>
                <div class="banner-title">{{ field.label }}</div>
                <div v-for="line in field.lines || []" :key="line">• {{ line }}</div>
              </div>
            </div>
            <div v-else-if="field.type === 'media-library-webhook'" class="media-library-webhook">
              <div
                v-if="!(field.items || []).length"
                class="banner warn flat">
                <v-icon icon="mdi-alert-outline" size="16" />
                <span>尚未配置 Emby 媒体服务器，暂时无法生成通知地址。</span>
              </div>
              <template v-for="item in field.items || []" :key="item.value">
                <div class="webhook-label">{{ item.title || item.value }} Webhook URL</div>
                <div class="field-with-actions">
                  <input
                    :value="mediaLibraryWebhookUrl(field, item.value)"
                    type="text"
                    class="field mono"
                    readonly>
                  <button
                    type="button"
                    class="btn subtle sm"
                    title="复制 Webhook URL"
                    @click="emit('copy-text', mediaLibraryWebhookUrl(field, item.value))">
                    复制
                  </button>
                </div>
              </template>
            </div>
            <AppleSettingsRow
              v-else-if="field.type === 'test-source'"
              :description="field.hint">
              <button
                type="button"
                class="btn tonal"
                :disabled="
                  !isTestSourceConfigured(field.source) || (Boolean(testingSource) && testingSource !== field.source)
                "
                :title="testSourceTitle(field.source)"
                @click="emit('test-source', field.source)">
                {{ field.label }}
              </button>
            </AppleSettingsRow>
            <AppleSettingsRow
              v-else-if="field.type === 'test-auto-subscribe'"
              :description="field.hint">
              <button
                type="button"
                class="btn tonal"
                :disabled="
                  !isAutoSubscribeConfigured(field.provider) ||
                  (Boolean(testingAutoSubscribe) && testingAutoSubscribe !== field.provider)
                "
                :title="autoSubscribeTestTitle(field.provider)"
                @click="emit('test-auto-subscribe', field.provider)">
                {{ field.label }}
              </button>
            </AppleSettingsRow>
            <div v-else-if="field.type === 'hdhive-oauth'" class="hdhive-oauth-panel">
              <div class="hdhive-oauth-status">
                <span :class="['badge', config.hdhive_access_token ? 'green' : 'amber']">
                  {{ config.hdhive_access_token ? "已获取用户 Token" : "尚未完成用户授权" }}
                </span>
                <span class="hdhive-oauth-scope">授权范围：query unlock write</span>
              </div>
              <input
                v-if="config.hdhive_response_mode !== 'postmessage'"
                v-model="config.hdhive_oauth_callback"
                type="text"
                class="field"
                placeholder="授权完成后的完整回调 URL"
                :title="'请粘贴同时包含 code 和 state 的完整地址；插件会校验 state 后在服务端换取 Token。'" />
              <div class="hdhive-oauth-actions">
                <button
                  type="button"
                  class="btn tonal"
                  :disabled="Boolean(hdhiveOauthAction) && hdhiveOauthAction !== 'start'"
                  @click="emit('hdhive-oauth-start')">
                  打开 HDHive 授权页
                </button>
                <button
                  v-if="config.hdhive_response_mode !== 'postmessage'"
                  type="button"
                  class="btn tonal"
                  :disabled="Boolean(hdhiveOauthAction) || !String(config.hdhive_oauth_callback || '').trim()"
                  @click="emit('hdhive-oauth-exchange')">
                  校验回调并完成授权
                </button>
              </div>
            </div>
            <AppleSettingsRow
              v-else-if="field.type === 'cleanup-residue'"
              :description="field.hint">
              <button
                type="button"
                class="btn danger"
                :disabled="residueCleaning"
                @click="cleanupResidue(field)">
                {{ field.label }}
              </button>
            </AppleSettingsRow>
            <!-- 3.9.7 P1-11/P1-15：体检按钮字段（智能体检 / 驱动测试）——
              只发事件，由挂载方打开已有的 DoctorDialog（复用体检，
              不新开后端端点）；按钮文案取 field.label。 -->
            <AppleSettingsRow
              v-else-if="field.type === 'doctor'"
              :description="field.hint">
              <button
                type="button"
                :class="['btn', field.color === 'pink' ? 'pink' : 'tonal']"
                @click="emit('open-doctor')">
                {{ field.buttonText || field.label }}
              </button>
            </AppleSettingsRow>
            <!-- 3.9.7 P1-11：诊断导出按钮字段——GET 诊断包并下载为 JSON
              文件（与 cleanup-residue 同款：组件内自含调用 + notify）。 -->
            <AppleSettingsRow
              v-else-if="field.type === 'diagnostic-export'"
              :description="field.hint">
              <button
                type="button"
                class="btn tonal"
                :disabled="diagnosticExporting"
                @click="exportDiagnostic(field)">
                {{ field.buttonText || field.label }}
              </button>
            </AppleSettingsRow>
            <CheckinTimeline
              v-else-if="field.type === 'checkin-timeline'"
              :api="api"
              :providers="field.providers"
              :config="config"
              @result="emit('checkin-result', $event)" />
            <RegionMediaMapField
              v-else-if="field.type === 'region-media-map' || field.type === 'priority-order'"
              v-model="config[field.key]"
              :field="field" />
            <div v-else-if="field.type === 'online-documents'" class="online-documents">
              <div v-if="field.hint" class="online-documents-hint">{{ field.hint }}</div>
              <div
                v-for="(document, documentIndex) in onlineDocuments(field.key)"
                :key="documentIndex"
                class="online-document-row">
                <input
                  v-model="document.url"
                  type="text"
                  class="field"
                  placeholder="https://docs.qq.com/...">
                <MultiSelectDialogField
                  v-model="document.resource_types"
                  :field="{...field, label: '资源类型', items: onlineDocumentTypeItems(field)}"
                  hide-label
                  @load-options="emit('load-options', $event)"
                  @refresh-options="emit('refresh-options', $event)" />
                <button
                  type="button"
                  class="mini-btn"
                  title="在下方添加文档"
                  @click="addOnlineDocument(field.key, documentIndex)">
                  <v-icon icon="mdi-plus" size="13" />
                </button>
                <button
                  type="button"
                  class="mini-btn"
                  title="删除此文档"
                  @click="removeOnlineDocument(field.key, documentIndex)">
                  <v-icon icon="mdi-delete-outline" size="13" />
                </button>
              </div>
            </div>
            <SyncPathPairsField
              v-else-if="field.type === 'sync-path-pairs'"
              v-model="config[field.key]"
              :field="field"
              :disabled="Boolean(field.disabled?.(config))" />
          </template>
        </template>
</div>
</details>
<!-- 3.9.12：一卡一组（115STRM AppleSettingsGroup 同款 bezel 卡）：
  每组包进 .sgroup-card（白卡 + 组头进卡头 + 行分隔，token 见
  csx-prototype.css 3.9.12 区），组头与行本身不动；旧注释“组头在
  卡片之上”作废——组头现在卡片之内。 -->
<section v-else class="sgroup" v-show="visibleFieldsFor(group).length">
<div class="sgroup-card">
<div
v-if="!group.hideHeading"
class="sgroup-head group-heading group-heading--collapsible"
role="button"
tabindex="0"
:aria-expanded="isGroupExpanded(group)"
@click="toggleGroup(group)"
@keydown.enter.prevent="toggleGroup(group)"
@keydown.space.prevent="toggleGroup(group)">
<span v-if="group.icon" class="gi">
<v-icon:icon="group.icon" size="16" />
</span>
<h3>{{ group.title}}</h3>
<span v-if="group.hint" class="gsub":title="group.detail || undefined">
{{ group.hint}}
</span>
<div class="group-heading-right">
<span v-if="groupHasChanges(group)" class="group-modified-dot" title="本组有修改" />
<span class="group-field-count">{{ visibleFieldsFor(group).length}} 项</span>
<button
v-if="index === 0 && canResetCurrentSubtab"
type="button"
class="btn subtle sm"
:title="`仅恢复当前配置项为默认值`"
@click.stop="promptResetSubtab">
恢复默认值
</button>
<span class="group-fold-chevron">
<v-icon
:icon="isGroupExpanded(group)? 'mdi-chevron-down': 'mdi-chevron-right'"
size="18" />
</span>
</div>
</div>

<div v-show="isGroupExpanded(group)">
        <template v-for="field in visibleFieldsFor(group)" :key="field.key">
          <template v-if="isFieldVisible(group, field)">
            <!-- 行字段：标题左、控件右（原型 .srow；AppleSettingsRow 已按原型重做）。
              3.9.8：全部 Vuetify 输入组件（v-switch/v-select/v-text-field/
              v-textarea/v-combobox/v-autocomplete）改原生控件 + 原型类，
              绑定/事件/条件逻辑不变。 -->
            <AppleSettingsRow
              v-if="isRowField(field)"
              :title="field.label"
              :description="field.hint"
              :wide-control="isWideField(field)">
              <!-- 存储模块：原型是分段选择（S15），定义文件是 select 类型——
                这里按 key 特判渲染 .seg，不改定义文件。 -->
              <AppleSegmentedControl
                v-if="field.key === 'storage_module'"
                v-model="config[field.key]"
                :items="selectItems(field)" />
              <label
                v-else-if="field.type === 'switch'"
                class="switch">
                <input
                  type="checkbox"
                  v-model="config[field.key]"
                  :disabled="Boolean(field.disabled?.(config))">
                <span class="tr" />
              </label>
              <CronPicker
                v-else-if="field.type === 'cron'"
                v-model="config[field.key]"
                :disabled="Boolean(field.disabled?.(config))" />
              <MultiSelectDialogField
                v-else-if="(field.type === 'select' || field.type === 'multi-select') && field.multiple"
                hide-label
                v-model="config[field.key]"
                :field="field"
                :disabled="Boolean(field.disabled?.(config))"
                @load-options="emit('load-options', $event)"
                @refresh-options="emit('refresh-options', $event)" />
              <select
                v-else-if="field.type === 'select'"
                v-model="config[field.key]"
                class="field"
                :disabled="Boolean(field.disabled?.(config))">
                <option
                  v-if="!selectItems(field).length"
                  disabled>
                  无可用选项，请先在网盘管理中配置驱动
                </option>
                <option
                  v-for="opt in selectItems(field)"
                  :key="String(opt.value)"
                  :value="opt.value">
                  {{ opt.title }}
                </option>
              </select>
              <textarea
                v-else-if="field.type === 'textarea-list'"
                :value="listLinesText(config[field.key])"
                class="field"
                :rows="field.rows || 2"
                :placeholder="field.placeholder"
                :disabled="Boolean(field.disabled?.(config))"
                @input="config[field.key] = splitListLines($event.target.value)" />
              <textarea
                v-else-if="field.type === 'textarea'"
                v-model="config[field.key]"
                class="field"
                rows="2"
                :placeholder="field.placeholder"
                :disabled="Boolean(field.disabled?.(config))" />
              <div v-else-if="field.type === 'combobox'" class="chips-wrap">
                <div class="chips">
                  <button
                    v-for="option in comboOptions(field)"
                    :key="option"
                    type="button"
                    class="chip"
                    :class="{ on: isChipOn(field, option) }"
                    @click="toggleChip(field, option)">
                    {{ option }}
                  </button>
                </div>
                <input
                  v-model="chipDraft[field.key]"
                  type="text"
                  class="field chip-add"
                  placeholder="输入后回车添加"
                  @keyup.enter="addChip(field)">
              </div>
              <div
                v-else-if="field.type === 'cloud-directory' || field.type === 'local-directory'"
                class="field-with-actions">
                <input
                  v-model="config[field.key]"
                  type="text"
                  class="field"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))">
                <button
                  type="button"
                  class="btn subtle sm"
                  @click="emit(
                    'browse-directory',
                    field.key,
                    field.driveProvider,
                    field.type === 'local-directory',
                    field.directoryDefaultPath,
                  )">
                  {{ field.type === 'local-directory' ? '选择' : '浏览网盘' }}
                </button>
              </div>
              <div v-else-if="field.type === 'proxy'" class="field-with-actions">
                <input
                  v-model="config[field.key]"
                  type="text"
                  :name="field.key"
                  autocomplete="off"
                  class="field"
                  :placeholder="field.placeholder">
                <button
                  type="button"
                  class="mini-btn"
                  title="测试代理连通性、延迟和出口"
                  :disabled="testingProxy || !hasText(config[field.key])"
                  @click="emit('test-proxy')">
                  <v-icon icon="mdi-lan-connect" size="13" />
                </button>
              </div>
              <div v-else-if="field.type === 'auto-subscribe-proxy'" class="field-with-actions">
                <input
                  v-model="config[field.key]"
                  type="text"
                  :name="field.key"
                  autocomplete="off"
                  class="field"
                  :placeholder="field.placeholder">
                <button
                  type="button"
                  class="mini-btn"
                  title="测试榜单代理连通性和延迟"
                  :disabled="testingAutoSubscribeProxy || !hasText(config[field.key])"
                  @click="emit('test-auto-subscribe-proxy')">
                  <v-icon icon="mdi-lan-connect" size="13" />
                </button>
              </div>
              <div v-else-if="field.type === 'number'" class="num-wrap">
                <input
                  v-model.number="config[field.key]"
                  type="number"
                  class="field"
                  :min="field.min"
                  :max="field.max"
                  :step="field.step"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))">
                <span v-if="field.suffix || field.unit" class="unit">{{ field.suffix || field.unit }}</span>
              </div>
              <div v-else class="field-with-actions">
                <textarea
                  v-if="field.type === 'text' && (field.key?.endsWith('_re') || String(field.label || '').includes('正则'))"
                  v-model="config[field.key]"
                  class="field"
                  rows="2"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))" />
                <input
                  v-else
                  v-model="config[field.key]"
                  :type="field.type === 'password' ? 'password' : field.type === 'time' ? 'time' : 'text'"
                  :name="field.key"
                  :autocomplete="field.type === 'password' ? 'new-password' : field.autocomplete || 'off'"
                  class="field"
                  :placeholder="field.placeholder"
                  :disabled="Boolean(field.disabled?.(config))">
                <button
                  v-if="field.scanProvider"
                  type="button"
                  class="mini-btn"
                  title="扫码登录"
                  @click="emit('scan', field.scanProvider)">
                  <v-icon icon="mdi-qrcode-scan" size="13" />
                </button>
                <button
                  v-if="getAssociatedTestSource(group, field)"
                  type="button"
                  class="mini-btn"
                  :disabled="
                    !isTestSourceConfigured(getAssociatedTestSource(group, field).source) ||
                    (Boolean(testingSource) && testingSource !== getAssociatedTestSource(group, field).source)
                  "
                  :title="testSourceTitle(getAssociatedTestSource(group, field).source) || '测试搜索'"
                  @click="emit('test-source', getAssociatedTestSource(group, field).source)">
                  <v-icon icon="mdi-flask-outline" size="13" />
                </button>
              </div>
            </AppleSettingsRow>
            <AccountInfo
              v-else-if="field.type === 'account'"
              :account="getAccountInfo(field)"
              :compact="Boolean(field.compact)"
              :loading="refreshingAccounts.includes(field.accountKey)"
              :refreshable="Boolean(field.accountKey)"
              @refresh="emit('refresh-account', field.accountKey)" />
            <div v-else-if="field.type === 'info'" class="banner info flat">
              <v-icon icon="mdi-information-outline" size="16" />
              <div>
                <div class="banner-title">{{ field.label }}</div>
                <div v-for="line in field.lines || []" :key="line">• {{ line }}</div>
              </div>
            </div>
            <div v-else-if="field.type === 'media-library-webhook'" class="media-library-webhook">
              <div
                v-if="!(field.items || []).length"
                class="banner warn flat">
                <v-icon icon="mdi-alert-outline" size="16" />
                <span>尚未配置 Emby 媒体服务器，暂时无法生成通知地址。</span>
              </div>
              <template v-for="item in field.items || []" :key="item.value">
                <div class="webhook-label">{{ item.title || item.value }} Webhook URL</div>
                <div class="field-with-actions">
                  <input
                    :value="mediaLibraryWebhookUrl(field, item.value)"
                    type="text"
                    class="field mono"
                    readonly>
                  <button
                    type="button"
                    class="btn subtle sm"
                    title="复制 Webhook URL"
                    @click="emit('copy-text', mediaLibraryWebhookUrl(field, item.value))">
                    复制
                  </button>
                </div>
              </template>
            </div>
            <AppleSettingsRow
              v-else-if="field.type === 'test-source'"
              :description="field.hint">
              <button
                type="button"
                class="btn tonal"
                :disabled="
                  !isTestSourceConfigured(field.source) || (Boolean(testingSource) && testingSource !== field.source)
                "
                :title="testSourceTitle(field.source)"
                @click="emit('test-source', field.source)">
                {{ field.label }}
              </button>
            </AppleSettingsRow>
            <AppleSettingsRow
              v-else-if="field.type === 'test-auto-subscribe'"
              :description="field.hint">
              <button
                type="button"
                class="btn tonal"
                :disabled="
                  !isAutoSubscribeConfigured(field.provider) ||
                  (Boolean(testingAutoSubscribe) && testingAutoSubscribe !== field.provider)
                "
                :title="autoSubscribeTestTitle(field.provider)"
                @click="emit('test-auto-subscribe', field.provider)">
                {{ field.label }}
              </button>
            </AppleSettingsRow>
            <div v-else-if="field.type === 'hdhive-oauth'" class="hdhive-oauth-panel">
              <div class="hdhive-oauth-status">
                <span :class="['badge', config.hdhive_access_token ? 'green' : 'amber']">
                  {{ config.hdhive_access_token ? "已获取用户 Token" : "尚未完成用户授权" }}
                </span>
                <span class="hdhive-oauth-scope">授权范围：query unlock write</span>
              </div>
              <input
                v-if="config.hdhive_response_mode !== 'postmessage'"
                v-model="config.hdhive_oauth_callback"
                type="text"
                class="field"
                placeholder="授权完成后的完整回调 URL"
                :title="'请粘贴同时包含 code 和 state 的完整地址；插件会校验 state 后在服务端换取 Token。'" />
              <div class="hdhive-oauth-actions">
                <button
                  type="button"
                  class="btn tonal"
                  :disabled="Boolean(hdhiveOauthAction) && hdhiveOauthAction !== 'start'"
                  @click="emit('hdhive-oauth-start')">
                  打开 HDHive 授权页
                </button>
                <button
                  v-if="config.hdhive_response_mode !== 'postmessage'"
                  type="button"
                  class="btn tonal"
                  :disabled="Boolean(hdhiveOauthAction) || !String(config.hdhive_oauth_callback || '').trim()"
                  @click="emit('hdhive-oauth-exchange')">
                  校验回调并完成授权
                </button>
              </div>
            </div>
            <AppleSettingsRow
              v-else-if="field.type === 'cleanup-residue'"
              :description="field.hint">
              <button
                type="button"
                class="btn danger"
                :disabled="residueCleaning"
                @click="cleanupResidue(field)">
                {{ field.label }}
              </button>
            </AppleSettingsRow>
            <!-- 3.9.7 P1-11/P1-15：体检按钮字段（智能体检 / 驱动测试）——
              只发事件，由挂载方打开已有的 DoctorDialog（复用体检，
              不新开后端端点）；按钮文案取 field.label。 -->
            <AppleSettingsRow
              v-else-if="field.type === 'doctor'"
              :description="field.hint">
              <button
                type="button"
                :class="['btn', field.color === 'pink' ? 'pink' : 'tonal']"
                @click="emit('open-doctor')">
                {{ field.buttonText || field.label }}
              </button>
            </AppleSettingsRow>
            <!-- 3.9.7 P1-11：诊断导出按钮字段——GET 诊断包并下载为 JSON
              文件（与 cleanup-residue 同款：组件内自含调用 + notify）。 -->
            <AppleSettingsRow
              v-else-if="field.type === 'diagnostic-export'"
              :description="field.hint">
              <button
                type="button"
                class="btn tonal"
                :disabled="diagnosticExporting"
                @click="exportDiagnostic(field)">
                {{ field.buttonText || field.label }}
              </button>
            </AppleSettingsRow>
            <CheckinTimeline
              v-else-if="field.type === 'checkin-timeline'"
              :api="api"
              :providers="field.providers"
              :config="config"
              @result="emit('checkin-result', $event)" />
            <RegionMediaMapField
              v-else-if="field.type === 'region-media-map' || field.type === 'priority-order'"
              v-model="config[field.key]"
              :field="field" />
            <div v-else-if="field.type === 'online-documents'" class="online-documents">
              <div v-if="field.hint" class="online-documents-hint">{{ field.hint }}</div>
              <div
                v-for="(document, documentIndex) in onlineDocuments(field.key)"
                :key="documentIndex"
                class="online-document-row">
                <input
                  v-model="document.url"
                  type="text"
                  class="field"
                  placeholder="https://docs.qq.com/...">
                <MultiSelectDialogField
                  v-model="document.resource_types"
                  :field="{...field, label: '资源类型', items: onlineDocumentTypeItems(field)}"
                  hide-label
                  @load-options="emit('load-options', $event)"
                  @refresh-options="emit('refresh-options', $event)" />
                <button
                  type="button"
                  class="mini-btn"
                  title="在下方添加文档"
                  @click="addOnlineDocument(field.key, documentIndex)">
                  <v-icon icon="mdi-plus" size="13" />
                </button>
                <button
                  type="button"
                  class="mini-btn"
                  title="删除此文档"
                  @click="removeOnlineDocument(field.key, documentIndex)">
                  <v-icon icon="mdi-delete-outline" size="13" />
                </button>
              </div>
            </div>
            <SyncPathPairsField
              v-else-if="field.type === 'sync-path-pairs'"
              v-model="config[field.key]"
              :field="field"
              :disabled="Boolean(field.disabled?.(config))" />
          </template>
        </template>
</div>
</div>
</section>
</template>
</div>
</transition>
</div>
<ConfirmDialog
v-model="resetDialogVisible"
:title="`确认恢复默认值？`"
confirm-text="恢复默认值"
alert-type="error"
alert-text="仅将当前渠道的相关配置项恢复为默认值，不会影响其他渠道与全局设置。"
@confirm="executeResetSubtab">
<div>确认将的所有配置项恢复为初始默认值？</div>
</ConfirmDialog>
</div>
</template>


<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from "vue";
import AccountInfo from "./AccountInfo.vue";
import CheckinTimeline from "./CheckinTimeline.vue";
import RegionMediaMapField from "./RegionMediaMapField.vue";
import SyncPathPairsField from "./SyncPathPairsField.vue";
import MultiSelectDialogField from "./MultiSelectDialogField.vue";
import CronPicker from "./CronPicker.vue";
import ConfirmDialog from "../dialogs/ConfirmDialog.vue";
import AppleSettingsRow from "../ui/AppleSettingsRow.vue";
import AppleSegmentedControl from "../ui/AppleSegmentedControl.vue";

const props = defineProps({
  section: { type: Object, required: true },
  config: { type: Object, required: true },
  options: {type: Object, default: () => ({})},
  api: { type: [Object, Function], required: true },
  refreshingAccounts: { type: Array, default: () => [] },
  testingSource: { type: String, default: "" },
  testingAutoSubscribe: {type: String, default: ""},
  testingProxy: { type: Boolean, default: false },
  testingAutoSubscribeProxy: {type: Boolean, default: false},
  hdhiveOauthAction: { type: String, default: "" },
  // 3.9.12：内嵌到手写页（DownloadTransferPage / SearchChannelsPage
  // 的片段、源配置 SHEET）时不显示子页顶部信息卡——内层 ConfigSection
  // 只渲染片段分组，卡片若出现会落在页中而不是页顶；默认 false，
  // 配置页的 12 个 ConfigSection 直挂子页不受影响。
  // 3.9.12：hideFoldToolbar 已删（group-fold-toolbar 随 115STRM
  // 对照一并删除，见模板注释；DownloadTransferPage 的绑定同步删除）。
  hideInfoCard: { type: Boolean, default: false },
})

const residueCleaning = ref(false)
async function cleanupResidue(field) {
  if (residueCleaning.value) return
  residueCleaning.value = true
  try {
    const endpoint =
      field?.endpoint || "plugin/CloudSubscribeX/residue/cleanup"
    const result = await props.api.post(endpoint, {})
    if (!result?.success) throw new Error(result?.message || "执行失败")
    emit("notify", result.message || "已开始执行", "success")
  } catch (error) {
    emit(
      "notify",
      error?.response?.data?.message || error.message || String(error),
      "error",
    )
  } finally {
    residueCleaning.value = false
  }
}

const diagnosticExporting = ref(false)
async function exportDiagnostic(field) {
  if (diagnosticExporting.value) return
  diagnosticExporting.value = true
  try {
    const endpoint =
      field?.endpoint || "plugin/CloudSubscribeX/diagnostic/export"
    const result = await props.api.get(endpoint)
    if (result?.success === false) throw new Error(result?.message || "导出诊断包失败")
    const data = result?.data?.data || result?.data || result
    const stamp = new Date()
    const pad = (n) => String(n).padStart(2, "0")
    const name =
      `csx-diagnostic-${data?.version || "unknown"}-` +
      `${stamp.getFullYear()}${pad(stamp.getMonth() + 1)}${pad(stamp.getDate())}-` +
      `${pad(stamp.getHours())}${pad(stamp.getMinutes())}${pad(stamp.getSeconds())}.json`
    const blob = new Blob([JSON.stringify(data, null, 2)], {type: "application/json"})
    const url = URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = name
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    emit("notify", "诊断包已导出", "success")
  } catch (error) {
    emit(
      "notify",
      error?.response?.data?.message || error.message || String(error),
      "error",
    )
  } finally {
    diagnosticExporting.value = false
  }
}

function getAccountInfo(field) {
  if (field.data && typeof field.data === "object" && Object.keys(field.data).length > 0) {
    return field.data;
  }
  const key = String(field.accountKey || "").trim();
  if (!key) return field.data || {};
  const [category, source] = key.split(":", 2);
  if (category === "drive") {
    return (
      props.options?.accounts?.[source] ||
      (props.options?.account && props.config?.cloud_drive === source ? props.options.account : null) ||
      {}
    );
  }
  if (category === "search") {
    return props.options?.searchAccounts?.[source] || {};
  }
  return field.data || {};
}
const emit = defineEmits([
  "scan",
  "browse-directory",
  "test-source",
  "test-auto-subscribe",
  "test-proxy",
  "test-auto-subscribe-proxy",
  "refresh-account",
  "hdhive-oauth-start",
  "hdhive-oauth-exchange",
  "checkin-result",
  "copy-text",
  "load-options",
  "refresh-options",
  "notify",
  "open-doctor",
])
const hasText = (value) => Boolean(String(value || "").trim())

const resetDialogVisible = ref(false);
// 3.8.0：搜索渠道并入“订阅同步”组；“通用设置”子页签（common）仍不
// 参与按子页签恢复默认值（它下面是全部无 tab 分组，重置会误伤）。
const isSearchSection = computed(() => props.section?.value === "subscribe-sync");
const currentSubtabTitle = computed(() => {
  const current = (props.section?.subtabs || []).find((t) => t.value === activeSubtab.value);
  return current?.title || activeSubtab.value || "该项";
});
const canResetCurrentSubtab = computed(() => {
  if (!activeSubtab.value) return false;
  if (isSearchSection.value && activeSubtab.value === "common") return false;
  return visibleGroups.value.some((g) =>
    (g.fields || []).some((f) => f.key && !["account", "test-source", "hdhive-oauth"].includes(f.type)),
  );
});

function promptResetSubtab() {
  resetDialogVisible.value = true;
}

function executeResetSubtab() {
  resetDialogVisible.value = false;
  const fieldsToReset = [];
  visibleGroups.value.forEach((group) => {
    (group.fields || []).forEach((field) => {
      if (field.key && !["account", "test-source", "hdhive-oauth"].includes(field.type)) {
        fieldsToReset.push(field);
      }
    });
  });

  let count = 0;
  fieldsToReset.forEach((field) => {
    const defVal = fieldDefaultValue(field);
    props.config[field.key] = JSON.parse(JSON.stringify(defVal));
    count++;
  });

  emit("notify", `已恢复【${currentSubtabTitle.value}】默认值（共重置 ${count} 项）`);
}
function isTestSourceConfigured(source) {
  // 通用原则：前端不耦合具体渠道配置，仅检查是否配置了资源类型优先级
  return Array.isArray(props.config.resource_type_order) && props.config.resource_type_order.length > 0;
}

function testSourceTitle(source) {
  return isTestSourceConfigured(source) ? "测试当前搜索渠道" : "请先在搜索顺序中选择至少一种资源类型";
}

function isAutoSubscribeConfigured(provider) {
  return Boolean(provider);
}

function autoSubscribeTestTitle(provider) {
  return "测试抓取最多 3 条榜单示例，仅验证连通性，不创建订阅";
}

const FALLBACK_ONLINE_DOC_TYPES = [
  {title: "115网盘", value: "115"},
  {title: "123网盘", value: "123"},
  {title: "夸克网盘", value: "quark"},
  {title: "阿里云盘", value: "alipan"},
  {title: "百度网盘", value: "baidu"},
  {title: "UC网盘", value: "uc"},
  {title: "天翼云盘", value: "tianyi"},
  {title: "移动云盘", value: "yun139"},
  {title: "光鸭网盘", value: "guangya"},
  {title: "迅雷网盘", value: "xunlei"},
  {title: "磁力链接", value: "magnet"},
  {title: "电驴链接", value: "ed2k"},
];

function onlineDocumentTypeItems(field) {
  if (Array.isArray(props.options?.resourceTypes) && props.options.resourceTypes.length > 0) {
    return props.options.resourceTypes.map((item) => ({
      title: item.name || item.title || item.value,
      value: item.value,
    }));
  }
  if (Array.isArray(field?.items) && field.items.length > 0) {
    return field.items;
  }
  return FALLBACK_ONLINE_DOC_TYPES;
}

function onlineDocuments(key) {
  if (!Array.isArray(props.config[key])) props.config[key] = []
  return props.config[key]
}

function addOnlineDocument(key, index) {
  onlineDocuments(key).splice(index + 1, 0, { url: "", resource_types: [] })
}

function removeOnlineDocument(key, index) {
  const documents = onlineDocuments(key)
  if (documents.length <= 1) {
    documents.splice(0, 1, { url: "", resource_types: [] })
    return
  }
  documents.splice(index, 1)
}

function getAssociatedTestSource(group, field) {
  if (!group?.fields?.length || !field) return null;
  const isAddressField =
    field.key?.endsWith("_base_url") ||
    (field.key?.endsWith("_url") && String(field.label || "").includes("地址")) ||
    field.testSource;
  if (!isAddressField) return null;

  const sourceKey = field.testSource || group.fields.find((f) => f.type === "test-source")?.source;
  if (!sourceKey) return null;
  return {source: sourceKey};
}

function isFieldEmbedded(group, field) {
  if (field.type !== "test-source") return false;
  return Boolean(
    group.fields?.some(
      (f) =>
        f.key?.endsWith("_base_url") ||
        (f.key?.endsWith("_url") && String(f.label || "").includes("地址")) ||
        f.testSource,
    ),
  );
}

// 3.7.5：扁平列表行字段——单控件 + 标题/说明的字段走“标题左、控件右”
// 的行壳；面板/按钮类字段（账号、提示、测试按钮、授权、签到时间线、
// 区域映射、在线文档等）仍按原样整行渲染；未见过的类型默认走行壳，
// 与旧的默认文本分支行为一致。
const ROW_EXCLUDED_FIELD_TYPES = new Set([
  "account", "info", "media-library-webhook", "test-source",
  "test-auto-subscribe", "hdhive-oauth", "cleanup-residue",
  "doctor", "diagnostic-export",
  "checkin-timeline", "region-media-map", "priority-order",
  "online-documents", "sync-path-pairs",
])

function isRowField(field) {
  return !ROW_EXCLUDED_FIELD_TYPES.has(field?.type)
}

// 3.9.8：行可见性 = 条件显示 + 内嵌测试按钮行不重复渲染。
function isFieldVisible(group, field) {
  return evalShowCondition(field.show, props.config) && !isFieldEmbedded(group, field)
}

function visibleFieldsFor(group) {
  return (group?.fields || []).filter((f) => isFieldVisible(group, f))
}

// 3.9.8：宽行控件（原型 .srow.wide）——除开关/数字外全部字段走宽行，
// 控件 flex:1 1 240px / max-width:340px；开关与数字用原型 .switch /
// .num-wrap，贴右窄列。
function isWideField(field) {
  return field?.type !== "switch" && field?.type !== "number"
}

// 3.9.8：下拉选项归一化——定义文件里 items 可能是字符串数组或
// {title,value} 数组，options 是个别字段的同义词。
function selectItems(field) {
  const raw = Array.isArray(field?.items)
    ? field.items
    : Array.isArray(field?.options)
      ? field.options
      : []
  return raw.map((item) => {
    if (item && typeof item === "object") {
      return {title: item.title ?? item.label ?? String(item.value ?? ""), value: item.value}
    }
    return {title: String(item), value: item}
  })
}

// 3.9.8：combobox（多选 chips）——原型 .chips/.chip 点按切换；
// 另留一个输入框回车追加自定义值（旧 v-combobox 的自由输入能力）。
function comboOptions(field) {
  const items = Array.isArray(field?.items) ? field.items : []
  return items
    .map((item) => (typeof item === "string" ? item : item?.title ?? item?.value ?? ""))
    .filter(Boolean)
}

function comboValues(field) {
  const value = props.config[field.key]
  return Array.isArray(value) ? value : []
}

function isChipOn(field, option) {
  return comboValues(field).includes(option)
}

function toggleChip(field, option) {
  const values = [...comboValues(field)]
  const index = values.indexOf(option)
  if (index >= 0) values.splice(index, 1)
  else values.push(option)
  props.config[field.key] = values
}

const chipDraft = ref({})

function addChip(field) {
  const draft = String(chipDraft.value[field.key] || "").trim()
  if (!draft) return
  if (!comboValues(field).includes(draft)) {
    props.config[field.key] = [...comboValues(field), draft]
  }
  chipDraft.value[field.key] = ""
}

// dev.19：textarea-list——列表值用多行文本编辑（每行一项），显示时
// join("\n")，输入时按行 split 回数组。输入时不 trim（正在输入的空格
// 不能吃掉），空行由后端归一化丢弃。
function listLinesText(value) {
  if (Array.isArray(value)) return value.map((item) => String(item ?? "")).join("\n")
  return String(value ?? "")
}

function splitListLines(text) {
  return String(text ?? "").split("\n")
}

const activeSubtab = ref(props.section.subtabs?.[0]?.value || "")
const subtabScrollRef = ref(null);
const canScrollLeft = ref(false);
const canScrollRight = ref(false);

function updateScrollState() {
  const el = subtabScrollRef.value;
  if (!el) return;
  canScrollLeft.value = el.scrollLeft > 6;
  canScrollRight.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 6;
}

function onSubtabScroll() {
  updateScrollState();
}

function scrollSubtabs(delta) {
  if (subtabScrollRef.value) {
    subtabScrollRef.value.scrollBy({left: delta, behavior: "smooth"});
    setTimeout(updateScrollState, 260);
  }
}

function onSubtabWheel(event) {
  if (subtabScrollRef.value && event.deltaY !== 0) {
    subtabScrollRef.value.scrollLeft += event.deltaY;
    updateScrollState();
  }
}

function onSubtabClick(val, event) {
  activeSubtab.value = val;
  nextTick(() => {
    updateScrollState();
    if (event?.currentTarget) {
      event.currentTarget.scrollIntoView({behavior: "smooth", inline: "center", block: "nearest"});
    } else if (subtabScrollRef.value) {
      const activeEl = subtabScrollRef.value.querySelector(".subtab-item--active");
      activeEl?.scrollIntoView({behavior: "smooth", inline: "center", block: "nearest"});
    }
  });
}

onMounted(() => {
  nextTick(() => {
    updateScrollState();
    seedExpandedGroups();
    window.addEventListener("resize", updateScrollState);
  });
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", updateScrollState);
});

watch(
  () => props.section,
  (newSection) => {
    if (newSection?.subtabs?.length) {
      if (!newSection.subtabs.some((t) => t.value === activeSubtab.value)) {
        activeSubtab.value = newSection.subtabs[0].value;
      }
      nextTick(updateScrollState);
    }
  },
  {immediate: true},
);

function evalShowCondition(condition, config) {
  if (condition === undefined || condition === null || condition === "") return true;
  if (typeof condition === "function") {
    try {
      return Boolean(condition(config));
    } catch {
      return true;
    }
  }
  if (typeof condition === "boolean") return condition;
  if (typeof condition === "string") {
    try {
      return Boolean(new Function("config", `"use strict"; return Boolean(${condition});`)(config));
    } catch {
      return true;
    }
  }
  return true;
}

const availableGroups = computed(() =>
  (props.section?.groups || []).filter((group) => evalShowCondition(group.show, props.config)),
);
const visibleGroups = computed(() => {
  const leadingGroups = availableGroups.value.filter((group) => group.beforeTabs)
  const tabGroups = availableGroups.value.filter(
    (group) => !group.beforeTabs && (!props.section.subtabs?.length || !group.tab || group.tab === activeSubtab.value),
  )
  return [...leadingGroups, ...tabGroups]
})

// 3.9.12：子页顶部信息卡文案（只取现成说明，不编新功能说明）。
// 顺序：section.description（字段定义文件若以后补子页说明，走这里）→
// 本子页第一组第一个字段的 hint → 第一组 group 的 hint；三者都没有
// 则返回空串，模板不渲染该卡。字段 hint 优先于组 hint：assemble 时
// groupTitle 改名会连带继承原组 hint（如订阅管理首组“订阅接管”
// 继承“全局运行”的“插件总开关与全局行为”、洗版首组同理），组 hint
// 可能串味；字段 hint 一定属于本页实际渲染的字段。取
// availableGroups[0] 而不是 visibleGroups[0]：三级子页签切换时
// 卡片文案保持稳定，不随 tab 变。
const pageDescription = computed(() => {
  if (props.hideInfoCard) return ""
  const direct = String(props.section?.description || "").trim()
  if (direct) return direct
  const first = (availableGroups.value || [])[0]
  if (!first) return ""
  const firstField = (first.fields || [])[0]
  const fieldHint = String(firstField?.hint || "").trim()
  if (fieldHint) return fieldHint
  return String(first.hint || "").trim()
})

// 3.9.12：三级子页签切页回顶——115STRM 没有第三级，这是 CSX 自己的
// 补齐（桌面端验证已确认二级切页不回顶是遗留问题）。滚动体是
// Config.vue 的内层 .stage-scroll（最近祖先）；源配置 SHEET 里的
// 内层 ConfigSection 被 Teleport 到 body，closest 找不到滚动体时
// 不做事（SHEET 有自己的 .sheet-body 滚动）。
const tabContentRef = ref(null)
function scrollStageToTop() {
  tabContentRef.value?.closest?.(".stage-scroll")?.scrollTo({top: 0, behavior: "smooth"})
}

// ---------------------------------------------------------------- 分组折叠（1.10.5）
// 展开状态按分组标题记在 localStorage（按 section 区分）；没存过时默认
// 全部展开（3.7.3：Howard 要求每组都是可折叠卡片、默认展开；1.10.5
// 的“只展开首组与有修改的组”就此作废）；首次切进某个 subtab 时若该
// tab 一组都没展开，也先展开首组（之后完全按用户手动折叠的选择来）。
const GROUP_FOLD_STORAGE_PREFIX = "csx-config-expanded-groups:"
const expandedGroups = ref(new Set())
const visitedSubtabs = ref(new Set())

// 3.9.2：驱动上传 4 组改名迁移——3.9.1 去掉“高级 · ”前缀并取消
// defaultCollapsed（node 实测真实分组数据：3.9.0 的 4 组全是
// “高级 · X”+ defaultCollapsed，3.9.1 是原名且无 defaultCollapsed），
// 但折叠记忆按分组标题存在 localStorage，改名后旧标题对不上新标题，
// 存过的展开状态就丢了；21:13 真机上传引擎/上传调参展开、熔断与
// 退避/上传代理收起，正是这份旧记忆在作怪，不是默认折叠（4 组代码
// 默认本就是展开）。只针对这 4 组做一次性迁移：首次 seed 时按新
// 默认值全部展开、把旧标题换成新标题并存回、打迁移标记；之后用户
// 手动折叠照常记忆，不再覆盖。驱动页签（drive）与设置弹窗网盘管理
// （drive-mgmt）渲染的是同一 4 组，两处各迁一次。
const DRIVE_UPLOAD_GROUP_TITLES = ["上传引擎", "上传调参", "熔断与退避", "上传代理"]
const DRIVE_UPLOAD_GROUP_SECTIONS = ["drive", "drive-mgmt"]
// 3.9.2：迁移标记写进同一条折叠记忆里，不另开 localStorage 键——
// ConfigSection 只允许一读一写 localStorage（见
// test_fold_storage_key_unchanged_and_only_one）。标记本身不是分组
// 标题，isGroupExpanded 永远对不上它，不影响渲染；seed 时原样保留它，
// 免得下次 seed 又把用户收起的组重新展开（3.9.12：全部展开/全部收起
// 按钮已随 group-fold-toolbar 删除，标记的保留逻辑仍在 seed 里）。

// 一次性迁移：把旧“高级 · X”标题换成新原名，并按新默认值展开这 4 组
// （只动当前页签实际可见的组）。返回 true 表示本次执行了迁移，
// 调用方需把结果存回；标记已在记忆里时直接返回 false，不再碰记忆。
const DRIVE_UPLOAD_MIGRATION_MARKER = "__migrated_drive_upload_3_9_2"
function migrateDriveUploadGroups(next) {
  if (!DRIVE_UPLOAD_GROUP_SECTIONS.includes(props.section?.value)) return false
  if (next.has(DRIVE_UPLOAD_MIGRATION_MARKER)) return false
  const visibleTitles = new Set(visibleGroups.value.map((g) => g.title))
  for (const title of DRIVE_UPLOAD_GROUP_TITLES) {
    if (!visibleTitles.has(title)) continue
    next.delete(`高级 · ${title}`)
    next.add(title)
  }
  next.add(DRIVE_UPLOAD_MIGRATION_MARKER)
  return true
}

function groupFoldStorageKey() {
  return `${GROUP_FOLD_STORAGE_PREFIX}${props.section?.value || "main"}`
}

function readStoredFoldState() {
  try {
    const raw = window.localStorage.getItem(groupFoldStorageKey())
    if (!raw) return null
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter((t) => typeof t === "string") : null
  } catch {
    return null
  }
}

function saveFoldState() {
  try {
    window.localStorage.setItem(groupFoldStorageKey(), JSON.stringify([...expandedGroups.value]))
  } catch {
    // 隐私模式等写不进 localStorage 时只记内存状态。
  }
}

function seedExpandedGroups() {
  const stored = readStoredFoldState()
  const next = new Set(stored || [])
  if (!stored) {
    // 3.7.3：无手动折叠记录时默认全部展开。
    // 3.7.7：但“高级”组（defaultCollapsed）默认折叠——用户点开后按
    // 标题记入 localStorage，下次照旧；已存过的手动选择优先于默认值。
    for (const group of visibleGroups.value) {
      if (!group.defaultCollapsed) next.add(group.title)
    }
  }
  const migrated = migrateDriveUploadGroups(next)
  expandedGroups.value = next
  if (migrated) saveFoldState()
  visitedSubtabs.value = new Set([activeSubtab.value || "main"])
}

function isGroupExpanded(group) {
  // 无标题分组（hideHeading）没有可点的折叠头，必须始终展开；
  // 否则 driver schema 的「115账号」组会因未展开而整块空白。
  if (!group) return false
  if (group.hideHeading) return true
  return expandedGroups.value.has(group?.title)
}

function toggleGroup(group) {
  if (!group?.title) return
  const next = new Set(expandedGroups.value)
  if (next.has(group.title)) next.delete(group.title)
  else next.add(group.title)
  expandedGroups.value = next
  saveFoldState()
}

function ensureFirstGroupExpanded() {
  const key = activeSubtab.value || "main"
  if (visitedSubtabs.value.has(key)) return
  visitedSubtabs.value.add(key)
  const visible = visibleGroups.value
  if (!visible.length) return
  if (visible.some((g) => isGroupExpanded(g))) return
  // 3.7.7：首组是“高级”组时不自动展开——默认折叠就是它的初始状态；
  // 只在有核心组时展开首个核心组；全是高级组时一个都不自动展开。
  const firstCore = visible.find((g) => !g.defaultCollapsed)
  if (!firstCore) return
  const next = new Set(expandedGroups.value)
  next.add(firstCore.title)
  expandedGroups.value = next
}

// 字段默认值：字段定义优先，其次后端下发的默认值表（Config.vue 的
// applyOptions 会把 ui_options 的 defaults 存进 options.defaults），
// 都没有再按类型兜底。恢复默认值与“有修改”圆点共用同一口径。
function fieldDefaultValue(field) {
  let defVal = field.default;
  if (defVal === undefined || defVal === null) {
    defVal = props.options?.defaults?.[field.key];
  }
  if (defVal === undefined || defVal === null) {
    if (field.type === "switch") defVal = false;
    else if (field.type === "number") defVal = field.min ?? 0;
    else if (field.type === "cloud-directory") defVal = "/";
    else if (field.type === "select" && Array.isArray(field.options) && field.options.length) {
      defVal = field.options[0].value;
    } else if (["priority-order", "tags", "channels", "plugins"].includes(field.type)) {
      defVal = [];
    } else if (field.type === "online-documents") {
      defVal = [{url: "", resource_types: []}];
    } else {
      defVal = "";
    }
  }
  return defVal;
}

// 按钮/信息类字段没有可比的值，不计入“有修改”。
const NON_VALUE_FIELD_TYPES = new Set([
  "account", "test-source", "test-auto-subscribe", "hdhive-oauth",
  "info", "checkin-timeline", "media-library-webhook", "cleanup-residue",
  "doctor", "diagnostic-export",
])

function isFieldChanged(field) {
  if (!field?.key || NON_VALUE_FIELD_TYPES.has(field.type)) return false
  const current = props.config[field.key]
  if (current === undefined || current === null) return false
  try {
    return JSON.stringify(current) !== JSON.stringify(fieldDefaultValue(field))
  } catch {
    return current !== fieldDefaultValue(field)
  }
}

function groupHasChanges(group) {
  return (group?.fields || []).some((field) => isFieldChanged(field))
}

watch(
  () => props.section?.value,
  () => {
    nextTick(() => seedExpandedGroups())
  },
)

watch(activeSubtab, () => {
  nextTick(() => {
    updateScrollState()
    ensureFirstGroupExpanded()
    scrollStageToTop()
  })
})

function mediaLibraryWebhookUrl(field, serverName) {
  const relativeUrl = String(field?.urls?.[serverName] || "").trim()
  return relativeUrl ? new URL(relativeUrl, window.location.origin).toString() : ""
}
</script>

<style scoped>
/* 3.9.12：滚动架构按 115STRM 重做——唯一滚动体是 Config.vue 的内层
   .stage-scroll；.config-tab-content 与 .config-section-scroll 只做
   min-height:0 + overflow:visible，不得再设 overflow-y:auto 或定高
   （旧基规则的 height:100% + overflow:hidden 与内层 overflow-y:auto
   是双滚动体嵌套的来源，已中和；#46 的 ≤959px 释放块随之删除）。 */
.config-tab-content {
  --csx-config-group-gap: 22px;
  --csx-config-row-pad-y: 12px;
  --csx-config-row-gap: 16px;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  height: auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: visible;
}

.config-section-scroll {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  min-height: 0;
  flex: none;
  height: auto;
  overflow: visible;
}

/* 子页顶部固定信息卡（原型 .banner.info 蓝卡）：滚动体之外的固定行，
   不参与滚动、不被压缩；与 segbar 同款固定行。 */
.page-info-card {
  flex: none;
  margin-bottom: 14px;
}

.page-info-card svg {
  color: var(--ink-blue);
}

.subtab-pane {
  min-width: 0;
}

/* 二级子页切换（原型 .seg pill，横向可滚）。 */
.subtab-seg {
  flex: 0 0 auto;
  margin-bottom: 16px;
}
.subtab-seg .seg button{ display:inline-flex; align-items:center; justify-content:center; gap:6px; height:32px; min-height:32px; padding:0 12px; line-height:1; }
.subtab-seg .seg button.active{ font-weight:560; }
.subtab-seg .seg .v-icon{ flex:none; margin:0; }

/* 组头可折叠（原型 .sgroup-head 之外的既有机制：修改圆点、项数、恢复按钮）。 */
.group-heading--collapsible {
  cursor: pointer;
}

.group-heading-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  margin-left: auto;
}

.sgroup-head .gsub + .group-heading-right {
  margin-left: 0;
}

.group-modified-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--pink);
  flex: none;
}

.group-field-count {
  font-size: 0.72rem;
  color: var(--text3);
  white-space: nowrap;
}

.group-fold-chevron {
  color: var(--text3);
  display: flex;
}

/* 带操作按钮的输入行：输入框占满剩余宽度，按钮贴右。 */
.field-with-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-width: 0;
}

.field-with-actions > .field {
  flex: 1 1 auto;
  min-width: 0;
}

.field-with-actions > .btn,
.field-with-actions > .mini-btn {
  flex: none;
}

/* combobox：chips + 自定义追加输入。 */
.chips-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
  min-width: 0;
}

/* info 横幅标题。 */
.banner-title {
  font-weight: 620;
  margin-bottom: 2px;
}

/* Emby 媒体库 Webhook 行。 */
.media-library-webhook {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 0;
}

.webhook-label {
  font-size: 0.81rem;
  font-weight: 600;
}

/* HDHive OAuth 面板（原型之外，授权流程既有结构保留）。 */
.hdhive-oauth-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 0;
}

.hdhive-oauth-status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.hdhive-oauth-scope {
  font-size: 0.76rem;
  color: var(--text2);
}

.hdhive-oauth-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

/* 在线文档行。 */
.online-documents {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 0;
}

.online-documents-hint {
  font-size: 0.76rem;
  color: var(--text2);
}

.online-document-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.online-document-row > .field {
  flex: 1 1 auto;
  min-width: 0;
}

.online-document-row > .mini-btn {
  flex: none;
}

/* 子页切换淡入（旧 transition 名保留，行为不变）。 */
.tab-fade-enter-active,
.tab-fade-leave-active {
  transition: opacity 0.18s ease;
}

.tab-fade-enter-from,
.tab-fade-leave-to {
  opacity: 0;
}

@media (max-width: 700px) {
  .sgroup-head{ display:grid; grid-template-columns:16px minmax(0,1fr) auto; grid-template-areas:"icon title right" "hint hint hint"; align-items:center; column-gap:8px; row-gap:4px; }
  .sgroup-head .gi{ grid-area:icon; }
  .sgroup-head h3{ grid-area:title; margin:0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .sgroup-head .gsub{ grid-area:hint; margin-left:0; text-align:left; white-space:normal; width:100%; }
  .sgroup-head .group-heading-right{ grid-area:right; }
}
</style>
