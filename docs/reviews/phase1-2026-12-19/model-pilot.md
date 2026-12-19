# 四个 AI 入口的本地模型联调

**结论**　四个入口可以通过 Web、Redis、Dramatiq 和本机模型返回结构化建议。五次模拟请求验证了协议、来源边界和一次明确错误的引导，样本不足以衡量课堂正确率。使用前仍需教师审核。所有样例来自本地演示数据，未传入飞书原文、真实学生记录或隐藏测试点。

## 结果

[逐次记录与完整生成正文](model-runs.json)保留了响应内容、状态、计时、词元和复盘引用来源。只移除路径 UUID 和下一次提示时间。接口轮询间隔约 0.35 至 0.4 秒。各行均只有一次观察，均为新运行，未使用应用结果缓存。模型自身可能复用提示词前缀。

| 场景 | 请求至界面可取结果 | worker | 输入 / 输出词元 | 人工核对 |
| --- | --- | --- | --- | --- |
| 路径解释 | 14.61 秒 | 13.84 秒 | 1265 / 368 | 保留五步顺序，目标为 BFS，队列排在目标之前。部分理由仍偏泛 |
| 提交解读 | 8.52 秒 | 7.71 秒 | 1295 / 206 | 合成 WA 的第 9 行将起点距离设为 1。根据示例错误模式指出初值问题，建议用单站图检查 |
| 一级引导 | 3.83 秒 | 3.48 秒 | 800 / 96 | 保持一级，提出计量单位问题，未直接给出算法名。“站点数”和“乘坐次数”仍应由学生区分 |
| BFS 复盘 | 4.90 秒 | 3.93 秒 | 601 / 124 | 引文与课程片段连续匹配，建议画出汇合路线、观察入队次数 |
| DFS 复盘 | 4.92 秒 | 4.33 秒 | 591 / 143 | 引文连续匹配，提示核对孤立点。两条复盘均验证幂等重放与评价写入 |

五次总计输入 4552、输出 937 词元。模型运行在本机，没有按次 API 账单。若以后改用按百万词元计费的服务，应按该服务实际输入、输出单价分别计算，并加入重试、缓存、向量查询和运维成本。此处不推断学校的服务定价。复盘输出更接近知识点解释，个性化主要来自规则统计、资料和练习目标，不能从一次通过推断掌握。

## 失败案例与处理

1. [Qwen2.5 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) 的 Q4_K_M 文件在通用模式下两条复盘通过，另三个入口未返回契约要求的格式，均被阻断。切换结构化生成后曾出现直接提示 BFS、错误复杂度和引用行号不准确。为此增加了首级知识点与别名检查、行号上界检查、路径元组和提示等级约束。未通过提交只给排查建议，复杂度待验证。
2. [Qwen3 4B](https://huggingface.co/Qwen/Qwen3-4B-GGUF) 初次把初值错误误判为没有正确入队。原样例第 14 行实际已加入邻居。接入题目和判题结果范围内的[示例错误模式](../../examples/graph-demo-errors.json)后，模型根据“初始距离与计量单位”的提示指向第 9 行。建议中的边界问题由已匹配的示例提供。该案例只验证了有依据的引导，无法证明独立诊断能力。
3. 新模式保留原工具白名单、审计、版本校验和安全检查。运行器按需预取可见题面和经过过滤的错误模式，模型不能自行要求调用工具。错误模式采用关键词检索，重合度不代表错误概率。测试覆盖模式撤回、错误行号、越权工具调用、题面变更和首级提示泄露。教师仍需核查语义错误、隐晦剧透与不在样例范围内的解答。
4. 为快速重复测量，专用模拟学生的新会话在测试夹具中跳过首次等待。正式等待配置保留默认 180 秒。夹具未改变公开接口、等级上限或真实账号。此前端到端测试记录只涵盖一级真实生成，二、三级和冷却交由回归用例检查。

## 本机重现

本轮使用 llama.cpp 0.5.0，构建号 11146，提交 7fe450e19。测试了[服务器支持的 JSON Schema 模式](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)，使用 Draft 7 的 items 元组绑定路径各步骤。其他后端需单独验证这一能力。既有默认配置仍用工具模式。

先按[演示说明](README.md)准备专用开发库。在未受版本控制的私有目录下载模型，按 [Qwen3 4B 固定版本](https://huggingface.co/Qwen/Qwen3-4B-GGUF/tree/bc640142c66e1fdd12af0bd68f40445458f3869b)核对文件。示例只绑定本机，模型密钥由运行者随机产生。

```bash
umask 077
url=https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b
curl -fsSL "$url/Qwen3-4B-Q4_K_M.gguf" -o qwen4.gguf
echo '7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5  qwen4.gguf' | shasum -a 256 -c -
openssl rand -hex 32 > model.key
llama-server --model qwen4.gguf --alias xmuoj-local --host 127.0.0.1 --port 18132 \
  --api-key-file model.key --no-webui --threads 3 --ctx-size 8192 --parallel 1 \
  --seed 245 --jinja --reasoning off --sleep-idle-seconds 300 --cache-ram 128
```

Web 与 worker 的终端均需加载相同数据库、Redis 和以下设置。用私有密钥的实际路径替换示例路径。部署时应由密钥管理机制注入。

```bash
export AGENT_MODEL_MODE=json_schema AGENT_MODEL_NAME=xmuoj-local
export AGENT_MODEL_URL=http://127.0.0.1:18132/v1/chat/completions
export AGENT_MODEL_API_KEY="$(cat /private/path/model.key)"
export AGENT_MODEL_CONFIG_VERSION=qwen3-4b-q4-v3
export NO_PROXY=127.0.0.1,localhost
```

在 backend 目录分别启动 `python manage.py runserver 127.0.0.1:8000` 和 `python manage.py rundramatiq --processes 1 --threads 1 --queues agent`。使用演示学生访问四个入口。大段提交可能超出本机模型的上下文，供应商失败和超限应当显示可辨识的错误，禁止将部分结果当作完整代码分析。更新权重、提示词或策略后应递增配置版本，并重启两个进程。未配置模型时，规则复盘、知识点和路径仍可用。
