# XMUOJ-AI

在线编程评测系统，包含用户端、管理端和后端服务，支持题目浏览、代码提交、比赛与排名、用户和题目管理。代码基于 OnlineJudge 项目扩展，由 XMUOJ-AI 组织维护。

**[二期验收报告](docs/reviews/phase2/README.md)**　查看 25 道练习、两核同机判题、断线恢复、学生主动引导和飞书问题的复测结果。

**先跑一次完整练习**　按[隔离演示](tools/acceptance/compact/README.md#先体验学生流程)在空数据卷中启动专用测试站，使用合成学生提交并查看真实判定、自查、复盘和下一题。首批 20 道练习可以再[追加 5 道前置练习](tools/acceptance/compact/README.md#追加前置练习)。题包和测试程序仅供项目组使用。

**准备试用部署**　见[两核 4 GB 部署](deploy/compact/README.md)、[服务检查和恢复](deploy/compact/RESTORE.md)、[学生主动请求与出站限制](docs/reviews/phase2/model-boundary.md)及[首批题库](docs/reviews/phase2/problem-inventory.md)。生成 API 默认关闭。站内规则和复盘独立运行，CPU 语义检索可按需启用。

[一期联调与验收记录](docs/reviews/phase1-2026-12-19/README.md)汇总了四个学生入口、可重复导入的图论题包、演示数据、并发与检索实测、模型联调和待确认项。

## 目录结构

```text
XMUOJ-AI/
├── README.md              # 项目说明
├── AGENTS.md              # AI 协作规则
├── .gitignore
├── .dockerignore          # 仓库根目录的 Docker 构建上下文规则
├── deploy/compact/        # 单机 Compose、运行检查和冷备份
├── tools/                 # 导入、评测、验收及交付
├── docs/                  # 项目资料和测试记录
├── frontend/              # Vue 前端
│   ├── README.md
│   ├── package.json
│   ├── vite.config.mjs
│   ├── build/
│   └── src/
└── backend/               # Django 后端
    ├── README.md
    ├── README-CN.md
    ├── manage.py
    ├── Dockerfile
    ├── oj/
    └── deploy/
```

前后端通过 HTTP API 通信。后端依赖 PostgreSQL 和 Redis。仓库内的[单机配置](deploy/compact/compose.yaml)可通过 judge 配置组接入固定版本的外部 JudgeServer 镜像。判题服务及沙箱的源码由配套项目维护。

## 技术与环境

- 前端：Vue 3、Vue Router 4、Vuex 4、Vite；学生端使用 View UI Plus，管理端使用 Element Plus。命令定义在 `frontend/package.json`。
- 后端：Django 5.2.18 LTS、Django REST Framework 3.18.3、Gunicorn 26.2.0、Dramatiq，依赖清单为 `backend/deploy/requirements.txt`。
- 后端使用 Python 3.10+、PostgreSQL 14+；本机验收使用 Python 3.11，Dockerfile 使用 Python 3.12 Alpine。Redis 开发环境使用 7。

前端统一使用 Node.js 24 和 npm，按 `frontend/package-lock.json` 安装锁定依赖。无需 DLL 构建或 OpenSSL 兼容参数。浏览器范围为 Chrome、Edge、Firefox 最近两个版本及 Safari 16.4+，不支持 IE。CodeMirror 5、ECharts 3 和 Simditor 核心保留；Simditor 的三个历史 Git 依赖及其许可固定在 `frontend/vendor/`。

## 前端开发

在仓库根目录执行：

```bash
cd frontend
npm ci
TARGET=http://127.0.0.1:8000 npm run dev
```

`TARGET` 指向后端服务；可用 `PORT=8090 npm run dev` 指定端口。学生端入口为 `/`，管理端为 `/admin/`，登录页为 `/admin/login`。

生产构建和代码检查，在 `frontend/` 执行：

```bash
npm run build
npm run lint
npm test
```

构建产物位于 `frontend/dist/`，保留 `index.html`、`admin/index.html` 和 `static/` 路径。可在构建前设置 `STATIC_CDN_HOST` 指定静态资源 CDN。`npm run preview` 可本地检查生产静态产物，生产构建始终关闭 Mock。

## 前端 Mock 预览

无需启动后端，可在安装前端依赖后执行：

```bash
cd frontend
npm run dev:mock
```

默认访问 `http://127.0.0.1:8080`，可用 `PORT=8090 npm run dev:mock` 改端口。Mock 服务仅监听本机，不代理真实后端。

Mock 模式默认登录模拟学生，提供题目、提交、比赛与榜单、四个 AI 功能以及管理后台的演示数据。后台登录使用 `mock_admin` 和任意非空密码；`mock_student` 与 `mock_other` 用于学生和账号切换场景。这些账号只存在于本地 Mock。提交不执行代码，AI 不调用模型，修改仅保留在内存中，重启后恢复初始数据。未实现的接口会明确报错。退出服务用 `Ctrl+C`。

## 后端开发

在仓库根目录创建并激活虚拟环境，然后安装依赖：

```bash
python3 -m venv .venv
source .venv/bin/activate
cd backend
python -m pip install -r deploy/requirements.txt
```

安装 `psycopg2`、Pillow 等依赖可能需要本机编译工具和相应系统库。

启动前准备 PostgreSQL 数据库和 Redis。开发配置在 `backend/oj/dev_settings.py`，支持以下环境变量：

| 环境变量 | 默认值 |
| --- | --- |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `127.0.0.1` / `5432` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | `onlinejudge` |
| `REDIS_HOST` / `REDIS_PORT` | `127.0.0.1` / `6379` |

默认使用开发配置；`OJ_ENV=production` 会切换为生产配置。开发默认凭据仅用于本地环境。

在 `backend/` 生成本地密钥文件（已有文件会保留），然后迁移并启动：

```bash
python - <<'PY'
from pathlib import Path
import secrets
path = Path('data/config/secret.key')
path.parent.mkdir(parents=True, exist_ok=True)
if not path.exists():
    path.write_text(secrets.token_urlsafe(48))
    path.chmod(0o600)
PY
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

后台任务需要在另一个已激活虚拟环境、使用相同配置的终端中运行 `python manage.py rundramatiq`。实际判题还需配置外部判题服务器。

历史脚本 `backend/init_db.sh` 会删除并重建同名开发容器，且映射到 PostgreSQL `5435`、Redis `6380`；这些端口与开发配置默认值不同，不应直接当作无副作用的初始化命令。

## 检查与测试

前端在 `frontend/` 执行 `npm run lint` 和 `npm test`，回归测试使用 Vitest、Vue Test Utils 2 和 jsdom。后端在依赖、密钥和数据库等环境就绪后，于 `backend/` 执行：

```bash
flake8 --statistics .
python manage.py test problem --settings=oj.settings
# 需要全量检查时：
python manage.py test --settings=oj.settings
```

将 `problem` 替换为本次修改涉及的 Django 模块。测试使用数据库时，数据库用户需具备创建测试数据库的权限。历史 `run_test.py` 的退出码不能可靠反映检查失败，因此这里列出独立命令。

## 镜像与部署

同机部署请按[单机步骤](deploy/compact/README.md)构建 `xmuoj-ai:compact`，账号与数据卷保存在代码仓库以外。下方命令单独构建与验证应用镜像。

先完成前端生产构建，再在仓库根目录执行：

```bash
docker build -f backend/Dockerfile -t xmuoj-ai .
# 可选，在 Docker 内网用临时 PostgreSQL 和 Redis 验证镜像，不发布端口
tools/smoke_release.sh xmuoj-ai
```

Dockerfile 从根构建上下文复制 `backend/` 和 `frontend/dist/`。镜像构建不等于完整部署，数据库、Redis、持久化数据及判题组件仍需单独配置。

从旧版升级前备份数据库与文件，停止旧 web/worker 写入，执行迁移后再启动新版本；不要混跑旧判题 worker。对需要修正的历史比赛执行 `python manage.py rebuild_contest_scores <contest_id>`。插件客户端需保存 Session Cookie 并发送 CSRF header，详见[插件协议](backend/plugin/README.md)。依赖兼容、迁移和验收限制见[本轮整改报告](docs/reviews/backend-remediation-2026-10-12.md)。

构建需要 Docker BuildKit/buildx（Dockerfile 使用缓存挂载）。生产镜像默认采用 HTTPS 安全 Cookie 与 1 小时 HSTS；证书、TLS 网关及可信代理设置见 [HTTPS 部署配置](docs/deployment-https.md)。批量导入的随机账号凭据采用私有临时导出，详见 [账号导入与凭据交付](docs/account-import-credentials.md)；镜像中的清理进程每分钟删除过期文件。

`frontend/redeploy_local.sh` 用于更新已有部署，会替换容器中的前端产物并重启服务。使用时应通过 `COMPOSE_FILE` 指定实际的外部 Compose 文件；默认查找仓库下 `OnlineJudgeDeploy/docker-compose.yml`，该目录不随本仓库提供。

`frontend/deploy/Dockerfile` 则是独立前端容器入口：将 `frontend/` 源码挂载到 `/OJ_FE`，启动脚本使用 Node 24 安装锁定依赖并构建到 `/OJ_FE/dist`，随后由 Nginx 提供学生端和管理端。此配置要求容器网络内有 `oj-backend:8080`，并将后端公开文件目录所在的数据根目录挂载到 `/app/data`，以提供 `/public/` 文件。它与上述后端镜像内的 `/app/dist` 部署路径不同。

## 项目协作文档

以下链接来自飞书「AI领航员」群聊，访问权限以飞书文档设置为准。

- [项目共享文件夹](https://mcngekjmg24m.feishu.cn/drive/folder/DS9Efifedlci7Jd6DovcBv0Wnjd?from=from_copylink)
- [技术路线与功能实现设计](https://mcngekjmg24m.feishu.cn/docx/VMLjdhgZQo5lS1xgUKNcbUKQnGb)
- [第一期讨论](https://mcngekjmg24m.feishu.cn/docx/DxtBdkz4son5enxFEtdcJJoDngt)

## 组件文档与来源

- [前端说明](frontend/README.md)
- [前端代码导览](frontend/CODE_WIKI.md)
- [后端中文说明](backend/README-CN.md)
- [后端英文说明](backend/README.md)
- [AI 协作规则](AGENTS.md)

组件文档保留上游项目名称和历史部署示例，旧目录和外部仓库示例不代表当前仓库结构。当前开发入口以本文为准，组件源码及许可文件保留在各自目录中。

## 本地整理与后端实施资料

2026-10-11 以本地后端为主整合远端 `shiyuan@6d969e6`（包含 `fuyue/tab`）的更新。当前合并内容、真实 API 接入范围及验证记录见 [合并记录](docs/reviews/local-first-merge-2026-10-11.md)。

2026-10-07 整理后，项目原件、新知识点评审包和仍适用的第一期契约统一收录在 [docs/README.md](docs/README.md)。后端实施结果见 [当前任务清单](docs/plans/backend-follow-up-2026-10-07.md)、[完成矩阵](docs/plans/backend-completion-matrix.md) 与 [H1–H7 整改计划](docs/plans/backend-h1-h7-implementation-2026-10-07.md)。知识点原交付包仍为未冻结的 0.9.9 评审稿，原稿与当前工作契约分别保留；实现和验证状态以验收记录为准。
