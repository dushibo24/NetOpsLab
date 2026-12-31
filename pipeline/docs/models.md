# 科研模型配置

在仓库根目录使用 `./pipeline/control models`。命令读取 [默认策略](../config/models.json)，第一次提交变更后使用本机的 `var/state/config/models.json` 完整快照。切换无需重启。所有标识均区分大小写。例子中的预览不修改当前系统。

## 快速使用

```sh
./pipeline/control models list
./pipeline/control models show
./pipeline/control models show ml
./pipeline/control models check
./pipeline/control models set ml novelty gpt-6.3-astra:xhigh --dry-run
./pipeline/control models set ml lead flash --dry-run
./pipeline/control models set pure decisions kimi --dry-run
./pipeline/control models unset pure decisions --dry-run
./pipeline/control models set pure research kimi --dry-run
./pipeline/control models set global impact gpt-6.3-astra:high --dry-run
./pipeline/control models set defaults claude flash --dry-run
```

`set` 的三个参数依次为作用域、角色、模型。去掉 `--dry-run` 提交修改。优先级从高到低为某研究线的角色、全局角色、对应运行器的默认值。研究线为 gateway、scale、llm、ml、pure。默认值使用 defaults 与 codex 或 claude。Codex 值为模型名加冒号和推理强度。可用清单由 `list` 输出。清单表示适配器兼容性，实际可用性还取决于服务端授权、额度及版本。

| 运行器 | 角色 | 用途 |
|---|---|---|
| Codex 或 Claude Code | design / intake | 批量提出选题与技术建议、应用价值初审 |
| Codex 或 Claude Code | lead / review | 主项目持续决策、其他项目阶段复核 |
| Codex 或 Claude Code | method | 双方案独立设计 |
| Codex 或 Claude Code | novelty / credibility / impact | 创新性、可信度、实际价值三类独立评审 |
| Claude Code | scout / literature | 定期资料搜集、按项目派出的文献子任务 |
| Claude Code | research / trial / compute | 主线实作、冻结对照分支、独立计算子任务 |
| Claude Code | critique / cleanup | 无投票权的数据核对、存储维护建议 |
| Claude Code | calibration | 封闭校准工具，仅使用全局配置 |

八个决策和评审角色均可直接指定 `flash`、`kimi`、`glm` 以选择 Claude Code，或用 Codex 模型名和推理强度。批量别名 `decisions` 只在 set 和 unset 时展开，一次修改当前作用域全部八个角色并生成一份历史快照。批量 set 会覆盖该作用域这八个角色的已有单项设置。批量 unset 清除这些覆盖，按优先级重新继承。要恢复任意混合配置请使用 rollback。切换全局设置不会覆盖更具体的分线设置。显式批量设置包含 intake，因此需独立初审。

默认决策与评审使用 gpt-6.3-astra:high。授权执行使用 flash，其他已登记档位为 kimi、glm。运行器按能力分组，模型选项不允许自定义命令、凭据、端点、权限或突破工具隔离。原生通用 Agent 基线、固定评估合同、失败判据和三审门槛独立于模型配置。保留所有既有的研究范围与安全约束。

## 批量变更和回滚

```sh
./pipeline/control models check pipeline/config/models.json
./pipeline/control models apply pipeline/config/models.json --dry-run
./pipeline/control models history
./pipeline/control models rollback --dry-run
./pipeline/control models reset --dry-run
```

批量修改时把完整 JSON 保存为本机候选文件，先 check，再 apply。apply 是完整替换。可用 `./pipeline/control models unset ml novelty` 去掉一项既有覆盖。撤销上次变更用 rollback，恢复出厂配置用 reset。提交时加文件锁，经校验后原子替换。旧版本自动归档到 `var/state/config/history`，可以按完整文件名重新 apply。预览不会启动模型。未知角色、未知研究线、重复键和运行器不匹配会被拒绝。

## 决策时长

gateway、scale、llm、ml、pure 的八个决策和评审角色均不设单次总时长上限。两次独立初审各自适用。Codex 不套用计时终止命令，Claude Code 同时取消外层和客户端时限。不同时间策略分批。调度快照的 unlimited_decision_lanes 标明适用范围。astra_seconds 是限时路线的备用值，必须为正，不控制账户额度。已有进程沿用启动参数。

排队间隔、额度节奏、设备租约、单次工具保护、存储维护和冻结对照预算保持不变。长调用会占用对应决策槽。暂停只停派，已启动的调用自然结束。中断或证据不足不产生有效投票。

## 运行语义

- 各角色在新调用或新一轮开始时读策略。任务记录中的 model-route.json 给出角色、配置版本、请求模型、框架与推理强度。执行侧以实际回执核验模型和框架，缺失指纹保留为空。Codex 的请求记录不能单独证明后端指纹。服务错误或返回型号不符不会静默换模型。
- Codex 负责人续接独立原生会话。Claude Code 负责人每轮使用独立临时环境，载入控制器整理的项目历史、已采纳笔记和本轮证据，保留项目锁和轮次记录，不持久化远端会话。leads 分列 native_decisions 和 replay_decisions。换模型或推理强度后，从已有项目摘要接续，归档旧绑定。改回旧模型同样从当前证据接续。进程中的旧任务继续按原绑定执行。新建配对实验一次固定双方的设计与执行档位，跨轮重试沿用同一合同。
- 两个运行器分别排队，只有 Codex 调用受 Codex 账户余额和每次采样限额约束。Claude Code 决策遵守重试间隔与暂停规则，只有公开文献检索和指定站点的只读工具，无实验执行权限。所选服务不可用、模型回执不符或缺少规定的检索证据时，本次决策不生效，不自动切换运行器。
- 默认选题批次同时给出应用判断。显式设置 intake 覆盖或设计与初审档位不同时，候选要经过独立初审。每次初审均需预算，尚未取得结果的候选不能进入实验。不同模型的项目不混在同一个决策调用中。改变模型不会新增研究线或启用原本没有的定期检索。
- 队列和资源约束继续生效。Codex 共用账户预算，Claude Code 模型的可用额度由各提供方决定。切换模型前应核对提供方是否适合处理该项目资料。实验归档以本地记录和冻结合同为准，网页仅用于观察。
