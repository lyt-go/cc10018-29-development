import { request } from './client'
import type { EntryRow } from '@/data/types'

export type EvidenceSource = {
  source_id: number
  档案号: string
  版本: number
  status: string
  排查状态: string
  排查区域: string
  污染类型: string
  疑似来源: string
  污染程度: string
  排查人员: string
  排查日期: string
  reason?: string
  source_area?: string
}

export type EvidencePackSummary = {
  id: number
  包号: string
  下载编号: string
  report_id: number
  report_title: string
  report_area: string
  status: string
  created_at: string
  created_by: string
  ready_at?: string | null
  issued_at?: string | null
  evidence_count: number
  pending_count: number
  can_issue: boolean
  stale_sources: { source_id: number; 档案号: string; reason: string; 收录版本?: number; 当前版本?: number }[]
  download_identity?: EvidenceIdentity | null
  supersedes?: number | null
}

export type EvidenceIdentity = {
  download_no: string
  content_sha256: string
  evidence_count: number
  report_id: number
  frozen_at: string
}

export type EvidencePackDetail = {
  ok: boolean
  pack: EvidencePackSummary
  evidence: EvidenceSource[]
  pending: EvidenceSource[]
  blockers: string[]
  missing_sources: { source_id?: number; 档案号?: string; reason: string; 当前版本?: number }[]
  decision: 'issue' | 'rebuild' | 'wait' | 'issued' | 'missing'
  answer: string
  previous_valid_pack: EvidencePackSummary | null
  report: Record<string, unknown>
  expected_download_no: string
}

export type IssuedDownload = {
  id: number
  包号: string
  下载编号: string
  report_id: number
  report_title: string
  report_area: string
  issued_at: string
  issued_by: string
  evidence_count: number
  content_sha256: string
  frozen_evidence: { 档案号: string; 版本: number }[]
}

export type PreviewResult = {
  ok: boolean
  message: string
  report: Record<string, unknown>
  usable: EvidenceSource[]
  rejected: EvidenceSource[]
  pending: EvidenceSource[]
  summary: { usable_count: number; rejected_count: number; pending_count: number }
}

export type ReportBundle = {
  ok: boolean
  report: Record<string, unknown>
  confirmed_sources: EvidenceSource[]
  pending_sources: EvidenceSource[]
  packs: EvidencePackSummary[]
  latest_pack: EvidencePackSummary | null
  latest_detail: EvidencePackDetail | null
  previous_valid_pack: IssuedDownload | null
  issued_downloads: IssuedDownload[]
}

async function readJson<T>(response: Response): Promise<T> {
  const payload = (await response.json()) as T & { message?: string; detail?: string }
  if (!response.ok) {
    throw new Error(payload?.message || payload?.detail || '接口返回异常')
  }
  return payload as T
}

export async function loadSources(): Promise<EntryRow[]> {
  const response = await request('/api/pollution_source?size=200')
  const payload = await readJson<{ items: EntryRow[] }>(response)
  return payload.items
}

export async function correctSource(
  id: number,
  values: Record<string, string>,
  operator = '报告员',
): Promise<{ ok: boolean; message: string; version: number; archive_no: string }> {
  const response = await request(`/api/pollution_source/${id}/corrections`, {
    method: 'POST',
    body: JSON.stringify({ values, operator }),
  })
  return readJson(response)
}

export async function loadReports(): Promise<EntryRow[]> {
  const response = await request('/api/assessment_report?size=200')
  const payload = await readJson<{ items: EntryRow[] }>(response)
  return payload.items
}

export async function previewPack(
  reportId: number,
  sourceIds: number[],
): Promise<PreviewResult> {
  const params = new URLSearchParams({ report_id: String(reportId) })
  sourceIds.forEach((id) => params.append('source_id', String(id)))
  const response = await request(`/api/evidence-packs/preview?${params.toString()}`)
  return readJson(response)
}

export async function createPack(
  reportId: number,
  sourceIds: number[] | null,
  createdBy = '报告员',
): Promise<{ ok: boolean; message: string; pack: EvidencePackSummary; pending: EvidenceSource[] }> {
  const response = await request('/api/evidence-packs', {
    method: 'POST',
    body: JSON.stringify({ report_id: reportId, source_ids: sourceIds, created_by: createdBy }),
  })
  return readJson(response)
}

export async function getPack(packId: number): Promise<EvidencePackDetail> {
  const response = await request(`/api/evidence-packs/${packId}`)
  return readJson(response)
}

export async function issuePack(
  packId: number,
  downloadNo: string,
  operator = '签发人',
): Promise<{
  ok: boolean
  message: string
  decision?: string
  blockers?: string[]
  missing_sources?: { source_id?: number; 档案号?: string; reason: string }[]
  expected_download_no?: string
  download_identity?: EvidenceIdentity
  pack?: EvidencePackSummary
  previous_valid_pack?: EvidencePackSummary | null
  idempotent?: boolean
}> {
  const response = await request(`/api/evidence-packs/${packId}/issue`, {
    method: 'POST',
    body: JSON.stringify({ download_no: downloadNo, operator }),
  })
  return readJson(response)
}

export async function loadPackList(reportId?: number): Promise<EvidencePackSummary[]> {
  const query = reportId ? `?report_id=${reportId}` : ''
  const response = await request(`/api/evidence-packs${query}`)
  const payload = await readJson<{ items: EvidencePackSummary[] }>(response)
  return payload.items
}

export async function loadReportBundle(reportId: number): Promise<ReportBundle> {
  const response = await request(`/api/assessment_report/${reportId}/evidence`)
  return readJson(response)
}

export async function loadIssuedDownloads(reportId?: number): Promise<IssuedDownload[]> {
  const query = reportId ? `?report_id=${reportId}` : ''
  const response = await request(`/api/evidence-packs/downloads${query}`)
  const payload = await readJson<{ items: IssuedDownload[] }>(response)
  return payload.items
}

export function evidenceFileUrl(downloadNo: string): string {
  return `/api/evidence-packs/downloads/${encodeURIComponent(downloadNo)}/file`
}

export async function fetchEvidenceFile(downloadNo: string): Promise<{
  blob: Blob
  sha256: string
}> {
  const response = await request(evidenceFileUrl(downloadNo))
  if (!response.ok) throw new Error('按原版本下载失败，附件可能尚未签发')
  return {
    blob: await response.blob(),
    sha256: response.headers.get('X-Evidence-SHA256') ?? '',
  }
}

export async function downloadIssuedEvidence(downloadNo: string): Promise<void> {
  const { blob } = await fetchEvidenceFile(downloadNo)
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${downloadNo}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}
