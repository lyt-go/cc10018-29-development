<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
        <RouterLink
          v-if="meta.key === 'pollution_source'"
          class="btn evidence-link"
          data-testid="open-evidence-export"
          to="/pollution_source/evidence"
        >
          导出污染证据包
        </RouterLink>
        <RouterLink
          v-if="meta.key === 'pollution_source'"
          class="btn evidence-link"
          data-testid="open-download-registry"
          to="/evidence-downloads"
        >
          已签发附件登记簿
        </RouterLink>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th v-if="hasEvidenceColumns">档案号</th>
          <th v-if="hasEvidenceColumns">版本</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)" :data-version="String(row['版本'] ?? '')">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td v-if="hasEvidenceColumns" :data-testid="`archive-${row.id}`">{{ row['档案号'] ?? '—' }}</td>
          <td v-if="hasEvidenceColumns" :data-testid="`version-${row.id}`">v{{ row['版本'] ?? 1 }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <RouterLink
              v-if="meta.key === 'assessment_report'"
              class="link"
              :data-testid="`detail-${row.id}`"
              :to="`/assessment_report/${row.id}/detail`"
            >
              报告详情
            </RouterLink>
            <button
              v-if="hasEvidenceColumns"
              class="link"
              type="button"
              :data-testid="`correct-${row.id}`"
              @click="openCorrect(row)"
            >
              登记更正
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + (hasEvidenceColumns ? 4 : 2)" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showCorrect" class="modal-backdrop" data-testid="correct-modal">
      <form class="modal" @submit.prevent="submitCorrect">
        <h3>登记排查更正</h3>
        <p class="modal-hint">
          档案号 {{ correctRow?.['档案号'] }} · 当前 v{{ correctRow?.['版本'] ?? 1 }}。
          更正只升版本、不改档案号；已签发附件仍按原收录版本可查。
        </p>
        <label v-for="field in correctableFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="correctValues[field]" :data-testid="`correct-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCorrect = false">取消</button>
          <button class="btn primary" data-testid="submit-correct" type="submit" :disabled="correcting">
            {{ correcting ? '提交中…' : '确认更正' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="noticeMessage" class="notice-text" data-testid="workbench-notice">{{ noticeMessage }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import { correctSource } from '@/api/evidence'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const hasEvidenceColumns = meta.key === 'pollution_source'
const correctableFields = ['排查区域', '污染类型', '疑似来源', '污染程度', '排查人员', '排查日期', '备注说明']
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const showCorrect = ref(false)
const correcting = ref(false)
const correctRow = ref<EntryRow | null>(null)
const correctValues = ref<Record<string, string>>({})
const noticeMessage = ref('')
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

function openCorrect(row: EntryRow) {
  correctRow.value = row
  correctValues.value = Object.fromEntries(
    correctableFields.map((field) => [field, String(row[field] ?? '')]),
  )
  errorMessage.value = ''
  noticeMessage.value = ''
  showCorrect.value = true
}

async function submitCorrect() {
  if (!correctRow.value) return
  correcting.value = true
  errorMessage.value = ''
  try {
    const result = await correctSource(Number(correctRow.value.id), correctValues.value)
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    showCorrect.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正登记失败'
  } finally {
    correcting.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
