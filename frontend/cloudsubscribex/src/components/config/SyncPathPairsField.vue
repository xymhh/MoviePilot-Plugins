<!-- dev.21：STRM 目录对逐行编辑器（照抄 115STRM 的做法）。
  布局抄 PathMappingComposer（双栏：本地 | 箭头 | 网盘 | 操作，
  全量行多一个启用开关）；行↔字符串互转抄 usePathManagement 的
  generatePathsConfig + 解析 watcher（每对是 {local, remote, enabled}
  对象，改动拼回字符串数组）。

  存的值格式与旧 textarea-list 完全一样（仍是字符串数组）：
  全量每行 `本地#网盘#1/0`、增量每行 `本地#网盘`；不改后端、
  不做数据迁移。浏览选目录按钮这次不做：CSX 的 browse-directory
  是整字段写回（Config.vue 的 selectDirectory 直接写
  config[fieldKey]），行级写回要改共享选择器契约，见汇报。
-->
<template>
  <div class="sync-path-pairs">
    <div class="sync-path-head">
      <span class="sync-path-label">{{ field.label }}</span>
      <span v-if="field.hint" class="sync-path-hint">{{ field.hint }}</span>
    </div>
    <div
      v-for="(row, index) in rows"
      :key="index"
      class="sync-path-card">
      <div
        class="sync-path-row"
        :class="{ 'sync-path-row--with-toggle': showEnabled }">
        <label
          v-if="showEnabled"
          class="switch sync-path-enabled"
          :title="row.enabled ? '参与同步，点击停用' : '已停用，点击恢复'">
          <input
            type="checkbox"
            v-model="row.enabled"
            :disabled="disabled">
          <span class="tr" />
        </label>
        <input
          v-model="row.local"
          type="text"
          class="field"
          :placeholder="field.localPlaceholder || '本地目录，如 /strm/115网盘/电影'"
          :disabled="disabled">
        <span class="sync-path-arrow" aria-hidden="true">
          <v-icon icon="mdi-arrow-right" size="16" />
        </span>
        <input
          v-model="row.remote"
          type="text"
          class="field"
          :placeholder="field.remotePlaceholder || '网盘目录，如 /Alist/影视/moviepilot/媒体库/电影'"
          :disabled="disabled">
        <button
          type="button"
          class="mini-btn sync-path-remove"
          title="删除这一对"
          :disabled="disabled"
          @click="removeRow(index)">
          <v-icon icon="mdi-delete-outline" size="13" />
        </button>
      </div>
      <div
        v-if="(row.local && !row.remote) || (!row.local && row.remote)"
        class="sync-path-warn">
        <v-icon icon="mdi-alert-circle-outline" size="14" />
        <span>请补全成对目录，单侧留空将不会生效</span>
      </div>
    </div>
    <div>
      <button
        type="button"
        class="btn subtle sm"
        :disabled="disabled"
        @click="addRow">
        <v-icon icon="mdi-plus" size="13" />
        {{ field.addLabel || "添加目录对" }}
      </button>
    </div>
  </div>
</template>

<script setup>
import {ref, watch} from "vue";

const props = defineProps({
  modelValue: {type: [String, Array], default: () => []},
  field: {type: Object, required: true},
  disabled: {type: Boolean, default: false},
});

const emit = defineEmits(["update:modelValue"]);

// 全量行带启用开关（showEnabled），增量没有：与 115STRM
// fullSyncPaths / incrementSyncPaths 同款。
const showEnabled = Boolean(props.field?.showEnabled);

function blankRow() {
  return {local: "", remote: "", enabled: true};
}

// 行 → 值：与后端 parse_sync_paths（split("#", 2)，行尾 #0 停用）
// 同款语义。两侧都空的行不写出；增量行不带 #1/0 后缀，但旧数据里
// 已有的 #0 照原样带回，不擅自启用。
function parseLines(value) {
  const lines = Array.isArray(value)
    ? value.map((item) => String(item ?? ""))
    : String(value ?? "").split("\n");
  const parsed = [];
  for (const raw of lines) {
    const line = String(raw ?? "").trim();
    if (!line) continue;
    const first = line.indexOf("#");
    if (first < 0) {
      parsed.push({local: line, remote: "", enabled: true});
      continue;
    }
    const local = line.slice(0, first);
    const rest = line.slice(first + 1);
    const second = rest.indexOf("#");
    const remote = second < 0 ? rest : rest.slice(0, second);
    const flag = second < 0 ? "" : rest.slice(second + 1).trim();
    parsed.push({local, remote, enabled: flag !== "0"});
  }
  return parsed.length ? parsed : [blankRow()];
}

function serialize(list) {
  const out = [];
  for (const row of list || []) {
    const local = String(row?.local || "").trim();
    const remote = String(row?.remote || "").trim();
    if (!local && !remote) continue;
    if (showEnabled) out.push(`${local}#${remote}#${row?.enabled === false ? "0" : "1"}`);
    else if (row?.enabled === false) out.push(`${local}#${remote}#0`);
    else out.push(`${local}#${remote}`);
  }
  return out;
}

const rows = ref([blankRow()]);

// 外部值（初次加载 / 恢复默认值 / 后端下发）变化时才重解析；
// 行内编辑只走下面的深监听，不重置 rows，避免输入中丢光标。
watch(
  () => props.modelValue,
  (value) => {
    const next = parseLines(value);
    if (JSON.stringify(serialize(next)) !== JSON.stringify(serialize(rows.value))) {
      rows.value = next;
    }
  },
  {immediate: true},
);

watch(
  rows,
  () => {
    const next = serialize(rows.value);
    if (JSON.stringify(next) !== JSON.stringify(serialize(parseLines(props.modelValue)))) {
      emit("update:modelValue", next);
    }
  },
  {deep: true},
);

function addRow() {
  rows.value.push(blankRow());
}

function removeRow(index) {
  rows.value.splice(index, 1);
  if (!rows.value.length) rows.value = [blankRow()];
}
</script>

<style scoped>
/* 布局抄 115STRM PathMappingComposer（双栏卡片 + 窄屏堆叠），
   控件与 token 用 CSX 原型那套（.field/.mini-btn/.btn/.switch、
   --hair/--inset/--text2/--ink-blue/--amber/--red）。 */
.sync-path-pairs {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 0;
  min-width: 0;
}

.sync-path-head {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sync-path-label {
  font-size: 0.85rem;
  font-weight: 620;
}

.sync-path-hint {
  font-size: 0.76rem;
  color: var(--text2);
}

.sync-path-card {
  padding: 10px 12px;
  border: 1px solid var(--hair);
  border-radius: 12px;
  background: var(--inset);
  min-width: 0;
}

.sync-path-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 26px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.sync-path-row--with-toggle {
  grid-template-columns: auto minmax(0, 1fr) 26px minmax(0, 1fr) auto;
}

.sync-path-row .field {
  min-width: 0;
}

.sync-path-arrow {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--ink-blue);
  opacity: 0.75;
}

.sync-path-enabled {
  flex: none;
}

.sync-path-remove {
  flex: none;
  color: var(--red);
}

.sync-path-warn {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.73rem;
  color: var(--amber);
}

@media (max-width: 700px) {
  .sync-path-row,
  .sync-path-row--with-toggle {
    grid-template-columns: minmax(0, 1fr);
  }

  .sync-path-arrow {
    transform: rotate(90deg);
    justify-self: center;
    height: 16px;
  }

  .sync-path-enabled,
  .sync-path-remove {
    justify-self: end;
  }
}
</style>
