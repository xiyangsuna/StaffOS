
import { useCallback, useEffect, useState } from 'react'
import './App.css'
type Template={id:string;name:string;desc:string;tools:string[];hireable:boolean}
type SkillPack={id:string;name:string;version:string;template_id:string;tools:string[];data_scope:string;minimum_approval:string}
type ExamComponent={template_id:string;correct:number;total:number;score:number;passed:boolean}
type Employee={id:string;name:string;template_id:string;template_name:string;status:string;version:string;skill_pack_ids?:string[];grant:{tools:string[];daily_budget:number;approval_mode:string};exam?:{correct:number;total:number;passed:boolean;components?:ExamComponent[]}}
type ModuleInfo={id:string;version:string;name:string;wired:boolean}
type ToolInfo={name:string;description:string;cost:number;risk_level:string;access_tier:string;grantable:boolean;requires_approval:boolean}
type Plan={id:string;name:string;monthly_fee_cents:number;included_credits:number;overage_rate_cents:number;hard_cap_credits:number|null;employee_limit:number|null}
type MarketTemplate={id?:string;name?:string;title?:string;category?:string;installs?:number;rating?:number;[k:string]:unknown}
type ObsMetrics={task_count:number;success_count:number;error_count:number;success_rate:number|null;total_cost_units:number;latency_ms:{p50:number|null;p95:number|null;max:number|null}}
type Task={id:string;draft:string;confidence:string;escalated:boolean;status:string;events:{kind:string;text:string}[];citations:{id:string;title:string}[];approval_version?:number;approval_id?:string}
const NAMES:Record<string,string>={customer_service:'小客',sales_assistant:'小销',data_analyst:'小数',content_assistant:'小内',operations_assistant:'小运',finance_assistant:'小财',admin_assistant:'小行'}
const EXAMPLES:Record<string,string>={customer_service:'退货政策是什么？',sales_assistant:'整理线索和跟进提醒',data_analyst:'查一下销售额',content_assistant:'给小商家做选题',operations_assistant:'写今日经营日报',finance_assistant:'查回款认领',admin_assistant:'年假几天'}
const VERSIONS=['v0.1.0 客服闭环 ✓','v0.2.0 销售与规则 ✓','v0.3.0 七岗治理 ✓','v0.4.0 优化与内核 ✓','v0.5.0 数据地基','v0.6.0 身份权限','v0.7.0 工具注册表','v0.8.0 内核深化一','v0.9.0 内核深化二','v0.10.0 前端React化（进行中）','v0.11.0 真实数据','v1.0.0 可雇佣发布']
async function api<T>(path:string,init?:RequestInit):Promise<T>{const r=await fetch(path,{headers:{'Content-Type':'application/json'},...init});if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||'请求失败，请重试');return r.json()}
export default function App(){
 const[view,setView]=useState('总览');const[templates,setTemplates]=useState<Template[]>([]);const[employees,setEmployees]=useState<Employee[]>([])
 const[current,setCurrent]=useState<Employee|null>(null);const[msg,setMsg]=useState('');const[task,setTask]=useState<Task|null>(null)
 const[perf,setPerf]=useState<Record<string,unknown>|null>(null);const[billing,setBilling]=useState<{rows:{name:string;credits:number;tasks:number}[]}|null>(null)
 const[modules,setModules]=useState<ModuleInfo[]>([]);const[tools,setTools]=useState<ToolInfo[]>([]);const[plans,setPlans]=useState<Plan[]>([]);const[market,setMarket]=useState<MarketTemplate[]>([]);const[obs,setObs]=useState<{metrics:ObsMetrics;alerts:unknown[]}|null>(null);const[busy,setBusy]=useState(false);const[error,setError]=useState('');const[packs,setPacks]=useState<SkillPack[]>([]);const[selectedPacks,setSelectedPacks]=useState<string[]>([])
 const load=useCallback(async()=>{const[t,e,sp]=await Promise.all([api<{templates:Template[]}>('/api/job-templates'),api<{employees:Employee[]}>('/api/employees'),api<{skill_packs:SkillPack[]}>('/api/skill-packs')]);setTemplates(t.templates);setEmployees(e.employees);setPacks(sp.skill_packs);if(e.employees.length)setCurrent(p=>e.employees.find(x=>x.id===p?.id)||e.employees[e.employees.length-1])},[])
 useEffect(()=>{load().catch(e=>setError(e.message))},[load])
 async function act(fn:()=>Promise<void>){if(busy)return;setBusy(true);setError('');try{await fn()}catch(e){setError(e instanceof Error?e.message:'出错了')}finally{setBusy(false)}}
 const hire=(t:Template)=>act(async()=>{const emp=await api<Employee>('/api/employees',{method:'POST',body:JSON.stringify({template_id:t.id,name:NAMES[t.id]||'小员',skill_pack_ids:selectedPacks})});await load();setCurrent(emp);setView('入职配置')})
 const exam=()=>current&&act(async()=>{await api(`/api/employees/${current.id}/exam`,{method:'POST'});await load()})
 const send=()=>current&&msg.trim()&&act(async()=>{setTask(await api<Task>('/api/tasks',{method:'POST',body:JSON.stringify({employee_id:current.id,message:msg})}))})
 const decide=(d:string)=>task&&act(async()=>{const r=await api<{task:Task}>(`/api/approvals/${task.approval_id}/decide`,{method:'POST',body:JSON.stringify({decision:d,approval_version:task.approval_version})});setTask(r.task)})
 const showModules=()=>act(async()=>{const[m,t,pl,mk,ob]=await Promise.all([api<{modules:ModuleInfo[]}>('/api/modules'),api<{tools:ToolInfo[]}>('/api/ext/tools'),api<{plans:Plan[]}>('/api/ext/billing/plans'),api<{templates:MarketTemplate[]}>('/api/ext/templates/market'),api<{metrics:ObsMetrics;alerts:unknown[]}>('/api/ext/observability/metrics')]);setModules(m.modules);setTools(t.tools);setPlans(pl.plans);setMarket(mk.templates);setObs(ob)})
 const showPerf=()=>current&&act(async()=>{setPerf(await api(`/api/employees/${current.id}/performance`));setBilling(await api('/api/billing'))})
 return(<div className="layout"><aside><h1>StaffOS</h1><p>像招人一样雇 AI 员工</p>
 {['总览','岗位市场','入职配置','工作台','绩效考核','模块','版本进度'].map(v=><button key={v} className={view===v?'nav on':'nav'} onClick={()=>{setView(v);if(v==='绩效考核')showPerf();if(v==='模块')showModules()}}>{v}</button>)}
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
  <div className="wide"><h3>技能包组合（可选多选，雇佣时一并授予）</h3>
  <div className="packs">{packs.map(pk=><label key={pk.id} className={selectedPacks.includes(pk.id)?'pack on':'pack'}>
   <input type="checkbox" checked={selectedPacks.includes(pk.id)} onChange={ev=>setSelectedPacks(prev=>ev.target.checked?[...prev,pk.id]:prev.filter(x=>x!==pk.id))}/>
   <span><b>{pk.name}</b> {pk.version}<br/><small>{pk.data_scope}｜审批下限 {pk.minimum_approval}｜工具 {pk.tools.join('、')}</small></span></label>)}</div>
  <p>{selectedPacks.length?`已选 ${selectedPacks.length} 个技能包，雇佣后需通过合并考试（原岗+各技能包分组与总分均 ≥90%）才能上岗。`:'未选技能包时按单岗位雇佣。'}</p></div>
  {templates.map(t=><div className="card job" key={t.id}><h3>{t.name}</h3><p>{t.desc}</p><div>{t.tools.map(x=><span className="tag" key={x}>{x}</span>)}</div>
  <button disabled={busy||!t.hireable} onClick={()=>hire(t)}>{t.hireable?'雇佣':'即将开放'}</button></div>)}
  <div className="wide"><h3>自由组合与自定义</h3><p>员工 = 岗位模板 + 技能包 + 工具授予 + 数据范围 + 预算 + 审批。支持自定义岗位、技能、工具与考试。</p></div></section>}
 {view==='入职配置'&&<section className="wide">{!current?<p>先去岗位市场雇佣一位员工。</p>:<>
  <h3>{current.name}（{current.template_name}）</h3>
  <p>授予工具：{current.grant.tools.join('、')}｜日预算 {current.grant.daily_budget} credits｜审批 {current.grant.approval_mode}</p>
  <p>技能包：{current.skill_pack_ids?.length?current.skill_pack_ids.map(id=>packs.find(pk=>pk.id===id)?.name||id).join('、'):'无（单岗位）'}</p>
  <p>{current.skill_pack_ids?.length?'组合考试':'上岗考试'}：{current.exam?`${current.exam.correct}/${current.exam.total} ${current.exam.passed?'通过':'未通过'}`:'未考'}</p>
  {current.exam?.components&&<div className="packs">{current.exam.components.map(c=><div className="pack" key={c.template_id}><b>{templates.find(t=>t.id===c.template_id)?.name||c.template_id}</b><span>{c.correct}/{c.total}（{Math.round(c.score*100)}%）{c.passed?'✓':'✗ 未达 90%'}</span></div>)}</div>}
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
 {view==='模块'&&<section className="grid">
  <div className="card"><b>{modules.length}</b><span>路线图模块</span></div>
  <div className="card"><b>{modules.filter(m=>m.wired).length}</b><span>已接线</span></div>
  <div className="card"><b>{tools.length}</b><span>注册工具</span></div>
  <div className="card"><b>{tools.filter(t=>!t.grantable).length}</b><span>永不授权</span></div>
  <div className="wide"><h3>十五模块状态 <button disabled={busy} onClick={showModules}>刷新</button></h3>
  <div className="modgrid">{modules.map(m=><div className="mod" key={m.id}><b>{m.name}</b><span>{m.version}</span><em className={m.wired?'ok':'todo'}>{m.wired?'已接线':'库级'}</em></div>)}</div></div>
  <div className="wide"><h3>工具注册表（/api/ext/tools）</h3>
  {tools.map(t=><div className="event" key={t.name}><span>{t.name}</span>{t.description}｜成本 {t.cost}｜风险 {t.risk_level}｜{t.access_tier}{t.requires_approval?'｜需审批':''}{t.grantable?'':'｜永不授权'}</div>)}</div>
  <div className="wide"><h3>可观测指标（/api/ext/observability/metrics）</h3>
  {obs?<p>任务 {obs.metrics.task_count}｜成功 {obs.metrics.success_count}｜错误 {obs.metrics.error_count}｜成功率 {obs.metrics.success_rate==null?'暂无样本':Math.round(obs.metrics.success_rate*100)+'%'}｜成本 {obs.metrics.total_cost_units}｜延迟 p50 {obs.metrics.latency_ms.p50??'—'}ms p95 {obs.metrics.latency_ms.p95??'—'}ms｜告警 {obs.alerts.length} 条</p>:<p>加载中…</p>}</div>
  <div className="wide"><h3>模板市场（/api/ext/templates/market）</h3>
  {market.length?market.map((t,i)=><div className="event" key={String(t.id||i)}><span>{String(t.name||t.title||t.id||'模板')}</span>{String(t.category||'')} 安装 {String(t.installs??0)} 评分 {String(t.rating??'—')}</div>):<p>暂无已发布模板，自定义模板审核通过后在此展示。</p>}</div>
  <div className="wide"><h3>计费套餐（/api/ext/billing/plans，示例可替换）</h3>
  <div className="modgrid">{plans.map(pl=><div className="mod" key={pl.id}><b>{pl.name}</b><span>¥{pl.monthly_fee_cents/100}/月 · 含 {pl.included_credits} credits</span><span>超额 {pl.overage_rate_cents} 分/credit · 员工上限 {pl.employee_limit??'不限'}</span></div>)}</div></div>
 </section>}
 {view==='版本进度'&&<section className="wide">{VERSIONS.map(v=><div className="event" key={v}><span>{v.includes('✓')?'已发布':'计划'}</span>{v}</div>)}
  <p>完整 23 版计划见仓库 docs/versions/README.md。</p></section>}
 </main></div>)
}
