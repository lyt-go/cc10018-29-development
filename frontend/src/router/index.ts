import { createRouter, createWebHistory } from 'vue-router'

import EvidenceDownloadsView from '@/views/EvidenceDownloadsView.vue'
import Overview from '@/views/Overview.vue'
import PipelineView from '@/views/PipelineView.vue'
import PollutionEvidenceView from '@/views/PollutionEvidenceView.vue'
import ReportDetailView from '@/views/ReportDetailView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/pipeline', name: 'pipeline', component: PipelineView },
    // 固定路径必须排在 /:moduleKey 之前
    { path: '/pollution_source/evidence', name: 'pollution-evidence', component: PollutionEvidenceView },
    { path: '/evidence-downloads', name: 'evidence-downloads', component: EvidenceDownloadsView },
    { path: '/assessment_report/:reportId/detail', name: 'report-detail', component: ReportDetailView, props: true },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
