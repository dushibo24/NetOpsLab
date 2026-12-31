"""Export only visible text messages from the project's Codex conversation."""
import json, os, pathlib, collections, tempfile, uuid
root=pathlib.Path(__file__).resolve().parents[1]
private=root/'var/sessions'
sid=str(uuid.UUID((private/'thread_id').read_text().strip()))
sessions=pathlib.Path(os.getenv('CODEX_HOME',str(pathlib.Path.home()/'.codex')))/'sessions'
paths=list(sessions.rglob('rollout-*-'+sid+'.jsonl'))
if len(paths)!=1:raise RuntimeError('Expected one local Codex rollout for this project')
counts=collections.Counter()
with paths[0].open('rb') as src, tempfile.NamedTemporaryFile(dir=private,mode='w',encoding='utf-8',delete=False) as out:
 out.write('# NetOpsLab 选题讨论记录\n\n当前会话的可见文字快照。时间采用原始记录时区。\n')
 for line in src:
  if not line.endswith(b'\n'):break
  row=json.loads(line)
  if row.get('type')!='response_item':continue
  x=row['payload']
  if x.get('type')!='message':continue
  if x.get('role')=='user':who='用户'
  elif x.get('role')=='assistant' and x.get('phase') in ('final_answer','commentary'):
   who='Codex' if x['phase']=='final_answer' else 'Codex 进度'
  else:continue
  body='\n'.join(c['text'] for c in x['content'] if c.get('type') in ('input_text','output_text'))
  if not body.strip() or body.lstrip().startswith('<environment_context>'):continue
  counts[who]+=1
  out.write('\n## '+who+' · '+row['timestamp']+'\n\n'+body+'\n')
if not counts['用户'] or not counts['Codex']:raise RuntimeError('Missing user or assistant text')
os.replace(out.name,private/'conversation.md')
print(dict(counts))
