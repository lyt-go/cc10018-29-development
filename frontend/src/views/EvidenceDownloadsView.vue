<template>
  <section class="page" data-module="evidence_downloads">
    <header class="page-head">
      <div>
        <h2>已签发附件登记簿</h2>
        <p class="page-desc">
          断开响应后重新打开本页，可按下载编号逐个核对已签发附件；
          每个编号对应固定的收录版本与内容 SHA256，补报后另行生成新材料。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/pollution_source/evidence" data-testid="registry-to-export">污染证据包导出</RouterLink>
        <button class="btn" data-testid="registry-refresh" type="button" @click="reload">重新读取下载记录</button>
      </div>
    </header>

    <div v-if="errorMessage" class="error-banner" data-testid="registry-error">{{ errorMessage }}</div>
    <div v-if="noticeMessage" class="notice-banner" data-testid="registry-notice">{{ noticeMessage }}</div>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>下载编号</span>
        <input v-model="keyword" data-testid="registry-keyword" placeholder="按下载编号核对，如 EV-2026-0001" />
      </label>
      <button class="btn" data-testid="registry-query" type="submit">核对编号</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th>下载编号</th><th>包号</th><th>报告</th><th>评价海域</th>
          <th>收录数</th><th>签发时间</th><th>签发人</th><th>内容 SHA256</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in filtered" :key="item['下载编号']" :data-testid="`registry-${item['下载编号']}`">
          <td>{{ item['下载编号'] }}</td>
          <td>{{ item['包号'] }}</td>
          <td>{{ item.report_title }}</td>
          <td>{{ item.report_area }}</td>
          <td>{{ item.evidence_count }}</td>
          <td>{{ item.issued_at }}</td>
          <td>{{ item.issued_by }}</td>
          <td class="mono">{{ item.content_sha256.slice(0, 16) }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`registry-download-${item['下载编号']}`" @click="download(item['下载编号'])">
              按原版本下载
            </button>
            <button class="link" type="button" @click="toggleExpand(item['下载编号'])">
              {{ expanded === item['下载编号'] ? '收起收录' : '核对收录' }}
            </button>
          </td>
        </tr>
        <tr v-if="!filtered.length">
          <td colspan="9" class="empty-state">没有匹配的已签发附件</td>
        </tr>
      </tbody>
    </table>

    <section v-if="expandedItem" class="detail-box" data-testid="registry-detail">
      <h3>下载编号 {{ expandedItem['下载编号'] }} 的收录清单（签发时固定）</h3>
      <table class="data-table">
        <thead><tr><th>档案号</th><th>收录版本</th></tr></thead>
        <tbody>
          <tr v-for="(row, index) in expandedItem.frozen_evidence" :key="index">
            <td>{{ row['档案号'] }}</td>
            <td>v{{ row['版本'] }}</td>
          </tr>
        </tbody>
      </table>
      <p class="mono">内容 SHA256：{{ expandedItem.content_sha256 }}</p>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { downloadIssuedEvidence, loadIssuedDownloads, type IssuedDownload } from '@/api/evidence'

const items = ref<IssuedDownload[]>([])
const keyword = ref('')
const expanded = ref<string | null>(null)
const errorMessage = ref('')
const noticeMessage = ref('')

const filtered = computed(() => {
  const probe = keyword.value.trim()
  if (!probe) return items.value
  return items.value.filter((item) => item['下载编号'].includes(probe) || item['包号'].includes(probe))
})

const expandedItem = computed(
  () => items.value.find((item) => item['下载编号'] === expanded.value) ?? null,
)

function toggleExpand(downloadNo: string) {
  expanded.value = expanded.value === downloadNo ? null : downloadNo
}

async function reload() {
  errorMessage.value = ''
  try {
    items.value = await loadIssuedDownloads()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '下载记录读取失败'
  }
}

async function download(downloadNo: string) {
  errorMessage.value = ''
  try {
    await downloadIssuedEvidence(downloadNo)
    noticeMessage.value = `已按下载编号 ${downloadNo} 取回签发时的附件`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '下载失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.detail-box { margin-top: 1rem; background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
.detail-box h3 { margin: 0 0 8px; font-size: 14px; }
.mono { font-family: monospace; font-size: 12px; }
.error-banner { padding: 10px; background: #fde8e8; color: #b42318; border-radius: 6px; margin-top: 10px; }
.notice-banner { padding: 10px; background: #eef6ff; color: #1f6feb; border-radius: 6px; margin-top: 10px; }
</style>
