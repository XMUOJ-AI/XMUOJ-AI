# XMUOJ-AI 一期联调与验收记录

2026-12-19 · 本地开发与测试 · 基线 `8c2072ce1fed900354b666b6401556a5a956589a` · 工作分支 `fuyue/phase1-acceptance`

**可演示的流程**　学生查看近七天练习，定位 BFS 或 DFS，查阅对应资料，确认生成学习路径，再进入公开题目练习。规则反馈不依赖大模型。四个 AI 入口已用本地模型试跑。日常演示使用四次模拟判题记录。另用交付镜像完成真实 JudgeServer、Redis、评分回放和 Milvus 隔离实验。试点数据、教师评审和目标环境验收仍待完成。

[四个功能的实机走查](walkthrough/index.html)　·　[判题和检索实测](services.md)　·　[模型案例](model-pilot.md)　·　[评分与并发](evaluation.md)

## 一期范围与实际交付

依据飞书[第一期讨论](https://mcngekjmg24m.feishu.cn/docx/DxtBdkz4son5enxFEtdcJJoDngt)和[技术路线与功能实现设计](https://mcngekjmg24m.feishu.cn/docx/VMLjdhgZQo5lS1xgUKNcbUKQnGb)。[测试问题表](https://mcngekjmg24m.feishu.cn/wiki/HljnwTWt7iao9FkVre4cDdjNnnQ)在一期仅通过机器人读取到嵌入表入口。12 月 20 日已从登录后的文档页[逐项核对六条记录](../phase2/feishu.md)，并与[仓库记录](../../../测试问题记录.md)比对。未对飞书或远程仓库写入。未确认的负责人、冻结日期和验收签字均保留待定。

选用 [PR 3 的开发基线](https://github.com/XMUOJ-AI/XMUOJ-AI/pull/3)，其历史已包含当时的 main。仓库已迁移 Vue 3、Vue Router 4 和 Vite，沿用既有 Options API。飞书中的 Vue 2 是早期设计前提。前端契约测试检查依赖树中没有 Vue 2 兼容运行时。

| 任务 | 本地实现和证据 | 尚需确认 |
| --- | --- | --- |
| 知识点及映射 | [数据字典](../../data-model-v1.md)、[知识点工作契约](../../knowledge/implementation-notes-2026-10-07.md)、[演示清单](../../../backend/knowledge/management/commands/seed_knowledge_demo.py)。14 个启用点、1 个草稿、1 个停用点、12 条正式依赖 | 演示账号模拟提交与审批。教师仍需确认实际依赖、权重和公开范围 |
| 题包与批量交换 | [原生 QDUOJ 样例](../../examples/graph-demo.zip)、[批量交付](../../batch-data-delivery-v1.md)、[导入契约](../../problem-import-contract-v1.md)。2 道原创题，每题 10 组判题数据，重复导入无重复题目。两份修正后的 Python3 程序均通过[真实判题](judge.json) | 校内判题服务、题库标注及后续外部来源授权 |
| 评分与路径 | [算法说明](../../learning-implementation-2026-10-07.md)、[学习 API](../../openapi/learning-api-v1.yaml)、[数据核对](demo-audit.json)。已验证多标签去重、重判、并发、重复事件和稀疏记录 | 真实历史覆盖率、TLE 和 RE 等的计分政策、教学阈值与班级容量 |
| 课程检索与模型 | [测评记录](evaluation.md)、[查询集](../../../tools/retrieval/graph.json)、[模型案例](model-pilot.md)。复盘按知识点选取可见课程片段，逐字校验引用。独立的 Milvus 实验完成 432 次检索 | 教师标注盲测、校内模型和 Milvus 实例、容量与成本 |
| 统一环境与发布 | [开发说明](../../../README.md)、[工作流](../../../.github/workflows/phase1.yml)、[生产镜像自检](../../../tools/smoke_release.sh)。本地完成构建、空库迁移、进程、HTTPS 检查及镜像重新加载 | Windows 原生 CI、真实域名和证书、外部服务、正式发布与回退演练 |

### 学生端入口

| 入口 | 可直接查看的组件 | 行为与边界 |
| --- | --- | --- |
| `/user-home?tab=learning-feedback` | [近七天练习回顾](../../../frontend/src/pages/oj/views/user/LiveLearningFeedback.vue) | 只限本人。仅计公开、非比赛、已评分且重判修订一致的提交，取最近 50 次，按未通过次数列出最多三个知识点。缺资料、样本少和模型不可用分别说明 |
| `/user-home?tab=learning-path&target=demo_bfs` | [目标与路径](../../../frontend/src/pages/oj/views/user/LiveLearningPath.vue) | 选目标后由学生确认刷新。优先补前置，缺少候选时仅给复习步骤。模型不能改动步骤和顺序 |
| `/problem/XMUOJ-BFS` | [分层引导](../../../frontend/src/pages/oj/views/problem/LiveProblemGuidance.vue) | 学生先写思路，默认等待 180 秒。三级引导由服务端推进，失败不升级 |
| `/status/lab_BFS_0/` | [本人提交解读](../../../frontend/src/pages/oj/views/submission/LiveSubmissionAnalysis.vue) | 登录演示学生后查看合成的 WA。CE 看编译器信息，判题中、无权访问或代码超限时不生成 |

知识点列表、图谱、详情分别为 `/knowledge`、`/knowledge/graph`、`/knowledge/demo_bfs`。管理端通过 `/admin/knowledge/reviews` 处理审核。所有 AI 入口均为学生主动点击后触发。[等待、重试与结果显示](../../../frontend/src/pages/oj/components/AgentRun.vue)复用幂等键与既有任务，成功后可[提交评价](../../../frontend/src/pages/oj/components/AgentRating.vue)。账号切换与组件卸载会使旧响应失效。

## 复现演示

先按[仓库说明](../../../README.md)准备开发密钥、Python 3.12、Node 24、独立本机 PostgreSQL 及 Redis。以下命令在仓库根运行，使用预先创建的空库 `xmuoj_phase1_demo`。请给演示实例分配独立的 Redis 和数据目录。首次运行会输出随机演示密码，请保存在本机并避免附入共享日志。

```bash
export OJ_ENV=dev POSTGRES_HOST=127.0.0.1 POSTGRES_DB=xmuoj_phase1_demo REDIS_HOST=127.0.0.1
(cd backend && python manage.py migrate --noinput)
python tools/prepare_learning_demo.py
(cd backend && python manage.py audit_learning)
(cd backend && python manage.py runserver 127.0.0.1:8000)
```

另一个终端运行 `cd frontend && npm ci && TARGET=http://127.0.0.1:8000 npm run dev`。打开前端打印的地址，从知识点入口登录 `demo_student`，再访问个人主页的学习反馈。需试用模型时按[模型案例](model-pilot.md)在启动 Web 和 worker 前配置同一模型。

[演示脚本](../../../tools/prepare_learning_demo.py)限定本机 DEBUG 专用库。它经原有导入服务写入两道隐藏题，再由专用的两个演示管理员完成样例标注流程。随后加入两段课程材料、两条[示例错误模式](../../examples/graph-demo-errors.json)和四条模拟判题记录，同步回放评分。该脚本不会连接判题服务器。重复运行保留原密码和提交时间。七天后旧记录自然离开复盘窗口。全新验收请另建独立环境，切勿清空已有业务库。

### 只验证题包

在另一个空白开发实例先运行 `python manage.py seed_knowledge_demo` 准备账号，随后在 backend 目录执行以下命令。预检保留批次和报告，不创建正式题目。

```bash
python manage.py import_collected_problems ../docs/examples/graph-demo.zip \
  --dry-run --uploaded-by demo_reviewer --report /tmp/xmuoj-demo-report.json
```

预检 2 题有效，0 错误，7 个警告。标签未解析 2 个、映射待审 1 个、知识点候选不完整 2 个、需人工复核 2 个。显式确认警告后导入两次返回同一批次和两道隐藏题，均未开放测试文件下载，也未自动批准任何正式映射。可通过[导入测试](../../../backend/problem_import/tests.py)和[样例再生成测试](../../../tools/problem_batch/tests/test_graph_demo.py)复查。使用 `python tools/problem_batch/build_graph_demo.py /tmp/graph-demo.zip` 重建。

## 验收与交接

- 本机 macOS arm64 使用 Python 3.12.13、Django 5.2.18、PostgreSQL 16.16、Redis 7.4.7、Node 24.19.0。开发虚拟环境使用同版本 psycopg2-binary 2.9.9，生产镜像按原 requirements 编译 psycopg2 2.9.9。
- Django 全套 422 项，部署单测 11 项，前端 21 个文件共 103 项，题包工具 7 项，合计 543 项均通过。Django check、迁移漂移检查、flake8、OpenAPI 和 Schema 校验、ESLint、生产构建与 actionlint 通过。Vite 仍报告部分构建块超过 500 kB。
- 通过真实 Vite 代理验证 Session 与 CSRF。访客读取复盘返回 401，非同源 POST 及缺令牌 POST 返回 403，同源带令牌刷新路径返回 200。未配置模型直接创建运行返回可重试的 503。浏览器完成知识点搜索、详情、复盘、目标路径、进入题目及回到对应步骤。另用三个新 Chrome 会话从复盘、带目标的路径页、知识点详情进入，均能在登录后返回原地址。有效会话缺少本地标记时由服务端恢复身份。
- 一期已改由 Node 运行 npm 提供的 CLI 文件。12 月 20 日继续核对直接启动 Vitest 的情况，`7282983` 移除测试内的 npm 子进程，在 CI 单独运行依赖检查。在 macOS 模拟 PATH 无 npm 且没有 `npm_execpath` 时通过。原生 Windows 和远程 CI 尚无结果，ISSUE-20261015-03 保持处理中。
- 新增 `agent_service.0002_learning_review`，升级前需备份数据库及题目文件，Web 和 worker 配置保持一致。存在 `learning_review` 数据时不能直接回退到旧的服务枚举约束。镜像自检只使用隔离内网与临时数据，未推送镜像、部署公网、变更团队记录或合并 PR。

下一轮在试点机用授权样本重跑判题、并发和画像回放，重点检查 240 人集中提交时的终态写入延迟。另请教师审核题目、错误模式、引用与建议质量。试点通过前不把演示统计用于学生评价。
