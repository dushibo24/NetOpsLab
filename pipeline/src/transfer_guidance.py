"""Current topic preferences, loaded by each new decision process and literature scout."""
import sys, json
from pathlib import Path
from layout import STATE as P
INTRO='选题和技术设计可跨领域迁移，尤其关注推荐、生成、序列决策与系统研究。对照原方法直接迁移、简单替代和近期强手，解释新困难、适配贡献及反证。遵循本次获准范围和原输出格式，文献仅为查证线索。'
NOTES={
 'scale':'⑥优先 Network for AI。保留现题复评，主动寻找推理以外及相邻的通信问题，如多副本 Agent 服务恢复、后训练的 rollout 与权重更新、数据供给与集体通信。优先真实损失和能校准的闭环实验。会话迁移核对 Basin、RampMeter、ThunderAgent、Prefix-Cache Thrashing 与工程实践，分开只改路由、转移存量 KV 和重算的效果。Mooncake FAST25 conversation 与 toolagent 有 10938 条元数据重合，不作独立留出。',
 'ml':'ML 主动从 NeurIPS、IJCAI、WWW、ICML、AAAI 正会等跨领域找 RL 和后训练方法，不限流量论文和现有应用。可用分布奖励、决策后悔、离线到在线适配、过程反馈等。先查有无真实决策错误，防止奖励投机。比较基模、监督微调、直接迁移和重采样，按新任务或时间留出。不要硬套 RL。',
 'llm':'AI for Network 关注网络状态变化后旧经验能否复用。查 OpsHarness、SADE、SkillOpt、CoEvoSkills、FGSE、What Does a Harness Buy 及后续；区分写入和使用经验。按变化类型与拓扑留出，加入无关变更和健康情形。用 deepseek-flash + Claude Code 原生重复运行估计波动；和同信息提示、直接迁移及强非学习方法等成本比较。评估业务后果及离线成本。'}
SCOUT={
 'ml':'跨领域搜集 NeurIPS、IJCAI、WWW、ICML、AAAI 近期 RL 和后训练方法，优先推荐、生成、序列决策等非网络场景，提取训练信号、分布迁移和强基线。可用 public_read 核实会议目录，不能凭预印本断言录用。',
 'llm':'搜集成熟通用 Agent 的领域适配实证，跨领域查经验验证、技能演化、证据失效、等预算复测。关注 OpsHarness、SADE、CoEvoSkills、FGSE 的后续与反例。'}
TIPS={}
NEWS='已有值得用户关注的可核查发现或关键障碍时，在该项目的执行、暂停或并行委派决策 JSON 中另加可选字段 "bulletin":{"kind":"进展或卡点二选一","title":"简短中文结论","result":"样本、对照与实测数值","limit":"未解问题或验证条件"}，kind 仅用“进展”或“卡点”。内容显示在私有看板，不放路径、敏感信息和隐藏数据。仅在有新证据时填写，评审规则不变。'
def guidance(prompt):
 if prompt.startswith('[field_study]\n'):return ''
 return '\n'.join([INTRO,*([NEWS] if '待核对项目' in prompt else []),*NOTES.values(),*(v for tag,v in TIPS.items() if tag in prompt)])+'\n'
def lead(key):
 for code,row in json.loads((P/'scheduler/leadership.json').read_text()).items() if (P/'scheduler/leadership.json').exists() else ():
  if row.get('project')==key and code in NOTES:return NOTES[code]+'\n'+TIPS.get(key[:10],'')+'\n'
 return TIPS.get(key[:10],'')+'\n' if key[:10] in TIPS else ''
def scout(folder):
 code=folder.name.split('-')[-1]
 return SCOUT.get(code,'')
if __name__=='__main__':
 msg=sys.stdin.read()
 sys.stdout.write(guidance(msg)+msg)
