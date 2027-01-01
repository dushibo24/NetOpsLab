# 科研产出复盘

[观察工具](../tools/research_watch.py)读取控制器已有的任务、回执和配对结果，按研究线生成本地快照。它不会派单、调用模型或改变评审状态。科研结论由复盘者核对原始证据后记入台账。

## 使用

在已部署的仓库根目录中，将实际切换时间写入 `var/sessions/research-watch/start.txt`。使用带 UTC 偏移的 ISO 8601 时间，下面的日期仅为示例。对同一批观察保持起点不变。

```sh
umask 077
mkdir -p var/sessions/research-watch
printf '%s\n' '2025-01-01T12:00:00+08:00' > var/sessions/research-watch/start.txt
python3 -B tools/research_watch.py
```

加 `--observe` 可在前台持续采集，每六小时一次。文件锁限制同一实例只能有一个持续采集进程。工具以 UTC+8 显示时间。在同一目录查看 `latest.json` 和每个六小时区间首次采样的 `window-*.json`。控制台输出、配置与台账均为本地数据，请勿提交。

## 核对工作量与成果

- 对比切换前一天、切换以来、最近六小时、滚动一天和最近完整部署日。用派单时间区分继承任务和后续任务。新提名与研究笔记的因果关系需另查原始批次和授权记录。`carry_in` 与批次计数有重叠。
- 按回执落盘时间统计输入、缓存、输出和读取异常。跨界任务的回执可能包含窗口外的消耗。原生续接线程对累计用量做差分，缺少前序读数或发生重置时标记 `unresolved`。用量仅覆盖有标准记录的环节。
- 配对实验中至少一个候选降低平均开发损失时，计入 `dev_better_pair`。仍需核对同等约束、业务效果和独立复验。避免将重跑、预检和多个候选分别算作科研发现。

复盘者在 `evidence.jsonl` 中逐行追加 JSON。下面用虚构工时演示格式。

```json
{"id":"demo-task","key":"0000000000/00001","lane":"ml","at":"2025-01-01T13:00:00+08:00","kind":"work","scope":"已验收的单个数据转换任务","evidence":"合成测试的逐行校验表","reviewed":true,"human":{"type":"matched","active_minutes":[20,25,30],"source":"合成计时样本"}}
```

`key` 使用项目前十位和五位轮次。`at` 记录贡献发生时间。相同 `id` 以最后一条为准，撤回时追加同一 `id` 和 `kind=withdrawn`。`reviewed` 表示复盘者检查过该轮证据。除已核验交付 `work` 外，可分别用 `observation`、`decision`、`result`、`confirmed` 记录观察、改变重要选择的证据、强基线比较和独立确认。注明局限及后续决策依据。

只有输入、工具和验收质量可比的实测人类工作量可用 `matched`。记录主动耗时，含必要返工，剔除无人值守的等待。每个互不重叠的交付取中位数，再汇总成窗口内每自然小时对应的已覆盖人时。没有匹配时为 `null`。相近任务用 `type=analogy`、`minutes` 和 `source` 单列，不计入人时吞吐。覆盖轮次的输出 token 包含该轮其他工作。判断研究效率还需结合成果质量、失败成本、任务成熟度和未覆盖部分。

离线验证可直接运行 `python3 -B tools/test_research_watch.py`。测试仅使用临时合成数据。
