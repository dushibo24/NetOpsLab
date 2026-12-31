"""Controller-only diagnostic on the existing synthetic dev split. No main holdout."""
import json,shlex,os,statistics
from pathlib import Path
import trial as t, flashbench,ledger as l
def seed(d,r):
 # Parse only the development array in a fresh, unprivileged offline sandbox.
 src=t.bundle(d,['data3/dev.npz'])['data3/dev.npz']
 uid,path=l.allocate();home=dict(uid=uid,base=path)
 f=Path(path)/'dev.npz';f.write_bytes(src);os.chown(f,uid,uid)
 code="""import json,numpy as np
a=np.load('dev.npz',allow_pickle=False)
assert a['actions'].tolist()==[17,23,29] and a['obs'].shape==(9000,3)
r=np.random.default_rng(301229)
train=[];blind=[];labels=[]
for i in r.permutation(len(a['env'])):
 e=int(a['env'][i]); v=a['obs'][i].tolist(); y=int(a['defect'][i]); w=float(a['user_minutes'][i])
 if e<2:train.append([v,y,w])
 else:blind.append(v);labels.append([e,y,w,max(v)])
assert len(train)==len(blind)==4500
for name,obj in [('train',train),('blind',blind),('labels',labels)]:
 with open(name+'.json','w') as out:json.dump(obj,out,allow_nan=False)
"""
 rc,msg=flashbench.work(uid,path,'/opt/conda/bin/python -I -c '+shlex.quote(code),45,1500)
 if rc:raise ValueError(msg)
 files={n:t.fetch(home,n) for n in ('train.json','blind.json')}
 contract="""网关发布 v3 附加开发数据诊断，非正式留出。固定64/96/128核各20分钟，三列为对应标准化 stall 增量。train.json 每行 [三列观测,是否缺陷,影响用户分钟]，来自前两个开发机群。blind.json 为另外两机群打乱后的三列观测，无标签。禁止对盲样拟合、按行号预测或索取标签。基线是三列最大值 max-z。在训练上核对数值，向控制端仅交付 4500 个有限数值的盲样风险分，按原序。控制端统一在每机群前500个正常样本的第490小值校准，严格大于才拦截；报告剩余正常误拦率与每注入漏损。仅筛选固定观测能否改进，不能解释观测前未触发的慢缺陷，不宣称优于正式基线。"""
 plans=dict(A=dict(mechanism='依赖正常协方差的多尺度匹配检验',prediction='跨核同向弱信号可被积累，共同漂移也可能制造假阳性。',task='用训练正常样本估计三维均值和协方差，协方差向其对角收缩10%。对方向(1,1,1),(0,1,1),(0,0,1),(0,1,0),(1,0,0)计算中心化白化匹配得分 dᵀΣ⁻¹(x−μ)/sqrt(dᵀΣ⁻¹d)，取最大值。不得选参。只用 numpy，保留 score.py。'),
 B=dict(mechanism='损失加权的非线性分区排序',prediction='极少量高损缺陷优先排序可减少残余损失，但可能跨机群失准。',task='numpy 实现训练集核近邻回归。用训练均值和标准差标准化三维观测，取最近128个样本，权重 exp(-平方距离/第128近平方距离)，分母下界1e-8。分数为加权用户分钟之和除以(正常样本权重和+2)。盲样分批推理，禁止调参。保留 score.py。'))
 c=t.folder(d,r);l.put(c/'labels.json',json.loads(t.fetch(home,'labels.json')))
 l.put(c/'origin.json',dict(input_sha=t.digest(src),seed=301229))
 return t.create(d,r,contract,['检验统计量','损失加权排序'],files,'current-session-pilot','gateway',plans)
def score(c,values):
 data=l.load(c/'labels.json')
 if any(len(v)!=len(data) or not all(map(t.numeric,v)) for v in values.values()):raise ValueError('bad risk scores')
 metrics={}
 for k,v in dict(maxz=[a[3] for a in data],**values).items():
  res={}
  for e in sorted({x[0] for x in data}):
   pos=[i for i,x in enumerate(data) if x[0]==e and x[1]]
   neg=[i for i,x in enumerate(data) if x[0]==e and not x[1]]
   threshold=sorted(v[i] for i in neg[:500])[489]
   res[str(e)]=dict(injected=len(pos),normal=len(neg)-500,miss_user_min=round(statistics.mean(data[i][2] if v[i]<=threshold else 0 for i in pos),2),false_blocks=sum(v[i]>threshold for i in neg[500:]),threshold=threshold)
  metrics[k]=res
 return metrics
