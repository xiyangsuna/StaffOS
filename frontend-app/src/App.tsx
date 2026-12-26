import { useCallback, useEffect, useRef, useState } from 'react'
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
const VERSIONS:[string,string,boolean][]=[['v0.1.0','客服闭环',true],['v0.2.0','销售与规则',true],['v0.3.0','七岗治理',true],['v0.4.0','优化与内核',true],['v0.5.0','数据地基',false],['v0.6.0','身份权限',false],['v0.7.0','工具注册表',false],['v0.8.0','内核深化一',false],['v0.9.0','内核深化二',false],['v0.10.0','前端 React 化（进行中）',false],['v0.11.0','真实数据',false],['v1.0.0','可雇佣发布',false]]
const SUBS:Record<string,string>={'总览':'雇佣全链路一屏看清：选岗、入职、派活、审批、绩效','岗位市场':'七个岗位可雇佣，可叠加技能包自由组合','入职配置':'授予边界与上岗考试，通过才能上岗','工作台':'派活后全程可见：意图、拆解、工具、反思、结论','绩效考核':'任务、成本与计费台账，口径可见','模块':'十五个路线图模块的接线状态与注册表','版本进度':'严格 SemVer 逐版推进，完整计划见仓库文档'}
const ICONS:Record<string,string>={'总览':'M3 12l9-8 9 8M5 10v10h5v-6h4v6h5V10','岗位市场':'M4 7h16M4 12h16M4 17h10','入职配置':'M12 3l7 3v5c0 5-3.5 8-7 10-3.5-2-7-5-7-10V6z','工作台':'M4 5h16v11H4zM2 20h20','绩效考核':'M5 20V10M12 20V4M19 20v-7','模块':'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z','版本进度':'M5 12h14M13 6l6 6-6 6'}
const FLOW:[string,string][]=[['岗位市场','选岗并组合技能包'],['入职配置','授予工具、数据与预算'],['上岗考试','金标集判分，≥90% 上岗'],['工作台','派活、审批、交付'],['绩效考核','考核、培训、升级']]
async function api<T>(path:string,init?:RequestInit):Promise<T>{const r=await fetch(path,{headers:{'Content-Type':'application/json'},...init});if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||'请求失败，请重试');return r.json()}
const pct=(n:number,d:number)=>d?Math.round(n/d*100):0
const KIND:Record<string,string>={intent:'理解意图',plan:'拆解任务',tool:'调用工具',reflect:'反思核对',conclusion:'得出结论',blocked:'越权拦截',context:'组装上下文',approval:'等待审批'}
const STATUS:Record<string,string>={awaiting_approval:'待审批',delivered:'已交付',rejected:'已驳回',active:'在岗',onboarding:'入职中'}
const MAIN_NAV=['总览','岗位市场','入职配置','工作台','绩效考核']
const SYS_NAV=['模块','版本进度']
function AnimatedNumber({value}:{value:number}){
 const[shown,setShown]=useState(0);const prev=useRef(0)
 useEffect(()=>{const from=prev.current;prev.current=value
  if(window.matchMedia('(prefers-reduced-motion: reduce)').matches||from===value){setShown(value);return}
  const t0=performance.now();let raf=0
  const tick=(t:number)=>{const k=Math.min(1,(t-t0)/500);setShown(Math.round(from+(value-from)*(1-Math.pow(1-k,3))));if(k<1)raf=requestAnimationFrame(tick)}
  raf=requestAnimationFrame(tick);return()=>cancelAnimationFrame(raf)},[value])
 return <>{shown}</>}
export default function App(){
 const[view,setView]=useState('总览');const[templates,setTemplates]=useState<Template[]>([]);const[employees,setEmployees]=useState<Employee[]>([])
 const[current,setCurrent]=useState<Employee|null>(null);const[msg,setMsg]=useState('');const[task,setTask]=useState<Task|null>(null)
 const[perf,setPerf]=useState<Record<string,unknown>|null>(null);const[billing,setBilling]=useState<{rows:{name:string;credits:number;tasks:number}[]}|null>(null)
 const[modules,setModules]=useState<ModuleInfo[]>([]);const[tools,setTools]=useState<ToolInfo[]>([]);const[plans,setPlans]=useState<Plan[]>([]);const[market,setMarket]=useState<MarketTemplate[]>([]);const[obs,setObs]=useState<{metrics:ObsMetrics;alerts:unknown[]}|null>(null);const[busy,setBusy]=useState(false);const[loading,setLoading]=useState(true);const[error,setError]=useState('');const[packs,setPacks]=useState<SkillPack[]>([]);const[selectedPacks,setSelectedPacks]=useState<string[]>([])
 const load=useCallback(async()=>{const[t,e,sp]=await Promise.all([api<{templates:Template[]}>('/api/job-templates'),api<{employees:Employee[]}>('/api/employees'),api<{skill_packs:SkillPack[]}>('/api/skill-packs')]);setTemplates(t.templates);setEmployees(e.employees);setPacks(sp.skill_packs);if(e.employees.length)setCurrent(p=>e.employees.find(x=>x.id===p?.id)||e.employees[e.employees.length-1])},[])
 useEffect(()=>{load().catch(e=>setError(e.message)).finally(()=>setLoading(false))},[load])
 async function act(fn:()=>Promise<void>){if(busy)return;setBusy(true);setError('');try{await fn()}catch(e){setError(e instanceof Error?e.message:'出错了')}finally{setBusy(false)}}
 const hire=(t:Template)=>act(async()=>{const emp=await api<Employee>('/api/employees',{method:'POST',body:JSON.stringify({template_id:t.id,name:NAMES[t.id]||'小员',skill_pack_ids:selectedPacks})});await load();setCurrent(emp);setView('入职配置')})
 const exam=()=>current&&act(async()=>{await api(`/api/employees/${current.id}/exam`,{method:'POST'});await load()})
 const send=()=>current&&msg.trim()&&act(async()=>{setTask(await api<Task>('/api/tasks',{method:'POST',body:JSON.stringify({employee_id:current.id,message:msg})}))})
 const decide=(d:string)=>task&&act(async()=>{const r=await api<{task:Task}>(`/api/approvals/${task.approval_id}/decide`,{method:'POST',body:JSON.stringify({decision:d,approval_version:task.approval_version})});setTask(r.task)})
 const showModules=()=>act(async()=>{const[m,t,pl,mk,ob]=await Promise.all([api<{modules:ModuleInfo[]}>('/api/modules'),api<{tools:ToolInfo[]}>('/api/ext/tools'),api<{plans:Plan[]}>('/api/ext/billing/plans'),api<{templates:MarketTemplate[]}>('/api/ext/templates/market'),api<{metrics:ObsMetrics;alerts:unknown[]}>('/api/ext/observability/metrics')]);setModules(m.modules);setTools(t.tools);setPlans(pl.plans);setMarket(mk.templates);setObs(ob)})
 const showPerf=()=>current&&act(async()=>{setPerf(await api(`/api/employees/${current.id}/performance`));setBilling(await api('/api/billing'))})
 const hireable=templates.filter(t=>t.hireable).length,active=employees.filter(e=>e.status==='active').length
 const rate=(k:string)=>{const v=perf?.[k];if(typeof v!=='string')return null;const[a,b]=v.split('/').map(Number);return isNaN(a)||isNaN(b)?null:{a,b,p:b?Math.round(a/b*100):0}}
 const completion=rate('completion_rate'),editRate=rate('human_edit_rate')
 const perfRows:([string,number,string])[]=perf?[
  ['任务总数',Number(perf.tasks_total||0),'件'],['已交付',Number(perf.delivered||0),'件'],
  ['越权拦截',Number(perf.grant_blocked||0),'次'],['已用成本',Number(perf.credits_used||0),'credits'],
  ['日预算',Number(perf.daily_budget||0),'credits']]:[]
 const billingMax=Math.max(1,...(billing?.rows.map(r=>r.credits)||[1]))
 return(<div className="layout"><aside>
  <div className="brand"><div className="brand-mark">S</div><div><h1>StaffOS</h1><p>像招人一样雇 AI 员工</p></div></div>
  <nav className="nav-group"><div className="nav-label">老板的一天</div>
  {MAIN_NAV.map(v=><button key={v} className={view===v?'nav on':'nav'} onClick={()=>{setView(v);if(v==='绩效考核')showPerf()}}>
   <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>{v}</button>)}
  <details className="nav-sys" open={SYS_NAV.includes(view)}><summary>系统（诊断）</summary>
  {SYS_NAV.map(v=><button key={v} className={view===v?'nav on':'nav'} onClick={()=>{setView(v);if(v==='模块')showModules()}}>
   <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>{v}</button>)}
  </details></nav>
  <div className="side-foot"><span className="dot"/>示例数据可整体替换<br/>动钱 / 外发永不授权<br/>越权调用下游零执行</div></aside>
 <main><div className="main-inner">
  <header><div><h2>{view}</h2><p className="sub">{SUBS[view]}</p></div>
  {current&&<span className="badge"><span className={current.status==='active'?'dot live':'dot'}/>{current.template_name} · {current.name} · {current.status==='active'?'在岗':'入职中'} · {current.version}</span>}</header>
  {error&&<div className="error" role="alert"><b>没成功：</b><span>{error}。检查后端服务后重试，数据未被改动。</span></div>}

  {view==='总览'&&<>
   <section className="ledger">
    <div className="kpi"><div className="label">可雇佣岗位</div><div className="value">{loading?<span className="skel" aria-label="加载中"/>:<AnimatedNumber value={hireable}/>}</div><div className="note">岗位模板 {templates.length} 个中可雇佣</div></div>
    <div className="kpi"><div className="label">已雇员工</div><div className="value">{loading?<span className="skel" aria-label="加载中"/>:<AnimatedNumber value={employees.length}/>}</div><div className="note">含入职中与在岗</div></div>
    <div className="kpi"><div className="label">在岗员工</div><div className="value">{loading?<span className="skel" aria-label="加载中"/>:<AnimatedNumber value={active}/>}</div><div className="note">已雇 {employees.length} 人中通过考试 {active} 人</div></div>
    <div className="kpi"><div className="label">当前版本</div><div className="value">v0.4.0</div><div className="note">SemVer，逐版文档见版本进度</div></div>
   </section>
   <section className="wide"><h3>雇佣全链路</h3>
    <p>每个员工有明确的工具、数据、预算与审批边界，可自由组合技能包，也可自定义员工。动钱与外发类工具永不授权，越权请求在网关拦截、下游零调用。</p>
    <div className="flow">{FLOW.map(([t,d],i)=><div className="step" key={t}><span className="no">0{i+1}</span><b>{t}</b><span>{d}</span></div>)}</div>
   </section>
   {employees.length>0&&<section className="wide"><div className="section-head"><h3>员工名册</h3><span className="hint">点击切换当前员工</span></div>
    <div className="row" style={{margin:0}}>{employees.map(e=><button key={e.id} className={e.id===current?.id?'chip on':'chip'} onClick={()=>setCurrent(e)}>{e.template_name} · {e.name} · {e.status==='active'?'在岗':'入职中'}</button>)}</div></section>}
  </>}

  {view==='岗位市场'&&<>
   <section className="wide"><div className="section-head"><h3>技能包组合</h3><span className="hint">可选多选，雇佣时一并授予</span></div>
    <div className="packs">{packs.map(pk=><label key={pk.id} className={selectedPacks.includes(pk.id)?'pack on':'pack'}>
     <input type="checkbox" checked={selectedPacks.includes(pk.id)} onChange={ev=>setSelectedPacks(prev=>ev.target.checked?[...prev,pk.id]:prev.filter(x=>x!==pk.id))}/>
     <span><b>{pk.name}</b><span className="ver">{pk.version}</span>
     <small>{pk.data_scope}｜审批下限 {pk.minimum_approval}<br/>工具 {pk.tools.join('、')}</small></span></label>)}</div>
    <p className="pack-meta">{selectedPacks.length?`已选 ${selectedPacks.length} 个技能包：雇佣后须通过合并考试（原岗与各技能包分组、总分均 ≥90%）才能上岗。`:'未选技能包时按单岗位雇佣，之后组合需重新考试。'}</p></section>
   <section className="grid">
    {templates.map(t=><div className="panel job" key={t.id}>
     <div className="job-head"><div className="avatar">{t.name.slice(0,1)}</div>
      <div><h3>{t.name}</h3><div className="role-note">{t.hireable?'可雇佣 · 考试上岗':'即将开放'}</div></div></div>
     <p>{t.desc}</p>
     <div className="tags">{t.tools.map(x=><span className="tag" key={x}>{x}</span>)}</div>
     <button className={t.hireable?'btn primary':'btn'} disabled={busy||!t.hireable} onClick={()=>hire(t)}>{t.hireable?`雇佣${NAMES[t.id]||''}`:'即将开放'}</button></div>)}
   </section>
   <section className="wide" style={{marginTop:16}}><h3>自由组合与自定义</h3>
    <p>员工 = 岗位模板 + 技能包 + 工具授予 + 数据范围 + 预算 + 审批。支持自定义岗位、技能、工具与考试；任何组合都不能授予动钱与外发工具。</p></section>
  </>}

  {view==='入职配置'&&<section className="wide">{!current
   ?<div className="empty"><b>还没有员工</b>先去岗位市场雇佣一位，再回来配置授予与考试。</div>
   :<>
    <div className="section-head"><h3>{current.name}（{current.template_name}）</h3>
     <span className={current.status==='active'?'pill ok':'pill warn'}><span className="dot"/>{current.status==='active'?'在岗':'入职中'}</span></div>
    <dl className="defs">
     <div className="def"><dt>授予工具</dt><dd>{current.grant.tools.join('、')||'无'}</dd></div>
     <div className="def"><dt>日预算</dt><dd>{current.grant.daily_budget} credits（含重试，超限拒绝并审计）</dd></div>
     <div className="def"><dt>审批模式</dt><dd>{current.grant.approval_mode}</dd></div>
     <div className="def"><dt>技能包</dt><dd>{current.skill_pack_ids?.length?current.skill_pack_ids.map(id=>packs.find(pk=>pk.id===id)?.name||id).join('、'):'无（单岗位）'}</dd></div>
     <div className="def"><dt>{current.skill_pack_ids?.length?'组合考试':'上岗考试'}</dt><dd>{current.exam
       ?<>{current.exam.correct}/{current.exam.total}（{pct(current.exam.correct,current.exam.total)}%，门槛 90%）{' '}
         <span className={current.exam.passed?'pill ok':'pill warn'}><span className="dot"/>{current.exam.passed?'通过':'未通过'}</span></>
       :'未考，通过前不能接活'}</dd></div>
    </dl>
    {current.exam?.components&&<div className="exam-grid">{current.exam.components.map(c=><div className="exam-card" key={c.template_id}>
      <div className="top"><b>{templates.find(t=>t.id===c.template_id)?.name||c.template_id}</b>
       <span className={c.passed?'pill ok':'pill warn'}><span className="dot"/>{c.passed?'达标':'未达 90%'}</span></div>
      <div className="score">{c.correct}<small> / {c.total} 题 · {Math.round(c.score*100)}%</small></div>
      <div className="bar"><i className={c.passed?'ok':'warn'} style={{width:`${Math.round(c.score*100)}%`}}/></div></div>)}</div>}
    <div className="row"><button className="btn primary" disabled={busy} onClick={exam}>{busy?'考试中…':'开始上岗考试'}</button>
     <span className="pack-meta">金标集判分，分数如实报告分子 / 分母</span></div>
    {employees.length>1&&<><div className="section-head" style={{marginTop:8}}><h3>切换员工</h3></div>
     <div className="row" style={{margin:0}}>{employees.map(e=><button key={e.id} className={e.id===current.id?'chip on':'chip'} onClick={()=>setCurrent(e)}>{e.template_name} · {e.name}</button>)}</div></>}
   </>}</section>}

  {view==='工作台'&&<section className="wide">
   {employees.length===0?<div className="empty"><b>还没有员工可派活</b>先去岗位市场雇佣并通过上岗考试。</div>:<>
   <div className="row" style={{marginTop:0}}>{employees.map(e=><button key={e.id} className={e.id===current?.id?'chip on':'chip'} onClick={()=>{setCurrent(e);setMsg(EXAMPLES[e.template_id]||'')}}>{e.template_name} · {e.name}</button>)}</div>
   <textarea value={msg} onChange={e=>setMsg(e.target.value)} placeholder="给员工派活，例如：退货政策是什么？" aria-label="任务内容"/>
   <div className="composer-foot"><span className="hint">执行全程可见；写操作与交付按审批模式等待你确认</span>
    <button className="btn primary" disabled={busy||!current||!msg.trim()} onClick={send}>{busy?'执行中…':'派活'}</button></div>
   {task&&<div className="task">
    <p className="draft-label">执行记录</p>
    <div className="timeline">{task.events.map((e,i)=><div className={e.kind==='blocked'?'event blocked':'event done'} style={{animationDelay:`${i*140}ms`}} key={i}><span className="kind">{KIND[e.kind]||e.kind}</span>{e.text}{e.kind==='blocked'&&<span className="pill warn">下游零调用</span>}</div>)}</div>
    <p className="draft-label">交付草稿</p>
    <div className="draft">{task.draft}</div>
    <div className="task-meta">
     <span className={task.confidence==='verified'?'pill ok':'pill warn'}><span className="dot"/>{task.confidence==='verified'?'verified 有依据':'partial 部分依据'}</span>
     {task.escalated&&<span className="pill warn"><span className="dot"/>已转人工</span>}
     <span>引用：</span>{task.citations.length?task.citations.map(c=><span className="cite" key={c.id}>{c.title}</span>):<span>无引用，不编造结论</span>}
    </div>
    {task.status==='awaiting_approval'
     ?<div className="approval"><div><b>等待你的审批</b><p>批准后才交付；驳回则不执行，审批绑定当前草稿版本。</p></div>
       <div className="actions"><button className="btn primary" disabled={busy} onClick={()=>decide('approve')}>批准交付</button>
       <button className="btn danger-ghost" disabled={busy} onClick={()=>decide('reject')}>驳回</button></div></div>
     :<div className="approval settled"><div><b aria-live="polite">状态：{STATUS[task.status]||task.status}</b><p>该任务已处理完毕，可继续派下一件活。</p></div></div>}
   </div>}</>}
  </section>}

  {view==='绩效考核'&&<>
   <section className="wide"><div className="section-head"><h3>{current?`${current.name}（${current.template_name}）绩效`:'绩效'}</h3>
    <button className="btn ghost sm" disabled={busy||!current} onClick={showPerf}>刷新绩效</button></div>
    {!current?<div className="empty"><b>还没有员工</b>雇佣并派活后，这里显示任务与成本绩效。</div>
    :perf?<>
      {completion&&<div className="perf-row"><span className="name">完成率</span>
        <div className="bar"><i className="ok" style={{width:`${completion.p}%`}}/></div>
        <span className="val">{completion.a}/{completion.b} · {completion.p}%</span></div>}
      {editRate&&<div className="perf-row"><span className="name">人工修改率</span>
        <div className="bar"><i className="warn" style={{width:`${editRate.p}%`}}/></div>
        <span className="val">{editRate.a}/{editRate.b} · {editRate.p}%</span></div>}
      {perfRows.map(([k,v,u])=><div className="perf-row" key={k}>
        <span className="name">{k}</span><span className="hint">{u}</span>
        <span className="val"><AnimatedNumber value={v}/></span></div>)}
      <p className="pack-meta">完成率=已交付/任务总数；人工修改率=人工改稿/已交付。不同单位不共用同一把尺。</p></>
    :<p className="pack-meta">暂无绩效数据，去工作台派一件活后再回来刷新。</p>}
   </section>
   {billing&&<section className="wide"><div className="section-head"><h3>计费台账</h3><span className="hint">credits 为成本单位，含重试</span></div>
    {billing.rows.length?billing.rows.map((r,i)=><div className="perf-row" key={i}>
      <span className="name">{r.name}</span>
      <div className="bar"><i className="ok" style={{width:`${Math.round(r.credits/billingMax*100)}%`}}/></div>
      <span className="val">{r.credits} credits · {r.tasks} 任务</span></div>)
    :<p className="pack-meta">暂无计费记录。</p>}</section>}
  </>}

  {view==='模块'&&<>
   <section className="ledger">
    <div className="kpi"><div className="label">路线图模块</div><div className="value">{modules.length}</div><div className="note">v0.5–v2.0 逐版计划</div></div>
    <div className="kpi"><div className="label">已接线</div><div className="value">{modules.filter(m=>m.wired).length}</div><div className="note">模块 {modules.length} 个中已接线 {modules.filter(m=>m.wired).length} 个</div></div>
    <div className="kpi"><div className="label">注册工具</div><div className="value">{tools.length}</div><div className="note">网关唯一入口校验</div></div>
    <div className="kpi"><div className="label">永不授权</div><div className="value">{tools.filter(t=>!t.grantable).length}</div><div className="note">动钱 / 外发类，任何组合不可授予</div></div>
   </section>
   <section className="wide"><div className="section-head"><h3>十五模块状态</h3>
    <button className="btn ghost sm" disabled={busy} onClick={showModules}>刷新</button></div>
    <div className="modgrid">{modules.map(m=><div className="mod" key={m.id}>
     <div className="top"><b>{m.name}</b><span className={m.wired?'pill ok':'pill warn'}><span className="dot"/>{m.wired?'已接线':'库级'}</span></div>
     <span>{m.version}</span></div>)}</div></section>
   <section className="wide"><div className="section-head"><h3>工具注册表</h3><span className="hint">/api/ext/tools</span></div>
    <div className="table-wrap"><table className="table"><thead><tr>
     <th>工具</th><th>说明</th><th className="r">成本</th><th>风险</th><th>读写分级</th><th>授权</th></tr></thead>
     <tbody>{tools.map(t=><tr key={t.name}>
      <td className="mono">{t.name}</td><td>{t.description}</td><td className="r">{t.cost}</td>
      <td>{t.risk_level}</td><td>{t.access_tier}{t.requires_approval?' · 需审批':''}</td>
      <td>{t.grantable?<span className="pill info">可授予</span>:<span className="pill warn"><span className="dot"/>永不授权</span>}</td></tr>)}</tbody></table></div></section>
   <section className="wide"><div className="section-head"><h3>可观测指标</h3><span className="hint">/api/ext/observability/metrics</span></div>
    {obs?<dl className="defs">
     <div className="def"><dt>任务</dt><dd>{obs.metrics.task_count} 件（成功 {obs.metrics.success_count} · 错误 {obs.metrics.error_count}）</dd></div>
     <div className="def"><dt>成功率</dt><dd>{obs.metrics.success_rate==null?'暂无样本，不编造':`${Math.round(obs.metrics.success_rate*100)}%（${obs.metrics.success_count}/${obs.metrics.task_count}）`}</dd></div>
     <div className="def"><dt>成本</dt><dd>{obs.metrics.total_cost_units} 成本单位</dd></div>
     <div className="def"><dt>延迟</dt><dd>p50 {obs.metrics.latency_ms.p50??'—'} ms · p95 {obs.metrics.latency_ms.p95??'—'} ms</dd></div>
     <div className="def"><dt>告警</dt><dd>{obs.alerts.length} 条</dd></div></dl>
    :<p className="pack-meta">加载中…</p>}</section>
   <section className="wide"><div className="section-head"><h3>模板市场</h3><span className="hint">/api/ext/templates/market</span></div>
    {market.length?<div className="modgrid">{market.map((t,i)=><div className="mod" key={String(t.id||i)}>
      <b>{String(t.name||t.title||t.id||'模板')}</b>
      <span>{String(t.category||'')} · 安装 {String(t.installs??0)} · 评分 {String(t.rating??'—')}</span></div>)}</div>
    :<div className="empty"><b>暂无已发布模板</b>自定义模板审核通过后在此展示。</div>}</section>
   <section className="wide"><div className="section-head"><h3>计费套餐</h3><span className="hint">示例可替换 · /api/ext/billing/plans</span></div>
    <div className="modgrid">{plans.map(pl=><div className="mod" key={pl.id}><b>{pl.name}</b>
     <span className="price">¥{pl.monthly_fee_cents/100}<small> / 月 · 含 {pl.included_credits} credits</small></span>
     <span>超额 {pl.overage_rate_cents} 分 / credit · 员工上限 {pl.employee_limit??'不限'}</span></div>)}</div></section>
  </>}

  {view==='版本进度'&&<section className="wide">
   {VERSIONS.map(([v,name,done])=><div className="ver-row" key={v}>
    <span className="v">{v}</span><span className="name">{name}</span>
    <span className={done?'pill ok':'pill neutral'}><span className="dot"/>{done?'已发布':'计划'}</span></div>)}
   <p className="pack-meta" style={{marginTop:14}}>完整 23 版计划见仓库 docs/versions/README.md；未完成项如实标注，不冒充已交付。</p>
  </section>}
 </div></main></div>)
}
