# 从停止状态复制一套小机环境

这套流程用于计划维护和恢复演练。需要独占维护窗口、受控的 Docker 主机、相同的架构和原镜像。仅覆盖本目录默认的 PostgreSQL 16、Redis、应用、判题用例四个具名数据卷。备份包含数据库内容、登录会话、密钥、证书、上传文件及隐藏测试点，必须保存在权限受限的加密存储中。不要发布、加入 Git 或发给学生。

工具没有停机、切流量或删除卷的功能。请先停止入口写入，等待判题、导入和学习队列处理完，再由运维有计划地停止整套服务。不要同时启动其他使用这些卷的进程。演练使用独立的合成环境。生产维护前应先在副本演练。

## 一、保存

在源码仓库根目录执行。先确认 Docker 当前连接的是正确的主机，使用[部署说明](README.md)中定义的 `oj_compose` 与原来的私有环境文件。把示例项目名换成 `COMPOSE_PROJECT_NAME` 的实际值。目标目录必须尚不存在，父目录需位于仓库外。

```sh
umask 077
oj_compose ps -a
oj_compose stop --timeout 45
python3 deploy/compact/cold_copy.py save xmuoj "$snapshot"
```

工具核对三个服务的容器和卷归属、数据库主版本、数据库和 Redis 的退出状态，以及是否还有运行容器使用这些卷。只读挂载卷，在无网络的临时容器内打包。全部完成后才生成快照目录，含四个 `.tar.gz` 和一个 `manifest.json`。请另行安全保管原私有环境文件、原应用镜像、编码器构建材料、独立证书及外置判题配置。快照不含这些外部文件，也不保留判题临时工作区、判题日志和主机反向代理配置。

原站需要继续运行时，使用原私有文件与原项目名执行 `oj_compose up -d --wait --wait-timeout 210` 并检查服务。新副本不要接入同一外部判题服务、通知服务或计费接口。

## 二、恢复到全新项目

只接收来源可信的快照。文件摘要可以发现传输错误，无法鉴定来源。恢复前将应用、Redis 和数据库镜像装入目标主机，工具会核对三个镜像 ID。先用原版本恢复，确认可用后再规划升级。不要跨数据库大版本或主机架构搬运物理卷。

在受控演练机创建独立的私有配置副本 `private_copy`，保留原数据库名、数据库口令及内部判题令牌。更改项目名及本机端口，清空外部生成地址、名称和密钥，将额度置零。检查配置中没有指向外部业务的地址。演练副本包含原站账号及会话，应与用户入口隔离。以下示例使用项目名 `xmuoj-recovery`，必须与副本文件一致。

```sh
oj_copy() {
  docker compose --env-file "$private_copy" -f deploy/compact/compose.yaml --profile judge --profile semantic "$@"
}
oj_copy config -q
oj_copy create --pull never --no-build
python3 deploy/compact/cold_copy.py restore-new xmuoj-recovery "$snapshot"
oj_copy up -d --wait --wait-timeout 210
oj_copy exec -T -u 900:903 backend python - --practice --semantic < deploy/compact/check.py
oj_copy exec -T -u 900:903 backend python manage.py audit_learning
```

先用 `create` 生成空容器和卷。恢复时要求目标容器全部处于 `created` 状态，签名密钥和数据库等卷必须为空。写入前逐一核对摘要，写入单卷时再检查一次。任何一步失败都要先停下定位原因。中途退出可能留下部分写入的临时项目，应使用另一个全新项目重新演练。工具不会覆盖已有数据。

最后在隔离的测试副本核对公开题数、测试点、资料可见性、评分数量及一条既有路径，再提交一份标准程序观察判题和评分。没有部署语义检索的站点省略 `--profile semantic` 及 `--semantic`，按实际配置核对关键词检索。
