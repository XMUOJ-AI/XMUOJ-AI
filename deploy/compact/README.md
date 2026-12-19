# 2 核 4 GB 部署

该配置用于一台专用 Linux 主机，依赖 Docker Compose、Python 3.12 和已构建的生产镜像。生产生成模型只使用外部 API，不需要生成权重。数据库、Redis、判题与编码服务均无宿主机端口。唯一默认入口是本机 `https://127.0.0.1:18443`。默认自签名证书只用于初验，面向学生前须由运维接入可信证书及学校域名。可将正式证书及私钥装入应用卷的 `/data/ssl/server.crt` 和 `server.key` 后重启应用。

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

## 运行与边界

- `judge` 配置只用于同机判题测试及小规模试用。测试点卷在判题容器只读，判题网与数据库网分开。外置判题时移除 `--profile judge`，由运维建立受控的心跳、判题专网及测试点同步。在真实 JudgeServer 注册并完成标准解验收前，不可把只有应用的环境当成可判题系统。
- `OJ_PROVIDER_LIMIT=0` 关闭生成。启用时须配置 `OJ_PROVIDER_URL`、`OJ_PROVIDER_NAME`、`OJ_PROVIDER_KEY`、每日请求数 `OJ_PROVIDER_LIMIT`，并检查并发、超时和配置版本。[出站规则](../../backend/agent_service/README.md)始终适用。修改私有文件后用 `oj_compose up -d --wait` 应用，单独 restart 不会重读环境变量。只允许把应用连接至获准的供应商。
- 默认由同一任务进程分别读取判题和画像消息。判题完成后，画像更新可以先于尚未开始的判题执行。切换前请先排空旧队列。需要兼容只监听默认队列的运维配置时，在私有配置文件中设置 `OJ_SEPARATE_LEARNING_QUEUE=0`，让 Web、恢复器和工作进程同时切换。该开关不改变评分或重判规则。
- 默认每个应用线程最多复用 PostgreSQL 连接 60 秒。跨请求复用前执行健康检查，减少短请求重复创建连接的开销。将 OJ_DB_CONN_MAX_AGE 设为 0 即恢复逐请求关闭。若修改进程或线程数，请重新核算数据库连接上限。
- 单个 Web 进程、单个任务进程和共用恢复进程。各容器上限分别为应用 1408、数据库 800、Redis 240、编码 448、判题 768 MiB。限制之和不能代表可用学生人数，需按实际机器监测整体 OOM、交换、排队和分位延迟。
- `oj_compose stop` 和 `oj_compose start` 保留数据。日常升级前停止写入，备份 PostgreSQL、应用卷（含签名密钥和证书）、测试点卷及私有配置，验证副本可以还原。不要对有用的数据使用 down -v。保留 Redis AOF 以恢复队列，检查后台任务和评分覆盖情况。
- `init-env.py --disposable` 只用于隔离验收，另用项目名、端口、账密和数据卷。不得对真实数据库执行合成负载。
