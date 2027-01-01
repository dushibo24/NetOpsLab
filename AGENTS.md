本项目维护网络系统与独立 AI 研究。先读 README.md，讨论选题、调研或立项时先读 docs/selection.md。
本地会话、原始实验记录、服务器路径和敏感信息不进入版本控制。默认使用隔离仿真，不修改共享设备。用户偏好 DeepSeek 的 deepseek-flash 接口，复测时记录实际模型及指纹。
所有 AI for Network 项目都须在应用价值初筛后、判断优化空间前，实测 deepseek-flash + Claude Code 通用 Agent 的任务完成情况，包括传统机器学习、预测、优化与实时控制。允许自主探索、编程、训练和验证，实时任务用冻结的策略回放。按相同可见信息、留出数据、预算和业务指标与强基线比较，分开报告交付成功率、失败原因、任务效果、开发和运行代价。缺少同题评分不得通过终审。单次模型调用或预设脚本不能替代通用 Agent。
纯 AI 线覆盖语言模型、推荐模型、Agent 和其他机器学习方向，不要求网络背景。按原始主张选对照，仅研究 Agent 能力时要求原生通用 Agent 实测。以网络运维结果为目标的研究仍属 AI for Network。
④ 网关与⑥ 扩容继续正式攻关。独立 ML 流量模型与 AI for Network 分开选题，均排除卫星网络与车联网。ML 以同任务强基线、跨分布泛化与算力和标签成本评估。

查找其他人的现成数据时只看开放目录的层级、名称和大小等元数据，优先按已知公开版本的精确字节数匹配。不得打开或读取他人的文件内容，不做哈希、复制、解压或导入。大小匹配只标为候选。

## 科研流程维护

把五条研究线作为同一个长期运行的系统维护。修改前先读 pipeline/README.md 的当前流程。Codex 决策与独立评审默认用 Astra，Claude Code 执行默认用 Flash 并且只按授权执行，模型覆盖和冻结规则见 pipeline/docs/models.md，控制器负责状态、资源、核验和恢复。变更需检查从立项、派单、执行到三审和暂停恢复的整体一致性，同步状态显示与文档，补跨阶段回归测试。使用 pipeline/control 的 test、check、status 核验，避免并行启动多个调度器。

科研流程调整必须同步架构图。核对 pipeline/ui/architecture.template.svg 与实际职责、状态转移及资源策略，按需修订模板，用 pipeline/control diagram 生成，检查静态图和实时图，再运行 test 与 check。禁止为了通过检查仅刷新摘要而不核对语义。

遵循 docs/maintenance.md 和 studies/README.md。共享流程在 pipeline，课题专用实现在 studies，本地会话工具在 tools，设备连接在 .secrets。所有实验输入、状态、历史和本机配置由 var 分类存放。项目路径用 pipeline/control projects 查询。禁止从实验目录导入模块或创建旧目录的兼容链接。源码修改后运行 pipeline/control audit，部署检查加 --deployment。

各线的真实项目工作区由控制器分配到 var/workspaces 下。按 var/workspaces/INDEX.md 或项目编号定位，保持独立 UID。工作目录不得进入 Git，已复核的可复用实现放入 studies 对应研究线。
