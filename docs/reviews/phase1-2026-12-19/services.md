# 交付镜像的判题与检索实测

使用最终交付的 Linux ARM64 镜像，经过导出、压缩校验、重新加载和镜像 ID 比对。两组实验使用不同的空库。浏览器演示库中的四条模拟记录未参与这些实验。

## 判题和复盘

[判题验收脚本](../../../tools/acceptance/judge.py)通过 HTTPS 登录学生账号，验证证书、Session 和 CSRF。先按标准导入流程写入题包并审核知识映射，再通过学生提交接口触发 Redis、Dramatiq 和独立 [JudgeServer](https://github.com/QingdaoU/JudgeServer)。应用等待真实的判题心跳，并在后台更新学习记录。所有程序都是本轮专用的 Python3 测试程序。

| 顺序 | 提交内容 | 判题结果 | 测试点 | 计入复盘 |
| --- | --- | --- | --- | --- |
| 1 | 校园接驳站，起点距离误设为 1 | 答案错误 | 3 / 10 | 是 |
| 2 | 校园接驳站，起点距离改为 0 | 通过 | 10 / 10 | 是 |
| 3 | 相连的展厅，外层遍历漏掉最后一个顶点 | 答案错误 | 7 / 10 | 是 |
| 4 | 相连的展厅，遍历全部顶点 | 通过 | 10 / 10 | 是 |
| 5 | 相连的展厅，函数定义缺少右括号 | 编译错误 | 未执行 | 否 |
| 重判 | 管理员重判第 2 次提交 | 通过 | 10 / 10 | 更新原记录 |

[原始结果](judge.json)记录了 5 次提交、1 次重判和 50 个实际执行的测试点。后台将 4 次有效练习全部写入最新版本的评分历史，其中 2 次通过。复盘显示 BFS 和 DFS 各 2 次练习、1 次通过，两个知识点均带课程片段。重判前后复盘版本更新，计数和资料不变，目标路径成功生成，判题服务占用归零。观察时间包含轮询和异步处理，不能用来推断班级容量。

该测试沿用[仓库上次记录](../backend-h1-h7-evidence-2026-10-07/h6-h7/README.md)中的 Judge 镜像 1.6.1，内部 Judger 版本 2.1.1。演示用的 Web 实例没有常驻判题服务。隔离实验只执行已知输入和自编程序，未评估开放提交场景的沙箱安全性、其他语言、特殊判题或校内服务器。

## 同一查询集的服务端表现

在 Linux ARM64 的隔离环境内，以 3 个虚拟 CPU 和 5 GiB 内存运行 Django 应用、PostgreSQL、Redis、中文 [BGE](https://huggingface.co/BAAI/bge-small-zh-v1.5) 编码服务与 [Milvus 2.6.6 单机服务](https://github.com/milvus-io/milvus/blob/v2.6.6/scripts/standalone_embed.sh)。使用[同一批 12 段短材料](../../../tools/retrieval/graph.json)，每段各配 1 条直接问法、1 条改写问法。所有材料绑定同一知识点，避免通过标签提前选出答案。

| 检索方式 | 直接问法前三命中 | 改写首位命中 | 改写前三命中 | 改写 MRR@5 | 1 / 4 线程 P95 | 4 线程吞吐 |
| --- | --- | --- | --- | --- | --- | --- |
| PostgreSQL 当前全文与子串检索 | 11 / 12 | 0 / 12 | 0 / 12 | 0.0000 | 2.98 / 19.57 ms | 388.48 次/秒 |
| BGE 512 维 + Milvus | 12 / 12 | 6 / 12 | 10 / 12 | 0.7042 | 22.69 / 72.34 ms | 73.32 次/秒 |
| 同上，查询加中文检索前缀 | 12 / 12 | 6 / 12 | 10 / 12 | 0.6903 | 22.91 / 79.36 ms | 70.68 次/秒 |

[原始服务数据](rag-service.json)含 3 种方式、每种 2 档并发，每档 24 个问题重复 3 轮，合计 432 次检索。排名按每条查询的目标文档计一次，各轮一致。MRR@5 取前五名内目标排名倒数的均值，未入前五按零计。每次从 Django 检索函数调用开始计时，包含权限过滤、编码和 Milvus HTTP，未包含浏览器、Web 入口、排队或生成模型。表中检索用的是正式适配器，复盘页面依然按知识点直接找可见课程片段。

**为什么和离线结果差一条？** [本机离线](retrieval.json)和 [Linux 离线](retrieval-linux.json)使用相同的语料、模型文件摘要、查询前缀和评估脚本。改写组中，“有向图判环”的目标段落在 macOS 上排第 3，在 Linux 上排第 4，“邻接表”均排第 5。Linux 离线和带前缀的 Milvus 排名完全一致。对来自同一服务的向量另外逐对计算余弦相似度，两种输入下的精确排名也都与 Milvus 一致。差异在进入向量库前已经出现，尚未定位到具体的运行库或算子。

**权限和更新。** 12 个片段重复写入第一条后仍为 12 个唯一 ID。把第一份资料限定为教师可见，再改为停用，学生搜索立即排除这份资料。此时尚未删除向量。执行重建后确认向量只剩 11 条。初始 12 份材料建索引耗时 0.276 秒，不含服务冷启动。

[容器资源](retrieval-resources.txt)记录本次实验的 cgroup 内存高水位。编码服务 80.84 MiB、Milvus 112.60 MiB、应用 528.79 MiB、PostgreSQL 98.85 MiB。各容器峰值出现时间不同，可能含操作系统缓存。每条查询没有第三方接口账单。现有数据无法估算校内长期运行的电力、设备折旧和运维开销。

建议在试点机上用教师标注的长文本、相近知识点和无答案问题复测，再决定是否启用向量服务。当前每组仅 12 条，首位命中率只有一半，不宜自动把检索第一条作为教学依据。

## 复现

先准备 Docker 和本轮镜像。下列命令在仓库根执行。脚本每次创建两张内部网络，数据服务和判题或向量服务分开，临时用例卷以只读方式提供给判题端。没有宿主机端口或宿主机目录挂载。退出后清理本次容器、网络及测试卷。仅在独立测试环境中运行。

```bash
image=xmuoj-phase1:local-20261219
docker pull postgres:16-alpine
docker pull redis:7-alpine
docker pull registry.cn-hongkong.aliyuncs.com/oj-image/judge:1.6.1
bash tools/smoke_release.sh "$image"
bash tools/acceptance/run.sh judge "$image" > /tmp/xmuoj-judge-result.json
```

使用[离线评估步骤](evaluation.md)准备 `model_dir` 中的两个固定模型文件。编码服务只接受实验网络内的请求，不应直接对公网使用。

```bash
docker pull milvusdb/milvus:v2.6.6
encoder_dir=$(mktemp -d)
cp tools/retrieval/requirements.txt tools/retrieval/evaluate.py "$encoder_dir/"
cp tools/acceptance/encoder.py tools/acceptance/Dockerfile.encoder "$encoder_dir/"
cp "$model_dir/model_quantized.onnx" "$model_dir/tokenizer.json" "$encoder_dir/"
docker build -f "$encoder_dir/Dockerfile.encoder" -t xmuoj-bge:smoke "$encoder_dir"
bash tools/acceptance/run.sh rag "$image" > /tmp/xmuoj-rag-result.json

# 独立运行 Linux 离线对照
cid=$(docker create --network none xmuoj-bge:smoke python -B evaluate.py /encoder)
docker cp tools/retrieval/graph.json "$cid:/encoder/graph.json"
docker start -a "$cid" > /tmp/xmuoj-retrieval-linux.json
docker rm -fv "$cid"
```

[镜像自检结果](release-smoke.txt)包含 HTTP 跳转、学生页和管理页、两份 JavaScript、公开 API 及个人复盘访客拒绝。脚本不发布镜像，也不写入已有课程库。CI 的标准镜像自检不要求下载 JudgeServer、Milvus 或模型，它们是单独运行的验收项。
