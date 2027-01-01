"""Generate the static diagram and the local status view from the same template."""
import layout
from pathlib import Path
from html import escape
import hashlib
import priorities
from ledger import read,save,load
from layout import STATE as P
def sources():
 # Include only maintained sources and the three private deployment inputs.
 yield layout.PIPELINE/'control'
 for folder in (layout.CODE,layout.SUPPORT,layout.PROMPTS,layout.UI,layout.CONFIG,layout.STUDIES):
  for path in sorted(folder.rglob('*')):
   if not path.is_file() or '__pycache__' in path.parts or '.local.' in path.name:continue
   if folder in (layout.STUDIES,layout.SUPPORT,layout.CODE) and path.suffix not in ('.py','.sh'):continue
   yield path
 for name in ('ascend.json','lead_projects.json','priorities.json'):
  yield P/'config'/name

def version():
 signature=hashlib.sha256()
 for path in sources():
  signature.update(str(path.relative_to(layout.REPO) if path.is_relative_to(layout.REPO) else path.name).encode()+b'\0'+path.read_bytes()+b'\0')
 return signature.hexdigest()

def render(cap,info=None):
 template=read(layout.UI/'architecture.template.svg')
 def label(x,y,txt,size=22,color='#263F59',bold=500):
  return f'<text x="{x}" y="{y}" font-family="Noto Sans CJK SC,Microsoft YaHei,sans-serif" font-weight="{bold}" font-size="{size}" fill="{color}">{escape(txt)}</text>'
 study=cap.get('field_study')
 lanes=list(priorities.LANES)
 markup=[f'<metadata>workflow:{version()}</metadata>',
   '<rect x="50" y="138" width="1500" height="200" rx="18" fill="#F1F5FA" stroke="#C8D4E4" stroke-width="2"/>',
   label(73,175,'五线并行',25,'#263F59',700),
   label(225,175,f'按研究线与角色选择 Codex 或 Claude Code。方向复核借用复审额度，无派单权。执行任务独立授权。',21)]
 names={'gateway':'④  推理网关','scale':'⑥  推理扩容','llm':'AI for Network','ml':'ML 流量模型','pure':'纯 AI'}
 roles={'gateway':'限流与服务控制','scale':'权重与 KV 传输','llm':'网络运维与决策','ml':'流量学习与泛化','pure':'语言模型、推荐、Agent 等'}
 states={'covered':'充足','low':'缺备用','empty':'已断档','review_first':'先复审','disabled':'未启用'}
 for i,code in enumerate(lanes):
  x=72+i*294
  w=277
  markup.append(f'<rect x="{x}" y="192" width="{w}" height="86" rx="12" fill="white"/>')
  markup.append(label(x+16,225,names[code],23,'#203F70',700))
  desc=roles[code];ink='#526980'
  if info and (info.get('supply') or {}).get(code):
   v=info['supply'][code]
   ink='#006A5A' if v['state']=='covered' else '#95540F'
   lead=info.get('leads',{}).get(code,{})
   tag=lead.get('title','待选专项')[:9]
   if 'leads' in info:
    desc=f"{tag} · {v['running']} 在跑"
   else:
    desc=f"执行 {v['running']} · 备用 {v['spare']} · {states[v['state']]}"
  markup.append(label(x+16,260,desc,20,ink))
 markup.extend([label(73,317,'六个研究兴趣共用五条线。可只留笔记，空线不催题。旧题建议交负责人判断。复算与专项优先，暂停保留证据。' if study else '覆盖空线后优先复算与专项。初审排队时该线暂缓补题。暂停保留证据。接近日增上限时由各项目执行员清理。',21,'#2155AB'),
   '<path d="M550 338 V406" fill="none" stroke="#3167B9" stroke-width="3" stroke-dasharray="8 6"/><path d="M542 402 H558 L550 416Z" fill="#3167B9"/>',
   label(570,386,'可选提名' if study else '定向补题',20,'#2155AB',700)])
 clock='模型策略 · 任务级记录' if not info else '调度快照  '+info['at'].replace('T',' ')
 capacity='五线共享资源。按 CPU、可用内存、I/O 压力与磁盘余量调节启动速度。'
 if not study:template=template.replace('长期跟踪问题','跨领域文献与实证').replace('跨线读笔记与封存结果','保留原文和来源')
 return template.replace('<!--CAPACITY-->',escape(capacity)).replace('<!--LANES-->','\n'.join(markup)).replace('<!--CLOCK-->',escape(clock))
def current():
 return read(P/'architecture.svg')==render(load(layout.CONFIG/'hybrid_policy.json'))
def live(folder,info,cap):
 save(folder/'architecture-live.svg',render(cap,info))
if __name__=='__main__':
 cap=load(layout.CONFIG/'hybrid_policy.json')
 save(P/'architecture.svg',render(cap))
 info=load(P/'scheduler/workflow.json')
 if info.get('supply') and set(info['supply'])==set(priorities.LANES):live(P/'scheduler',info,cap)
