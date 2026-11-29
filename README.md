# 海洋环境监测数据分析系统

海洋学家、监测工程师和数据分析师共同管理海洋监测站点，记录水质与生物多样性数据，分析生态环境变化趋势后按监测周期编制评估报告。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 站点登记 | `station_register` | 监测站点 | 站点编号、站点名称、所属海域 |
| 水质监测 | `water_quality` | 水质数据 | 监测站点、水温读数、盐度读数 |
| 浮游生物调查 | `plankton_survey` | 浮游生物记录 | 调查站点、网具型号、采样深度 |
| 底栖生物调查 | `benthos_survey` | 底栖生物记录 | 调查站点、底质类型、采样工具 |
| 沉积物分析 | `sediment_analysis` | 沉积物样品 | 采样站点、采样深度、粒度组成 |
| 营养盐监测 | `nutrient_monitor` | 营养盐数据 | 监测站点、硝酸盐浓度、磷酸盐浓度 |
| 赤潮预警 | `red_tide_alert` | 赤潮记录 | 发生海域、优势藻种、藻密度 |
| 海气观测 | `meteorological_obs` | 气象数据 | 观测站点、风速读数、风向数据 |
| 海流测量 | `current_measure` | 海流数据 | 测量站点、流速数据、流向数据 |
| 生物多样性评估 | `biodiversity_index` | 评估记录 | 评估区域、Shannon指数、Simpson指数 |
| 污染源排查 | `pollution_source` | 排查记录 | 排查区域、污染类型、疑似来源 |
| 栖息地制图 | `habitat_map` | 栖息地图层 | 图层名称、覆盖海域、底质类型 |
| 设备部署 | `equipment_deploy` | 设备记录 | 设备编号、设备类型、部署站点 |
| 数据校准 | `data_calibration` | 校准记录 | 仪器编号、校准项目、标准值 |
| 调查航次 | `research_voyage` | 航次档案 | 航次编号、调查海域、起止日期 |
| 模型模拟 | `model_simulation` | 模拟记录 | 模拟主题、模型类型、输入参数 |
| 评价报告 | `assessment_report` | 报告档案 | 报告标题、监测周期、评价海域 |
| 协作单位 | `cooperation_unit` | 协作档案 | 单位名称、协作内容、协作周期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`，用于承载各模块业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 污染证据包（污染源排查 → 评价报告）

污染源排查模块新增「导出污染证据包」，把已确认的排查记录按评价海域收进一份可随评价报告签发的材料：

- **只收本海域**：包内记录必须与报告评价海域一致；跨区域来源提交正式附件会被拦截，并标注来源海域。
- **只收已确认**：仅「已确认」且填了疑似来源的记录进正式附件；未确认项进入待办，不混入附件。
- **版本与档案号**：每条排查记录有固定档案号（如 `PS-2026-0001`）和版本号；迟到更正走
  `POST /api/pollution_source/{id}/corrections`，只升版本、不改档案号。
- **过期判定**：打包会冻结快照。打包处理中来源被更正，原包判为「已过期」，
  详情接口直接回答「需要重新打包」并返回仍待补齐的来源；签发时用已有下载编号提交会被拦截。
- **签发固定**：签发后固定证据集合与下载身份（下载编号 + 内容 SHA256），同编号重复签发幂等。
- **按原版本重下载**：已签发附件始终按签发时的收录版本返回，补报更正后另行生成新材料；
  历史签发的包仍可在下载登记簿与报告详情中查到。

页面入口：

- `/pollution_source/evidence` 污染证据包导出（选报告 → 勾来源 → 预检 → 打包）
- `/assessment_report/{id}/detail` 评价报告详情（核对确认记录与档案号、签发、上一份有效包）
- `/evidence-downloads` 已签发附件登记簿（断开响应后重开，逐个核对下载编号）

相关接口：`/api/evidence-packs*`、`/api/assessment_report/{id}/evidence`、
`/api/pollution_source/{id}/corrections`。打包处理耗时可用环境变量
`EVIDENCE_PACK_PROCESS_SECONDS` 调整（默认 2 秒），便于复现打包中更正。
