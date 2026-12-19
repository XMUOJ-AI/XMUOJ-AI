# 2 核环境的可复现验收

请在独立测试机和空数据卷上执行，勿向有学生数据的环境加载本目录。测试会创建合成账号、打开练习、发布合成审核过的题目与讲义、提交参考解、撤权、重判，临时给测试库添加计时触发器。只在测试机上启用 `track_commit_timestamp`。本目录、题包、判题文件与测试记录都限项目组内部使用。

## 准备

- 按[部署说明](../../../deploy/compact/README.md)从干净提交构建应用和 BGE 编码镜像。需有 JudgeServer 镜像和 Docker Compose V2。不要调用正常部署的私有配置。
- 从仓库根目录执行。运行测量需要在两核、最多 4 GiB 内存的独立 Linux Docker 主机上使用 Python 3.10 以上、cgroup v2 和 Docker CLI。若从 macOS 操作私人 Colima 虚拟机，可设置 `QA_COLIMA_PROFILE` 为相应的测试配置名，计量仍在 Linux 内进行。
- 开发机另备[离线编码依赖及模型](../../../backend/rag/README.md)。`MODEL_DIR` 指向已校验的 BGE 目录。`ENCODER_PY` 指向安装了 `tools/retrieval/requirements.txt` 的 Python 解释器。

```sh
umask 077
work=$(mktemp -d)
python3 deploy/compact/init-env.py --disposable "$work/qa.env"
# 项目名默认 xmuoj-qa，若机器已有同名实例，先将新文件改为 xmuoj-qa-加英文小写或数字后缀，并更换端口。
qa() { tools/acceptance/compact/qa.sh "$work/qa.env" "$@"; }
```

## 先体验学生流程

在上面的空白项目中运行以下四步。请把私有目录保存好。若要做下节的全量验收，请另建一个干净的测试项目。两者不要混用。

```sh
qa up
qa seed
qa vectors
qa walkthrough
```

`walkthrough` 只用于本机回环地址。它要求一个只有模拟审核账号、20 道题和 21 篇已编码讲义的专用库，生成服务必须关闭。命令创建一名普通演示学生，额外导入 20 条模拟审核的自查问题，关闭注册与全站提交列表。首次执行在私有环境文件旁生成权限为 0600 的 `项目名.student.txt`，终端只显示入口和文件路径。请勿将该文件加入版本库或发送给学生。

登录后查看学习反馈中的 7 份判题记录和 3 次通过。观察广度优先搜索的近期掌握度，打开校园接驳站的错误记录，主动点击查看自查建议。再进入知识点详情检索复习资料，或从已有路径进入下一道未通过的练习。演示站使用测试证书，公开试用前请按[正式部署说明](../../../deploy/compact/README.md)配置。

首次准备若中断，使用原有账号文件重跑同一命令。只允许补齐计划中缺少的练习，已提交的代码、顺序和判题必须吻合。手动练习或使用自查后不再重复准备。关闭用 `qa stop`，继续用 `qa up`。七天后旧记录自然移出近七天复盘。

## 完整验收

使用上述准备步骤创建另一个全新的独立项目，执行以下步骤。

```sh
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
python3 tools/acceptance/compact/assess.py "$work"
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

`judge_slot_ceiling` 记录配置的单台判题机并发上限，0 表示只使用心跳推导的上限。旧记录未设置上限。`queue_peaks.judge_slots` 记录采样时实际占用的最高并发，短任务可能落在采样间隔内。`running` 则包含正在预约或释放判题位置、写入结果的任务。若实际判定偏离预期，脚本输出对应的自编题号、预期与实际状态、最慢测试点时间，保留非零退出码。核查重判前后记录后再复测，勿直接把重判后的结果计入原负载。

每秒采集虚拟机总内存减可用内存、交换及容器资源，包含压测客户端。主机与容器峰值可能来自不同采样点，秒级样本可能漏掉瞬时峰值。检查 OOM、交换读写、容器重启与队列积压。峰值与并发档位仅适用于这次负载。稳态报告按计划发出时刻分组，列出每分钟各类请求的 P95、超过目标的数量和客户端调度延迟。主机窗口从创建测试进程开始，包括准备时间，报告 CPU 使用率和 Linux 内核支持的资源等待占比。两个起点有准备时间差。

## 模型边界与恢复

`capture` 约需九分钟。合成学生每一级真实等待 180 秒，计时器不代替学生点击。应用连接同容器内的回环捕获端，预算为五次合成调用。脚本检查重复点击、缓存、空思路、三级上限、额度上限、请求字段、原文标记和用量账本。结束后重建应用以移除测试环境变量。请避免跨站点时间的午夜运行，当前配置使用 UTC。若在测试途中中断而需续测，可先核对当日合成记录，再将 `QA_CAPTURE_LIMIT` 设为当天已有调用数加五，重新运行。此值仅作用于捕获配置。

`recover` 关闭并重启所有容器，核对原学生的判题与复盘、已生成路径、旧模型结果失效、无密钥拒绝和本地规则。只轮换合成测试账号的密码。`stop` 保留测试数据。冷启动复测请另建独立项目，勿在有用的数据卷上清空数据库。

可单独执行 `tools/acceptance/compact/vector-ci.sh xmuoj-ai:compact`。它为当前应用镜像创建带 pgvector 的临时数据库，在测试模板安装扩展，输出数据库区域设置与 glibc 版本，核对知识排序并执行向量、权限和资料回归。测试完成后仅删除本次随机项目及其临时卷。

## 浏览器联调

浏览器运行在开发机上，页面只访问当前测试项目的本地 HTTPS 入口。使用 Node.js 24、npm 和本机 Chrome。默认用 Chrome 的无头模式，测试前请确认该端口没有被其他服务占用。在 `qa walkthrough` 完成后，或者在完整验收的 `qa patterns` 和 `qa semantic` 完成后单独运行。不要与负载测试并行。

```sh
(cd tools/acceptance/compact/browser && npm ci)
qa browser > "$work/browser.json"
qa reminder > "$work/reminder.json"
```

- `browser` 用随机学生登录、更换密码并重新登录。它通过页面检索讲义，用编辑器提交已知错误的程序，主动打开本站的自查建议，然后提交正确程序、查看复盘、生成目标路径并进入下一题。浏览器验证通过的题已排除。
- `reminder` 会临时启用回环捕获配置，结束后恢复。真实等待约三分钟。连续交三份错误程序，检查前两次不展示提醒、第三次能关闭，计时结束不发请求，清空思路后按钮禁用。
- 两项测试都使用新的合成学生，禁止浏览器访问其他站点。后端只把临时登录信息和自编的测试程序通过管道传给浏览器进程。完成后同时核对页面请求、评分记录、站内自查任务与供应商账本。报告不输出登录信息、提交编号或源程序。不要单独把准备步骤重定向到日志文件。

## 追加前置练习

首批 20 题用于固定基准。编程基础、数组、栈、队列、图原来各只有两题，完成全部仍不满足最近三道不同题的观察条件。需要完整体验时，在 `qa walkthrough` 之后运行 `qa expand`。这一步以模拟审核导入[另一个五题包](../../../docs/examples/prerequisites-5.zip)和[配套的自查问题](../../../docs/examples/prerequisites-errors.json)。核对 20 道旧题的编号与目录未变，新题重复导入仍是 25 道。追加后无需再运行初始演示命令。

专用验收项目可在 20 题测试结束后按下列顺序核查。不要在展示给学生的演示项目执行后两项，它们会产生新的历史或临时改变题目可见性。

```sh
qa expand > "$work/expanded.json"
qa recommendations > "$work/expanded-recommendations.json"
qa check-expansion > "$work/expanded-judge.json"
```

`check-expansion` 为七个知识点分别创建一名合成学生，先通过两道不同题，第三题先做错再改对。每次真实判题后检查近七天复盘中的掌握度，最后排除已经通过的题。补充题另验站内自查以及 C、C++。扩容后负载脚本自动覆盖 25 题，保留 20 题验收结果时请写入不同的输出路径。

## 复算性能

将同一题池的 `base.json`、`readings.json`、`burst.json`、`mixed.json` 保存在同一目录。运行 `python3 tools/acceptance/compact/assess.py 目录`。程序核对固定测试时长、调用构成、完整的分段计时、每分钟计数、判题总数、自动调用、容器与整机资源，再按建议目标列出超标项。样本缺失或完整性检查失败时返回非零。性能目标为建议，超标时仍会打印报表，需另查具体记录。

复现 25 题的读写压力时，从另一空库开始，依次执行 `up-base`、`seed`、`expand`、`semantic`、`base --seconds 120`、`up`、`patterns`、`readings`、`burst`、`mixed --seconds 1800`。建议从同一提交导出只读测试目录，避免过程中改动脚本、配置或样例。
