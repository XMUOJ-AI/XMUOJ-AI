# 飞书测试问题逐项核对

2026 年 12 月 20 日，在「厦大软工大创」已登录的文档页面查看[测试问题表](https://mcngekjmg24m.feishu.cn/wiki/HljnwTWt7iao9FkVre4cDdjNnnQ)的「问题清单」。共 6 条，5 条标记为已解决。10 月 17 日群分享卡片只显示前 5 条，末行是验收清单问题。飞书的解决标记与本地验证结果分开列出。没有在飞书中修改字段、分配人员或发送消息。

| 飞书编号 | 问题 | 表中已解决 | 本地核对 |
| --- | --- | --- | --- |
| ISSUE-20261015-01 | 知识测试缺 OpenAPI 依赖 | 是 | [依赖清单](../../../backend/deploy/requirements.txt)固定了 openapi-schema-validator。干净镜像可安装，知识测试通过。 |
| ISSUE-20261015-02 | 知识排序断言依赖数据库排序区域 | 是 | [排序用例](../../../backend/knowledge/tests.py)已在 Debian PostgreSQL 16.16、glibc 2.41、en_US.utf8 环境运行通过。 |
| ISSUE-20261015-03 | Windows 下 npm test 的 build-contracts 用例调用 npm 报 ENOENT | **否** | 本地修复与非 Windows 复测见[问题记录](../../../测试问题记录.md)。仍需在 Windows 本机或[原生 CI](../../../.github/workflows/phase1.yml)执行对应提交。 |
| ISSUE-20261015-04 | 读取数据文件时没有明确指定 UTF-8 | 是 | 历史回归覆盖 GBK 区域设置和未设置 PYTHONUTF8 的情况。运行环境为 macOS，未取得 Windows 全套测试的复测结果。 |
| ISSUE-20261017-01 | 非法权重返回 400 | 是 | 对应仓库 ISSUE-20261018-01。[输入校验测试](../../../backend/knowledge/tests.py)区分业务范围错误 422 和非法输入 400。两处原编号都保留。 |
| ISSUE-20261015-05 | 验收清单的种子命令、账号和版本与仓库不一致 | 是 | [人工清单](../../../知识点体系功能测试清单.md)与[演示命令](../../../backend/knowledge/management/commands/seed_knowledge_demo.py)均在库中，Django 5.2.18。[四项回归](../../../backend/knowledge/test_seed.py)覆盖开发环境限制、重复执行、账号角色和既有题的保护。 |

仓库另有 ISSUE-20261015-06，记录开发库为空的环境问题。它未出现在此次可见的六行中，不计作第七条飞书记录。开发库的种子命令只能在 DEBUG 环境使用。独立练习演示按[专用步骤](../../../tools/acceptance/compact/README.md#先体验学生流程)导入题包并准备学生，不能对校内正式库运行。

工作区的 `./larkcli` 按次指定 `xmuoj-feishu`。机器人已读取[一期讨论](https://mcngekjmg24m.feishu.cn/docx/DxtBdkz4son5enxFEtdcJJoDngt)与[技术路线](https://mcngekjmg24m.feishu.cn/docx/VMLjdhgZQo5lS1xgUKNcbUKQnGb)，没有嵌入表的行读取权限。这次通过已登录页面补齐核对，未更改 CLI 的全局身份、共享权限或登录凭据。
