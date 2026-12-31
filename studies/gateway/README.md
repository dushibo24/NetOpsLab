# 推理网关

多租户限流、请求派发和批任务抢占。复算时记录请求到达、服务时间、配额关系和调度器能看到的信息。

[实验工作区](../../var/workspaces/gateway/) · [A/B 分支](../../var/workspaces/gateway/_trials/) · [全部课题](../../var/workspaces/INDEX.md)

在仓库根目录运行 `./pipeline/control projects --all --lane gateway` 查看当前范围的课题。实验脚本与原始数据由对应工作区保管，经过核验的共享实现按[实验规范](../README.md)整理进本目录。

[网关策略评分器](controller/trial_gateway.py)
