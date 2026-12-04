<template>
  <div class="config-tab-content">
    <div v-if="section.subtabs?.length" class="subtab-wrapper">
      <transition name="fade">
        <button
          v-if="canScrollLeft"
          type="button"
          class="subtab-arrow-btn"
          title="向左滚动"
          @click="scrollSubtabs(-180)">
          <v-icon icon="mdi-chevron-left" size="16" />
        </button>
      </transition>

      <div class="subtab-viewport-wrapper">
        <!-- 左侧截断渐变遮罩 -->
        <transition name="fade">
          <div v-show="canScrollLeft" class="subtab-fade-mask subtab-fade-mask--left" />
        </transition>

        <div
          ref="subtabScrollRef"
          class="subtab-scroll-container"
          @scroll.passive="onSubtabScroll"
          @wheel.passive="onSubtabWheel">
          <nav class="subtab-bar" aria-label="二级配置分类">
            <button
              v-for="tab in section.subtabs"
              :key="tab.value"
              type="button"
              class="subtab-item"
              :class="{ 'subtab-item--active': activeSubtab === tab.value }"
              @click="onSubtabClick(tab.value, $event)">
              <v-icon :icon="tab.icon" size="15" class="subtab-icon" />
              <span>{{ tab.title }}</span>
            </button>
          </nav>
        </div>

        <!-- 右侧截断渐变遮罩（明确提示右侧有内容被截断） -->
        <transition name="fade">
          <div v-show="canScrollRight" class="subtab-fade-mask subtab-fade-mask--right" />
        </transition>
      </div>

      <transition name="fade">
        <button
          v-if="canScrollRight"
          type="button"
          class="subtab-arrow-btn"
          title="向右滚动"
          @click="scrollSubtabs(180)">
          <v-icon icon="mdi-chevron-right" size="16" />
        </button>
      </transition>

      <!-- 全部分类/渠道下拉速选菜单（带未查看更多红点指示） -->
      <v-menu location="bottom end" :close-on-content-click="true">
        <template #activator="{ props }">
          <button
            v-bind="props"
            type="button"
            class="subtab-menu-trigger"
            :class="{ 'has-hidden': canScrollRight }"
            title="查看全部渠道与分类"
            aria-label="查看全部渠道与分类">
            <v-icon icon="mdi-format-list-bulleted" size="15" class="mr-1" />
            <span class="subtab-menu-text">更多 ({{ section.subtabs.length }})</span>
            <span v-if="canScrollRight" class="subtab-more-dot" />
          </button>
        </template>
        <div class="subtab-dropdown-menu rounded-lg">
          <div class="subtab-dropdown-header">
            <span>全部分类</span>
            <span class="subtab-dropdown-count">{{ section.subtabs.length }}</span>
          </div>
          <div class="subtab-dropdown-list">
            <button
              v-for="tab in section.subtabs"
              :key="tab.value"
              type="button"
              class="subtab-dropdown-item"
              :class="{ 'is-active': activeSubtab === tab.value }"
              @click="onSubtabClick(tab.value)">
              <v-icon :icon="tab.icon" size="15" class="subtab-dropdown-icon" />
              <span class="subtab-dropdown-title">{{ tab.title }}</span>
              <v-icon
                v-if="activeSubtab === tab.value"
                icon="mdi-check"
                size="15"
                class="subtab-dropdown-check" />
            </button>
          </div>
        </div>
      </v-menu>
    </div>
    <div class="config-section-scroll">
      <transition name="tab-fade" mode="out-in">
        <div :key="activeSubtab || 'main'" class="subtab-pane">
          <!-- 1.10.5：分组折叠。3.7.3：每组是可折叠卡片，默认全部展开，
            点标题切换；有修改的组标题旁有圆点。 -->
          <div v-if="visibleGroups.length > 1 && !hideFoldToolbar" class="group-fold-toolbar">
            <span class="group-fold-count">{{ visibleGroups.length }} 组</span>
            <div class="group-fold-actions">
              <button type="button" class="group-fold-btn" @click="expandAllGroups">全部展开</button>
              <button type="button" class="group-fold-btn" @click="collapseAllGroups">全部收起</button>
            </div>
          </div>
          <template v-for="(group, index) in visibleGroups" :key="group.title">
            <!-- 分组外框（3.5.0：自研分组外框类已删，只留 plain
              .config-group；标题 + 副标题 + 可折叠结构不动） -->
            <section class="config-group">
              <div
                v-if="!group.hideHeading"
                class="group-heading group-heading--collapsible d-flex align-center justify-space-between"
                role="button"
                tabindex="0"
                :aria-expanded="isGroupExpanded(group)"
                @click="toggleGroup(group)"
                @keydown.enter.prevent="toggleGroup(group)"
                @keydown.space.prevent="toggleGroup(group)">
                <div class="d-flex align-center min-w-0 flex-grow-1">
                  <v-icon :icon="group.icon" size="small" class="group-heading-icon" />
                  <div class="group-heading-content">
                <span class="group-title text-subtitle-2 font-weight-medium">
                  {{ group.title }}
                </span>
                    <span v-if="group.hint" class="group-hint text-caption text-medium-emphasis" :title="group.detail || undefined">
                  {{ group.hint }}
                </span>
                  </div>
                </div>
                <div class="group-heading-right d-flex align-center ga-1 flex-shrink-0">
                  <span v-if="groupHasChanges(group)" class="group-modified-dot" title="本组有修改" />
                  <span class="group-field-count">{{ (group.fields || []).length }} 项</span>
                  <v-btn
                    v-if="index === 0 && canResetCurrentSubtab"
                    variant="tonal"
                    size="x-small"
                    color="error"
                    prepend-icon="mdi-restore"
                    class="subtab-reset-btn ml-2 flex-shrink-0"
                    :title="`仅恢复当前【${currentSubtabTitle}】配置项为默认值`"
                    @click.stop="promptResetSubtab">
                    恢复默认值
                  </v-btn>
                  <v-icon
                    :icon="isGroupExpanded(group) ? 'mdi-chevron-down' : 'mdi-chevron-right'"
                    size="18"
                    class="group-fold-chevron" />
                </div>
          </div>

              <!-- 3.8.1：展开的分组内容包在复刻原型双层卡里（外层
                .csx-bezel 托盘 + 内层卡片面由 .config-field-col 的
                卡片底提供，见下方样式注释）；折叠机制不变（v-show）。 -->
              <v-row v-show="isGroupExpanded(group)" dense class="config-fields-row csx-bezel">
            <template v-for="field in group.fields" :key="field.key">
              <v-col
                v-if="evalShowCondition(field.show, config) && !isFieldEmbedded(group, field)"
                :cols="12"
                :title="field.detail || undefined"
                class="config-field-col">
                <!-- 3.7.5：扁平列表行——单控件字段走“标题左、控件右”的行壳
                  （标题 + 说明在左，控件在右）；面板/按钮类字段走 v-else
                  整行原样渲染。 -->
                <div v-if="isRowField(field)" class="config-field-row">
                  <div class="config-field-label">
                    <span class="config-field-title">{{ field.label }}</span>
                    <span v-if="field.hint" class="config-field-hint">{{ field.hint }}</span>
                  </div>
                  <div class="config-field-control">
                    <VCronField
                      v-if="field.type === 'cron'"
                      v-model="config[field.key]"
                      :placeholder="field.placeholder"
                      density="compact" />
                    <v-switch
                      v-else-if="field.type === 'switch'"
                      v-model="config[field.key]"
                      :disabled="Boolean(field.disabled?.(config))"
                      color="primary"
                      density="compact"
                      hide-details="auto"
                      class="config-switch" />
                    <MultiSelectDialogField
                      v-else-if="(field.type === 'select' || field.type === 'multi-select') && field.multiple"
                      hide-label
                      v-model="config[field.key]"
                      :field="field"
                      :disabled="Boolean(field.disabled?.(config))"
                      @load-options="emit('load-options', $event)"
                      @refresh-options="emit('refresh-options', $event)" />
                    <v-autocomplete
                      v-else-if="field.type === 'select' && field.searchable"
                      v-model="config[field.key]"
                      v-model:search="selectSearch[field.key]"
                      :items="filteredSelectItems(field)"
                      :disabled="Boolean(field.disabled?.(config))"
                      :no-filter="true"
                      no-data-text="没有匹配的订阅"
                      density="compact"
                      variant="outlined"
                      hide-details="auto" />
                    <v-select
                      v-else-if="field.type === 'select'"
                      v-model="config[field.key]"
                      :items="field.items"
                      :disabled="Boolean(field.disabled?.(config))"
                      density="compact"
                      variant="outlined"
                      hide-details="auto" />
                    <v-textarea
                      v-else-if="field.type === 'textarea'"
                      v-model="config[field.key]"
                      :placeholder="field.placeholder"
                      :disabled="Boolean(field.disabled?.(config))"
                      auto-grow
                      rows="2"
                      density="compact"
                      variant="outlined"
                      hide-details="auto" />
                    <v-combobox
                      v-else-if="field.type === 'combobox'"
                      v-model="config[field.key]"
                      :items="field.items || []"
                      :loading="Boolean(field.loading)"
                      :multiple="field.multiple !== false"
                      :return-object="Boolean(field.returnObject)"
                      chips
                      closable-chips
                      clearable
                      density="compact"
                      variant="outlined"
                      hide-details="auto" />
                    <v-text-field
                      v-else-if="field.type === 'cloud-directory' || field.type === 'local-directory'"
                      v-model="config[field.key]"
                      :placeholder="field.placeholder"
                      density="compact"
                      variant="outlined"
                      hide-details="auto">
                      <template #append-inner>
                        <v-btn
                          :icon="field.type === 'local-directory' ? 'mdi-folder-open-outline' : 'mdi-folder-search-outline'"
                          variant="text"
                          color="primary"
                          size="small"
                          :title="field.type === 'local-directory' ? '浏览并选择本地目录' : '浏览网盘目录'"
                          @click="emit(
                            'browse-directory',
                            field.key,
                            field.driveProvider,
                            field.type === 'local-directory',
                            field.directoryDefaultPath,
                          )" />
                      </template>
                    </v-text-field>
                    <v-text-field
                      v-else-if="field.type === 'proxy'"
                      v-model="config[field.key]"
                      :name="field.key"
                      autocomplete="off"
                      :placeholder="field.placeholder"
                      clearable
                      density="compact"
                      variant="outlined"
                      hide-details="auto">
                      <template #append-inner>
                        <v-btn
                          icon="mdi-lan-connect"
                          variant="text"
                          color="primary"
                          size="small"
                          title="测试代理连通性、延迟和出口"
                          :loading="testingProxy"
                          :disabled="testingProxy || !hasText(config[field.key])"
                          @click="emit('test-proxy')" />
                      </template>
                    </v-text-field>
                    <v-text-field
                      v-else-if="field.type === 'auto-subscribe-proxy'"
                      v-model="config[field.key]"
                      :name="field.key"
                      autocomplete="off"
                      :placeholder="field.placeholder"
                      clearable
                      density="compact"
                      variant="outlined"
                      hide-details="auto">
                      <template #append-inner>
                        <v-btn
                          icon="mdi-lan-connect"
                          variant="text"
                          color="primary"
                          size="small"
                          title="测试榜单代理连通性和延迟"
                          :loading="testingAutoSubscribeProxy"
                          :disabled="testingAutoSubscribeProxy || !hasText(config[field.key])"
                          @click="emit('test-auto-subscribe-proxy')" />
                      </template>
                    </v-text-field>
                    <v-text-field
                      v-else-if="field.type === 'number'"
                      v-model.number="config[field.key]"
                      type="number"
                      :min="field.min"
                      :max="field.max"
                      :suffix="field.suffix"
                      :placeholder="field.placeholder"
                      :clearable="field.clearable"
                      :disabled="Boolean(field.disabled?.(config))"
                      density="compact"
                      variant="outlined"
                      hide-details="auto" />
                    <v-text-field
                      v-else
                      v-model="config[field.key]"
                      :type="field.type || 'text'"
                      :name="field.key"
                      :autocomplete="field.type === 'password' ? 'new-password' : field.autocomplete || 'off'"
                      :placeholder="field.placeholder"
                      :disabled="Boolean(field.disabled?.(config))"
                      density="compact"
                      variant="outlined"
                      hide-details="auto">
                      <template v-if="field.scanProvider || getAssociatedTestSource(group, field)" #append-inner>
                        <v-btn
                          v-if="field.scanProvider"
                          icon="mdi-qrcode-scan"
                          variant="text"
                          color="primary"
                          size="small"
                          title="扫码登录"
                          @click="emit('scan', field.scanProvider)" />
                        <v-btn
                          v-if="getAssociatedTestSource(group, field)"
                          icon="mdi-flask-outline"
                          variant="text"
                          color="primary"
                          size="small"
                          :loading="testingSource === getAssociatedTestSource(group, field).source"
                          :disabled="
                            !isTestSourceConfigured(getAssociatedTestSource(group, field).source) ||
                            (Boolean(testingSource) && testingSource !== getAssociatedTestSource(group, field).source)
                          "
                          :title="testSourceTitle(getAssociatedTestSource(group, field).source) || '测试搜索'"
                          @click="emit('test-source', getAssociatedTestSource(group, field).source)" />
                      </template>
                    </v-text-field>
                  </div>
                </div>
                <template v-else>
                  <AccountInfo
                    v-if="field.type === 'account'"
                    :account="getAccountInfo(field)"
                    :compact="Boolean(field.compact)"
                    :loading="refreshingAccounts.includes(field.accountKey)"
                    :refreshable="Boolean(field.accountKey)"
                    @refresh="emit('refresh-account', field.accountKey)" />
                  <v-alert v-else-if="field.type === 'info'" type="info" variant="tonal" density="compact">
                    <div class="text-body-2 font-weight-medium mb-1">
                      {{ field.label }}
                    </div>
                    <div v-for="line in field.lines || []" :key="line" class="text-caption mb-1">• {{ line }}</div>
                  </v-alert>
                  <div v-else-if="field.type === 'media-library-webhook'" class="media-library-webhook">
                    <v-alert
                      v-if="!(field.items || []).length"
                      type="warning"
                      variant="tonal"
                      density="compact"
                      text="尚未配置 Emby 媒体服务器，暂时无法生成通知地址。" />
                    <v-text-field
                      v-for="item in field.items || []"
                      v-else
                      :key="item.value"
                      :model-value="mediaLibraryWebhookUrl(field, item.value)"
                      :label="`${item.title || item.value} Webhook URL`"
                      readonly
                      density="compact"
                      variant="outlined"
                      hide-details="auto">
                      <template #append-inner>
                        <div class="media-library-webhook__actions">
                          <v-btn
                            icon="mdi-content-copy"
                            variant="text"
                            color="primary"
                            size="small"
                            title="复制 Webhook URL"
                            @click="emit('copy-text', mediaLibraryWebhookUrl(field, item.value))" />
                        </div>
                      </template>
                    </v-text-field>
                  </div>
                  <v-btn
                    v-else-if="field.type === 'test-source' && !isFieldEmbedded(group, field)"
                    color="primary"
                    variant="tonal"
                    prepend-icon="mdi-flask-outline"
                    :loading="testingSource === field.source"
                    :disabled="
                      !isTestSourceConfigured(field.source) || (Boolean(testingSource) && testingSource !== field.source)
                    "
                    :title="testSourceTitle(field.source)"
                    @click="emit('test-source', field.source)">
                    {{ field.label }}
                  </v-btn>
                  <v-btn
                    v-else-if="field.type === 'test-auto-subscribe'"
                    color="primary"
                    variant="tonal"
                    prepend-icon="mdi-flask-outline"
                    :loading="testingAutoSubscribe === field.provider"
                    :disabled="
                      !isAutoSubscribeConfigured(field.provider) ||
                      (Boolean(testingAutoSubscribe) && testingAutoSubscribe !== field.provider)
                    "
                    :title="autoSubscribeTestTitle(field.provider)"
                    @click="emit('test-auto-subscribe', field.provider)">
                    {{ field.label }}
                  </v-btn>
                  <div v-else-if="field.type === 'hdhive-oauth'" class="hdhive-oauth-panel">
                    <div class="d-flex align-center flex-wrap ga-2 mb-2">
                      <v-chip size="small" variant="tonal" :color="config.hdhive_access_token ? 'success' : 'warning'">
                        {{ config.hdhive_access_token ? "已获取用户 Token" : "尚未完成用户授权" }}
                      </v-chip>
                      <span class="text-caption text-medium-emphasis">授权范围：query unlock write</span>
                    </div>
                    <v-text-field
                      v-if="config.hdhive_response_mode !== 'postmessage'"
                      v-model="config.hdhive_oauth_callback"
                      label="授权完成后的完整回调 URL"
                      hint="请粘贴同时包含 code 和 state 的完整地址；插件会校验 state 后在服务端换取 Token。"
                      persistent-hint
                      clearable
                      density="compact"
                      variant="outlined"
                      hide-details="auto"
                      class="mb-2" />
                    <div class="d-flex flex-wrap ga-2">
                      <v-btn
                        color="primary"
                        variant="tonal"
                        prepend-icon="mdi-open-in-new"
                        :loading="hdhiveOauthAction === 'start'"
                        :disabled="Boolean(hdhiveOauthAction) && hdhiveOauthAction !== 'start'"
                        @click="emit('hdhive-oauth-start')">
                        打开 HDHive 授权页
                      </v-btn>
                      <v-btn
                        v-if="config.hdhive_response_mode !== 'postmessage'"
                        color="success"
                        variant="tonal"
                        prepend-icon="mdi-shield-check-outline"
                        :loading="hdhiveOauthAction === 'exchange'"
                        :disabled="Boolean(hdhiveOauthAction) || !String(config.hdhive_oauth_callback || '').trim()"
                        @click="emit('hdhive-oauth-exchange')">
                        校验回调并完成授权
                      </v-btn>
                    </div>
                  </div>
                  <div v-else-if="field.type === 'cleanup-residue'" class="d-flex align-center flex-wrap ga-2">
                    <v-btn
                      color="warning"
                      variant="tonal"
                      prepend-icon="mdi-broom"
                      :loading="residueCleaning"
                      :disabled="residueCleaning"
                      @click="cleanupResidue(field)">
                      {{ field.label }}
                    </v-btn>
                    <span v-if="field.hint" class="text-caption text-medium-emphasis">{{ field.hint }}</span>
                  </div>
                  <!-- 3.9.7 P1-11/P1-15：体检按钮字段（智能体检 / 驱动测试）——
                    只发事件，由挂载方打开已有的 DoctorDialog（复用体检，
                    不新开后端端点）；按钮文案取 field.label。 -->
                  <div v-else-if="field.type === 'doctor'" class="d-flex align-center flex-wrap ga-2">
                    <v-btn
                      :color="field.color || 'primary'"
                      :variant="field.variant || 'tonal'"
                      :prepend-icon="field.icon || 'mdi-heart-pulse'"
                      @click="emit('open-doctor')">
                      {{ field.buttonText || field.label }}
                    </v-btn>
                    <span v-if="field.hint" class="text-caption text-medium-emphasis">{{ field.hint }}</span>
                  </div>
                  <!-- 3.9.7 P1-11：诊断导出按钮字段——GET 诊断包并下载为 JSON
                    文件（与 cleanup-residue 同款：组件内自含调用 + notify）。 -->
                  <div v-else-if="field.type === 'diagnostic-export'" class="d-flex align-center flex-wrap ga-2">
                    <v-btn
                      color="primary"
                      variant="tonal"
                      :prepend-icon="field.icon || 'mdi-download'"
                      :loading="diagnosticExporting"
                      :disabled="diagnosticExporting"
                      @click="exportDiagnostic(field)">
                      {{ field.buttonText || field.label }}
                    </v-btn>
                    <span v-if="field.hint" class="text-caption text-medium-emphasis">{{ field.hint }}</span>
                  </div>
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
                    <div v-if="field.hint" class="text-caption text-medium-emphasis mb-3">{{ field.hint }}</div>
                    <div
                      v-for="(document, documentIndex) in onlineDocuments(field.key)"
                      :key="documentIndex"
                      class="online-document-row">
                      <v-text-field
                        v-model="document.url"
                        label="文档地址"
                        placeholder="https://docs.qq.com/..."
                        density="compact"
                        variant="outlined"
                        hide-details="auto" />
                      <v-select
                        v-model="document.resource_types"
                        label="资源类型"
                        :items="onlineDocumentTypeItems(field)"
                        item-title="title"
                        item-value="value"
                        multiple
                        chips
                        closable-chips
                        density="compact"
                        variant="outlined"
                        hide-details="auto" />
                      <v-btn
                        icon="mdi-plus"
                        variant="text"
                        color="primary"
                        title="在下方添加文档"
                        @click="addOnlineDocument(field.key, documentIndex)" />
                      <v-btn
                        icon="mdi-delete-outline"
                        variant="text"
                        color="error"
                        title="删除此文档"
                        @click="removeOnlineDocument(field.key, documentIndex)" />
                    </div>
                  </div>
                </template>
              </v-col>
            </template>
          </v-row>
        </section>
      </template>
        </div>
      </transition>
    </div>
    <ConfirmDialog
      v-model="resetDialogVisible"
      :title="`确认恢复【${currentSubtabTitle}】默认值？`"
      confirm-text="恢复默认值"
      alert-type="error"
      alert-text="仅将当前渠道的相关配置项恢复为默认值，不会影响其他渠道与全局设置。"
      @confirm="executeResetSubtab">
      <div>确认将【<strong>{{ currentSubtabTitle }}</strong>】的所有配置项恢复为初始默认值？</div>
    </ConfirmDialog>
  </div>
</template>

<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from "vue";
import AccountInfo from "./AccountInfo.vue";
import CheckinTimeline from "./CheckinTimeline.vue";
import RegionMediaMapField from "./RegionMediaMapField.vue";
import MultiSelectDialogField from "./MultiSelectDialogField.vue";
import ConfirmDialog from "../dialogs/ConfirmDialog.vue";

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
  // 3.9.4：内嵌到手写页（DownloadTransferPage）时不显示“ N 组 +
  // 全部展开/全部收起”工具条——它会把后 3 组标成一个独立小块，
  // 破坏 6 组扁平一列；默认 false，其他面不受影响。
  hideFoldToolbar: { type: Boolean, default: false },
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
  "online-documents",
])

function isRowField(field) {
  return !ROW_EXCLUDED_FIELD_TYPES.has(field?.type)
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

const selectSearch = ref({})

function normalizeSearchText(value) {
  return String(value ?? "")
    .normalize("NFKC")
    .toLocaleLowerCase()
    .replace(/\s+/g, "")
}

function filteredSelectItems(field) {
  const items = Array.isArray(field.items) ? field.items : []
  const keyword = normalizeSearchText(selectSearch.value[field.key])
  if (!keyword) return items
  const selected = new Set(
    (Array.isArray(props.config[field.key]) ? props.config[field.key] : [props.config[field.key]])
      .filter((value) => value !== undefined && value !== null)
      .map((value) => String(value)),
  )
  return items.filter(
    (item) =>
      selected.has(String(item?.value ?? "")) ||
      normalizeSearchText(`${item?.title || ""} ${item?.value || ""}`).includes(keyword),
  )
}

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
// 标题，isGroupExpanded 永远对不上它，不影响渲染；collapseAll /
// expandAll 原样保留它，免得下次 seed 又把用户收起的组重新展开。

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

function expandAllGroups() {
  const next = new Set(visibleGroups.value.map((g) => g.title))
  // 迁移标记原样保留（它是折叠记忆值里的一项，不占分组标题）。
  if (expandedGroups.value.has(DRIVE_UPLOAD_MIGRATION_MARKER)) next.add(DRIVE_UPLOAD_MIGRATION_MARKER)
  expandedGroups.value = next
  saveFoldState()
}

function collapseAllGroups() {
  // 只留迁移标记，其余全收起——否则下次 seed 会把用户收起的
  // 驱动上传 4 组又重新展开。
  expandedGroups.value = new Set(
    expandedGroups.value.has(DRIVE_UPLOAD_MIGRATION_MARKER) ? [DRIVE_UPLOAD_MIGRATION_MARKER] : [],
  )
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
  })
})

function mediaLibraryWebhookUrl(field, serverName) {
  const relativeUrl = String(field?.urls?.[serverName] || "").trim()
  return relativeUrl ? new URL(relativeUrl, window.location.origin).toString() : ""
}
</script>

<style scoped>
.config-tab-content {
  /* 3.7.7：行高/留白统一变量——设置弹窗与七页签共用 ConfigSection，
     两处行高/间距以这里为准，不再各处写死数值；TabConfigSection 不自带
     行样式（见其文件头注释），故两处天然一致。 */
  --csx-config-row-pad-y: 12px;
  --csx-config-row-gap: 16px;
  --csx-config-row-label-gap: 2px;
  --csx-config-group-gap: 22px;
  --csx-config-row-pad-y-mobile: 10px;
  --csx-config-row-gap-mobile: 8px;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.config-section-scroll {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  min-height: 0;
  flex: 1 1 0;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
  touch-action: pan-y;
  scrollbar-width: none;
}

.config-section-scroll::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}

/* 3.8.1：扁平列表改回双层卡片（复刻原型）——组头在卡片之上，
   组与组之间 22px 间距，不再画 v-divider 分隔；组头 + 卡片
   共用 .config-group 的 margin-bottom。 */
.config-group {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  margin-bottom: var(--csx-config-group-gap);
  padding: 0;
  box-sizing: border-box;
  background: transparent;
  border: none;
  border-radius: 0;
}

.config-group:last-child {
  margin-bottom: 0;
}

/* 3.8.1：字段行（复刻原型 .srow）——标题 + 说明在左，控件在右；
   min-height 52px、padding 12px 16px；行与行之间 hair2 顶边分隔
   （首行无顶边，替代旧 border-bottom + 末行去边）。 */
.config-field-row {
  display: flex;
  align-items: center;
  gap: var(--csx-config-row-gap);
  width: 100%;
  min-width: 0;
  min-height: 52px;
  padding: var(--csx-config-row-pad-y) 16px;
  border-top: 1px solid var(--csx-border-hair-2, rgba(15, 23, 42, 0.06));
  box-sizing: border-box;
}

.config-field-col:has(> .config-field-row) {
  margin-bottom: 0;
  padding-top: 0;
  padding-bottom: 0;
  padding-inline: 0;
}

.config-field-col:first-child > .config-field-row {
  border-top: none;
}

.config-field-label {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--csx-config-row-label-gap);
}

.config-field-title {
  font-size: 0.875rem;
  font-weight: 560;
  line-height: 1.4;
  color: rgb(var(--v-theme-on-surface));
}

.config-field-hint {
  font-size: 0.76rem;
  line-height: 1.5;
  color: rgba(var(--v-theme-on-surface), 0.58);
  overflow-wrap: anywhere;
}

.config-field-control {
  flex: 0 0 320px;
  width: 320px;
  max-width: 55%;
  min-width: 0;
  display: flex;
  justify-content: flex-end;
}

.config-field-control > * {
  width: 100%;
  min-width: 0;
}

/* 开关本身不撑满控件列：贴右对齐，标题留在左侧。 */
.config-field-control > .config-switch {
  width: auto;
  margin-left: auto;
}

/* 现代连贯一体化二级 Tab 选项卡（Line Tab）设计 */
.subtab-wrapper {
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
  margin-bottom: 16px;
  flex: 0 0 auto;
  border-bottom: 1px solid rgba(var(--v-border-color), 0.12);
  gap: 2px;
}

.subtab-arrow-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  border: none;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.55);
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s ease;
  margin-bottom: 2px;
}

.subtab-arrow-btn:hover:not(.is-disabled) {
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.08);
  transform: scale(1.06);
}

.subtab-arrow-btn.is-disabled {
  opacity: 0.22;
  cursor: default;
  pointer-events: none;
}

.subtab-viewport-wrapper {
  position: relative;
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
}

.subtab-fade-mask {
  position: absolute;
  top: 0;
  bottom: 1px;
  width: 28px;
  pointer-events: none;
  z-index: 2;
  transition: opacity 0.2s ease;
}

.subtab-fade-mask--left {
  left: 0;
  background: linear-gradient(to right, rgb(var(--v-theme-surface)), transparent);
}

.subtab-fade-mask--right {
  right: 0;
  background: linear-gradient(to left, rgb(var(--v-theme-surface)), transparent);
}

.subtab-menu-trigger {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 30px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid rgba(var(--v-border-color), 0.18);
  background: rgba(var(--v-theme-on-surface), 0.03);
  color: rgba(var(--v-theme-on-surface), 0.75);
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s ease;
  margin-left: 4px;
  margin-bottom: 2px;
  white-space: nowrap;
}

.subtab-menu-text {
  font-size: 0.8125rem;
  font-weight: 500;
  line-height: 1;
}

.subtab-menu-trigger:hover,
.subtab-menu-trigger.has-hidden {
  color: rgb(var(--v-theme-primary));
  border-color: rgba(var(--v-theme-primary), 0.35);
  background: rgba(var(--v-theme-primary), 0.06);
}

.subtab-more-dot {
  position: absolute;
  top: -2px;
  right: -2px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: rgb(var(--v-theme-primary));
  box-shadow: 0 0 0 2px rgb(var(--v-theme-surface));
  animation: pulse-dot 2s infinite ease-in-out;
}

@keyframes pulse-dot {
  0%, 100% {
    transform: scale(1);
    opacity: 0.9;
  }
  50% {
    transform: scale(1.3);
    opacity: 1;
  }
}

.subtab-dropdown-menu {
  max-height: 380px;
  overflow-y: auto;
  overflow-x: hidden;
  width: max-content;
  min-width: 0;
  /* 3.7.0：390px 窄屏下渠道名再长也不得撑出视口；标题超出时省略。 */
  max-width: calc(100vw - 24px);
  padding: 5px;
  background-color: rgb(var(--v-theme-surface));
  border: 1px solid rgba(var(--v-border-color), 0.18);
  border-radius: 10px !important;
  box-shadow: 0 10px 28px -4px rgba(0, 0, 0, 0.14), 0 2px 6px -1px rgba(0, 0, 0, 0.06);
}

.subtab-dropdown-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 4px 8px 6px;
  font-size: 0.75rem;
  font-weight: 600;
  color: rgba(var(--v-theme-on-surface), 0.52);
  border-bottom: 1px solid rgba(var(--v-border-color), 0.08);
  margin-bottom: 4px;
  user-select: none;
  white-space: nowrap;
}

.subtab-dropdown-count {
  font-size: 0.6875rem;
  padding: 0 5px;
  height: 16px;
  line-height: 16px;
  border-radius: 4px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: rgba(var(--v-theme-on-surface), 0.58);
  font-weight: 600;
}

.subtab-dropdown-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: max-content;
  min-width: 100%;
  max-width: 100%;
}

.subtab-dropdown-item {
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
  height: 32px;
  padding: 0 8px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.78);
  cursor: pointer;
  text-align: left;
  user-select: none;
  transition: all 0.15s cubic-bezier(0.4, 0, 0.2, 1);
  font-size: 0.84rem;
  white-space: nowrap;
}

.subtab-dropdown-item:hover {
  background: rgba(var(--v-theme-on-surface), 0.05);
  color: rgb(var(--v-theme-on-surface));
}

.subtab-dropdown-item.is-active {
  background: rgba(var(--v-theme-primary), 0.09) !important;
  color: rgb(var(--v-theme-primary)) !important;
  font-weight: 600;
}

.subtab-dropdown-icon {
  margin-right: 8px;
  flex-shrink: 0;
  opacity: 0.72;
}

.subtab-dropdown-item.is-active .subtab-dropdown-icon {
  opacity: 1;
  color: rgb(var(--v-theme-primary));
}

.subtab-dropdown-title {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
  margin-right: 12px;
}

.subtab-dropdown-check {
  margin-left: auto;
  flex-shrink: 0;
  color: rgb(var(--v-theme-primary));
}

.subtab-scroll-container {
  flex: 1 1 auto;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
  scroll-behavior: smooth;
}

.subtab-scroll-container::-webkit-scrollbar {
  display: none;
}

.subtab-bar {
  display: inline-flex;
  align-items: flex-end;
  gap: 2px;
  padding: 0;
  background: transparent !important;
  border: none !important;
}

.subtab-item {
  position: relative;
  display: inline-flex;
  align-items: center;
  height: 34px;
  padding: 0 13px;
  border: none !important;
  border-radius: 6px 6px 0 0;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.7);
  font-size: 0.875rem;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  user-select: none;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  flex-shrink: 0;
  margin-bottom: -1px;
}

.subtab-item:hover {
  color: rgb(var(--v-theme-on-surface));
  background: rgba(var(--v-theme-on-surface), 0.04);
}

.subtab-item--active {
  color: rgb(var(--v-theme-primary)) !important;
  font-weight: 600;
  background: rgba(var(--v-theme-primary), 0.06) !important;
}

.subtab-item--active::after {
  content: "";
  position: absolute;
  left: 6px;
  right: 6px;
  bottom: 0;
  height: 2px;
  border-radius: 2px 2px 0 0;
  background: rgb(var(--v-theme-primary));
}

.subtab-icon {
  margin-right: 6px;
  color: inherit;
  opacity: 0.85;
}

/* 二级 Tab 切换淡入淡出动画 */
.tab-fade-enter-active,
.tab-fade-leave-active {
  transition: opacity 0.18s cubic-bezier(0.4, 0, 0.2, 1), transform 0.18s cubic-bezier(0.4, 0, 0.2, 1);
}

.tab-fade-enter-from {
  opacity: 0;
  transform: translateY(4px);
}

.tab-fade-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

.group-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  padding-bottom: 2px;
}

/* 1.10.5：分组折叠。标题整行可点，展开/收起；有修改的组标题旁有圆点。 */
.group-heading--collapsible {
  cursor: pointer;
  border-radius: 8px;
  padding: 4px 6px;
  margin-inline: -6px;
}

.group-heading--collapsible:hover {
  background: rgba(var(--v-theme-on-surface), 0.04);
}

.group-heading--collapsible:focus-visible {
  outline: 2px solid rgba(var(--v-theme-primary), 0.5);
  outline-offset: 1px;
}

.group-heading-right {
  min-width: 0;
}

.group-modified-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: rgb(var(--v-theme-primary));
  flex-shrink: 0;
}

.group-field-count {
  font-size: 0.75rem;
  color: rgba(var(--v-theme-on-surface), 0.5);
  white-space: nowrap;
}

.group-fold-chevron {
  color: rgba(var(--v-theme-on-surface), 0.55);
  flex-shrink: 0;
  transition: transform 0.2s ease;
}

.group-fold-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.group-fold-count {
  font-size: 0.75rem;
  color: rgba(var(--v-theme-on-surface), 0.5);
}

.group-fold-actions {
  display: flex;
  gap: 2px;
}

.group-fold-btn {
  border: none;
  background: transparent;
  color: rgb(var(--v-theme-primary));
  font-size: 0.78rem;
  font-weight: 500;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 6px;
}

.group-fold-btn:hover {
  background: rgba(var(--v-theme-primary), 0.08);
}

.group-heading-icon {
  flex-shrink: 0;
  /* 3.8.1：组头图标 16px（模板 size="small"）+ text2 色，与标题同色。 */
  color: var(--csx-text-secondary, rgba(var(--v-theme-on-surface), 0.62));
}

.group-heading-content {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.group-title {
  flex-shrink: 0;
  /* 3.8.1：组头标题 .81rem / 630 / text2（复刻原型 .sgroup-head）。 */
  color: var(--csx-text-secondary, rgba(var(--v-theme-on-surface), 0.62));
  font-size: 0.81rem;
  font-weight: 630;
}

.group-hint {
  font-size: 0.78rem;
  line-height: 1.45;
  color: rgba(var(--v-theme-on-surface), 0.58);
}

.subtab-pane {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.config-fields-row {
  width: 100%;
  /* 3.8.1：外层即主题 .csx-bezel（托盘底 + 4px 内边 + 18px 圆角 +
     hair2 描边，见模板 class）；这里只收掉 v-row dense 的 -4px
     横向负边距（否则卡片比容器宽 8px），并裁掉子项方角。 */
  margin-inline: 0;
  overflow: hidden;
}

.config-field-col {
  min-width: 0;
  margin-bottom: 0;
  /* 3.8.1：内层卡片面——每列（满宽行）都是卡片底，纵向连成整面；
     首/末列的圆角收成 14px（.csx-r-card），与外层托盘 18px 配对。 */
  background: var(--csx-bg-card, rgb(var(--v-theme-surface)));
}

.config-field-col:first-child {
  border-radius: 14px 14px 0 0;
}

.config-field-col:last-child {
  border-radius: 0 0 14px 14px;
}

.config-field-col:first-child:last-child {
  border-radius: 14px;
}

/* 3.8.1：统一输入框规范（复刻原型 .field）——字号 .84rem、field 底、
   hair 描边、圆角 11px、横向内边 11px、min-height 34px（旧 40px/8px）。
   描边走 --v-field-border-opacity（outline 用 currentColor + 该透明度）：
   默认 0.12 ≈ hair，hover 0.2，聚焦保持 Vuetify 原生 2px 主色边。 */
.config-field-col :deep(.v-input) {
  width: 100%;
  min-width: 0;
}

.config-field-col :deep(.v-field) {
  width: 100%;
  min-width: 0;
  height: 34px !important;
  min-height: 34px !important;
  border-radius: 11px !important;
  font-size: 0.84rem;
  background: var(--csx-field-bg, rgba(15, 23, 42, 0.045));
  --v-field-border-opacity: 0.12;
  --v-field-padding-start: 11px;
  --v-field-padding-end: 11px;
}

.config-field-col :deep(.v-field:hover .v-field__outline) {
  --v-field-border-opacity: 0.2;
}

.config-field-col :deep(.v-field__input) {
  height: 34px !important;
  min-height: 34px !important;
  padding-top: 0 !important;
  padding-bottom: 0 !important;
  display: flex;
  align-items: center;
}

/* 多行 textarea 不锁 34px 高（auto-grow 才能展开），只保底 34px。 */
.config-field-col :deep(.v-textarea .v-field),
.config-field-col :deep(.v-textarea .v-field__input) {
  height: auto !important;
  min-height: 34px !important;
}

.config-field-col :deep(.v-field__append-inner),
.config-field-col :deep(.v-field__prepend-inner),
.config-field-col :deep(.v-field__clearable) {
  padding-top: 0 !important;
  display: flex;
  align-items: center;
}

.config-field-col :deep(.v-input__details) {
  padding-inline: 4px;
  min-height: 18px;
}

.inner-test-btn {
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
}

.inner-test-btn:hover {
  transform: scale(1.1);
  background-color: rgba(var(--v-theme-primary), 0.12) !important;
}

/* 3.8.1：开关（复刻原型 .switch）——轨道 46×28px、圆角 999px、
   未选中中性底、选中 linear-gradient(135deg,#38baf4,#2eb8f0)；
   滑块 22px 白底 + 柔和阴影；滑块行程 18px（input translate ±9px，
   wrapper 46px 时左右各留 3px，见 VSwitch.css 核对）。
   旧“拟物立体弹出开关”（40×22 轨道、16px 滑块、内凹阴影、hover
   放大、按压压扁）已替换为扁平原型款。 */
.config-switch {
  min-width: 0;
  width: 46px;
  min-height: 28px;
  margin: 0;
  padding: 0;
  cursor: pointer;
  user-select: none;
}

.config-switch :deep(.v-selection-control) {
  min-height: 28px;
}

.config-switch :deep(.v-selection-control__wrapper) {
  width: 46px;
  height: 28px;
}

/* 滑块载体：未选中 -9px / 选中 +9px（Vuetify 默认 ±10px 适配
   36px 轨道；46px 轨道 + 22px 滑块对应 ±9px，!important 盖掉
   .v-locale--is-ltr.v-switch 的同级规则）。 */
.config-switch :deep(.v-selection-control__input) {
  transform: translateX(-9px) !important;
}

.config-switch :deep(.v-selection-control--dirty .v-selection-control__input) {
  transform: translateX(9px) !important;
}

/* 开关轨道：28px 高、46px 宽、999px 圆角、3px 内容内边。 */
.config-switch :deep(.v-switch__track) {
  height: 28px !important;
  width: 46px !important;
  min-width: 46px !important;
  padding: 0 3px !important;
  border-radius: 999px !important;
  opacity: 1 !important;
  background-color: rgba(var(--v-theme-on-surface), 0.18) !important;
  box-shadow: none !important;
  transition: background-color 0.2s ease !important;
}

/* 选中轨道：135deg 蓝渐变（原型款，无光晕阴影）。 */
.config-switch :deep(.v-selection-control--dirty .v-switch__track) {
  background: linear-gradient(135deg, #38baf4, #2eb8f0) !important;
  box-shadow: none !important;
}

/* 滑块：22px 白底圆点 + 柔和投影。 */
.config-switch :deep(.v-switch__thumb) {
  width: 22px !important;
  height: 22px !important;
  border-radius: 50% !important;
  background: #ffffff !important;
  box-shadow: 0 2px 5px rgba(0, 0, 0, 0.25) !important;
  transition: transform 0.2s ease, box-shadow 0.2s ease !important;
}

.config-switch :deep(.v-selection-control--dirty .v-switch__thumb) {
  background: #ffffff !important;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.25) !important;
}

.config-switch :deep(.v-label) {
  min-width: 0;
  font-size: 0.875rem;
  line-height: 1.35;
  white-space: normal;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-on-surface));
}

.config-switch :deep(.v-input__details) {
  padding-inline: 4px;
}

.hdhive-oauth-panel {
  padding: 12px;
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  border-radius: 8px;
  background: rgba(var(--v-theme-primary), 0.035);
}

.media-library-webhook {
  display: grid;
  gap: 10px;
  min-width: 0;
}

.media-library-webhook__actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.online-documents {
  min-width: 0;
}

.region-media-map {
  display: grid;
  gap: 8px;
  min-width: 0;
}

.region-media-map__panels {
  margin-top: 8px;
}

.grouped-select {
  display: grid;
  gap: 8px;
  min-width: 0;
}

.grouped-select__panels {
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  border-radius: 8px;
  overflow: hidden;
}

.online-document-row {
  display: grid;
  grid-template-columns: minmax(220px, 1.2fr) minmax(220px, 1fr) 40px 40px;
  align-items: start;
  gap: 10px;
  margin-bottom: 10px;
}

@media (max-width: 720px) {
  /* 3.8.1：卡片内边距——组边 0 + 内容区边 12px；窄屏下字段行上下堆叠
     （标题在上、控件在下满宽），行内保留 12px 横向内边（卡片内不贴边）。 */
  .config-group {
    padding: 0;
    margin-bottom: var(--csx-config-group-gap);
    border-radius: 0;
  }

  .config-field-row {
    flex-direction: column;
    align-items: stretch;
    gap: var(--csx-config-row-gap-mobile);
    padding: var(--csx-config-row-pad-y-mobile) 12px;
  }

  .config-field-control {
    flex: 1 1 auto;
    width: 100%;
    max-width: none;
  }

  .subtab-arrow-btn {
    display: none !important;
  }

  .subtab-wrapper {
    gap: 0;
    margin-bottom: 12px;
  }

  .subtab-scroll-container {
    -webkit-overflow-scrolling: touch;
    touch-action: pan-x;
    overscroll-behavior-x: contain;
  }

  /* 3.7.0：移动端触摸目标 44px——页签此前 31px、“更多”触发器 30px，
     均低于触摸目标下限；箭头仍按 3.6.3 隐藏（横向滚动条本身可滑）。 */
  .subtab-item {
    height: 44px;
    padding: 0 12px;
    font-size: 0.8125rem;
  }

  .subtab-menu-trigger {
    height: 44px;
  }

  .online-document-row {
    grid-template-columns: minmax(0, 1fr) 44px 44px;
  }

  .online-document-row :deep(.v-select) {
    grid-column: 1;
  }
}

.subtab-reset-btn {
  font-size: 11px !important;
  height: 24px !important;
  padding: 0 8px !important;
  text-transform: none !important;
  border-radius: 6px !important;
}

:deep(input:-webkit-autofill),
:deep(input:-webkit-autofill:hover),
:deep(input:-webkit-autofill:focus),
:deep(input:-webkit-autofill:active) {
  -webkit-box-shadow: 0 0 0 1000px rgb(var(--v-theme-surface)) inset !important;
  -webkit-text-fill-color: rgb(var(--v-theme-on-surface)) !important;
  transition: background-color 5000s ease-in-out 0s;
}
</style>

<style scoped>
/* #46 移动端：配置区不再用内部滚动（父级高度为 auto 时会把内容压成 0），
   改为自然撑开，由外层 workspace-body 统一滚动。 */
@media (max-width: 959px) {
  .config-tab-content {
    height: auto;
    overflow: visible;
  }
  .config-section-scroll {
    flex: 0 0 auto;
    height: auto;
    overflow: visible;
  }
}
</style>
