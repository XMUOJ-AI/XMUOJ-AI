# 2 核环境的可复现验收

请在独立测试机和空数据卷上执行，勿向有学生数据的环境加载本目录。测试会创建合成账号、打开练习、发布合成审核过的题目与讲义、提交参考解、撤权、重判，临时给测试库添加计时触发器。只在测试机上启用 `track_commit_timestamp`。本目录、题包、判题文件与测试记录都限项目组内部使用。

## 准备

- 按[部署说明](../../../deploy/compact/README.md)从干净提交构建应用和 BGE 编码镜像。需有 JudgeServer 镜像和 Docker Compose V2。不要调用正常部署的私有配置。
- 从仓库根目录执行。运行测量需要在两核、最多 4 GiB 内存的独立 Linux Docker 主机上使用 Python 3、cgroup v2 和 Docker CLI。若从 macOS 操作私人 Colima 虚拟机，可设置 `QA_COLIMA_PROFILE` 为相应的测试配置名，计量仍在 Linux 内进行。
- 开发机另备[离线编码依赖及模型](../../../backend/rag/README.md)。`MODEL_DIR` 指向已校验的 BGE 目录。`ENCODER_PY` 指向安装了 `tools/retrieval/requirements.txt` 的 Python 解释器。

```sh
umask 077
work=$(mktemp -d)
python3 deploy/compact/init-env.py --disposable "$work/qa.env"
# 项目名默认 xmuoj-qa，若机器已有同名实例，先将新文件改为 xmuoj-qa-加英文小写或数字后缀，并更换端口。
qa() { tools/acceptance/compact/qa.sh "$work/qa.env" "$@"; }
qa up-base
qa seed > "$work/seed.json"
qa semantic > "$work/semantic.json"
qa base --seconds 120 > "$work/base.json"
qa up
qa judge > "$work/judge.json"
qa compiled > "$work/compiled.json"
qa patterns > "$work/patterns.json"
qa recommendations > "$work/recommendations.json"
qa readings > "$work/readings.json"
qa burst > "$work/burst.json"
qa mixed --seconds 1800 > "$work/mixed.json"
qa capture > "$work/capture.json"
qa recover > "$work/recover.json"
qa status
qa stop
```

`seed` 仅可在空白库执行一次。使用两位合成审核人来演示正式流程。先导入两题，再将二十题导入两遍，核对原有绑定和测试目录。通过管理命令预览、导入和重复导入 21 篇讲义。若只要题库与讲义，用 `qa vectors` 代替 `qa semantic` 并跳过依赖检索实验资料的负载测试。

`semantic` 增加 12 篇专用实验资料和 1 条撤权对照。先离线编码、重复加载并确认待编码清单归零，再将对照资料改为教师范围，分别用关键词、混合检索跑 60 个问题。记录前三命中和越权结果，最后清理撤权资料的向量。实验知识点独立于正式练习，不能用本组数据衡量真实课程效果。

`judge` 逐题提交 Python3 错误解和参考解。`compiled` 使用同一套可移植实现分别提交 C 和 C++，通过编译器宏校验语言路由。`patterns` 使用两位模拟审核人导入 20 条[自查问题](../../../docs/examples/starter-errors.json)。每题以一个新学生提交一份已知错解，判完后分别模拟学生主动请求代码解读和提交反馈，核对匹配内容、引用范围和模型调用次数。关键词命中仅提供自查思路，无法证明诊断正确。

`recommendations` 在回滚事务内设置固定的练习历史、重判和可见性条件。场景临时改变题目状态，不能与其他测量同时执行。

## 负载与计时

所有计时请求在测试容器内经 Nginx HTTPS、会话与 CSRF 发出。会话准备单独计时。响应耗时包含本机传输与解析，未包含校园网、浏览器渲染或真实模型等待。P95 取升序第 ⌈0.95n⌉ 个值，接口分布统计成功请求，失败另计。

| 动作 | 负载 |
| --- | --- |
| base | 仅应用、数据库、Redis 与编码器。30 个学生每人每五秒请求一次，错峰，不提交代码 |
| readings | 4 个已登录会话各执行 15 次语义查询，要求返回语义结果且无撤权内容 |
| burst | 60 个学生在每轮开始前同步，依次读取题目、刷新路径、读取复盘、同时提交 |
| mixed | 30 个学生错峰浏览题目、刷新路径、检索、读取画像与反馈。每人每 150 秒提交一次，30 分钟共 360 次提交 |

计时点由同一 PostgreSQL 记录。先从创建提交到进入判题，再到发出终态更新语句，随后分别测终态事务提交及画像处理提交。判题执行段包含调度与 JudgeServer 通信。写入只统计终态更新语句到事务提交，不含排队和后续画像。各段 P95 不能直接相加。负载后逐份核对提交、实际判定、评分明细和汇总。常规读取合并题目、画像、复盘、判定查询，单独报告路径与检索。

每秒采集虚拟机总内存减可用内存、交换及容器资源，包含压测客户端。主机与容器峰值可能来自不同采样点，秒级样本可能漏掉瞬时峰值。检查 OOM、交换读写、容器重启与队列积压。峰值与并发档位仅适用于这次负载。稳态报告按计划发出时刻分组，列出每分钟各类请求的 P95、超过目标的数量和客户端调度延迟。主机窗口从创建测试进程开始，包括准备时间，报告 CPU 使用率和 Linux 内核支持的资源等待占比。两个起点有准备时间差。

## 模型边界与恢复

`capture` 约需九分钟。合成学生每一级真实等待 180 秒，计时器不代替学生点击。应用连接同容器内的回环捕获端，预算为五次合成调用。脚本检查重复点击、缓存、空思路、三级上限、额度上限、请求字段、原文标记和用量账本。结束后重建应用以移除测试环境变量。请避免跨站点时间的午夜运行，当前配置使用 UTC。若在测试途中中断而需续测，可先核对当日合成记录，再将 `QA_CAPTURE_LIMIT` 设为当天已有调用数加五，重新运行。此值仅作用于捕获配置。

`recover` 关闭并重启所有容器，核对原学生的判题与复盘、已生成路径、旧模型结果失效、无密钥拒绝和本地规则。只轮换合成测试账号的密码。`stop` 保留测试数据。冷启动复测请另建独立项目，勿在有用的数据卷上清空数据库。

可单独执行 `tools/acceptance/compact/vector-ci.sh xmuoj-ai:compact`。它为当前应用镜像创建带 pgvector 的临时数据库，在测试模板安装扩展，输出数据库区域设置与 glibc 版本，核对知识排序并执行向量、权限和资料回归。测试完成后仅删除本次随机项目及其临时卷。
