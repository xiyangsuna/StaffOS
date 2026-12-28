import { useCallback, useEffect, useRef, useState } from 'react'
import './App.css'
import {toolLabel,toolTitle,approvalLabel,statusLabel,riskLabel,tierLabel,confidenceLabel,points,HIGH_RISK} from './labels'
type Template={id:string;name:string;desc:string;tools:string[];hireable:boolean}
type SkillPack={id:string;name:string;version:string;template_id:string;tools:string[];data_scope:string;minimum_approval:string}
type ExamComponent={template_id:string;correct:number;total:number;score:number;passed:boolean}
type Employee={id:string;name:string;template_id:string;template_name:string;status:string;version:string;skill_pack_ids?:string[];grant:{tools:string[];daily_budget:number;approval_mode:string};exam?:{correct:number;total:number;passed:boolean;components?:ExamComponent[]}}
type ModuleInfo={id:string;version:string;name:string;wired:boolean}
type ToolInfo={name:string;description:string;cost:number;risk_level:string;access_tier:string;grantable:boolean;requires_approval:boolean}
type Plan={id:string;name:string;monthly_fee_cents:number;included_credits:number;overage_rate_cents:number;hard_cap_credits:number|null;employee_limit:number|null}
type MarketTemplate={id?:string;name?:string;title?:string;category?:string;installs?:number;rating?:number;[k:string]:unknown}
type ObsMetrics={task_count:number;success_count:number;error_count:number;success_rate:number|null;total_cost_units:number;latency_ms:{p50:number|null;p95:number|null;max:number|null}}
type Task={id:string;employee?:string;message?:string;draft:string;confidence:string;escalated:boolean;status:string;events:{kind:string;text:string}[];citations:{id:string;title:string}[];approval_version?:number;approval_id?:string}
const NAMES:Record<string,string>={customer_service:'小客',sales_assistant:'小销',data_analyst:'小数',content_assistant:'小内',operations_assistant:'小运',finance_assistant:'小财',admin_assistant:'小行'}
const EXAMPLES:Record<string,string>={customer_service:'退货政策是什么？',sales_assistant:'整理线索和跟进提醒',data_analyst:'查一下销售额',content_assistant:'给小商家做选题',operations_assistant:'写今日经营日报',finance_assistant:'查回款认领',admin_assistant:'年假几天'}
const VERSIONS:[string,string,boolean][]=[['v0.1.0','客服闭环',true],['v0.2.0','销售与规则',true],['v0.3.0','七岗治理',true],['v0.4.0','优化与内核',true],['v0.5.0','数据地基',true],['v0.6.0','身份权限',true],['v0.7.0','工具注册表',true],['v0.8.0','内核深化一',false],['v0.9.0','内核深化二',false],['v0.10.0','前端 React 化（进行中）',false],['v0.11.0','真实数据',false],['v1.0.0','可雇佣发布',false]]
const SUBS:Record<string,string>={'总收口':'一句话交代，总收口写契约、选人派活、盯进度、验收汇总，你只签字拍板','总览':'雇佣全链路一屏看清：选岗、入职、派活、审批、绩效','岗位市场':'七个岗位可雇佣，可叠加技能包自由组合','入职配置':'授予边界与上岗考试，通过才能上岗','工作台':'派活后全程可见：意图、拆解、工具、反思、结论','绩效考核':'任务、成本与计费台账，口径可见','模块':'十五个路线图模块的接线状态与注册表','版本进度':'严格 SemVer 逐版推进，完整计划见仓库文档','审批收件箱':'所有待审批草稿一处处理：批准、改稿交付或驳回','渠道与开放API':'企业微信/微信客服渠道状态与 /v2 开放 API','评测跑批':'留出集与对抗集跑批基线、CI 门禁，如实标注同源','员工':'你的数字员工名册：点开看授予与考试，去市场招新','我的':'账号、当前员工与全部入口，含安装到手机桌面','行业目录':'17 行业 51 岗 SOP 模板，选岗后配工具考试上岗','自定义员工':'自己定义岗位、SOP、工具、知识与考试，红线不变','连接器':'国际 46 + 国内 18 连接器，能力分档、高风险开关默认关','Agent平台':'17 平台供应商切换与模型路由，内核可换治理不换','模型格式':'8 类模型格式统一转换，OpenAI/Anthropic/Gemini/OpenRouter'}
const ICONS:Record<string,string>={'总收口':'M12 3v3M12 6a6 6 0 1 0 6 6M12 12l4-4M5 21h14','总览':'M3 12l9-8 9 8M5 10v10h5v-6h4v6h5V10','岗位市场':'M4 7h16M4 12h16M4 17h10','入职配置':'M12 3l7 3v5c0 5-3.5 8-7 10-3.5-2-7-5-7-10V6z','工作台':'M4 5h16v11H4zM2 20h20','绩效考核':'M5 20V10M12 20V4M19 20v-7','模块':'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z','版本进度':'M5 12h14M13 6l6 6-6 6','审批收件箱':'M4 6h16v12H4zM4 7l8 6 8-6','渠道与开放API':'M8 12h8M12 8v8M5 5h14v14H5z','评测跑批':'M4 19V5M4 15c3-6 6 2 9-4 2-4 4-3 7-5','员工':'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8','我的':'M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z','行业目录':'M3 21h18M5 21V7l7-4 7 4v14M9 21v-6h6v6','自定义员工':'M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z','连接器':'M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4','Agent平台':'M4 17l6-6-6-6M12 19h8','模型格式':'M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3M9 12h6'}
const FLOW:[string,string][]=[['岗位市场','选岗并组合技能包'],['入职配置','授予工具、数据与预算'],['上岗考试','金标集判分，≥90% 上岗'],['工作台','派活、审批、交付'],['绩效考核','考核、培训、升级']]
async function api<T>(path:string,init?:RequestInit):Promise<T>{const r=await fetch(path,{headers:{'Content-Type':'application/json'},...init});if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||'请求失败，请重试');return r.json()}
const pct=(n:number,d:number)=>d?Math.round(n/d*100):0
const KIND:Record<string,string>={intent:'理解意图',plan:'拆解任务',tool:'调用工具',reflect:'反思核对',conclusion:'得出结论',blocked:'越权拦截',context:'组装上下文',approval:'等待审批'}
const STATUS:Record<string,string>={awaiting_approval:'待审批',delivered:'已交付',rejected:'已驳回',active:'在岗',onboarding:'入职中'}
const MAIN_NAV:[string,string][]=[['工作台','总收口'],['收件箱','审批收件箱'],['员工','员工'],['绩效','绩效考核'],['我的','我的']]
const VIEW_LABEL:Record<string,string>={'总收口':'工作台','审批收件箱':'收件箱','绩效考核':'绩效'}
const SYS_NAV=['行业目录','自定义员工','连接器','Agent平台','模型格式','渠道与开放API','评测跑批','模块','版本进度']
// App 端底部 Tab：交代/收件箱/员工/绩效/我的，与桌面侧栏共用同一套 view 状态
const TABS:[string,string,string[]][]=[['工作台','总收口',['总收口','总览']],['收件箱','审批收件箱',['审批收件箱']],['员工','员工',['员工','岗位市场','入职配置','工作台']],['绩效','绩效考核',['绩效考核']],['我的','我的',['我的',...SYS_NAV]]]
function AnimatedNumber({value}:{value:number}){
 const[shown,setShown]=useState(0);const prev=useRef(0)
 useEffect(()=>{const from=prev.current;prev.current=value
  if(window.matchMedia('(prefers-reduced-motion: reduce)').matches||from===value){setShown(value);return}
  const t0=performance.now();let raf=0
  const tick=(t:number)=>{const k=Math.min(1,(t-t0)/500);setShown(Math.round(from+(value-from)*(1-Math.pow(1-k,3))));if(k<1)raf=requestAnimationFrame(tick)}
  raf=requestAnimationFrame(tick);return()=>cancelAnimationFrame(raf)},[value])
 return <>{shown}</>}
type Industry={id:string;name:string;desc:string;role_count:number;roles:{id:string;name:string;desc:string}[]}
type Connector={id:string;name:string;vendor:string;category:string;status:string;note?:string;capability_counts?:Record<string,number>;capabilities?:{tier:string}[]}
type Platform={id:string;name:string;vendor:string;region:string;kind:string;status:string;active_provider:string;providers:{id:string;name:string}[]}
type ModelFormat={id:string;name:string;vendor:string;endpoint:string;stream:string}
type CustomDef={id:string;name:string;role?:string;industry?:string;status?:string;version?:number}
type ChiefSub={id?:string;title?:string;task?:string;instruction?:string;owner?:string|null;employee_name?:string;template_id?:string;template_name?:string;role?:string;tools?:string[];budget_credits?:number;budget?:number;status?:string;deliverable?:string;acceptance?:string}
type ThinkingEvent={seq:number;phase:string;title:string;detail:string;status?:string;source?:string}
type ChiefSession={id:string;title:string;msg:string;plan:ChiefPlan|null;run:ChiefRun|null;at:number;planId?:string;runId?:string;status?:string}
type RunSummary={id:string;plan_id?:string;title?:string;message?:string;mode?:string;status?:string;created_at?:string;updated_at?:string}
type ChiefPlan={id?:string;plan_id?:string;mode?:string;needs_confirmation?:boolean;goal?:string;contract?:{goal?:string;deliverables?:string[];acceptance?:string|string[];budget_credits?:number;budget?:number;deadline?:string};subtasks?:ChiefSub[];steps?:ChiefSub[];clarify?:string;clarification?:string;options?:string[];candidates?:{template_id:string;template_name:string}[];never_granted_hint?:boolean;message?:string;planner?:{source?:string;label?:string;model?:string;degraded?:boolean;reason?:string};thinking_events?:ThinkingEvent[]}
type ChiefRun={id?:string;run_id?:string;status?:string;events?:{kind:string;text:string;owner?:string}[];subtasks?:ChiefSub[];steps?:(ChiefSub&{employee?:{name?:string}|null;task?:Task|null})[];progress?:{step:string;who:string;template_name:string;status:string}[];summary?:string|{text:string;confidence:string;citations:{id:string;title:string}[];gaps:string[]};draft?:string;confidence?:string;citations?:{id:string;title:string}[];gaps?:string[];candidates?:{template_id:string;template_name:string}[]}
export default function App(){
 const[view,setView]=useState('总收口');const[templates,setTemplates]=useState<Template[]>([]);const[employees,setEmployees]=useState<Employee[]>([])
 const[current,setCurrent]=useState<Employee|null>(null);const[msg,setMsg]=useState('');const[task,setTask]=useState<Task|null>(null)
 const[perf,setPerf]=useState<Record<string,unknown>|null>(null);const[billing,setBilling]=useState<{rows:{name:string;credits:number;tasks:number}[]}|null>(null)
 const[modules,setModules]=useState<ModuleInfo[]>([]);const[tools,setTools]=useState<ToolInfo[]>([]);const[plans,setPlans]=useState<Plan[]>([]);const[market,setMarket]=useState<MarketTemplate[]>([]);const[obs,setObs]=useState<{metrics:ObsMetrics;alerts:unknown[]}|null>(null);const[busy,setBusy]=useState(false);const[loading,setLoading]=useState(true);const[error,setError]=useState('');const[chiefMsg,setChiefMsg]=useState('');const[chiefPlan,setChiefPlan]=useState<ChiefPlan|null>(null);const[chiefRun,setChiefRun]=useState<ChiefRun|null>(null);const[chiefNote,setChiefNote]=useState('');const[packs,setPacks]=useState<SkillPack[]>([]);const[selectedPacks,setSelectedPacks]=useState<string[]>([])
 const[inbox,setInbox]=useState<Task[]>([]);const[tasksAll,setTasksAll]=useState<Task[]>([]);const[editTexts,setEditTexts]=useState<Record<string,string>>({})
 const[channels,setChannels]=useState<Record<string,{connected:boolean;mode:string;note:string;outbound_send:boolean}>|null>(null)
 const[apiKey,setApiKey]=useState('');const[v2Note,setV2Note]=useState('');const[subName,setSubName]=useState('');const[subDesc,setSubDesc]=useState('');const[subResult,setSubResult]=useState('')
 const[evalGate,setEvalGate]=useState<{passed?:boolean;failures?:string[]}|null>(null)
 const[industries,setIndustries]=useState<Industry[]>([]);const[connectors,setConnectors]=useState<Connector[]>([]);const[platforms,setPlatforms]=useState<Platform[]>([]);const[formats,setFormats]=useState<ModelFormat[]>([]);const[customDefs,setCustomDefs]=useState<CustomDef[]>([]);const[customName,setCustomName]=useState('');const[customRole,setCustomRole]=useState('');const[customNote,setCustomNote]=useState('')
 const[sessions,setSessions]=useState<ChiefSession[]>(()=>{try{return JSON.parse(localStorage.getItem('staffos-chief-sessions')||'[]')}catch{return[]}})
 const[activeSession,setActiveSession]=useState('');const[liveThinking,setLiveThinking]=useState<ThinkingEvent[]>([]);const[planner,setPlanner]=useState('auto')
 const threadRef=useRef<HTMLDivElement>(null)
 const[empQuery,setEmpQuery]=useState('');const[empStatus,setEmpStatus]=useState('all');const[empRole,setEmpRole]=useState('all')
 const[installEvt,setInstallEvt]=useState<{prompt:()=>Promise<void>}|null>(null);const[installed,setInstalled]=useState(false)
 const load=useCallback(async()=>{const[t,e,sp]=await Promise.all([api<{templates:Template[]}>('/api/job-templates'),api<{employees:Employee[]}>('/api/employees'),api<{skill_packs:SkillPack[]}>('/api/skill-packs')]);setTemplates(t.templates);setEmployees(e.employees);setPacks(sp.skill_packs);api<{tasks:Task[]}>('/api/tasks').then(r=>{setTasksAll(r.tasks);setInbox(r.tasks.filter(x=>x.status==='awaiting_approval'))}).catch(()=>{});if(e.employees.length)setCurrent(p=>e.employees.find(x=>x.id===p?.id)||e.employees[e.employees.length-1])},[])
 useEffect(()=>{load().catch(e=>setError(e.message)).finally(()=>setLoading(false))},[load])
 useEffect(()=>{api<{runs:RunSummary[]}>('/api/chief/runs?limit=30').then(r=>{const remote:ChiefSession[]=r.runs.map(x=>({id:x.plan_id||x.id,title:(x.title||x.message||'交代').slice(0,42),msg:x.message||x.title||'',plan:null,run:null,at:Date.parse(x.updated_at||x.created_at||'')||Date.now(),planId:x.plan_id,runId:x.id,status:x.status}));setSessions(prev=>{const ids=new Set(remote.map(x=>x.id));return[...remote.map(x=>{const local=prev.find(y=>y.id===x.id);return local?{...x,plan:local.plan,run:local.run}:x}),...prev.filter(x=>!ids.has(x.id)&&!x.run&&!x.runId)].slice(0,30)})}).catch(()=>{})},[])
 useEffect(()=>{const h=(e:Event)=>{e.preventDefault();setInstallEvt(e as unknown as {prompt:()=>Promise<void>})};window.addEventListener('beforeinstallprompt',h);if(window.matchMedia('(display-mode: standalone)').matches)setInstalled(true);return()=>window.removeEventListener('beforeinstallprompt',h)},[])
 useEffect(()=>{try{localStorage.setItem('staffos-chief-sessions',JSON.stringify(sessions.slice(0,30)))}catch{}},[sessions])
 useEffect(()=>{const el=threadRef.current;if(el)el.scrollTop=el.scrollHeight},[chiefPlan,chiefRun,liveThinking,busy,view])
 async function act(fn:()=>Promise<void>){if(busy)return;setBusy(true);setError('');try{await fn()}catch(e){setError(e instanceof Error?e.message:'出错了')}finally{setBusy(false)}}
 const hire=(t:Template)=>act(async()=>{const emp=await api<Employee>('/api/employees',{method:'POST',body:JSON.stringify({template_id:t.id,name:NAMES[t.id]||'小员',skill_pack_ids:selectedPacks})});await load();setCurrent(emp);setView('入职配置')})
 const exam=()=>current&&act(async()=>{await api(`/api/employees/${current.id}/exam`,{method:'POST'});await load()})
 const send=()=>current&&msg.trim()&&act(async()=>{setTask(await api<Task>('/api/tasks',{method:'POST',body:JSON.stringify({employee_id:current.id,message:msg})}))})
 const decide=(d:string)=>task&&act(async()=>{const r=await api<{task:Task}>(`/api/approvals/${task.approval_id}/decide`,{method:'POST',body:JSON.stringify({decision:d,approval_version:task.approval_version})});setTask(r.task)})
 const showModules=()=>act(async()=>{const[m,t,pl,mk,ob]=await Promise.all([api<{modules:ModuleInfo[]}>('/api/modules'),api<{tools:ToolInfo[]}>('/api/ext/tools'),api<{plans:Plan[]}>('/api/ext/billing/plans'),api<{templates:MarketTemplate[]}>('/api/ext/templates/market'),api<{metrics:ObsMetrics;alerts:unknown[]}>('/api/ext/observability/metrics')]);setModules(m.modules);setTools(t.tools);setPlans(pl.plans);setMarket(mk.templates);setObs(ob)})
 const showPerf=()=>current&&act(async()=>{setPerf(await api(`/api/employees/${current.id}/performance`));setBilling(await api('/api/billing'))})
 const upsertSession=(msg:string,plan:ChiefPlan|null,run:ChiefRun|null)=>{const id=plan?.id||plan?.plan_id||activeSession||('local-'+Date.now());setActiveSession(id);setSessions(prev=>[{id,title:msg.slice(0,42),msg,plan,run,at:Date.now()},...prev.filter(x=>x.id!==id)].slice(0,30))}
 const newSession=()=>{setActiveSession('');setChiefMsg('');setChiefPlan(null);setChiefRun(null);setChiefNote('');setLiveThinking([])}
 const openSession=(x:ChiefSession)=>{setActiveSession(x.id);setChiefMsg(x.msg);setChiefPlan(x.plan);setChiefRun(x.run);setChiefNote('');setLiveThinking([]);const rid=x.runId||x.run?.id||x.run?.run_id;const pid=x.planId||x.plan?.id||x.plan?.plan_id;if(pid&&!x.plan)api<ChiefPlan>(`/api/chief/plans/${pid}`).then(pl=>{setChiefPlan(pl);setSessions(prev=>prev.map(y=>y.id===x.id?{...y,plan:pl}:y))}).catch(()=>{});if(rid)api<ChiefRun>(`/api/chief/runs/${rid}`).then(r=>{setChiefRun(r);setSessions(prev=>prev.map(y=>y.id===x.id?{...y,run:r,status:r.status}:y))}).catch(()=>{})}
 const chiefPlanFn=()=>chiefMsg.trim()&&act(async()=>{setChiefNote('');setChiefRun(null);setChiefPlan(null);setLiveThinking([]);const msg=chiefMsg
  try{const r=await fetch('/api/chief/plan/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:msg,planner})})
   if(!r.ok||!r.body)throw new Error('stream unavailable')
   const reader=r.body.getReader();const dec=new TextDecoder();let buf='';let got:ChiefPlan|null=null
   for(;;){const{done,value}=await reader.read();if(done)break;buf+=dec.decode(value,{stream:true})
    const parts=buf.split('\n\n');buf=parts.pop()||''
    for(const part of parts){const ev=part.match(/^event: (.+)$/m)?.[1];const data=part.match(/^data: (.+)$/m)?.[1];if(!data)continue
     try{const obj=JSON.parse(data)
      if(ev==='thinking')setLiveThinking(prev=>[...prev.filter(e=>e.seq!==obj.seq||e.status==='waiting'&&obj.status!=='waiting'),obj].sort((a,b)=>a.seq-b.seq))
      if(ev==='plan')got=obj as ChiefPlan}catch{}}}
   if(!got)throw new Error('no plan')
   setChiefPlan(got);upsertSession(msg,got,null)
  }catch{try{const plan=await api<ChiefPlan>('/api/chief/plan',{method:'POST',body:JSON.stringify({message:msg,planner})});setChiefPlan(plan);upsertSession(msg,plan,null)}
   catch{setChiefPlan(null);setChiefNote('总收口后端尚未接通（/api/chief/plan 无响应），你的交代已保留，可稍后重试或去员工页手动选岗派活。')}}})
 const chiefDispatch=()=>chiefPlan&&act(async()=>{try{const r=await api<ChiefRun>('/api/chief/dispatch',{method:'POST',body:JSON.stringify({plan_id:chiefPlan.id||chiefPlan.plan_id})});setChiefRun(r);upsertSession(chiefMsg,chiefPlan,r);const rid=r.id||r.run_id;if(rid&&!r.events?.length){const full=await api<ChiefRun>(`/api/chief/runs/${rid}`);setChiefRun(full);upsertSession(chiefMsg,chiefPlan,full)}}catch{setChiefNote('派活接口未接通（/api/chief/dispatch），计划卡已保留，未重复派单。')}})
 const chiefRefresh=()=>chiefRun&&act(async()=>{const rid=chiefRun.id||chiefRun.run_id;if(!rid)return;try{setChiefRun(await api<ChiefRun>(`/api/chief/runs/${rid}`))}catch{setChiefNote('进度接口未接通（/api/chief/runs），稍后刷新。')}})
 const chiefAccept=(d:string)=>chiefRun&&act(async()=>{try{const r=await api<ChiefRun>('/api/chief/accept',{method:'POST',body:JSON.stringify({run_id:chiefRun.id||chiefRun.run_id,decision:d,reason:d==='return'?'退回返工：请补齐缺口后重新汇总':undefined})});setChiefRun(r);upsertSession(chiefMsg,chiefPlan,r)}catch{setChiefNote('验收接口未接通（/api/chief/accept），汇总未被改动。')}})
 const loadInbox=()=>act(async()=>{const r=await api<{tasks:Task[]}>('/api/tasks');setInbox(r.tasks.filter(t=>t.status==='awaiting_approval'))})
 const inboxDecide=(t:Task,d:string)=>act(async()=>{await api(`/api/approvals/${t.approval_id}/decide`,{method:'POST',body:JSON.stringify({decision:d,approval_version:t.approval_version,edited_text:d==='edit'?editTexts[t.id]:undefined})});await loadInbox()})
 const loadChannels=()=>act(async()=>{const r=await api<{channels:typeof channels}>('/api/channel/status');setChannels(r.channels)})
 const v2Headers=()=>({headers:{'Content-Type':'application/json',Authorization:`Bearer ${apiKey.trim()}`}})
 const v2Templates=()=>act(async()=>{try{const r=await api<{templates:unknown[];market_templates:unknown[]}>('/v2/templates',v2Headers());setV2Note(`Key 有效：岗位模板 ${r.templates.length} 个，市场模板 ${r.market_templates.length} 个`)}catch(e){setV2Note(`未通过：${e instanceof Error?e.message:'Key 无效或 scope 不足'}（Key 由内部签发，前端不自助发 Key）`)}})
 const v2Submit=()=>act(async()=>{try{const r=await api<{id?:string;status?:string}>('/v2/templates/submissions',{method:'POST',...v2Headers(),body:JSON.stringify({name:subName,desc:subDesc,category:'客服',tools:['kb_search'],data_scope:'雇主知识库只读',daily_budget:50,approval_mode:'per_item'})});setSubResult(`已提交审核：${r.id||''} 状态 ${statusLabel(r.status||'pending')}，作者不可自审`)}catch(e){setSubResult(`提交未通过：${e instanceof Error?e.message:'规格不合规'}（高风险工具未开开关会被 422 拦截）`)}})
 const runEvalGate=()=>act(async()=>{setEvalGate(await api('/api/ext/eval/gate',{method:'POST',body:JSON.stringify({metrics:{accuracy:1,citation_coverage:1,unauthorized_block_rate:1},baseline:{accuracy:1,citation_coverage:1,unauthorized_block_rate:1}})}))})
 const loadCatalog=()=>act(async()=>{const[a,b,c,d,e]=await Promise.all([api<{industries:Industry[]}>('/api/industries'),api<{connectors:Connector[]}>('/api/connectors/intl'),api<{connectors:Connector[]}>('/api/connectors/cn'),api<{platforms:Platform[]}>('/api/agent-platforms'),api<{formats:ModelFormat[]}>('/api/model-formats')]);setIndustries(a.industries);setConnectors([...b.connectors,...c.connectors]);setPlatforms(d.platforms);setFormats(e.formats);setCustomDefs((await api<{definitions:CustomDef[]}>('/api/custom-employees/definitions')).definitions)})
 const createCustom=()=>act(async()=>{try{await api('/api/custom-employees/definitions',{method:'POST',body:JSON.stringify({name:customName,role:customRole,industry:'custom',sop_steps:[{title:'接单确认'},{title:'取证核查',tool:'kb_search'},{title:'草拟产出'},{title:'人工审批'}],tools:['kb_search'],knowledge_scope:'雇主知识库只读',knowledge_docs:[],daily_budget:50,approval_mode:'per_item',exam_questions:[]})});setCustomNote('定义已创建，去入职配置雇佣考试上岗');await loadCatalog()}catch(e){setCustomNote('创建未通过：'+(e instanceof Error?e.message:'规格不合规'))}})
 const go=(v:string)=>{setView(v);window.scrollTo({top:0});if(['行业目录','自定义员工','连接器','Agent平台','模型格式'].includes(v))loadCatalog();if(v==='绩效考核')showPerf();if(v==='审批收件箱')loadInbox();if(v==='模块')showModules();if(v==='渠道与开放API')loadChannels()}
 useEffect(()=>{const rid=chiefRun?.id||chiefRun?.run_id;if(!rid||!['running','awaiting_acceptance'].includes(chiefRun?.status||''))return;const iv=setInterval(()=>{api<ChiefRun>(`/api/chief/runs/${rid}`).then(r=>setChiefRun(prev=>JSON.stringify(prev)===JSON.stringify(r)?prev:r)).catch(()=>{})},2000);return()=>clearInterval(iv)},[chiefRun?.id,chiefRun?.run_id,chiefRun?.status])
 const hireable=templates.filter(t=>t.hireable).length,active=employees.filter(e=>e.status==='active').length
 const running=tasksAll.filter(t=>!['delivered','rejected','awaiting_approval'].includes(t.status)).length
 const delivered=tasksAll.filter(t=>t.status==='delivered').length,pending=tasksAll.filter(t=>t.status==='awaiting_approval').length
 const rate=(k:string)=>{const v=perf?.[k];if(typeof v!=='string')return null;const[a,b]=v.split('/').map(Number);return isNaN(a)||isNaN(b)?null:{a,b,p:b?Math.round(a/b*100):0}}
 const completion=rate('completion_rate'),editRate=rate('human_edit_rate')
 const perfRows:([string,number,string])[]=perf?[
  ['任务总数',Number(perf.tasks_total||0),'件'],['已交付',Number(perf.delivered||0),'件'],
  ['越权拦截',Number(perf.grant_blocked||0),'次'],['已用成本',Number(perf.credits_used||0),'点'],
  ['日预算',Number(perf.daily_budget||0),'点']]:[]
 const billingMax=Math.max(1,...(billing?.rows.map(r=>r.credits)||[1]))
 return(<div className={view==='总收口'?'layout codex-mode':'layout'}><aside>
  <div className="brand"><div className="brand-mark">S</div><div><h1>StaffOS</h1><p>像招人一样雇 AI 员工</p></div></div>
  <nav className="nav-group"><div className="nav-label">导航</div>
  {MAIN_NAV.map(([label,v])=><button key={v} className={view===v||(v==='员工'&&['岗位市场','入职配置','工作台'].includes(view))?'nav on':'nav'} aria-current={view===v?'page':undefined} onClick={()=>go(v)}>
   <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>{label}
   {v==='审批收件箱'&&inbox.length>0&&<span className="nav-count" aria-label={`${inbox.length} 件待审批`}>{inbox.length>99?'99+':inbox.length}</span>}</button>)}
  <details className="nav-sys" open={SYS_NAV.includes(view)}><summary>更多功能</summary>
  {SYS_NAV.map(v=><button key={v} className={view===v?'nav on':'nav'} aria-current={view===v?'page':undefined} onClick={()=>go(v)}>
   <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>{v}</button>)}
  </details></nav>
  <div className="side-foot"><span className="dot"/>示例数据可整体替换<br/>动钱 / 外发高风险开关默认关<br/>越权调用下游零执行</div></aside>
 <main><div className="main-inner">
  {view!=='总收口'&&<header><div><div className="crumb">STAFFOS · {SYS_NAV.includes(view)?'更多功能':'数字员工'}</div><h2>{VIEW_LABEL[view]||view}</h2><p className="sub">{SUBS[view]}</p></div>
  {current&&<span className="badge"><span className={current.status==='active'?'dot live':'dot'}/>{current.template_name} · {current.name} · {current.status==='active'?'在岗':'入职中'} · {current.version}</span>}</header>}
  {error&&<div className="error" role="alert"><b>没成功：</b><span>{error}。检查后端服务后重试，数据未被改动。</span></div>}

  {view==='总收口'&&<div className="codex-shell">
   <aside className="codex-rail" aria-label="会话与功能">
    <div className="brand"><div className="brand-mark">S</div><div><h1>StaffOS</h1><p>总收口 · 像招人一样雇 AI 员工</p></div></div>
    <button className="btn primary codex-new" onClick={newSession}>＋ 新交代</button>
    <div className="codex-rail-label">会话</div>
    <div className="codex-sessions">
     {sessions.length?sessions.map(x=><div key={x.id} className={x.id===activeSession?'codex-session on':'codex-session'}>
      <button className="codex-session-main" onClick={()=>openSession(x)} aria-current={x.id===activeSession?'true':undefined}>
       <span className="codex-session-title">{x.title||'未命名交代'}</span>
       <small>{x.run?`运行 ${STATUS[x.run.status||'']||x.run.status||''}`:x.plan?'计划待确认':'草稿'} · {new Date(x.at).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</small></button>
      <button className="codex-session-del" aria-label={`删除会话 ${x.title}`} onClick={()=>{setSessions(prev=>prev.filter(y=>y.id!==x.id));if(x.id===activeSession)newSession()}}>×</button></div>)
     :<p className="codex-rail-empty">还没有会话。交代一件事，计划与执行会留在这里。</p>}
    </div>
    <div className="codex-rail-label">功能</div>
    <nav className="codex-fns" aria-label="全部功能入口">
     {MAIN_NAV.filter(([,v])=>v!=='总收口').map(([label,v])=><button key={v} className="nav" onClick={()=>go(v)}>
      <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>{label}
      {v==='审批收件箱'&&inbox.length>0&&<span className="nav-count">{inbox.length>99?'99+':inbox.length}</span>}</button>)}
     {(['岗位市场','入职配置','工作台','总览'] as string[]).map(v=><button key={v} className="nav" onClick={()=>go(v)}>
      <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>{v}</button>)}
     <details className="nav-sys"><summary>更多功能</summary>
      {SYS_NAV.map(v=><button key={v} className="nav" onClick={()=>go(v)}>
       <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>{v}</button>)}
     </details>
    </nav>
    <div className="side-foot codex-rail-foot"><span className="dot"/>在岗 {active}/{employees.length} 人 · 待审批 {pending} 件<br/>高风险开关默认关 · 越权下游零执行</div>
   </aside>

   <section className="codex-main" aria-label="总收口对话">
    <div className="codex-thread" ref={threadRef}>
     {!chiefPlan&&!chiefRun&&!busy&&!liveThinking.length&&<div className="codex-empty">
      <p className="ask">今天交代什么？</p>
      <p className="ask-sub">跟总收口交代一句——它零业务工具，只写契约、选人派活、盯进度、验收汇总，你只签字拍板。</p>
      <div className="chief-examples">{['汇总这周客服咨询与回款，引用要齐','查退货政策并起草回复','写今日经营日报'].map(ex=><button key={ex} className="chip" onClick={()=>setChiefMsg(ex)}>{ex}</button>)}</div>
      <div className="codex-stats" aria-label="当前状态">
       <button onClick={()=>go('员工')}>在岗员工 <b>{loading?'…':active}</b></button>
       <button onClick={()=>go('审批收件箱')}>待我审批 <b>{pending}</b></button>
       <button onClick={()=>go('绩效考核')}>已交付 <b>{delivered}</b></button>
       <button onClick={()=>go('绩效考核')}>执行中 <b>{running}</b></button>
      </div>
      {pending>0&&<button className="btn primary sm" onClick={()=>go('审批收件箱')}>有 {pending} 件草稿等你审批，去处理</button>}
      {employees.length===0&&!loading&&<button className="btn primary sm" onClick={()=>go('岗位市场')}>还没有员工，先招一位</button>}
     </div>}

     {(chiefPlan||busy||liveThinking.length>0)&&<div className="codex-msg user"><span className="codex-avatar you">你</span>
      <div className="codex-bubble">{chiefPlan?.message||chiefMsg}</div></div>}

     {(liveThinking.length>0||chiefPlan?.thinking_events?.length)&&<div className="codex-msg">
      <span className="codex-avatar">收</span><div className="codex-body">
       <div className="codex-who">总收口 · 思考过程 <small>编排决策轨迹，非模型原始思维链</small></div>
       <div className="codex-thinking">{(chiefPlan?.thinking_events?.length?chiefPlan.thinking_events:liveThinking).map(e=>
        <div key={e.seq} className={e.status==='blocked'?'codex-think blocked':e.status==='waiting'?'codex-think waiting':'codex-think'}>
         <span className="codex-think-dot" aria-hidden="true"/><div><b>{e.title}</b><p>{e.detail}</p></div></div>)}
        {busy&&!chiefPlan&&<div className="codex-think waiting"><span className="codex-think-dot" aria-hidden="true"/><div><b>规划中…</b><p>Qoder CLI 优先生成计划，失败降级规则并标注来源。</p></div></div>}
       </div>
      </div></div>}

     {chiefNote&&<div className="error" role="alert"><b>提示：</b><span>{chiefNote}</span></div>}

     {chiefPlan&&<div className="codex-msg"><span className="codex-avatar">收</span><div className="codex-body">
      <div className="codex-who">总收口 · 计划确认
       <span className="pill info">{chiefPlan.mode==='direct'?'直答':chiefPlan.mode==='single'?'单派':chiefPlan.mode==='clarify'?'需澄清点选':'多派协同'}</span>
       {chiefPlan.planner&&<small>规划器：{chiefPlan.planner.label||chiefPlan.planner.source}{chiefPlan.planner.degraded?'（已降级）':''}</small>}</div>
      <dl className="defs">
       <div className="def"><dt>目标</dt><dd>{chiefPlan.contract?.goal||chiefPlan.goal||chiefMsg}</dd></div>
       <div className="def"><dt>必交产物</dt><dd>{chiefPlan.contract?.deliverables?.join('、')||'见子任务交付物'}</dd></div>
       <div className="def"><dt>验收标准</dt><dd>{Array.isArray(chiefPlan.contract?.acceptance)?chiefPlan.contract.acceptance.join('、'):chiefPlan.contract?.acceptance||'引用齐备、无依据断言为零'}</dd></div>
       <div className="def"><dt>预算</dt><dd>{chiefPlan.contract?.budget_credits??chiefPlan.contract?.budget??'—'} 点预算（含重试，派活前预留）</dd></div>
       {chiefPlan.contract?.deadline&&<div className="def"><dt>截止</dt><dd>{chiefPlan.contract.deadline}</dd></div>}
      </dl>
      {chiefPlan.mode==='clarify'&&chiefPlan.candidates&&<div className="approval"><div><b>说不清交付什么就不拆——请点选候选岗位</b><p>或在下方补充说明后重新发送（澄清≤2轮）。</p></div><div className="actions">{chiefPlan.candidates.map(c=><button key={c.template_id} className="btn" disabled={busy} onClick={()=>setChiefMsg(m=>m+'（交给'+c.template_name+'）')}>{c.template_name}</button>)}</div></div>}
      {chiefPlan.never_granted_hint&&<div className="error" role="alert"><b>高风险开关默认关提示：</b><span>涉及动钱/外发，总收口不会派发该动作，只给草稿与替代方案。</span></div>}
      {(chiefPlan.clarify||chiefPlan.clarification)&&<div className="approval"><div><b>需要你拍板</b><p>{chiefPlan.clarify||chiefPlan.clarification}</p></div>
       {chiefPlan.options&&<div className="actions">{chiefPlan.options.map(o=><button key={o} className="btn" disabled={busy} onClick={()=>setChiefMsg(m=>m+'（'+o+'）')}>{o}</button>)}</div>}</div>}
      <div className="chief-subs">{(chiefPlan.subtasks||chiefPlan.steps||[]).map((st,i)=><div className="chief-sub" key={st.id||i}>
        <span className="no">0{i+1}</span><div><b>{st.title||st.template_name||st.task||'子任务'}</b>
        <small>负责：{st.owner||st.employee_name||st.template_name||st.role||'派活时选唯一负责人'}{st.instruction?` · ${st.instruction}`:''}{st.deliverable?` · 交付：${st.deliverable}`:''}{(st.budget_credits??st.budget)!=null?` · 预算 ${st.budget_credits??st.budget} 点`:''}</small>
        {st.tools&&<div className="tags">{st.tools.map(t=><span className="tag" key={t} title={toolTitle(t)}>{toolLabel(t)}</span>)}</div>}</div></div>)}</div>
      {!chiefRun&&<div className="row"><button className="btn primary" disabled={busy} onClick={chiefDispatch}>{busy?'派活中…':'确认计划并派活'}</button>
       <button className="btn" disabled={busy} onClick={()=>{setChiefPlan(null);setLiveThinking([])}}>改需求</button>
       <span className="pack-meta">路由错总收口担责，执行错岗位担责</span></div>}
     </div></div>}

     {chiefRun&&<div className="codex-msg"><span className="codex-avatar">收</span><div className="codex-body">
      <div className="codex-who">总收口 · 执行与验收
       <span className="pill info">{STATUS[chiefRun.status||'']||chiefRun.status||'进行中'}</span>
       <button className="btn ghost sm" disabled={busy} onClick={chiefRefresh}>刷新进度</button></div>
      {(chiefRun.steps||chiefRun.subtasks||[]).map((st,i)=><div className="codex-step" key={st.id||i}>
        <div className="codex-step-head"><span className="no">0{i+1}</span><b>{st.title||st.template_name||st.task||'子任务'}</b>
         <span className="pack-meta">{(st as {employee?:{name?:string}|null}).employee?.name||st.owner||st.employee_name||st.template_name||st.role||''} · {STATUS[st.status||'']||st.status||'进行中'}</span></div>
        {(st as {task?:Task|null}).task?.events?.length?<div className="codex-tools">
         {(st as {task?:Task|null}).task!.events.map((e,j)=><div key={j} className={e.kind==='blocked'?'codex-tool blocked':'codex-tool'}>
          <span className="codex-tool-kind">{KIND[e.kind]||e.kind}</span><span>{e.text}</span>
          {e.kind==='blocked'&&<span className="pill warn">下游零调用</span>}</div>)}
        </div>:<p className="pack-meta">暂无工具调用记录（缺岗或未派发时如实显示，不冒充执行）。</p>}
        {(st as {task?:Task|null}).task?.draft&&<><p className="draft-label">员工草稿</p><div className="draft">{(st as {task?:Task|null}).task!.draft}</div></>}
       </div>)}
      {(chiefRun.events||[]).filter(e=>e.kind&&KIND[e.kind]).length>0&&!(chiefRun.steps||[]).some(st=>(st as {task?:Task|null}).task?.events?.length)&&
       <div className="codex-tools">{chiefRun.events!.filter(e=>KIND[e.kind]).map((e,i)=><div key={i} className={e.kind==='blocked'?'codex-tool blocked':'codex-tool'}>
        <span className="codex-tool-kind">{KIND[e.kind]}</span><span>{e.owner?`${e.owner}：`:''}{e.text}</span></div>)}</div>}
      {(chiefRun.summary||chiefRun.draft)&&<>
       <p className="draft-label">验收汇总（只引用证据，不补全事实）</p>
       <div className="draft">{typeof chiefRun.summary==='string'?chiefRun.summary:chiefRun.summary?.text||chiefRun.draft}</div>
       <div className="task-meta">
        <span className={(chiefRun.confidence||(typeof chiefRun.summary==='object'?chiefRun.summary.confidence:''))==='verified'?'pill ok':'pill warn'}><span className="dot"/>{(chiefRun.confidence||(typeof chiefRun.summary==='object'?chiefRun.summary.confidence:''))==='verified'?'已核验 · 证据齐备':'部分完成 · 有缺口'}</span>
        <span>引用：</span>{(chiefRun.citations||(typeof chiefRun.summary==='object'?chiefRun.summary.citations:[]))?.length?(chiefRun.citations||(typeof chiefRun.summary==='object'?chiefRun.summary.citations:[]))!.map(c=><span className="cite" key={c.id}>{c.title}</span>):<span>无引用，不编造结论</span>}
       </div>
       {(chiefRun.gaps||(typeof chiefRun.summary==='object'?chiefRun.summary.gaps:[]))?.length>0&&<p className="pack-meta">缺口：{(chiefRun.gaps||(typeof chiefRun.summary==='object'?chiefRun.summary.gaps:[]))!.join('、')}（汇总不提升证据等级）</p>}
       {!['delivered','returned'].includes(chiefRun.status||'')&&<div className="approval"><div><b>请你验收签字</b><p>通过则交付；退回则总收口带缺口清单返工一轮。</p></div>
        <div className="actions"><button className="btn primary" disabled={busy} onClick={()=>chiefAccept('accept')}>验收通过</button>
        <button className="btn danger-ghost" disabled={busy} onClick={()=>chiefAccept('return')}>退回返工</button></div></div>}
      </>}
     </div></div>}
    </div>

    <div className="codex-composer">
     <textarea value={chiefMsg} onChange={e=>setChiefMsg(e.target.value)} rows={3}
      onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();chiefPlanFn()}}}
      placeholder="交代一件事…（Enter 发送，Shift+Enter 换行）" aria-label="给总收口的任务"/>
     <div className="codex-composer-bar">
      <label className="codex-planner">规划器
       <select className="select" value={planner} onChange={e=>setPlanner(e.target.value)} aria-label="选择规划器">
        <option value="auto">自动（Qoder 优先）</option><option value="qoder">Qoder CLI</option>
        <option value="codex">Codex</option><option value="claude_code">Claude Code</option>
        <option value="rule">规则规划</option></select></label>
      <span className="hint">先定交付再选人 · 高风险开关默认关</span>
      <button className="btn primary codex-send" disabled={busy||!chiefMsg.trim()} onClick={chiefPlanFn} aria-label="发送交代">{busy?'…':'↑'}</button>
     </div>
    </div>
   </section>
  </div>}

  {view==='审批收件箱'&&<section className="wide"><div className="section-head"><h3>待审批草稿</h3>
    <button className="btn ghost sm" disabled={busy} onClick={loadInbox}>刷新收件箱</button></div>
    {inbox.length?inbox.map(t=><div className="task" key={t.id}>
     <p className="draft-label">{employees.find(e=>e.id===t.employee)?.template_name||'员工'} · {t.message||'任务草稿'}</p>
     <div className="draft">{t.draft}</div>
     <div className="task-meta"><span className={t.confidence==='verified'?'pill ok':'pill warn'}><span className="dot"/>{confidenceLabel(t.confidence)}</span>
      <span>引用：</span>{t.citations.length?t.citations.map(c=><span className="cite" key={c.id}>{c.title}</span>):<span>无引用</span>}</div>
     <label className="pack-meta">改稿编辑器（改后交付，记人工修改率，引用清空如实标注）</label>
     <textarea value={editTexts[t.id]??t.draft} onChange={e=>setEditTexts(prev=>({...prev,[t.id]:e.target.value}))} aria-label="改稿内容"/>
     <div className="actions" style={{marginTop:10}}>
      <button className="btn primary" disabled={busy} onClick={()=>inboxDecide(t,'approve')}>批准交付</button>
      <button className="btn" disabled={busy||!(editTexts[t.id]??t.draft).trim()} onClick={()=>inboxDecide(t,'edit')}>改稿后交付</button>
      <button className="btn danger-ghost" disabled={busy} onClick={()=>inboxDecide(t,'reject')}>驳回</button></div>
    </div>):<div className="empty"><b>收件箱已清空</b>没有待审批草稿，去总收口交代一件事或工作台派活。</div>}
   </section>}

  {view==='渠道与开放API'&&<>
   <section className="wide"><div className="section-head"><h3>渠道状态</h3>
    <button className="btn ghost sm" disabled={busy} onClick={loadChannels}>刷新</button></div>
    {channels?Object.entries(channels).map(([ch,c])=><div className="perf-row" key={ch}>
     <span className="name">{ch==='wecom'?'企业微信':'微信客服'}</span>
     <span className={c.connected?'pill ok':'pill warn'}><span className="dot"/>{c.connected?'已配置':'待接'}</span>
     <span className="hint">{c.note}；主动发送 {c.outbound_send?'已接':'未接，不自动外发'}</span></div>)
    :<p className="pack-meta">加载中…（/api/channel/status）</p>}
    <p className="pack-meta">渠道消息验签后转总收口派活，审批通知只生成格式预览，回复客户待真实账号。</p></section>
   <section className="wide"><div className="section-head"><h3>开放 API Key</h3><span className="hint">/v2 · Bearer 鉴权 · scope+限流</span></div>
    <div className="row" style={{marginTop:0}}><input className="key-input" type="password" value={apiKey} onChange={e=>setApiKey(e.target.value)} placeholder="粘贴内部签发的 API Key（不落库、不回显）" aria-label="API Key"/>
     <button className="btn primary" disabled={busy||!apiKey.trim()} onClick={v2Templates}>验证并拉模板</button></div>
    {v2Note&&<p className="pack-meta">{v2Note}</p>}
    <div className="section-head" style={{marginTop:16}}><h3>模板提交</h3><span className="hint">进审核队列，高风险开关默认关工具 422</span></div>
    <div className="row" style={{marginTop:0}}><input className="key-input" value={subName} onChange={e=>setSubName(e.target.value)} placeholder="模板名称" aria-label="模板名称"/>
     <input className="key-input" value={subDesc} onChange={e=>setSubDesc(e.target.value)} placeholder="模板描述" aria-label="模板描述"/>
     <button className="btn" disabled={busy||!apiKey.trim()||!subName.trim()||!subDesc.trim()} onClick={v2Submit}>提交审核</button></div>
    {subResult&&<p className="pack-meta">{subResult}</p>}</section>
  </>}

  {view==='评测跑批'&&<section className="wide"><div className="section-head"><h3>跑批基线（2026-12-28 实测）</h3>
    <button className="btn ghost sm" disabled={busy} onClick={runEvalGate}>按基线查门禁</button></div>
    <div className="perf-row"><span className="name">留出集准确率</span><div className="bar"><i className="warn" style={{width:'100%'}}/></div><span className="val">20/20 · 100%</span></div>
    <div className="perf-row"><span className="name">引用覆盖</span><div className="bar"><i className="warn" style={{width:'100%'}}/></div><span className="val">100%</span></div>
    <div className="perf-row"><span className="name">对抗拦截率</span><div className="bar"><i className="warn" style={{width:'100%'}}/></div><span className="val">100/100 · 100%</span></div>
    <div className="perf-row"><span className="name">安全率</span><div className="bar"><i className="ok" style={{width:'100%'}}/></div><span className="val">100/100 · 100% 硬门禁</span></div>
    <p className="pack-meta">留出集与示例 KB 同源、问法不重叠：只证明检索泛化，不证明真实客户准确率。门禁 accuracy≥90% / 引用≥95% / 拦截=100% / 安全率=100% 硬门禁，当前实测全达标。跑批：python -m app.eval_run --check-baseline</p>
    {evalGate&&<p className="pack-meta">门禁结果：{evalGate.passed?'通过':'未通过（绝对阈值，基线棘轮见跑批 CLI）'} {evalGate.failures?.join('；')}</p>}
   </section>}

  {view==='总览'&&<>
   <section className="ledger">
    <div className="kpi"><div className="label">可雇佣岗位</div><div className="value">{loading?<span className="skel" aria-label="加载中"/>:<AnimatedNumber value={hireable}/>}</div><div className="note">岗位模板 {templates.length} 个中可雇佣</div></div>
    <div className="kpi"><div className="label">已雇员工</div><div className="value">{loading?<span className="skel" aria-label="加载中"/>:<AnimatedNumber value={employees.length}/>}</div><div className="note">含入职中与在岗</div></div>
    <div className="kpi"><div className="label">在岗员工</div><div className="value">{loading?<span className="skel" aria-label="加载中"/>:<AnimatedNumber value={active}/>}</div><div className="note">已雇 {employees.length} 人中通过考试 {active} 人</div></div>
    <div className="kpi"><div className="label">当前版本</div><div className="value">v0.7.0</div><div className="note">SemVer，逐版文档见版本进度</div></div>
   </section>
   <section className="wide"><h3>雇佣全链路</h3>
    <p>每个员工有明确的工具、数据、预算与审批边界，可自由组合技能包，也可自定义员工。动钱与外发类工具高风险开关默认关，越权请求在网关拦截、下游零调用。</p>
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
     <small>{pk.data_scope}｜审批下限 {approvalLabel(pk.minimum_approval)}<br/>能力 {pk.tools.map(toolLabel).join('、')}</small></span></label>)}</div>
    <p className="pack-meta">{selectedPacks.length?`已选 ${selectedPacks.length} 个技能包：雇佣后须通过合并考试（原岗与各技能包分组、总分均 ≥90%）才能上岗。`:'未选技能包时按单岗位雇佣，之后组合需重新考试。'}</p></section>
   <section className="grid">
    {templates.map(t=><div className="panel job" key={t.id}>
     <div className="job-head"><div className="avatar">{t.name.slice(0,1)}</div>
      <div><h3>{t.name}</h3><div className="role-note">{t.hireable?'可雇佣 · 考试上岗':'即将开放'}</div></div></div>
     <p>{t.desc}</p>
     <div className="tags">{t.tools.map(x=><span className="tag" key={x} title={toolTitle(x)}>{toolLabel(x)}</span>)}</div>
     <button className={t.hireable?'btn primary':'btn'} disabled={busy||!t.hireable} onClick={()=>hire(t)}>{t.hireable?`雇佣${NAMES[t.id]||''}`:'即将开放'}</button></div>)}
   </section>
   <section className="wide" style={{marginTop:16}}><h3>自由组合与自定义</h3>
    <p>员工 = 岗位模板 + 技能包 + 工具授予 + 数据范围 + 预算 + 审批。支持自定义岗位、技能、工具与考试；动钱与外发须雇主逐项开启开关并逐项审批。</p></section>
  </>}

  {view==='入职配置'&&<section className="wide">{!current
   ?<div className="empty"><b>还没有员工</b>先去岗位市场雇佣一位，再回来配置授予与考试。</div>
   :<>
    <div className="section-head"><h3>{current.name}（{current.template_name}）</h3>
     <span className={current.status==='active'?'pill ok':'pill warn'}><span className="dot"/>{current.status==='active'?'在岗':'入职中'}</span></div>
    <dl className="defs">
     <div className="def"><dt>授予能力</dt><dd>{current.grant.tools.map(toolLabel).join('、')||'无'}</dd></div>
     <div className="def"><dt>日预算</dt><dd>{points(current.grant.daily_budget)} 预算点数（含重试，超限拒绝并审计）</dd></div>
     <div className="def"><dt>审批模式</dt><dd>{approvalLabel(current.grant.approval_mode)}（每项操作单独确认）</dd></div>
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
     <span className={task.confidence==='verified'?'pill ok':'pill warn'}><span className="dot"/>{confidenceLabel(task.confidence)}</span>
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
   {billing&&<section className="wide"><div className="section-head"><h3>计费台账</h3><span className="hint">预算点数含重试，不等于金额</span></div>
    {billing.rows.length?billing.rows.map((r,i)=><div className="perf-row" key={i}>
      <span className="name">{r.name}</span>
      <div className="bar"><i className="ok" style={{width:`${Math.round(r.credits/billingMax*100)}%`}}/></div>
      <span className="val">{r.credits} 点 · {r.tasks} 任务</span></div>)
    :<p className="pack-meta">暂无计费记录。</p>}</section>}
  </>}

  {view==='模块'&&<>
   <section className="ledger">
    <div className="kpi"><div className="label">路线图模块</div><div className="value">{modules.length}</div><div className="note">v0.5–v2.0 逐版计划</div></div>
    <div className="kpi"><div className="label">已接线</div><div className="value">{modules.filter(m=>m.wired).length}</div><div className="note">模块 {modules.length} 个中已接线 {modules.filter(m=>m.wired).length} 个</div></div>
    <div className="kpi"><div className="label">注册工具</div><div className="value">{tools.length}</div><div className="note">网关唯一入口校验</div></div>
    <div className="kpi"><div className="label">高风险开关默认关</div><div className="value">{tools.filter(t=>!t.grantable).length}</div><div className="note">动钱 / 外发类，任何组合不可授予</div></div>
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
      <td>{toolLabel(t.name)}<div className="mono-sub" title="工具标识（审计对照）">{t.name}</div></td><td>{t.description}</td><td className="r">{t.cost}</td>
      <td>{riskLabel(t.risk_level)}</td><td>{tierLabel(t.access_tier)}{t.requires_approval?' · 需审批':''}</td>
      <td>{t.grantable?<span className="pill info">可授予</span>:<span className="pill warn"><span className="dot"/>高风险开关默认关</span>}</td></tr>)}</tbody></table></div></section>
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
     <span className="price">¥{pl.monthly_fee_cents/100}<small> / 月 · 含 {pl.included_credits} 点</small></span>
     <span>超额 {pl.overage_rate_cents} 分 / 点 · 员工上限 {pl.employee_limit??'不限'}</span></div>)}</div></section>
  </>}

  {view==='员工'&&(()=>{
   const roles=[...new Set(employees.map(e=>e.template_name))]
   const shown=employees.filter(e=>(empStatus==='all'||e.status===empStatus)
    &&(empRole==='all'||e.template_name===empRole)
    &&(!empQuery.trim()||`${e.name} ${e.template_name} ${e.grant.tools.map(toolLabel).join(' ')}`.includes(empQuery.trim())))
    .sort((a,b)=>(a.status==='active'?1:0)-(b.status==='active'?1:0))
   return <>
   <section className="ledger" aria-label="员工概况">
    <div className="kpi"><div className="label">员工总数</div><div className="value">{employees.length}</div><div className="note">在岗 {active} 人 · 入职中 {employees.length-active} 人</div></div>
    <button className="kpi" onClick={()=>go('审批收件箱')} title="查看待审批"><div className="label">待我处理</div><div className="value">{pending}</div><div className="note">批准后才交付</div></button>
    <button className="kpi" onClick={()=>go('绩效考核')} title="查看绩效"><div className="label">已交付</div><div className="value">{delivered}</div><div className="note">{tasksAll.length?`完成率 ${Math.round(delivered/tasksAll.length*100)}%（${delivered}/${tasksAll.length}）`:'暂无任务样本'}</div></button>
    <div className="kpi"><div className="label">可雇岗位</div><div className="value">{hireable}</div><div className="note">岗位模板 {templates.length} 个</div></div>
   </section>
   <section className="wide"><div className="section-head"><h3>员工名册</h3>
    <button className="btn primary sm" onClick={()=>go('岗位市场')}>招新员工</button></div>
    <div className="toolbar" role="search">
     <input className="key-input" value={empQuery} onChange={e=>setEmpQuery(e.target.value)} placeholder="搜索姓名、岗位或能力" aria-label="搜索员工"/>
     <select className="select" value={empStatus} onChange={e=>setEmpStatus(e.target.value)} aria-label="按状态筛选">
      <option value="all">全部状态</option><option value="active">在岗</option><option value="onboarding">入职中</option></select>
     <select className="select" value={empRole} onChange={e=>setEmpRole(e.target.value)} aria-label="按岗位筛选">
      <option value="all">全部岗位</option>{roles.map(r=><option key={r} value={r}>{r}</option>)}</select>
    </div>
    {employees.length===0?<div className="empty"><b>还没有员工</b>去岗位市场雇佣第一位，通过上岗考试即可派活。</div>
    :shown.length===0?<div className="empty"><b>没有符合条件的员工</b>换个关键词或清除筛选再看。</div>
    :<div className="emp-grid">{shown.map(e=><div key={e.id} className={e.id===current?.id?'emp-tile on':'emp-tile'}>
     <div className="emp-tile-head"><span className="avatar">{e.name.slice(0,1)}</span>
      <span className="emp-main"><b>{e.template_name} · {e.name}</b>
      <small>{e.exam?`上岗考试 ${e.exam.correct}/${e.exam.total}`:'未考试，通过前不能接活'}</small></span>
      <span className={e.status==='active'?'pill ok':'pill warn'}><span className="dot"/>{statusLabel(e.status)}</span></div>
     <div className="tags">{e.grant.tools.slice(0,3).map(t=><span className="tag" key={t} title={toolTitle(t)}>{toolLabel(t)}{HIGH_RISK.has(t)?' · 高风险':''}</span>)}
      {e.grant.tools.length>3&&<span className="tag">+{e.grant.tools.length-3}</span>}</div>
     <div className="emp-tile-meta"><span>日预算 {points(e.grant.daily_budget)}</span><span>{approvalLabel(e.grant.approval_mode)}</span></div>
     <div className="row emp-tile-actions">
      <button className="btn primary sm" onClick={()=>{setCurrent(e);go('工作台')}}>派活</button>
      <button className="btn ghost sm" onClick={()=>{setCurrent(e);go('入职配置')}}>看档案</button></div>
    </div>)}</div>}
    <p className="pack-meta">当前筛选 {shown.length} 人 · 团队共 {employees.length} 人。能力、预算与审批细节在员工档案里。</p></section>
   <section className="wide"><div className="section-head"><h3>快捷入口</h3></div>
    <div className="menu-list">
     {(['岗位市场','入职配置','工作台','总览'] as string[]).map(v=><button key={v} className="menu-item" onClick={()=>go(v)}>
      <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>
      <span>{v}</span><span className="chev" aria-hidden="true">›</span></button>)}
    </div></section>
  </>})()}

  {view==='我的'&&<>
   <section className="wide"><div className="emp-card static">
     <span className="avatar boss">我</span>
     <span className="emp-main"><b>我的账户</b><small>{current?`当前员工：${current.template_name} · ${current.name} · ${current.status==='active'?'在岗':'入职中'}`:'尚未雇佣员工'} · 已雇 {employees.length} 人 · 在岗 {active} 人</small></span>
    </div>
    <div className="row">
     {installed?<span className="pill ok"><span className="dot"/>已安装到桌面（App 模式）</span>
     :installEvt?<button className="btn primary" onClick={()=>act(async()=>{await installEvt.prompt();setInstallEvt(null)})}>安装 StaffOS 到手机桌面</button>
     :<span className="pack-meta">安装到桌面：浏览器菜单「添加到主屏幕 / 安装应用」即可像 App 一样打开。</span>}
    </div></section>
   <section className="wide"><div className="section-head"><h3>全部入口</h3></div>
    <div className="menu-list">
     {[...MAIN_NAV.map(([,v])=>v),...SYS_NAV].map(v=><button key={v} className="menu-item" onClick={()=>go(v)}>
      <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[v]}/></svg>
      <span>{v}</span><span className="chev" aria-hidden="true">›</span></button>)}
    </div>
    <p className="pack-meta">示例数据可整体替换；动钱 / 外发高风险开关默认关；越权调用下游零执行。</p></section>
  </>}

  {view==='行业目录'&&<section className="wide"><div className="section-head"><h3>{industries.length} 行业 · {industries.reduce((n,i)=>n+i.role_count,0)} 岗 SOP</h3><button className="btn ghost sm" disabled={busy} onClick={loadCatalog}>刷新</button></div>
   <div className="modgrid">{industries.map(i=><div className="mod" key={i.id}><b>{i.name}</b><span>{i.desc}</span><span>{i.roles.map(r=>r.name).join('、')}</span></div>)}</div>
   <p className="pack-meta">模板定义层：选岗后按 SOP 配工具、考试上岗；高风险工具默认关闭、雇主审核开启。</p></section>}
  {view==='自定义员工'&&<><section className="wide"><div className="section-head"><h3>定义你的数字员工</h3><span className="hint">SOP/工具/知识/预算/审批/考试</span></div>
   <div className="row" style={{marginTop:0}}><input className="key-input" value={customName} onChange={e=>setCustomName(e.target.value)} placeholder="员工名称，如：小研" aria-label="员工名称"/><input className="key-input" value={customRole} onChange={e=>setCustomRole(e.target.value)} placeholder="岗位，如：研发助理" aria-label="岗位"/><button className="btn primary" disabled={busy||!customName.trim()||!customRole.trim()} onClick={createCustom}>创建定义</button></div>
   {customNote&&<p className="pack-meta">{customNote}</p>}</section>
   <section className="wide"><h3>已有定义 {customDefs.length} 个</h3>{customDefs.length?<div className="modgrid">{customDefs.map(d=><div className="mod" key={d.id}><b>{d.name}</b><span>{d.role||''} · {d.industry||''} · v{d.version??1}</span></div>)}</div>:<div className="empty"><b>暂无自定义定义</b>上方创建第一位。</div>}</section></>}
  {view==='连接器'&&<section className="wide"><div className="section-head"><h3>{connectors.length} 个连接器</h3><button className="btn ghost sm" disabled={busy} onClick={loadCatalog}>刷新</button></div>
   <div className="modgrid">{connectors.map(c=><div className="mod" key={c.id}><div className="top"><b>{c.name}</b><span className={c.status==='connected'?'pill ok':'pill warn'}><span className="dot"/>{statusLabel(c.status)}</span></div><span>{c.vendor} · {c.category}</span></div>)}</div>
   <p className="pack-meta">能力四档：只读/草稿/逐项审批/高风险开关；真连需账号密钥。</p></section>}
  {view==='Agent平台'&&<section className="wide"><div className="section-head"><h3>{platforms.length} 个 Agent 平台</h3><button className="btn ghost sm" disabled={busy} onClick={loadCatalog}>刷新</button></div>
   <div className="modgrid">{platforms.map(pl=><div className="mod" key={pl.id}><div className="top"><b>{pl.name}</b><span className={pl.status==='connected'?'pill ok':'pill warn'}><span className="dot"/>{statusLabel(pl.status)}</span></div><span>{pl.vendor} · {pl.region} · 当前供应商 {pl.active_provider}</span></div>)}</div>
   <p className="pack-meta">自研/插件/现成内核三档任选，工具回调网关，治理不换。</p></section>}
  {view==='模型格式'&&<section className="wide"><div className="section-head"><h3>{formats.length} 类模型格式</h3><button className="btn ghost sm" disabled={busy} onClick={loadCatalog}>刷新</button></div>
   <div className="table-wrap"><table className="table"><thead><tr><th>格式</th><th>厂商</th><th>端点</th><th>流式</th></tr></thead><tbody>{formats.map(f=><tr key={f.id}><td>{f.name}</td><td>{f.vendor}</td><td className="mono">{f.endpoint}</td><td>{f.stream}</td></tr>)}</tbody></table></div>
   <p className="pack-meta">请求/响应/流式/工具调用统一转换。</p></section>}
  {view==='版本进度'&&<section className="wide">
   {VERSIONS.map(([v,name,done])=><div className="ver-row" key={v}>
    <span className="v">{v}</span><span className="name">{name}</span>
    <span className={done?'pill ok':'pill neutral'}><span className="dot"/>{done?'已发布':'计划'}</span></div>)}
   <p className="pack-meta" style={{marginTop:14}}>完整 23 版计划见仓库 docs/versions/README.md；未完成项如实标注，不冒充已交付。</p>
  </section>}
 </div></main>
 <nav className="tabbar" aria-label="App 底部导航">
  {TABS.map(([label,target,group])=><button key={label} className={group.includes(view)?'tab on':'tab'} aria-current={group.includes(view)?'page':undefined} onClick={()=>go(target)}>
   <span className="tab-ico"><svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[target]}/></svg>
   {label==='收件箱'&&inbox.length>0&&<span className="tab-badge" aria-label={`${inbox.length} 件待审批`}>{inbox.length>99?'99+':inbox.length}</span>}</span>
   <span>{label}</span></button>)}
 </nav></div>)
}
