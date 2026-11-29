<template>
  <section class="page evidence-page" data-module="pollution_evidence">
    <header class="page-head">
      <div>
        <h2>污染证据包导出</h2>
        <p class="page-desc">
          从具体排查记录生成污染证据包。包内只收录报告评价海域内已确认的来源；
          跨区域来源会被拦截并标注来源海域，未确认项留待办、不混入正式附件。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" data-testid="evidence-to-registry" to="/evidence-downloads">
          已签发附件登记簿
        </RouterLink>
      </div>
    </header>

    <div v-if="errorMessage" class="error-banner" data-testid="evidence-error">{{ errorMessage }}</div>
    <div v-if="noticeMessage" class="notice-banner" data-testid="evidence-notice">{{ noticeMessage }}</div>

    <section class="evidence-section">
      <h3>1. 选择评价报告</h3>
      <div class="filter-bar">
        <label class="filter-item">
          <span>评价报告</span>
          <select v-model.number="reportId" data-testid="evidence-report-select" @change="onReportChange">
            <option v-for="report in reports" :key="report.id" :value="report.id">
              {{ report['报告标题'] }}（{{ report['评价海域'] }}）
            </option>
          </select>
        </label>
        <span v-if="report" class="muted-line" data-testid="evidence-report-area">
          评价海域：<strong>{{ report['评价海域'] }}</strong>
          · 监测周期：{{ report['监测周期'] }}
          · 状态：{{ report.status }}
        </span>
      </div>
    </section>

    <section class="evidence-section">
      <h3>2. 勾选排查来源</h3>
      <p class="muted-line">
        只勾选该评价海域的记录。跨区域来源提交正式附件会被拦截；未确认来源可以勾选查看，
        但只会进入待办，不会写入正式附件。
      </p>
      <table class="data-table">
        <thead>
          <tr>
            <th>收录</th>
            <th>档案号</th>
            <th>版本</th>
            <th>排查区域</th>
            <th>污染类型</th>
            <th>疑似来源</th>
            <th>污染程度</th>
            <th>排查状态</th>
            <th>海域判定</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="source in sources"
            :key="String(source.id)"
            :data-testid="`evidence-source-${source.id}`"
            :data-area-match="inReportArea(source) ? 'yes' : 'no'"
          >
            <td>
              <input
                type="checkbox"
                :checked="selectedIds.includes(Number(source.id))"
                :data-testid="`evidence-pick-${source.id}`"
                @change="toggleSource(Number(source.id))"
              />
            </td>
            <td :data-testid="`evidence-archive-${source.id}`">{{ source['档案号'] }}</td>
            <td :data-testid="`evidence-version-${source.id}`">v{{ source['版本'] ?? 1 }}</td>
            <td>{{ source['排查区域'] }}</td>
            <td>{{ source['污染类型'] }}</td>
            <td>{{ source['疑似来源'] || '—' }}</td>
            <td>{{ source['污染程度'] || '—' }}</td>
            <td>
              <span :class="source.status === '已确认' ? 'tag-ok' : 'tag-warn'">{{ source.status }}</span>
            </td>
            <td>
              <span v-if="inReportArea(source)" class="tag-ok">本海域</span>
              <span v-else class="tag-danger" :data-testid="`evidence-crossarea-${source.id}`">
                跨区域（{{ source['排查区域'] }}）
              </span>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="page-actions evidence-actions">
        <button class="btn" data-testid="evidence-preview" type="button" :disabled="!reportId" @click="runPreview">
          预检可收录范围
        </button>
        <button class="btn primary" data-testid="evidence-pack" type="button" :disabled="!reportId || packing" @click="startPack">
          {{ packing ? '打包中…' : '生成污染证据包' }}
        </button>
      </div>
    </section>

    <section v-if="preview" class="evidence-section" data-testid="evidence-preview-result">
      <h3>预检结果</h3>
      <p :class="preview.ok ? 'notice-text' : 'error-text'">{{ preview.message }}</p>
      <div class="evidence-grid">
        <article class="stat-card">
          <span class="stat-label">可收录（已确认且同海域）</span>
          <strong class="stat-value" data-testid="preview-usable">{{ preview.summary.usable_count }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">跨区域拦截</span>
          <strong class="stat-value" data-testid="preview-rejected">{{ preview.summary.rejected_count }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">未确认待办</span>
          <strong class="stat-value" data-testid="preview-pending">{{ preview.summary.pending_count }}</strong>
        </article>
      </div>

      <div v-if="preview.rejected.length" class="intercept-box" data-testid="preview-rejected-list">
        <h4>跨区域来源（不能作为正式附件）</h4>
        <ul>
          <li v-for="item in preview.rejected" :key="item.source_id">
            {{ item['档案号'] }} · {{ item['污染类型'] }} · {{ item.reason }}
          </li>
        </ul>
      </div>
      <div v-if="preview.pending.length" class="todo-box" data-testid="preview-pending-list">
        <h4>未确认来源（留待办，不混入附件）</h4>
        <ul>
          <li v-for="item in preview.pending" :key="item.source_id">
            {{ item['档案号'] }} · {{ item['排查区域'] }} · {{ item.reason }}
          </li>
        </ul>
      </div>
    </section>

    <section v-if="createdPack" class="evidence-section" data-testid="evidence-created">
      <h3>打包已发起</h3>
      <p>
        包号 <strong data-testid="created-pack-no">{{ createdPack['包号'] }}</strong>
        · 下载编号 <strong data-testid="created-download-no">{{ createdPack['下载编号'] }}</strong>
        · 状态 <span class="tag-warn" data-testid="created-pack-status">{{ createdPack.status }}</span>
      </p>
      <p class="muted-line">
        打包处理中来源若出现更正，原包会被判为过期；签发前请重新打开包详情核对。
      </p>
      <RouterLink
        class="btn primary"
        :to="`/assessment_report/${createdPack.report_id}/detail`"
        data-testid="created-open-report"
      >
        到评价报告详情核对并签发
      </RouterLink>
    </section>

    <section v-if="packs.length" class="evidence-section">
      <h3>该报告的历次证据包</h3>
      <table class="data-table">
        <thead>
          <tr>
            <th>包号</th><th>下载编号</th><th>状态</th><th>收录数</th><th>待办数</th><th>发起时间</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="pack in packs" :key="pack.id" :data-testid="`pack-row-${pack.id}`" :data-status="pack.status">
            <td>{{ pack['包号'] }}</td>
            <td>{{ pack['下载编号'] }}</td>
            <td><span :class="packClass(pack.status)">{{ pack.status }}</span></td>
            <td>{{ pack.evidence_count }}</td>
            <td>{{ pack.pending_count }}</td>
            <td>{{ pack.created_at }}</td>
            <td>
              <RouterLink class="link" :to="`/assessment_report/${pack.report_id}/detail`">打开报告详情</RouterLink>
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import {
  createPack,
  loadPackList,
  loadReports,
  loadSources,
  previewPack,
  type EvidencePackSummary,
  type PreviewResult,
} from '@/api/evidence'
import type { EntryRow } from '@/data/types'

const reports = ref<EntryRow[]>([])
const sources = ref<EntryRow[]>([])
const reportId = ref<number | null>(null)
const selectedIds = ref<number[]>([])
const preview = ref<PreviewResult | null>(null)
const packs = ref<EvidencePackSummary[]>([])
const createdPack = ref<EvidencePackSummary | null>(null)
const packing = ref(false)
const errorMessage = ref('')
const noticeMessage = ref('')

const report = computed(() => reports.value.find((item) => Number(item.id) === reportId.value) ?? null)
const reportArea = computed(() => String(report.value?.['评价海域'] ?? ''))

function inReportArea(source: EntryRow): boolean {
  const area = reportArea.value
  const sourceArea = String(source['排查区域'] ?? '')
  if (!area || !sourceArea) return false
  return area === sourceArea || area.includes(sourceArea) || sourceArea.includes(area)
}

function toggleSource(id: number) {
  const index = selectedIds.value.indexOf(id)
  if (index >= 0) selectedIds.value.splice(index, 1)
  else selectedIds.value.push(id)
}

async function loadPacks(rid: number) {
  packs.value = await loadPackList(rid)
}

async function onReportChange() {
  preview.value = null
  createdPack.value = null
  selectedIds.value = []
  if (reportId.value == null) return
  try {
    await loadPacks(reportId.value)
    // 默认只勾选本海域的已确认来源，跨区域与未确认项留给报告员显式处理
    selectedIds.value = sources.value
      .filter((source) => inReportArea(source) && source.status === '已确认')
      .map((source) => Number(source.id))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '证据包列表读取失败'
  }
}

async function runPreview() {
  if (reportId.value == null) return
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    preview.value = await previewPack(reportId.value, selectedIds.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '预检失败'
  }
}

async function startPack() {
  if (reportId.value == null) return
  packing.value = true
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await createPack(reportId.value, selectedIds.value.length ? selectedIds.value : null)
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    createdPack.value = result.pack
    noticeMessage.value = result.message
    await loadPacks(reportId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '打包失败'
  } finally {
    packing.value = false
  }
}

function packClass(status: string): string {
  if (status === '已签发') return 'tag-ok'
  if (status === '已过期') return 'tag-danger'
  if (status === '打包中') return 'tag-warn'
  return 'tag-info'
}

onMounted(async () => {
  try {
    const [reportRows, sourceRows] = await Promise.all([loadReports(), loadSources()])
    reports.value = reportRows
    sources.value = sourceRows
    if (reportRows.length) {
      reportId.value = Number(reportRows[0].id)
      await onReportChange()
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '基础数据读取失败'
  }
})
</script>

<style scoped>
.evidence-section { margin-top: 1.25rem; background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
.evidence-section h3 { margin: 0 0 8px; font-size: 15px; }
.evidence-actions { margin-top: 10px; }
.evidence-grid { display: flex; gap: 12px; margin: 8px 0; }
.muted-line { color: var(--muted); font-size: 13px; }
.intercept-box { border: 1px solid #f3c0c0; background: #fdf2f2; border-radius: 6px; padding: 10px; margin-top: 10px; color: #b42318; }
.todo-box { border: 1px solid #f2ddb4; background: #fffaf0; border-radius: 6px; padding: 10px; margin-top: 10px; color: #8a5a00; }
.intercept-box h4, .todo-box h4 { margin: 0 0 6px; font-size: 13px; }
.intercept-box ul, .todo-box ul { margin: 0; padding-left: 18px; font-size: 13px; }
.tag-ok { background: #e8f5e9; color: #2e7d32; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.tag-warn { background: #fff4e5; color: #b26a00; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.tag-danger { background: #fde8e8; color: #b42318; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.tag-info { background: #e8f0fe; color: #1f6feb; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.error-banner { padding: 10px; background: #fde8e8; color: #b42318; border-radius: 6px; margin-top: 10px; }
.notice-banner { padding: 10px; background: #eef6ff; color: #1f6feb; border-radius: 6px; margin-top: 10px; }
select { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; min-width: 320px; }
</style>
