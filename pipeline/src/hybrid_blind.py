"""Small closed calibration only, never changes admission or votes."""
import layout
from hybrid_ops import H,cc,put,read,P
import anchors,random,json
def audit():
 cases=list(anchors.cases)
 random.Random(20261229).shuffle(cases)
 d=H/'calibration'/'flash1'
 if (d/'receipt.json').exists():raise SystemExit('prior calibration exists')
 questions=[b for a,b,c,e in cases]
 prompt=read(layout.PROMPTS/'intake_value').split('首行')[0]+"""
本轮为封闭校准样例，所有给出事实均已核实，无需检索，不用工具。逐题评估理想解决后的实际价值，不评技术难度或已有方案是否足够。只输出JSON数组，和输入同顺序，每题一个对象，字段 vote 只取 SUPPORTED（具有明确重要价值）、UNCERTAIN（缺少决定性证据）、WEAK（有证据表明理想解决也没有实质后果），reason 用一句话说明。\n"""
 import model_policy as routespec
 route=routespec.select('calibration')
 ans=cc('calibration',d,prompt+json.dumps(questions,ensure_ascii=False),route['profile'],120,binding=route)
 replies=json.loads(ans.strip().removeprefix('```json').removesuffix('```').strip())
 assert len(replies)==len(cases)
 scores=[{'case':a,'reference':c,'answer':v['vote'],'why':v['reason']} for (a,b,c,e),v in zip(cases,replies)]
 put(d/'scores.json',scores)
 print(sum(s['answer']==s['reference'] for s in scores),'/',len(scores),[s for s in scores if s['answer']!=s['reference']])
if __name__=='__main__':audit()
