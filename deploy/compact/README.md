# 2 核 4 GB 部署

该配置用于一台专用 Linux 主机，依赖 Docker Compose、Python 3.12 和已构建的生产镜像。生产生成模型只使用外部 API，不需要生成权重。数据库、Redis、判题与编码服务均无宿主机端口。唯一默认入口是本机 `https://127.0.0.1:18443`。默认自签名证书只用于初验，面向学生前须由运维接入可信证书及学校域名。可将正式证书及私钥装入应用卷的 `/data/ssl/server.crt` 和 `server.key` 后重启应用。

要先体验完整的学生流程，可在专用测试机上使用[隔离演示步骤](../../tools/acceptance/compact/README.md#先体验学生流程)。下文用于建立独立的常规环境，默认不会创建学生、题目或题解。

## 准备

在仓库根目录执行。请将私有配置放在仓库外，文件权限为 0600。生成器只创建新文件。切勿将输出配置、Docker 检查详情或含凭据的展开配置发到群里。

```sh
mkdir -p "$HOME/.config/xmuoj"
chmod 700 "$HOME/.config/xmuoj"
private="$HOME/.config/xmuoj/.env"
python deploy/compact/init-env.py "$private"
(cd frontend && npm ci && npm run build)
docker build -t xmuoj-ai:compact -f backend/Dockerfile .
```

如已载入交付镜像，可跳过构建。可选语义检索使用 Xenova 的 BGE-small-zh-v1.5 量化 ONNX，权重来源及下载方法见[离线评测](../../docs/reviews/phase1-2026-12-19/evaluation.md)。将两个文件放在仓库外，镜像仅复制两个模型文件和编码所需脚本，启动会校验 SHA-256。关闭语义检索可省略 `--profile semantic`，同时设置 `OJ_RAG=postgres`。

```sh
deploy/compact/build-encoder.sh "$model_dir" xmuoj-bge:compact
oj_compose() {
  docker compose --env-file "$private" -f deploy/compact/compose.yaml --profile judge --profile semantic "$@"
}
oj_compose config -q
oj_compose up -d --wait --wait-timeout 180
oj_compose ps -a
oj_compose exec -T backend supervisorctl -c /app/deploy/supervisord.conf status
```

初次启动需拉取镜像。db-init 正常退出为 0。它只在专用数据库创建受限角色，准备 pg_trgm 及可用的 vector 扩展，应用不持有数据库超级用户口令。已有库勿直接切换此配置，先在备份副本验证所有权和迁移。首次管理员账号和密码仅见私有配置，登录后修改管理员密码，清空 `OJ_ADMIN_PASSWORD` 并重新创建应用。其他口令须随数据卷保留。

## 分阶段检查

在仓库根目录和上面定义函数的终端中执行。检查只输出状态及汇总数量。它不提交代码，不调用生成 API，也不生成查询向量。用默认参数确认迁移、受限数据库角色、Redis、Web 与后台进程和禁用生成的配置。首次启动时管理员初始密码仍在环境中会提示警告。

```sh
oj_backend() { oj_compose exec -T -u 900:903 backend "$@"; }
oj_check() { oj_backend python - "$@" < deploy/compact/check.py; }
oj_check
```

准备题目后加 `--practice`。此项检查判题心跳、当前开放语言、测试点清单和文件大小、已审核映射。至少需要一题符合推荐条件。它不会运行参考程序，仍需在隔离实例中完成真实判题。大题库会逐题检查磁盘文件，请在低峰期执行。启用判题后请给心跳留出注册时间。

开启语义检索后加 `--semantic`。此项要求至少一个可见且绑定有效资源的资料切片，检查数据库扩展、当前版本索引覆盖和内网编码服务的模型版本。完整索引无法证明检索相关性。生成已获授权并完成配置时再加 `--generation configured`。这个参数不发请求，无法验证供应商是否接受密钥。任一必选项失败时命令退出码为 1。

```sh
oj_check --practice --semantic
oj_backend python manage.py audit_learning
```

## 普通练习断网时

学生提交后如果已有编号，可以点「刷新判定」，或到提交记录查看。没有收到编号时，保留原代码和语言，点「重试提交」。同一学生、题目和程序沿用上一次的请求编号，服务器收到过就只返回原回执。编辑后提交会创建新的记录。浏览器不能保存草稿、换设备、切换账号或已经收到了回执时，请先查提交记录。

接口 `POST /api/submission` 的普通练习可带 `Idempotency-Key`。每次主动开始新提交都要使用新的随机键，只有重试同一请求才复用。允许 1 至 100 个可见 ASCII 字符，不含空格。键与登录用户共同计算摘要，回执表只保存摘要和提交编号。服务器按当前可见性核对题号、语言和代码。内容不一致时拒绝复用。键、提交和判题任务在同一事务中保存。升级时先应用 `submission.0014_practicereceipt` 迁移，再启用新前端。旧客户端不带键时仍按每次请求创建提交。比赛不使用此机制。

## 判题延迟或超时增多时

运行 `oj_check --practice --judge-window 15`。窗口可以是 1 至 1440 分钟，按最近一次调度状态更新时间统计已完成的记录。同一份提交重判后只显示最新判定。排队、执行中和调度失败的数量为当前总量。检查在只读事务内执行，报告不输出账号、提交编号、源程序或测试点。

- 实际耗时超限、CPU 超限和系统错误分开计数。实际耗时超限也可能来自程序自身的等待，警告只提示复核，不能自动判定平台问题。
- 若多名学生同时异常或参考解也超时，先暂缓新增压力，检查积压、物理机与虚拟机的资源争用、判题机心跳和沙箱日志。必要时降低每台机器的判题并发，或将 JudgeServer 迁至独立资源。
- 资源恢复后先用受控测试数据核对标准解。由教师核实受影响的具体提交，按原题目限制通过管理端重判，再用 `audit_learning` 核对。请保留重判前的证据，后续窗口只反映最新状态。

## 发布课程内容

以下步骤只用于已取得授权的课程副本。不要向学生分发导入包或测试仓库。上传 ZIP 可走管理端，也可以在服务器上操作。以下命令假定 `admin_name` 是已启用的管理员登录名，`author_id` 和 `reviewer_id` 是两位不同且已启用的超级管理员数字 ID。命令中没有口令。

1. 按[知识点约定](../../docs/knowledge/implementation-notes-2026-10-07.md)在管理端建立课程知识点，分开提交和审核依赖。检查[首批题目](../../docs/reviews/phase2/problem-inventory.md)与现有题的编号、难度与语言是否冲突。将题包传入应用临时目录预检。预检会保存批次和报告，不会开放练习。

```sh
stage=$(oj_backend mktemp -d)
oj_backend sh -c 'umask 077; cat > "$1/problems.zip"' sh "$stage" < docs/examples/starter-20.zip
oj_backend python manage.py import_collected_problems "$stage/problems.zip" --dry-run --uploaded-by "$admin_name" --report "$stage/report.json"
oj_backend cat "$stage/report.json"
```

2. 根据[导入契约](../../docs/problem-import-contract-v1.md)逐项处理报告。确认批次编号，本仓库首批题包的批次编号为 `xmuoj-starter-1.0.0`。使用同一文件和管理员，把 `--dry-run` 改为 `--commit`，用 `--batch-id` 指定已检查的批次，逐项传入 `--acknowledge-warning`。题目默认隐藏。审核语言、题面、测试点、主知识点、权重与初始分。由另一位管理员复核知识映射，并在隔离试用环境验证判题后开放。
3. 根据[讲义说明](../../backend/rag/README.md)在仓库外准备 `reviewed_notes` 指向的 JSON 文件。根据[规则说明](../../backend/agent_service/README.md)准备 `reviewed_checks` 指向的文件。讲义中的 `demo_*` 需改为正式知识点编码。自查问题由题目展示编号匹配，按规则编码覆盖，导入前核对已有记录。

```sh
oj_backend sh -c 'umask 077; cat > "$1/notes.json"' sh "$stage" < "$reviewed_notes"
oj_backend python manage.py import_readings "$stage/notes.json" --actor "$author_id"
# 确认预览和教学内容已经通过审核后，再执行发布。
oj_backend python manage.py import_readings "$stage/notes.json" --actor "$author_id" --commit
oj_backend sh -c 'umask 077; cat > "$1/checks.json"' sh "$stage" < "$reviewed_checks"
oj_backend python manage.py import_error_patterns "$stage/checks.json" --author "$author_id" --reviewer "$reviewer_id"
oj_backend rm -- "$stage/report.json" "$stage/problems.zip" "$stage/notes.json" "$stage/checks.json"
oj_backend rmdir -- "$stage"
```

4. 按[离线编码流程](../../backend/rag/README.md)导出变更、在受控开发机编码并加载向量。重跑相关自检。在试用站使用普通学生核对题面、错误判定、站内自查、修正通过、复盘、个性路径和下一题。测试前后都可运行 `audit_learning` 核对评分覆盖。

## 运行与边界

- `OJ_JUDGE_SLOTS_PER_SERVER` 为每台判题机同时执行的提交上限。单机配置默认 1，优先降低并行执行时的资源争用，集中提交时会增加排队。外置专用判题机可在验证后逐步提高。0 沿用心跳报告的核心数乘二，正整数只会下调此上限。其他部署未设置时默认 0。请在全部应用和工作进程中保持相同的值。判题机已满时由队列等待，题目时限和判定规则不变。
- `judge` 配置只用于同机判题测试及小规模试用。测试点卷在判题容器只读，判题网与数据库网分开。外置判题时移除 `--profile judge`，由运维建立受控的心跳、判题专网及测试点同步。在真实 JudgeServer 注册并完成标准解验收前，不可把只有应用的环境当成可判题系统。
- `OJ_PROVIDER_LIMIT=0` 关闭生成。启用时须配置 `OJ_PROVIDER_URL`、`OJ_PROVIDER_NAME`、`OJ_PROVIDER_KEY`、每日请求数 `OJ_PROVIDER_LIMIT`，并检查并发、超时和配置版本。[出站规则](../../backend/agent_service/README.md)始终适用。修改私有文件后用 `oj_compose up -d --wait` 应用，单独 restart 不会重读环境变量。只允许把应用连接至获准的供应商。
- 默认由同一任务进程分别读取判题和画像消息。判题完成后，画像更新可以先于尚未开始的判题执行。切换前请先排空旧队列。需要兼容只监听默认队列的运维配置时，在私有配置文件中设置 `OJ_SEPARATE_LEARNING_QUEUE=0`，让 Web、恢复器和工作进程同时切换。该开关不改变评分或重判规则。
- 默认每个应用线程最多复用 PostgreSQL 连接 60 秒。跨请求复用前执行健康检查，减少短请求重复创建连接的开销。将 OJ_DB_CONN_MAX_AGE 设为 0 即恢复逐请求关闭。若修改进程或线程数，请重新核算数据库连接上限。
- 单个 Web 进程、单个任务进程和共用恢复进程。各容器上限分别为应用 1408、数据库 800、Redis 240、编码 448、判题 768 MiB。限制之和不能代表可用学生人数，需按实际机器监测整体 OOM、交换、排队和分位延迟。
- `oj_compose stop` 和 `oj_compose start` 保留数据。使用固定镜像时可先在隔离副本演练[冷备份与全新环境恢复](RESTORE.md)。日常升级前停止写入，备份 PostgreSQL、应用卷（含签名密钥和证书）、测试点卷及私有配置，验证副本可以还原。不要对有用的数据使用 down -v。保留 Redis AOF 以恢复队列，检查后台任务和评分覆盖情况。
- `init-env.py --disposable` 只用于隔离验收，另用项目名、端口、账密和数据卷。不得对真实数据库执行合成负载。
