<!-- 3.9.8：目录树节点——原型 .finder 行形态（文件夹图标 + 名称 +
  展开 chevron），不再用 v-btn/v-icon。props/emits 不变。 -->
<template>
  <div class="tree-node">
    <div
      class="tree-row"
      :class="{ selected: node.path === selectedPath }"
      :style="{ paddingLeft: `${depth * 18 + 4}px` }"
      @click="$emit('select', node)"
      @dblclick.stop="$emit('toggle', node)">
      <button
        type="button"
        class="mini-btn tree-toggle"
        :disabled="disabled || node.loading"
        :aria-label="node.expanded ? '收起' : '展开'"
        @click.stop="$emit('toggle', node)"
        @dblclick.stop>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="node.expanded ? 'M5 9l7 7 7-7' : 'M9 5l7 7-7 7'" /></svg>
      </button>
      <svg class="tree-folder" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11z" /></svg>
      <span class="tree-label">{{ node.name }}</span>
      <span v-if="node.loading" class="tree-loading">读取中…</span>
    </div>
    <template v-if="node.expanded">
      <DirectoryTreeNode
        v-for="child in node.children"
        :key="child.id || child.path"
        :node="child"
        :selected-path="selectedPath"
        :depth="depth + 1"
        :disabled="disabled"
        @select="$emit('select', $event)"
        @toggle="$emit('toggle', $event)" />
      <div
        v-if="node.loaded && !node.loading && !node.children.length"
        class="tree-empty"
        :style="{ paddingLeft: `${(depth + 1) * 18 + 34}px` }">
        无子文件夹
      </div>
    </template>
  </div>
</template>

<script setup>
defineProps({
  node: {type: Object, required: true},
  selectedPath: {type: String, default: "/"},
  depth: {type: Number, default: 0},
  disabled: {type: Boolean, default: false},
})
defineEmits(["select", "toggle"]);
</script>

<style scoped>
.tree-row {
  display: flex;
  min-height: 36px;
  align-items: center;
  gap: 4px;
  border-radius: 9px;
  cursor: pointer;
  padding-right: 8px;
}

.tree-row:hover {
  background: rgba(46, 184, 240, 0.07);
}

.tree-row.selected {
  color: var(--ink-blue);
  background: rgba(46, 184, 240, 0.14);
}

.tree-toggle {
  border: none;
  background: transparent;
}

.tree-folder {
  width: 16px;
  height: 16px;
  color: var(--amber);
  flex: none;
}

.tree-label {
  min-width: 0;
  padding-right: 8px;
  overflow-wrap: anywhere;
  font-size: 0.84rem;
}

.tree-loading {
  font-size: 0.72rem;
  color: var(--text3);
}

.tree-empty {
  min-height: 28px;
  line-height: 28px;
  font-size: 0.76rem;
  color: var(--text2);
}
</style>
