<!-- 3.9.8：系统配置·缓存清理子页按复刻原型 S14 重做（info 横幅 + 4 张缓存卡，
  .cache-grid 2 列自适应，每卡标题 + 描述 + 同名 subtle block 按钮）：
  - 清理搜索缓存 → POST cache/clear {categories: ["search"]}
    （搜索结果 + Magnet 元数据缓存）；
  - 清理转存残留 → POST residue/cleanup（跨盘传输半截文件，与
    cleanup-residue 按钮同一端点）；
  - 清理 STRM 缓存 → POST cache/clear {categories: ["sync"]}：后端
    没有 STRM 专属缓存端点，最接近的现有后端是同步计算缓存（媒体识别 /
    季目录 / 洗版基线，STRM 生成下轮重算）；
  - 清理上传缓存 → POST cache/clear {categories: ["cloud"]}：115 驱动
    存储缓存（目录 ID / 文件详情 / SHA1，上传路径下轮重查）。
  根 scope 向主题同步注册（同 ShareCleanupSection），否则暗色宿主下
  本页卡片恒为浅色；新增的 csx-scope 根计入主题测试的总数
  （tests/test_csx_theme_3_8_4.py 的 EXPECTED_SCOPE_ROOT_COUNT
  12→13，见最终报告）。 -->
<template>
  <div ref="cacheCleanupScopeRef" class="csx-scope cache-cleanup-section">
    <div class="banner info flat">
      <v-icon size="16" icon="mdi-information-outline" />
      <span>清理缓存不会删除媒体文件与订阅数据，只清掉可重新生成的中间结果。</span>
    </div>

    <div class="cache-grid">
      <div v-for="card in cards" :key="card.key" class="cache-card">
        <h4>{{ card.title }}</h4>
        <p>{{ card.desc }}</p>
        <button
          type="button"
          class="btn subtle block"
          :disabled="running !== ''"
          @click="runCard(card)">
          {{ running === card.key ? "清理中…" : card.button }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from "vue"
import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"

const props = defineProps({
  api: { type: [Object, Function], required: true },
  pluginId: { type: String, default: "CloudSubscribeX" },
})
const emit = defineEmits(["notify"])

// 3.8.4：根 scope 须向主题同步注册（同 ShareCleanupSection），否则暗色宿主
// 下本页卡片恒为浅色。
const cacheCleanupScopeRef = ref(null)
useCsxHostTheme(cacheCleanupScopeRef)

const cards = [
  {
    key: "search",
    title: "清理搜索缓存",
    button: "清理搜索缓存",
    desc: "搜索结果、候选详情与 Magnet 元数据缓存",
    endpoint: "cache/clear",
    payload: { categories: ["search"] },
  },
  {
    key: "residue",
    title: "清理转存残留",
    button: "清理转存残留",
    desc: "跨盘传输半截文件与超期真名媒体残留",
    endpoint: "residue/cleanup",
    payload: {},
  },
  {
    key: "strm",
    title: "清理 STRM 缓存",
    button: "清理 STRM 缓存",
    desc: "同步计算缓存（媒体识别、季目录与洗版基线），STRM 生成下轮重算",
    endpoint: "cache/clear",
    payload: { categories: ["sync"] },
  },
  {
    key: "upload",
    title: "清理上传缓存",
    button: "清理上传缓存",
    desc: "115 驱动存储缓存（目录、文件详情与 SHA1），上传下轮重查",
    endpoint: "cache/clear",
    payload: { categories: ["cloud"] },
  },
]

const running = ref("")

async function runCard(card) {
  if (running.value) return
  running.value = card.key
  try {
    const result = await props.api.post(`plugin/${props.pluginId}/${card.endpoint}`, card.payload)
    if (!result?.success) throw new Error(result?.message || "清理缓存失败")
    emit("notify", result.message || "缓存已清理", "success")
  } catch (error) {
    emit("notify", error?.response?.data?.message || error.message || String(error), "error")
  } finally {
    running.value = ""
  }
}
</script>

<style scoped>
.cache-cleanup-section {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
