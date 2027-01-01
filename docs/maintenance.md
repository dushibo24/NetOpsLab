# 维护规范

## 变更归属

- 共享功能在 `pipeline/src/`。部署路径统一由 `layout.py` 推导。子进程只从源码目录加载程序，工作目录仅用于读写任务资料。共享 I/O、沙箱、账户分配与模型调用支持在 `pipeline/support/`。
- 默认策略、提示词和界面分别在 `pipeline/config/`、`pipeline/prompts/`、`pipeline/ui/`。专用评分器和算法遵循[实验规范](../studies/README.md)。本机端点、路径、密钥、回执、检查点、训练数据不得提交。
- 运行期不在源码树写数据，不从任务目录导入模块，不通过软链接拼出另一个代码目录。新增 CLI 从 `pipeline/control` 分派，同名命令只有一个实现。

## 本机数据

| 路径 | 管理者与用途 |
|---|---|
| `var/workspaces/` | 真实项目目录、配对分支和本地索引。外部临时池仅供短期校验、依赖下载和 UID 分配等用途 |
| `var/state/config/` | 部署配置、优先级、主项目种子、加速器策略和模型覆盖。模型通过 CLI 修改 |
| `var/state/projects/<id>/<轮次>/` | 控制器持有的题面、授权、证据和回执。工作区由项目的 workspace.json 绑定 |
| `var/state/scheduler/` | 监督进程、派单、负责人会话、资源、子任务、配对实验与评审记录 |
| `var/state/intake/`、`intake-scout/`、`ready/` | 选题、初筛和待人工核验材料 |
| `var/inputs/` | 账户池绑定、历史立项输入、预置验证数据与固定训练环境 |
| `var/clients/` | 依赖本机部署的模型和基线连接程序。通用逻辑留在源码树 |
| `var/dashboard/` | 只读看板、私有 Unix 套接字、回环端口登录密码与观察进程日志 |
| `var/policy/`、`var/sessions/` | 长期标准、通知和人工会话、文字快照 |
| `var/archive/` | 早期实验、旧部署和迁移备份。调度器不从这里读取代码或状态 |

已签发记录里的 `hybrid/reviews/<编号>` 是持久化评审标识。通过编号查 `var/state/scheduler/reviews/` 下的回执，禁止把记录里的字符串直接当文件路径使用。

## 改动与验收

1. 先查受影响的读写方、测试、看板和 CLI。给路径变动、角色切换、租约和失败恢复补回归。模型调整按[模型接口](../pipeline/docs/models.md)执行。
2. 纯源码检查用 `audit` 和 `test`。回归测试使用临时状态、合成项目和单独的 UID 范围。部署机再运行 `audit --deployment` 检查数据边界、私有目录和必要绑定。
3. 改变运行协议或移动状态时先 `stop`，核实旧任务和子进程已退出。保留部署快照，记录各项目题面与工作区绑定的摘要。搬移后再次核对。归档只用于追溯。不要并发启动调度器。
4. 核对架构模板的五线、授权、复算、评审、暂停和资源分配语义。运行下列命令。核实静态与实时架构图、看板、工作区绑定和新任务回执。若观察进程也改过代码，单独执行 `dashboard stop` 和 `dashboard start`。

```sh
./pipeline/control audit --deployment
./pipeline/control diagram
./pipeline/control test
./pipeline/control check
./pipeline/control status
```

如需恢复派单，执行 `./pipeline/control start`。等首个心跳后重查 `check` 与 `status`。未关闭的任务不可直接删除状态，失败轮次需按原始证据处理。清理时先识别无用缓存和临时产物，保留原始结果、工作区绑定和复现依据。

## 方向复核

试验规则见[方向复核](../pipeline/docs/directions.md)。维护时检查新旧候选、同模型独立初审、临时会话与原生会话隔离、暂停重启、旧意见失效、负责人异议及三审门槛。方向比较没有派单权。不要将其回执移入 reviews，或从历史派单补写事前判断。

## 工作区约定

工作区由控制器创建和校验，不能手动改名、调整权限或编辑绑定。可在本机 `var/state/config/workspace-names.json` 按完整项目编号设置分配前的短名。已分配项目以绑定为准。控制器会根据工作区状态更新 `var/workspaces/INDEX.md`。新项目、分支和短时计算各自使用独立 UID。外部临时池还保管公共 SDK 和 UID 锁。

部署机通过 POSIX ACL 给沙箱专用组授予仓库和 `var/` 的穿越权限，工作区分类目录也仅可穿越。项目目录权限为 0700，不向其他项目开放。不要递归修改属主或权限。运行 `./pipeline/control audit --deployment` 检查这些边界。

切换时只移动已结束且释放锁的工作区。调度器按 `var/state/scheduler/workspace-moves.json` 处理仍在运行的旧轮次。重启后按设备号和 inode 核对目录，更新用量、复制配额和绑定。队列完成后删除迁移记录。历史回执保留当时路径，查询当前路径使用 `projects --path work`。
