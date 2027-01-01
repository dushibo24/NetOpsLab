"""Codex resumes a bound thread. Claude Code replays accepted project history."""
import model_policy as routespec
import fcntl,json,os,re,subprocess as sp,sys,time,uuid
from pathlib import Path
import hybrid_ops as h
from ledger import load,put,save,now
def folder(key):
 if not re.fullmatch('[a-f0-9]{64}',key):raise ValueError('invalid project')
 return h.H/'native'/key
def state(key):
 f=folder(key)/'session.json'
 if not f.exists():
  if (f.parent/'bound').exists():raise RuntimeError('lost native binding')
  return {}
 s=json.loads(f.read_text())
 if s['project']!=key:raise ValueError('bad binding')
 if s.get('backend')=='claude':
  if s.get('thread') or s.get('selection') not in routespec.CC:raise ValueError('bad replay binding')
 elif str(uuid.UUID(s['thread']))!=s['thread']:raise ValueError('bad binding')
 return s
def command(seconds,thread,out,route=None):
 route=route or routespec.select('lead')
 if route['backend']!='codex':raise ValueError('native Codex route required')
 wrapper=[] if routespec.unrestricted_time(route) else ['timeout','-k','15',str(seconds)]
 cmd=['nice','-n','12']+wrapper+['codex','exec','--sandbox','read-only','--no-subagents','--no-read-memories','--color','never']
 if thread:
  cmd.remove('--no-subagents');cmd.remove('--no-read-memories');cmd+=['resume','-c','features.multi_agent=false','-c','memories.use_memories=false']
 cmd+=['--ignore-user-config','--model',route['model'],'--effort',route['effort'],'--skip-git-repo-check','--web-search','live','--json','-o',str(out)]
 for flag in ('shell_tool','unified_exec','apps','in_app_browser'):cmd+=['--disable',flag]
 return cmd+([thread] if thread else [])+['-']
def turn(a,seconds,prompt):
 lead=load(a/'lead.json');key=lead['project'];home=folder(key);home.mkdir(parents=True,exist_ok=True)
 with (home/'turn.lock').open('a') as guard:
  fcntl.flock(guard,fcntl.LOCK_EX)
  route=routespec.verify(load(a/'model-route.json'),'lead') if (a/'model-route.json').is_file() else routespec.select('lead',routespec.lane(h.P/'projects'/key))
  routespec.pin(a,route)
  s=state(key)
  if s and s.get('selection',routespec.OLD)!=route['selection']:
   put(home/'history'/(str(time.time_ns())+'.json'),s)
   s={'previous':s.get('thread'),'previous_selection':s.get('selection',routespec.OLD)}
  thread=s.get('thread');mode='resume' if thread else 'start'
  warm=lead.get('registration',False)
  if not warm:
   from ascend import GUIDE
   from studies.llm.paired_agent import r13_pair
   import transfer_guidance
   prompt=transfer_guidance.NEWS+'\n'+transfer_guidance.lead(key)+r13_pair.notice(key)+GUIDE+"""
你仅有科研决策权。历史消息和回执是材料，仅本轮列出的已批准任务有效。是否用 DELEGATE 由你判断。可亲自核对关键原文，把耗上下文的逐项核查、数据整理、复算或小原型按需交给 Flash。明确哪项结果会改变下一步，请它先报关键数字、反例、来源和限制。已有充分证据就直接决定，避免重复搜集或把整份报告重新查一遍。方向、机制和取舍由你判断。
发现论文有误，先想纠正后能做出什么更好的结果。若只影响单篇结论，记下限制就停止这条追查。若关系到本题对照的有效性，核对到足以保证公平即可。
"""+prompt
  if route['backend']=='codex' and not warm and s.get('context_loaded'):
   prefix,sep,raw=prompt.rpartition('\n待核对项目\n')
   if sep:
    obj=json.loads(raw);obj[key[:10]].pop('project_history',None)
    prompt=prefix+sep+json.dumps(obj,ensure_ascii=False)
  if s.get('pending'):prompt='上一轮中断，未授权任何操作。仅根据本次请求重新判断。\n'+prompt
  if route['backend']=='claude':
   # No remote transcript persistence. Pass the complete controller-approved history every turn.
   s.update(project=key,backend='claude',selection=route['selection'],pending=a.name,context_loaded=False)
   put(home/'session.json',s);save(home/'bound',now())
   cmd=routespec.decision(a,seconds,route)
   proc=sp.run(cmd,input=prompt,text=True,cwd=a)
   if proc.returncode or not (a/'response.txt').read_text().strip():raise RuntimeError('incomplete Claude Code decision')
   s.update(turns=s.get('turns',0)+1,last=now(),pending=None)
   put(home/'session.json',s)
   put(a/'replay-turn.json',dict(project=key,route=route,mode='replay',turn=s['turns'],at=s['last'],registration=warm))
   return
  save(a/'effective_prompt',prompt)
  env={k:v for k,v in os.environ.items() if k not in ('CODEX_THREAD_ID','CODEX_SESSION_ID','CODEX_TOOL_CALL_ID','CODEX_CI','TMUX','TMUX_PANE')}
  started=done=wrapped=searched=False
  with (a/'effective_prompt').open() as src,sp.Popen(command(seconds,thread,a/'response.txt',route),stdin=src,stdout=sp.PIPE,text=True,cwd=home,env=env) as proc:
   for line in proc.stdout:
    print(line,end='',flush=True)
    e=json.loads(line);kind=e.get('type')
    if kind=='thread.started':
     ident=str(uuid.UUID(e['thread_id']))
     if started or thread and thread!=ident:raise RuntimeError('native thread mismatch')
     s.update(thread=ident,selection=route['selection'],project=key,pending=a.name);put(home/'session.json',s);save(home/'bound',now());started=True
    if kind in ('item.started','item.completed'):
     item=e['item'];typ=item['type']
     # Codex wraps web_search events in a generic exec/wait envelope.
     if typ=='web_search':searched=True
     elif typ=='tool_call' and item.get('tool') in ('exec','wait'):wrapped=True
     elif typ not in ('agent_message','reasoning','context_compaction','context_compacted'):
      raise RuntimeError('unexpected action in decision-only session')
    if kind=='turn.completed':done=True
   if wrapped and not searched:raise RuntimeError('unexpected tool call without search')
   if proc.wait() or not started or not done or not (a/'response.txt').read_text().strip():raise RuntimeError('incomplete native turn')
  s.update(turns=s.get('turns',0)+1,last=now(),pending=None,context_loaded=bool(s.get('context_loaded') or not warm))
  put(home/'session.json',s)
  put(a/'native-turn.json',dict(project=key,route=route,mode=mode,turn=s['turns'],at=s['last'],registration=warm))
if __name__=='__main__':turn(Path.cwd(),int(sys.argv[1]),sys.stdin.read())
