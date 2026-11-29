<template>
  <section class="page report-detail" :data-module="'assessment_report_detail'">
    <header class="page-head">
      <div>
        <h2>评价报告详情</h2>
        <p class="page-desc">
          打开报告详情即关联污染证据包：核对收录的确认记录与档案号；
          无法签发时返回仍待补齐的来源和上一份有效包。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" :to="`/assessment_report`" data-testid="report-back">返回报告列表</RouterLink>
        <RouterLink class="btn" to="/evidence-downloads" data-testid="report-to-registry">已签发附件登记簿</RouterLink>
      </div>
    </header>

    <div v-if="errorMessage" class="error-banner" data-testid="report-detail-error">{{ errorMessage }}</div>

    <template v-if="bundle">
      <section class="detail-section" data-testid="report-summary">
        <h3>{{ report?.['报告标题'] }}</h3>
        <dl class="detail-grid">
          <div><dt>报告编号</dt><dd data-testid="report-id">{{ report?.id }}</dd></div>
          <div><dt>评价海域</dt><dd data-testid="report-area">{{ report?.['评价海域'] }}</dd></div>
          <div><dt>监测周期</dt><dd>{{ report?.['监测周期'] }}</dd></div>
          <div><dt>环境等级</dt><dd>{{ report?.['环境等级'] || '—' }}</dd></div>
          <div><dt>报告状态</dt><dd>{{ report?.status }}</dd></div>
          <div><dt>编制人</dt><dd>{{ report?.['编制人'] }}</dd></div>
        </dl>
      </section>

      <section class="detail-section" data-testid="report-confirmed-sources">
        <h3>本海域已确认排查来源（正式依据候选）</h3>
        <table class="data-table">
          <thead>
            <tr><th>档案号</th><th>版本</th><th>污染类型</th><th>疑似来源</th><th>污染程度</th><th>排查日期</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in bundle.confirmed_sources" :key="item.source_id" :data-testid="`confirmed-${item.source_id}`">
              <td>{{ item['档案号'] }}</td>
              <td>v{{ item['版本'] }}</td>
              <td>{{ item['污染类型'] }}</td>
              <td>{{ item['疑似来源'] }}</td>
              <td>{{ item['污染程度'] }}</td>
              <td>{{ item['排查日期'] }}</td>
            </tr>
            <tr v-if="!bundle.confirmed_sources.length">
              <td colspan="6" class="empty-state">本海域暂无已确认来源，不能作为正式依据</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="detail-section" data-testid="report-pending-sources">
        <h3>未确认来源（留待办，不混入正式附件）</h3>
        <table class="data-table">
          <thead>
            <tr><th>档案号</th><th>版本</th><th>污染类型</th><th>排查状态</th><th>待办原因</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in bundle.pending_sources" :key="item.source_id" :data-testid="`pending-${item.source_id}`">
              <td>{{ item['档案号'] }}</td>
              <td>v{{ item['版本'] }}</td>
              <td>{{ item['污染类型'] }}</td>
              <td><span class="tag-warn">{{ item['排查状态'] }}</span></td>
              <td>{{ item.reason }}</td>
            </tr>
            <tr v-if="!bundle.pending_sources.length">
              <td colspan="5" class="empty-state">没有未确认来源</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="detail-section" data-testid="report-latest-pack">
        <h3>当前证据包</h3>
        <p v-if="!detail" class="muted-line">
          该报告还没有证据包。
          <RouterLink to="/pollution_source/evidence">先去生成污染证据包</RouterLink>
        </p>
        <template v-else>
          <div class="pack-headline" :data-decision="detail.decision" data-testid="pack-decision">
            <strong>{{ decisionLabel(detail.decision) }}</strong>
            <span>{{ detail.answer }}</span>
          </div>
          <dl class="detail-grid">
            <div><dt>包号</dt><dd data-testid="pack-no">{{ detail.pack['包号'] }}</dd></div>
            <div><dt>下载编号</dt><dd data-testid="pack-download-no">{{ detail.pack['下载编号'] }}</dd></div>
            <div><dt>包状态</dt><dd data-testid="pack-status">{{ detail.pack.status }}</dd></div>
            <div><dt>收录确认记录</dt><dd data-testid="pack-evidence-count">{{ detail.evidence.length }}</dd></div>
            <div><dt>待办数</dt><dd>{{ detail.pending.length }}</dd></div>
            <div><dt>发起时间</dt><dd>{{ detail.pack.created_at }}</dd></div>
          </dl>

          <h4>收录的确认记录与档案号</h4>
          <table class="data-table">
            <thead>
              <tr><th>档案号</th><th>收录版本</th><th>排查区域</th><th>污染类型</th><th>疑似来源</th><th>含量哈希段</th></tr>
            </thead>
            <tbody>
              <tr v-for="item in detail.evidence" :key="item.source_id" :data-testid="`pack-evidence-${item.source_id}`">
                <td>{{ item['档案号'] }}</td>
                <td data-testid="pack-evidence-version">v{{ item['版本'] }}</td>
                <td>{{ item['排查区域'] }}</td>
                <td>{{ item['污染类型'] }}</td>
                <td>{{ item['疑似来源'] }}</td>
                <td class="mono">{{ (detail.pack.download_identity?.content_sha256 || '').slice(0, 16) || '—' }}</td>
              </tr>
            </tbody>
          </table>

          <div v-if="detail.blockers.length" class="blocker-box" data-testid="pack-blockers">
            <h4>无法签发的原因</h4>
            <ul>
              <li v-for="(blocker, index) in detail.blockers" :key="index">{{ blocker }}</li>
            </ul>
          </div>

          <div v-if="detail.missing_sources.length" class="todo-box" data-testid="pack-missing-sources">
            <h4>仍待补齐的来源</h4>
            <ul>
              <li v-for="(item, index) in detail.missing_sources" :key="index">
                {{ item['档案号'] || `来源 ${item.source_id}` }} · {{ item.reason }}
                <span v-if="item['当前版本']">（现 v{{ item['当前版本'] }}）</span>
              </li>
            </ul>
          </div>

          <div v-if="detail.pending.length" class="todo-box" data-testid="pack-todo">
            <h4>包内待办（未确认，未混入正式附件）</h4>
            <ul>
              <li v-for="item in detail.pending" :key="item.source_id">
                {{ item['档案号'] }} · {{ item.reason }}
              </li>
            </ul>
          </div>

          <div v-if="detail.pack.download_identity" class="identity-box" data-testid="pack-identity">
            <h4>已固定的签发身份</h4>
            <p>下载身份：<strong>{{ detail.pack.download_identity.download_no }}</strong></p>
            <p>证据集合：{{ detail.pack.download_identity.evidence_count }} 条</p>
            <p class="mono">内容 SHA256：{{ detail.pack.download_identity.content_sha256 }}</p>
            <p>固定时间：{{ detail.pack.download_identity.frozen_at }}</p>
            <button
              class="btn"
              type="button"
              data-testid="pack-download-issued"
              @click="download(detail.pack.download_identity.download_no)"
            >
              按该编号下载
            </button>
          </div>

          <div v-if="detail.decision !== 'issued'" class="issue-bar">
            <label class="filter-item">
              <span>下载编号（签发身份）</span>
              <input
                v-model="downloadNo"
                data-testid="issue-download-no"
                :placeholder="`默认 ${detail.expected_download_no}`"
              />
            </label>
            <button class="btn primary" data-testid="issue-submit" type="button" :disabled="issuing" @click="submitIssue">
              {{ issuing ? '签发中…' : '提交签发' }}
            </button>
            <RouterLink
              v-if="detail.decision === 'rebuild'"
              class="btn"
              :to="`/pollution_source/evidence`"
              data-testid="rebuild-link"
            >
              重新打包
            </RouterLink>
          </div>
          <p v-if="issueMessage" class="notice-text" data-testid="issue-message">{{ issueMessage }}</p>
          <p v-if="issueError" class="error-text" data-testid="issue-error">{{ issueError }}</p>

          <div v-if="issueResult?.download_identity" class="identity-box" data-testid="issue-identity">
            <h4>签发已固定</h4>
            <p>下载身份：<strong>{{ issueResult.download_identity.download_no }}</strong></p>
            <p>证据集合：{{ issueResult.download_identity.evidence_count }} 条</p>
            <p class="mono">内容 SHA256：{{ issueResult.download_identity.content_sha256 }}</p>
            <p>固定时间：{{ issueResult.download_identity.frozen_at }}</p>
            <button class="btn" type="button" data-testid="issue-download" @click="download(issueResult.download_identity.download_no)">
              按该编号下载附件
            </button>
          </div>

          <div v-if="detail.previous_valid_pack" class="previous-box" data-testid="previous-valid-pack">
            <h4>上一份有效包（已签发，仍可查）</h4>
            <p>
              {{ detail.previous_valid_pack['包号'] }} · 下载编号
              <strong data-testid="previous-download-no">{{ detail.previous_valid_pack['下载编号'] }}</strong>
              · {{ detail.previous_valid_pack.evidence_count }} 条 · 签发于
              {{ detail.previous_valid_pack.issued_at }}
            </p>
            <button class="btn" type="button" @click="download(detail.previous_valid_pack!['下载编号'])">
              下载上一版已签发附件
            </button>
          </div>
        </template>
      </section>

      <section class="detail-section" data-testid="report-issued-downloads">
        <h3>本报告历史已签发附件</h3>
        <table class="data-table">
          <thead>
            <tr><th>下载编号</th><th>包号</th><th>收录数</th><th>签发时间</th><th>签发人</th><th>内容 SHA256</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in bundle.issued_downloads" :key="item['下载编号']" :data-testid="`issued-${item['下载编号']}`">
              <td>{{ item['下载编号'] }}</td>
              <td>{{ item['包号'] }}</td>
              <td>{{ item.evidence_count }}</td>
              <td>{{ item.issued_at }}</td>
              <td>{{ item.issued_by }}</td>
              <td class="mono">{{ item.content_sha256.slice(0, 16) }}</td>
              <td>
                <button class="link" type="button" @click="download(item['下载编号'])">重新下载</button>
              </td>
            </tr>
            <tr v-if="!bundle.issued_downloads.length">
              <td colspan="7" class="empty-state">尚无已签发附件</td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import {
  downloadIssuedEvidence,
  getPack,
  issuePack,
  loadReportBundle,
  type EvidencePackDetail,
  type ReportBundle,
} from '@/api/evidence'

const props = defineProps<{ reportId: string }>()
const bundle = ref<ReportBundle | null>(null)
const detail = ref<EvidencePackDetail | null>(null)
const errorMessage = ref('')
const downloadNo = ref('')
const issuing = ref(false)
const issueMessage = ref('')
const issueError = ref('')
const issueResult = ref<{ download_identity?: { download_no: string; evidence_count: number; content_sha256: string; frozen_at: string } } | null>(null)

const report = computed(() => bundle.value?.report ?? null)

function decisionLabel(decision: string): string {
  if (decision === 'issue') return '原包可以继续签发'
  if (decision === 'rebuild') return '原包需要重新打包'
  if (decision === 'wait') return '原包仍在打包处理中'
  if (decision === 'issued') return '原包已签发'
  return '证据包状态未知'
}

async function refresh() {
  const id = Number(props.reportId)
  if (!Number.isFinite(id)) return
  errorMessage.value = ''
  try {
    const data = await loadReportBundle(id)
    bundle.value = data
    detail.value = data.latest_detail
    downloadNo.value = data.latest_detail?.expected_download_no ?? ''
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '报告详情读取失败'
  }
}

async function submitIssue() {
  if (!detail.value) return
  issuing.value = true
  issueError.value = ''
  issueMessage.value = ''
  issueResult.value = null
  try {
    const result = await issuePack(detail.value.pack.id, downloadNo.value)
    if (!result.ok) {
      issueError.value = result.message
    } else {
      issueMessage.value = result.message
      issueResult.value = { download_identity: result.download_identity }
    }
    const packId = detail.value.pack.id
    await refresh()
    // refresh 会重置 detail；重新拉取一次该包，保留刚才的签发结果提示
    try {
      detail.value = await getPack(packId)
    } catch {
      /* 保持 bundle 中的 latest_detail */
    }
  } catch (error) {
    issueError.value = error instanceof Error ? error.message : '签发失败'
  } finally {
    issuing.value = false
  }
}

async function download(downloadNoValue: string) {
  try {
    await downloadIssuedEvidence(downloadNoValue)
    issueMessage.value = `已按下载编号 ${downloadNoValue} 取回原收录版本`
  } catch (error) {
    issueError.value = error instanceof Error ? error.message : '下载失败'
  }
}

onMounted(refresh)
</script>

<style scoped>
.detail-section { margin-top: 1.25rem; background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
.detail-section h3 { margin: 0 0 10px; font-size: 15px; }
.detail-section h4 { margin: 12px 0 6px; font-size: 13px; }
.detail-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 16px; margin: 0; }
.detail-grid dt { font-size: 12px; color: var(--muted); }
.detail-grid dd { margin: 2px 0 0; font-size: 13px; }
.pack-headline { display: flex; flex-direction: column; gap: 4px; padding: 10px; border-radius: 6px; background: #eef6ff; color: #1f6feb; margin-bottom: 10px; }
.pack-headline[data-decision='rebuild'] { background: #fdf2f2; color: #b42318; }
.pack-headline[data-decision='wait'] { background: #fffaf0; color: #8a5a00; }
.pack-headline[data-decision='issued'] { background: #eefbf1; color: #2e7d32; }
.blocker-box { border: 1px solid #f3c0c0; background: #fdf2f2; border-radius: 6px; padding: 10px; margin-top: 10px; color: #b42318; }
.todo-box { border: 1px solid #f2ddb4; background: #fffaf0; border-radius: 6px; padding: 10px; margin-top: 10px; color: #8a5a00; }
.blocker-box ul, .todo-box ul { margin: 0; padding-left: 18px; font-size: 13px; }
.issue-bar { display: flex; gap: 10px; align-items: flex-end; margin-top: 12px; flex-wrap: wrap; }
.identity-box { border: 1px solid #b7e1c1; background: #f1fbf4; border-radius: 6px; padding: 10px; margin-top: 10px; }
.previous-box { border: 1px solid #c9d8f5; background: #f4f8ff; border-radius: 6px; padding: 10px; margin-top: 10px; }
.mono { font-family: monospace; font-size: 12px; }
.muted-line { color: var(--muted); font-size: 13px; }
.tag-ok { background: #e8f5e9; color: #2e7d32; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.tag-warn { background: #fff4e5; color: #b26a00; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.tag-danger { background: #fde8e8; color: #b42318; padding: 1px 6px; border-radius: 4px; font-size: 12px; }
.error-banner { padding: 10px; background: #fde8e8; color: #b42318; border-radius: 6px; margin-top: 10px; }
</style>
