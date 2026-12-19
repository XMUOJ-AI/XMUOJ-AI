# RAG 资料入库与检索

默认 `RAG_RETRIEVAL_BACKEND=postgres` 使用实际 PostgreSQL 全文检索和中文子串匹配，返回 `postgres-fts-lexical-v1`。它不产生或伪装向量相似度。资料通过管理命令入库。学生在知识点页提交查询即可检索，复盘直接读取当前可见的知识点资料。两条路径都不需要生成模型。

PostgreSQL 迁移 `rag.0002_lexical_search_indexes` 为 `to_tsvector('simple', COALESCE(content, ''))` 和 `UPPER(content)` 建立匹配查询表达式的 GIN 索引。后者使用 PostgreSQL 自带 `pg_trgm` 扩展；迁移账号须具备在该数据库创建此扩展的权限，或由数据库管理员预先安装。项目启用标准 `django.contrib.postgres` AppConfig，以正确生成 OpClass 表达式索引。索引建立会锁住写入；已有大语料的部署需安排维护窗口，并预留索引空间。

查询分别取得全文匹配和字面子串匹配的候选 ID，用 `UNION` 去重，再统一按原 `ts_rank` 降序、chunk UUID 升序取前五条；标题相同不会合并资料。英文多词仍使用 `plainto_tsquery(simple)` 的全部词匹配，子串分支仍忽略大小写并将 `%`、`_`、反斜线视作字面字符。两条分支及最终结果均保留当前资料范围、状态、知识点和题目可见性过滤；检索 API 和版本标识不变。

1/2 字中文或没有可提取 trigram 的符号查询仍保留任意子串召回，通常需要扫描当前知识点/题目范围内的候选资料；高频词的大量命中也需要排序。索引不能消除这些成本，不能据此声称任意短词都有固定低延迟。原理见 [PostgreSQL 14 pg_trgm 索引说明](https://www.postgresql.org/docs/14/pgtrgm.html#id-1.11.7.42.7)。本轮真实查询计划、语料说明和复现脚本位于 [H5 RAG 证据目录](../../docs/reviews/backend-h1-h7-evidence-2026-10-07/h5/rag/)。

入库必须指定未禁用的 Super Admin。默认资料为 `pending`，人工审核后可在输入 JSON 中明确设置 `active`。同来源、同清洗正文的重复导入复用同一文档；相同输入不会清空索引。权限、状态或元数据变更会清空本地索引标记，随后重建。新版本为 pending 时旧 active 版本继续可用，新版本启用后旧版本标为 disabled。

JSON 字段是 `title`、`source_type`、`source_id`、`source_url`（可省略）、`content`、`access_scope`、`status`、`metadata`。`metadata.knowledge_id` 使用知识点内部整数 ID；`metadata.problem_id` 使用题目展示编号。题目和题解资料必须带题目绑定。学生范围只接受可见普通题和 active 知识点，题解、完整程序或明显凭据不能进入学生范围。导入不抓取来源 URL，也不读取提交或隐藏测试点。

学生资料默认仅允许自然语言提示、策略和文字步骤式伪代码，不提供代码片段审核豁免。与 Agent 输出共用 `rag/safety.py` 的保守检查：正文、标题和元数据逐字段校验，拒绝可执行语句、代码围栏和常见编码/JSON伪装；`contains_full_solution=false` 不能绕过检查。检索时复检历史切片、标题和元数据，因此先前入库的代码也不会返回学生。teacher/admin 原文仍可保存，供管理员审核；`active` 只代表资料审核状态，不代表学生可以读取代码。未知语言和任意混淆不保证全部识别，类似代码的教学文本可能需要改写为自然语言。

在 backend 目录运行：

```sh
python manage.py ingest_rag /absolute/path/document.json --actor 1
python manage.py ingest_rag /absolute/path/document.json --actor 1 --index --create-collection
python manage.py rebuild_rag_index --document DOCUMENT_UUID --create-collection
```

可选 Milvus REST v2 模式需要配置：

| 配置 | 含义 |
| --- | --- |
| `RAG_RETRIEVAL_BACKEND=milvus` | 启用向量检索 |
| `RAG_EMBEDDING_URL` | 完整 OpenAI 格式 Embedding HTTP(S) endpoint |
| `RAG_EMBEDDING_MODEL` | 真实服务的模型名 |
| `RAG_EMBEDDING_API_KEY` | 服务凭据，可省略用于本地服务 |
| `RAG_EMBEDDING_VERSION` | 索引版本，默认 v1 |
| `RAG_MILVUS_URL` | Milvus 基础 HTTP(S) URL |
| `RAG_MILVUS_TOKEN` | Milvus Bearer 凭据 |
| `RAG_MILVUS_COLLECTION` | 集合名，默认 xmuoj_rag |

单个 HTTP 请求及其重试共用默认 15 秒预算，连接失败、429/502/503/504 在预算内最多重试一次，不跟随重定向。一次检索的 embedding 与向量搜索共用调用方给定的预算，默认共 30 秒。缺少服务、响应格式错误或索引失败返回明确的 `AGENT_DEPENDENCY_NOT_READY`，不会生成假向量或假结果。向量写入使用稳定 chunk UUID，可安全重跑失败文档；成功写入后才记录 embedding 模型与版本，重建期间资料变更会阻止写入过期标记。改变向量维数时应配置新集合并重建。

检索同时限制 collection、embedding 模型/版本、知识点/题目和学生范围；每条返回结果再经过 PostgreSQL 当前状态、权限、题目可见性和 content_hash 检查。资料禁用或题目隐藏即时停止返回，即使外部向量尚未清理。运行重建命令可清除 disabled 资料的向量。

`python manage.py test rag --settings=oj.settings` 覆盖真实 PostgreSQL 查询和本地 HTTP 协议夹具。HTTP 夹具验证超时、重试、索引恢复、幂等和恶意响应；它不代表已连接部署环境中的 Embedding/Milvus 服务。Milvus 请求结构按 [REST v2 集合创建](https://milvus.io/api-reference/restful/v2.6.x/v2/Collection%20%28v2%29/Create.md) 与 [向量检索](https://milvus.io/api-reference/restful/v2.6.x/v2/Vector%20%28v2%29/Search.md) 定义实现。

## 导入原创复习资料

[21 篇短讲义](../../docs/examples/starter-readings.json)按七个知识点各列三篇，含小例子和自查问题。文件用演示库的知识点编码。教师在正式发布前需要核对内容，将副本中的 `knowledge_code` 映射到实际启用的编码，保持每篇的 `id` 唯一且稳定。以下命令在 backend 目录运行，`admin_id` 是有效超级管理员的整数编号。

```sh
python manage.py import_readings ../docs/examples/starter-readings.json --actor "$admin_id"
# 确认资料已经审核、可向学生开放后执行
python manage.py import_readings ../docs/examples/starter-readings.json --actor "$admin_id" --commit
```

首条命令执行校验并回滚。第二条在同一事务中将新资料作为学生可见的讲义发布，来源编号为 `reading-` 加文件中的 `id`。重复执行会跳过完全一致的现有资料。已有资料只要发生撤权、换绑或编辑，整批都会停止。需要更新时请复核单篇后使用 `ingest_rag`。可先用关键词检索，随后按下文补齐向量。

## 小内存部署使用 pgvector

`RAG_RETRIEVAL_BACKEND=pgvector` 将查询限定在当前 SQL 允许的切片中，用 512 维向量的精确余弦距离排序，并保留一条直接字面命中。无扩展、索引为空、编码器不可用或版本不符时，先执行原关键词查询。没有匹配时列出至多三条同标签材料，显示为相关资料，不虚构匹配度。检索最多返回五条。Milvus 仍可选。旧的 Embedding 地址及新查询服务只准显式回环地址或隔离网络的 `http://encoder:8080/v1/embeddings`。原始资料和自由查询不发送给外部生成服务。

迁移只在已有扩展时增加向量列。后续安装时由数据库管理员在对应数据库执行 `CREATE EXTENSION IF NOT EXISTS vector`，再由应用执行 `python manage.py rag_vectors enable`。迁移与关键词查询无需该扩展。应用账号无须超级用户权限。

在[小内存部署](../../deploy/compact/README.md)中定义好 oj_compose 后，在开发机仓库根目录执行下列命令。预先准备 BGE 的两个权重文件及固定依赖，目录限授权人员访问。若在两台机器操作，只通过获准通道传递导出和向量文件。

```sh
umask 077
work=$(mktemp -d)
oj_compose exec -T -u 900:903 backend python manage.py rag_vectors export > "$work/changes.jsonl"
python -m venv "$work/encode"
"$work/encode/bin/python" -m pip install -r tools/retrieval/requirements.txt
"$work/encode/bin/python" tools/retrieval/encode.py "$model_dir" "$work/changes.jsonl" "$work/vectors.jsonl" --cache "$work/cache.sqlite"
oj_compose exec -T -u 900:903 backend python manage.py rag_vectors load < "$work/vectors.jsonl"
oj_compose exec -T -u 900:903 backend python manage.py rag_vectors purge
```

导出只含未索引或发生变化、已公开给学生且绑定有效主题或题目的资料。不可将导出加入 Git。用标题、正文、模型与切分版本生成摘要，按 1200 字切片、1000 字步长，离线端再取 360 字窗口、300 字步长并归一化平均向量。缓存可留在开发机的受限目录复用。窗口最长不到 512 个常规中文字，特殊分词仍可能截断。导入会在事务内重查每个切片的当前资格、摘要、模型版本及向量维数和范数，只接受可信开发机的产物。摘要只绑定资料和版本，不能证明向量由指定模型生成。撤权后 SQL 立即排除资料，compact 恢复进程每轮删除至多 500 个过期向量，其他部署可使用 purge。复盘直接按知识点查资料，因此不会触发编码或生成。
