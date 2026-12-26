
import { useCallback, useEffect, useState } from 'react'
import './App.css'
type Template={id:string;name:string;desc:string;tools:string[];hireable:boolean}
type Employee={id:string;name:string;template_id:string;template_name:string;status:string;version:string;grant:{tools:string[];daily_budget:number;approval_mode:string};exam?:{correct:number;total:number;passed:boolean}}
type Task={id:string;draft:string;confidence:string;escalated:boolean;status:string;events:{kind:string;text:string}[];citations:{id:string;title:string}[];approval_version?:number;approval_id?:string}
const NAMES:Record<string,string>={customer_service:'小客',sales_assistant:'小销',data_analyst:'小数',content_assistant:'小内',operations_assistant:'小运',finance_assistant:'小财',admin_assistant:'小行'}
const EXAMPLES:Record<string,string>={customer_service:'退货政策是什么？',sales_assistant:'整理线索和跟进提醒',data_analyst:'查一下销售额',content_assistant:'给小商家做选题',operations_assistant:'写今日经营日报',finance_assistant:'查回款认领',admin_assistant:'年假几天'}
const VERSIONS=['v0.1.0 客服闭环 ✓','v0.2.0 销售与规则 ✓','v0.3.0 七岗治理 ✓','v0.4.0 优化与内核 ✓','v0.5.0 数据地基','v0.6.0 身份权限','v0.7.0 工具注册表','v0.8.0 内核深化一','v0.9.0 内核深化二','v0.10.0 前端React化（进行中）','v0.11.0 真实数据','v1.0.0 可雇佣发布']
async function api<T>(path:string,init?:RequestInit):Promise<T>{const r=await fetch(path,{headers:{'Content-Type':'application/json'},...init});if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||'请求失败，请重试');return r.json()}
export default function App(){
 const[view,setView]=useState('总览');const[templates,setTemplates]=useState<Template[]>([]);const[employees,setEmployees]=useState<Employee[]>([])
 const[current,setCurrent]=useState<Employee|null>(null);const[msg,setMsg]=useState('');const[task,setTask]=useState<Task|null>(null)
 const[perf,setPerf]=useState<Record<string,unknown>|null>(null);const[billing,setBilling]=useState<{rows:{name:string;credits:number;tasks:number}[]}|null>(null)
 const[busy,setBusy]=useState(false);const[error,setError]=useState('')
 const load=useCallback(async()=>{const[t,e]=await Promise.all([api<{templates:Template[]}>('/api/job-templates'),api<{employees:Employee[]}>('/api/employees')]);setTemplates(t.templates);setEmployees(e.employees);if(e.employees.length)setCurrent(p=>e.employees.find(x=>x.id===p?.id)||e.employees[e.employees.length-1])},[])
 useEffect(()=>{load().catch(e=>setError(e.message))},[load])
 async function act(fn:()=>Promise<void>){if(busy)return;setBusy(true);setError('');try{await fn()}catch(e){setError(e instanceof Error?e.message:'出错了')}finally{setBusy(false)}}
 const hire=(t:Template)=>act(async()=>{const emp=await api<Employee>('/api/employees',{method:'POST',body:JSON.stringify({template_id:t.id,name:NAMES[t.id]||'小员'})});await load();setCurrent(emp);setView('入职配置')})
 const exam=()=>current&&act(async()=>{await api(`/api/employees/${current.id}/exam`,{method:'POST'});await load()})
 const send=()=>current&&msg.trim()&&act(async()=>{setTask(await api<Task>('/api/tasks',{method:'POST',body:JSON.stringify({employee_id:current.id,message:msg})}))})
 const decide=(d:string)=>task&&act(async()=>{const r=await api<{task:Task}>(`/api/approvals/${task.approval_id}/decide`,{method:'POST',body:JSON.stringify({decision:d,approval_version:task.approval_version})});setTask(r.task)})
 const showPerf=()=>current&&act(async()=>{setPerf(await api(`/api/employees/${current.id}/performance`));setBilling(await api('/api/billing'))})
 return(<div className="layout"><aside><h1>StaffOS</h1><p>像招人一样雇 AI 员工</p>
 {['总览','岗位市场','入职配置','工作台','绩效考核','版本进度'].map(v=><button key={v} className={view===v?'nav on':'nav'} onClick={()=>{setView(v);if(v==='绩效考核')showPerf()}}>{v}</button>)}
 <div className="side-note">示例数据可整体替换<br/>动钱/外发永不授权</div></aside>
 <main><header><h2>{view}</h2>{current&&<span className="badge">{current.template_name} · {current.name} · {current.status==='active'?'在岗':'入职中'} {current.version}</span>}</header>
 {error&&<div className="error">{error}</div>}
 {view==='总览'&&<section className="grid">
  <div className="card"><b>{templates.filter(t=>t.hireable).length}</b><span>可雇佣岗位</span></div>
  <div className="card"><b>{employees.length}</b><span>已雇员工</span></div>
  <div className="card"><b>{employees.filter(e=>e.status==='active').length}</b><span>在岗员工</span></div>
  <div className="card"><b>v0.4.0</b><span>当前版本</span></div>
  <div className="wide"><h3>雇佣全链路</h3><p>岗位市场选岗 → 入职配置授予与考试 → 工作台派活审批 → 绩效考核 → 培训升级。每个员工有明确工具、数据、预算与审批边界，可自由组合技能包，也可自定义员工。</p></div></section>}
 {view==='岗位市场'&&<section className="grid">
  {templates.map(t=><div className="card job" key={t.id}><h3>{t.name}</h3><p>{t.desc}</p><div>{t.tools.map(x=><span className="tag" key={x}>{x}</span>)}</div>
  <button disabled={busy||!t.hireable} onClick={()=>hire(t)}>{t.hireable?'雇佣':'即将开放'}</button></div>)}
  <div className="wide"><h3>自由组合与自定义</h3><p>员工 = 岗位模板 + 技能包 + 工具授予 + 数据范围 + 预算 + 审批。支持自定义岗位、技能、工具与考试。</p></div></section>}
 {view==='入职配置'&&<section className="wide">{!current?<p>先去岗位市场雇佣一位员工。</p>:<>
  <h3>{current.name}（{current.template_name}）</h3>
  <p>授予工具：{current.grant.tools.join('、')}｜日预算 {current.grant.daily_budget} credits｜审批 {current.grant.approval_mode}</p>
  <p>上岗考试：{current.exam?`${current.exam.correct}/${current.exam.total} ${current.exam.passed?'通过':'未通过'}`:'未考'}</p>
  <button disabled={busy} onClick={exam}>开始上岗考试</button>
  <div className="row">{employees.map(e=><button key={e.id} className={e.id===current.id?'chip on':'chip'} onClick={()=>setCurrent(e)}>{e.template_name}·{e.name}</button>)}</div></>}</section>}
 {view==='工作台'&&<section className="wide">
  <div className="row">{employees.map(e=><button key={e.id} className={e.id===current?.id?'chip on':'chip'} onClick={()=>{setCurrent(e);setMsg(EXAMPLES[e.template_id]||'')}}>{e.template_name}·{e.name}</button>)}</div>
  <textarea value={msg} onChange={e=>setMsg(e.target.value)} placeholder="给员工派活，例如：退货政策是什么？"/>
  <button disabled={busy||!current} onClick={send}>{busy?'执行中…':'派活'}</button>
  {task&&<div className="task">{task.events.map((e,i)=><div className="event" key={i}><span>{e.kind}</span>{e.text}</div>)}
  <pre>{task.draft}</pre><p>置信：{task.confidence}{task.escalated?' · 已转人工':''}｜引用：{task.citations.map(c=>c.title).join('、')||'无'}</p>
  {task.status==='awaiting_approval'?<div className="row"><button disabled={busy} onClick={()=>decide('approve')}>批准交付</button><button disabled={busy} onClick={()=>decide('reject')}>驳回</button></div>:<p className="badge">状态：{task.status}</p>}</div>}
 </section>}
 {view==='绩效考核'&&<section className="wide"><button disabled={busy||!current} onClick={showPerf}>刷新绩效</button>
  {perf&&<pre>{JSON.stringify(perf,null,2)}</pre>}
  {billing&&<><h3>计费台账</h3>{billing.rows.map((r,i)=><p key={i}>{r.name}：{r.credits} credits · {r.tasks} 任务</p>)}</>}</section>}
 {view==='版本进度'&&<section className="wide">{VERSIONS.map(v=><div className="event" key={v}><span>{v.includes('✓')?'已发布':'计划'}</span>{v}</div>)}
  <p>完整 23 版计划见仓库 docs/versions/README.md。</p></section>}
 </main></div>)
}
