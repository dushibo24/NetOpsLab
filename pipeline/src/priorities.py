"""Scope is independent of the four historical worker pools and all scientific votes."""
import json
import re
from pathlib import Path
from layout import STATE as P
AI='AI for Network'
G='4 网关'
W='6 扩容'
ML='ML 流量模型'
TRAFFIC='traffic-ml-v1'
PURE='纯 AI'
# Persistent scope identifier shared by existing and new pure AI projects.
PURE_SCOPE='postagent-v1'
LANES={'gateway':G,'scale':W,'llm':AI,'ml':ML,'pure':PURE}
SCOPES={'gateway':'gateway-v1','scale':'scale-v1','llm':'ainet-v1','ml':TRAFFIC,'pure':PURE_SCOPE}
def held_question(q):
    q=re.sub(r'https?://\S+', '', q).lower()
    return bool(re.search(r'卫星|星链|星地通信|星间链路|直连星|星座组网|车联网|车路协同|车载网络|车际通信|车联通信|智能网联车|车网协同|无人驾驶|自动驾驶|starlink|satellite|vehicular|connected (?:cars?|vehicles?)|internet of vehicles|\b(?:non[- ]terrestrial|leo|ntn|vanets?|iov|(?:c[- ]?)?v2[xvinp])\b',q))
def scope_for(area):
    return SCOPES.get(area,'ainet-v1')
SCOUT={
'llm':'AI for Network。让智能体实际解决网络运维、故障恢复或变更问题，找公开事故、生产损失与可核查的业务后果。排除服务大模型自身的网络和算力调度。',
'ml':'ML。跨领域查强化学习、后训练和序列决策，寻找能用真实网络决策验证的方法。流量模型可跟进 netFound、CascadeNet、FlowMamba、A Systematization of Synthetic Network Data Augmentation 及近期后续。'}
PURE_SEARCH='纯 AI 独立选题，不要求网络场景或 Agent。分别检索语言模型、推荐模型的实证难题，也接受其他机器学习与 Agent 研究。优先找多项研究中反复出现、影响实际能力或判断的现象、反例和可复现实验，核实最强简单替代及评测局限。'
HYBRID_SCOUT={**SCOUT,'pure':PURE_SEARCH}
GUIDE={
PURE:'纯 AI 包括语言模型、推荐模型、Agent 和其他机器学习研究，不要求网络场景。按原题选择同任务强基线与简单对照，先复现实质差距，再验证机制、跨分布泛化和总成本。语言模型对齐训练数据、训练与推理预算，查污染和跨任务退化。推荐模型固定时间切分、决策时可见特征、候选集和采样，核对曝光偏差、冷启动与长尾，离线排序不外推线上收益。仅涉及 Agent 能力的主张要求原生通用 Agent、同信息强提示、直接迁移及同类强手实测。普通模型研究无需 Agent 对照。仅限公开、良性、隔离离线实验，不执行外部数据或补丁，不泄露隐藏答案。',
ML:'独立 ML 流量模型选题。先复现对应近期强模型和简单方法，固定训练计算量、可见字段、数据与标签预算。检查重复流、采集和时间泄漏。优先按时间、站点或应用版本做分组外推，报告重跑波动、长尾、开销与失效条件。用适合任务的学习指标验证。若做生成，检验真实留出上的下游效用和简单重采样。只处理良性、脱敏、离线数据，不研究规避检测或攻击。',
G:'在隔离环境用真实网关决策代码接本地模拟上游，可用进程内 HTTP 测试替身。只用合成租户和公开脱敏数据，不访问真实服务。核对当前版本修复及强基线。实测并发、冷却、重试与开销。区分真实到达与假设配额、429、外部负载。等费用等等待预算，留出日期与共享结构，报告健康误拦、重复限流、超时和费用。不要把模拟频率当生产发生率。',
W:'优先 Network for AI 中可复现实测的通信瓶颈。推理扩容项目可用 MIST + ASTRA-sim 或独立网络模型交叉验证。标清实测与假设。先做最小共享瓶颈实验，扩容题用实测或公开实测曲线检验权重和 KV 同传、容量、驱逐及排队。留出负载核对策略排序、收益差及尾延迟，不能只校准平均吞吐。硬件不足明确缺项，不外推生产收益。仅用隔离环境，不操作共享设备。',
AI:'目标是用 AI 实质改善网络本身的决策与结果。明确学习或智能体带来的增量，和强非学习方法、廉价修补公平对照。每个项目先实测 deepseek-flash + Claude Code 的通用解法，含 ML 学习和实时策略设计，核对同信息、同预算、留出业务结果和完整成本。用公开数据或隔离环境核验实际业务后果、跨环境泛化与代价，不操作共享设备。'}
def plan():
    return json.loads((P/'config/priorities.json').read_text())
def track(d,x,cfg):
    if x.get('scope')=='paused-by-user' or held_question(x.get('problem','')):return None
    if d.name in cfg:return cfg[d.name]['track']
    if x.get('area')=='llm':
        for code in ('gateway','scale','pure'):
            if x.get('scope')==SCOPES[code]:return LANES[code]
    if x.get('scope')==TRAFFIC and x.get('area')=='ml':return ML
    if x.get('scope')=='ainet-v1' and x.get('area') in SCOUT:return AI
    return None
def rank(row,cfg):
    d,x,r,s=row
    return cfg.get(d.name,{}).get('order',2 if x.get('scope') in (TRAFFIC,'ainet-v1',PURE_SCOPE) else 99)
def guide(d,x):
    cfg=plan()
    return GUIDE.get(track(d,x,cfg),'')+' '+cfg.get(d.name,{}).get('task','')
