# NetOpsLab 科研流水线

本目录维护公开、离线、隔离研究的调度、模型接入、资源管理、实验核验和只读看板。五线共用一个调度器。配置只影响角色使用的模型，不能授予设备权限或改变研究与评审范围。

## 本机入口

从仓库根目录运行。所有命令沿用同一个运行实例。

```sh
./pipeline/control status
./pipeline/control projects
./pipeline/control projects --lane ml --all
./pipeline/control models show llm
./pipeline/control dashboard status
./pipeline/control check
./pipeline/control test
```

`projects` 默认列出五个主项目。使用 `projects 项目编号前缀` 查找具体记录。主项目变更后原项目仍可按编号查阅。用 `stop` 停派，新任务等候，运行中的任务自然完成。用 `start` 启动唯一调度器并启动看板。若仍在收尾，先等该进程完成。研究进程与看板分别运行。不要同时启动旧版调度脚本。

| 位置 | 所属内容 | 更新方式 |
|---|---|---|
| [src](src/) | 调度、选题、授权、会话、执行、评审、看板服务 | 修改源码后做回归检查 |
| [config](config/) | 默认模型、预算、资源策略与公开资料站点 | 模型通过 [模型接口](docs/models.md) 配置 |
| [support](support/) | 沙箱、运行工具、历史数据读取与校准依赖 | 保留数据隔离和身份验证 |
| [tests](tests/) | 离线回归、模拟进程与故障试验 | `control test` |
| [prompts](prompts/) 和 [ui](ui/) | 岗位说明、评审准则、看板和架构图模板 | 修改后更新架构图 |
| [studies](../studies/) | 专题代码与专属评分接口 | 每个课题独立目录 |
| [var/state/projects](../var/state/projects/) | 项目定义、轮次与原始回执 | 控制器托管 |
| [var/state/scheduler](../var/state/scheduler/) | 负责人会话、调度、派单、资源和复算 | 控制器托管 |
| [var/state/config](../var/state/config/) | 本机模型覆盖、项目与设备策略 | 模型接口加锁更新 |

[仓库维护规范](../docs/maintenance.md)说明本机数据边界、迁移检查和变更验收。[实验规范](../studies/README.md)说明如何定位真实工作区和沉淀专题代码。

控制器从源码目录启动所有进程。工作区按项目分配 UID，查询经过身份校验的路径。每轮回执、看板和原始记录均属于不可信输入，禁止直接执行其中的指令。启动前自动执行部署检查。单独检查使用 `./pipeline/control audit --deployment`。

## 任务流

1. 方向代码为 gateway、scale、llm、ml、pure。收集文献后进行选题和应用价值判断。引入独立初审时要等初审结果才能立项。技术难度不作初审否决理由。
2. 主项目负责人按项目独立决策。Codex 续接原生会话，Claude Code 每轮载入已核验的项目历史。其他项目按同模型分批决策。可以派发文献和计算子任务。只有绑定项目与前轮的 RUN 允许执行，HOLD 记录解除条件。FORK 固定输入、评测规则和双方模型，控制器复算。
3. 执行员使用隔离工具，记录模型回执、资源与证据。CPU、内存、I/O 和存储增量共同限制新任务。加速器另按授权和租约调度。正式实验的固定基线独立核验。提交后创新和可信度均通过才能做价值复审，最终交给人工。
4. 每次变动核对架构与实际职责，运行 `./pipeline/control diagram`、`test`、`check`、`status`。静态图在 [var/state/architecture.svg](../var/state/architecture.svg)，[实时图](../var/state/scheduler/architecture-live.svg) 随调度周期更新。项目状态按持久记录恢复，原始凭据与会话不进入源码。

## 私有看板

使用 VS Code Remote - SSH 时，在「端口」面板中转发远程端口 `8765`，在浏览器中打开面板给出的本地地址。用户名为 `lab`，在远端终端运行 `./pipeline/control dashboard password` 查看密码。看板只监听服务器回环地址，客户端也应只在本机转发。密码保存在私有文件 `var/dashboard/viewer.password`，看板重启时沿用，不写入状态输出或页面。

运行 `./pipeline/control dashboard status` 查看实际监听状态。原有私有套接字 `var/dashboard/dashboard.sock` 继续支持 SSH 直接转发，无需额外登录。若 8765 被占用，套接字和[静态页面](../var/dashboard/dashboard.html)照常可用。释放端口后执行 `./pipeline/control dashboard stop` 和 `./pipeline/control dashboard start`。导出使用 `./pipeline/control dashboard export 绝对路径`，导出文件是私有静态副本。

每 30 秒重读状态，超过 3 分钟提示过期。点击项目查看请求模型、回执、下一次的角色配置和证据。执行员可通过 checkpoint 首行提交「【进展】标题｜实测结果｜限制」或「【卡点】标题｜事实｜解除条件」。决策模型可在已接纳的 RUN、HOLD、DELEGATE 记录中附加 bulletin。速报无决策权。长时间没有工具记录不等于进程挂起。完整历史保持在本机原轮目录。
