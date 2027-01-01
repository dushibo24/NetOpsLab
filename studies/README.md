# 课题与实验

| 研究线 | 范围 | 现有共享实现 |
|---|---|---|
| [gateway](gateway/README.md) | 推理网关 | [网关策略复算](gateway/controller/) |
| [scale](scale/README.md) | 推理扩容 | 使用项目工作区 |
| [llm](llm/README.md) | AI for Network | [通用 Agent 配对评测](llm/paired_agent/) |
| [ml](ml/README.md) | 流量模型、强化学习和后训练 | 使用项目工作区 |
| [pure](pure/README.md) | 语言模型、推荐模型、Agent 等独立 AI 研究 | 使用项目工作区 |

[本地索引](../var/workspaces/INDEX.md)列出已分配的工作区。目录采用 `var/workspaces/<研究线>/<课题短名>--<编号前12位>/`。同一研究线下的 `_trials/` 存放配对实验，各分支独立分配 UID。历史范围外的工作区放在 `_retired/`，原始实验记录仍按完整编号组织。

## 从问题到一次实验

1. 先读[选题依据](../docs/selection.md)，明确实际使用者、强基线、可见信息、目标指标、成本与停止条件。用控制器登记和派单，既有项目先查当前轮次。
2. 通过下方命令找到真实的记录目录和隔离工作区。控制器按项目分配 UID。临时脚本、依赖、下载、训练和原始输出留在被授权的隔离环境。目录定位不会授予运行权限。用现有发单与沙箱工具执行实验。
3. 在项目工作区的实验说明中记录数据来源及版本、划分和防泄漏措施、对照组、随机种子、执行命令、依赖、硬件、用时、成本和输出摘要。涉及模型时记录请求模型、返回模型和指纹。失败、暂停和未完成的轮次单独记录。
4. 经验证后，把可复用的算法、评分器与最小公开样例放入 `studies/<研究线>/<课题名>/`。附上 README，写清输入输出、复现命令和已知局限。专用代码用 Python 包路径导入，如 `from studies.gateway.controller import trial_gateway`。新增跨模块测试放在 `pipeline/tests/`。
5. 使用同任务、同可见信息和可比预算复测。按项目要求做留出、跨分布、消融或规模实验。只有正式提交进入创新、可信度和应用价值复审。禁止手填通过结论、改写历史回执或手动复用工作目录。

```sh
./pipeline/control projects --lane gateway --all
./pipeline/control projects "$id" --path record
./pipeline/control projects "$id" --path work
```

`id` 取查询返回的唯一项目前缀。`record` 对应控制器托管的立项材料和各轮次，`work` 对应实际工作目录。还可查询 `orders`、`native`、`trials`、`subtasks`。未分配或匹配多项时命令报错。多条线同名课题以完整项目编号区分。
