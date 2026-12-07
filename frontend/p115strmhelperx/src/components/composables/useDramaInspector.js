/**
 * 剧集查询（Drama Inspector）共用逻辑
 * 仪表盘卡 DashboardDramaPanel 与全页 DramaInspectorSection 共用：
 * 查状态、开始扫描、扫描时每 2 秒轮询进度、拉结果、单部剧刷新。
 * 只读查询，不改任何文件。
 */
import { ref, computed, onUnmounted } from 'vue';
import { P115_STRM_HELPER_PLUGIN_ID } from '../../utils/pluginId.js';

const BASE = `plugin/${P115_STRM_HELPER_PLUGIN_ID}/drama_inspector`;
const POLL_INTERVAL_MS = 2000;

export function useDramaInspector(api) {
  const statusLoading = ref(false);
  const statusError = ref(null);
  const scanning = ref(false);
  const progress = ref(null);
  const lastScan = ref(null);

  const resultLoading = ref(false);
  const resultError = ref(null);
  const result = ref(null);

  const scanStarting = ref(false);
  const scanMessage = ref('');
  const scanMessageType = ref('info');

  let pollTimer = null;
  let wasScanning = false;
  let onScanFinished = null;

  const progressPct = computed(() => {
    const p = progress.value;
    if (!p || !p.dirs_total) return 0;
    return Math.min(100, Math.round(((p.dirs_done || 0) / p.dirs_total) * 100));
  });

  const lastScanTimeText = computed(() => {
    const s = lastScan.value;
    if (!s) return '';
    return s.finished_at || s.started_at || '';
  });

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function startPolling() {
    stopPolling();
    pollTimer = setInterval(() => {
      loadStatus();
    }, POLL_INTERVAL_MS);
  }

  /** 扫描结束后的回调（调用方用来刷新结果列表） */
  function setOnScanFinished(fn) {
    onScanFinished = typeof fn === 'function' ? fn : null;
  }

  async function loadStatus() {
    statusLoading.value = true;
    try {
      const res = await api.get(`${BASE}/status`);
      if (res && res.code === 0 && res.data) {
        const d = res.data;
        scanning.value = Boolean(d.scanning);
        progress.value = d.progress || null;
        lastScan.value = d.last_scan || null;
        statusError.value = null;
        if (scanning.value) {
          if (!pollTimer) startPolling();
        } else {
          stopPolling();
          if (wasScanning && onScanFinished) onScanFinished();
        }
        wasScanning = scanning.value;
      } else {
        throw new Error(res?.msg || '获取扫描状态失败');
      }
    } catch (err) {
      statusError.value = err.message || '获取扫描状态失败';
      stopPolling();
    } finally {
      statusLoading.value = false;
    }
  }

  async function startScan(scope) {
    if (scanning.value || scanStarting.value) return;
    scanStarting.value = true;
    scanMessage.value = '';
    try {
      const res = await api.post(`${BASE}/scan`, { scope: scope || 'all' });
      if (res && res.code === 0) {
        scanMessage.value = res.msg || '扫描已启动，后台进行中';
        scanMessageType.value = 'success';
        scanning.value = true;
        wasScanning = true;
        startPolling();
      } else if (res && res.code === 1) {
        // 已在扫描：不报错，直接跟进进度
        scanMessage.value = res.msg || '已有扫描在进行中';
        scanMessageType.value = 'info';
        scanning.value = true;
        wasScanning = true;
        startPolling();
      } else {
        throw new Error(res?.msg || '开始扫描失败');
      }
    } catch (err) {
      scanMessage.value = `开始扫描失败：${err.message || '未知错误'}`;
      scanMessageType.value = 'error';
    } finally {
      scanStarting.value = false;
    }
  }

  async function loadResult(region, statusFilter) {
    resultLoading.value = true;
    try {
      const qs = new URLSearchParams({
        region: region || 'all',
        status_filter: statusFilter || 'all',
      });
      const res = await api.get(`${BASE}/result?${qs.toString()}`);
      if (res && res.code === 0 && res.data) {
        result.value = res.data;
        resultError.value = null;
      } else {
        throw new Error(res?.msg || '获取扫描结果失败');
      }
    } catch (err) {
      resultError.value = err.message || '获取扫描结果失败';
    } finally {
      resultLoading.value = false;
    }
  }

  async function refreshDrama(tmdbId, season) {
    const res = await api.post(`${BASE}/refresh_drama`, {
      tmdb_id: tmdbId,
      season,
    });
    if (res && res.code === 0 && res.data) return res.data;
    throw new Error(res?.msg || '刷新失败');
  }

  onUnmounted(() => {
    stopPolling();
  });

  return {
    statusLoading,
    statusError,
    scanning,
    progress,
    progressPct,
    lastScan,
    lastScanTimeText,
    resultLoading,
    resultError,
    result,
    scanStarting,
    scanMessage,
    scanMessageType,
    loadStatus,
    startScan,
    loadResult,
    refreshDrama,
    setOnScanFinished,
    stopPolling,
  };
}
