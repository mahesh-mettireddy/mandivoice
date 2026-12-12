import {useT} from '../i18n'
import {Rupees,paise,rupeeInput} from '../components/Rupees'
import {useState,type FormEvent} from 'react'
import {request,useAction,useCreate,useQuery,type Page} from '../api'
import {ErrorBox,kg,money,date,Loading} from '../components/ui'
import type {Me} from '../auth/types'
import {Catalogue} from './Market'
import {Fields,type Data,type Review} from './Review'

export function Admin(){
 const stats=useQuery<Data>('/admin/stats'), requests=useQuery<Page<Data>>('/admin/requests'), providers=useQuery<Page<Data>>('/admin/providers')
 return <section className="stack"><h1>Operations</h1>
  <ErrorBox error={stats.error||requests.error||providers.error} retry={()=>{stats.refresh();requests.refresh();providers.refresh()}}/>
  {stats.loading&&<Loading/>}
  {stats.data&&<div className="record-grid">{Object.entries(stats.data).map(([label,value])=>
    <article className="card" key={label}><small>{label.replaceAll('_',' ')}</small><h2>{value==null?'—':Number(value).toLocaleString('en-IN',{maximumFractionDigits:1})}</h2></article>)}</div>}
  <article className="card"><h2>Provider activity</h2>{providers.data?.items.length===0&&<p>No recorded provider requests.</p>}
   {providers.data?.items.map((row)=><Fields data={row} key={row.provider}/>)}</article>
  <article className="card"><h2>Recent requests</h2>{requests.data?.items.length===0&&<p>No recorded requests.</p>}
   {requests.data?.items.map(row=><div className="spread" key={row.id}><span>{row.route_kind}</span><span>{row.status} · {row.duration_ms} ms</span></div>)}</article>
 </section>
}

export function Compare({me}:{me:Me}){
 const task=useAction(),[result,setResult]=useState<Data>()
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const data=new FormData(e.currentTarget)
  const body=Object.fromEntries(Array.from(data.entries()).filter(([,v])=>v!=='').map(([k,v])=>[k,k==='qty_kg'?Number(v):paise(String(v),k.endsWith('per_kg')?'rate':'total')]))
  void task.run(async()=>setResult(await request('/comparisons/'+(me.role==='SELLER'?'seller':'buyer'),body)))
 }
 return <section className="stack"><h2>Compare prices</h2><form className="card" onSubmit={submit}>
  <label>Quantity in kg<input name="qty_kg" type="number" min={1} max={1000000} step={1} required/></label>
  <label>Price (₹/kg)<Rupees kind="rate" name="rate_paise_per_kg" required/></label>
  <label>Known expenses (₹ total)<Rupees kind="total" name="expenses_paise"/></label>
  <label>Alternative price (₹/kg)<Rupees kind="rate" name="alternative_rate_paise_per_kg"/></label>
  <label>Alternative known expenses (₹ total)<Rupees kind="total" name="alternative_expenses_paise"/></label>
  <button className="primary" disabled={task.busy}>Compare</button></form><ErrorBox error={task.error}/>
  {result&&<article className="card"><h3>Comparison</h3><Fields data={result}/></article>}
 </section>
}

export function Demand({me,epoch,review}:{me:Me;epoch:number;review:(r:Review)=>void}){
 const task=useAction(),t=useT(),[crop,setCrop]=useState(''),[variety,setVariety]=useState('')
 const buyer=me.role==='BUYER'
 const [filter,setFilter]=useState(''),[browse,setBrowse]=useState(false)
 const [cursors,paginate]=useState<string[]>([])
 const params=new URLSearchParams({limit:'20'})
 if(cursors.length)params.set('cursor',cursors[cursors.length-1])
 if(filter)params.set('commodity_id',filter)
 const list=useQuery<Page<Data>>((browse?'/marketplace/demands':buyer?'/buyer/demands':'/seller/opportunities')+'?'+params,epoch)
 const modes:Record<string,string>={
  BUYER_PICKUP:t('Buyer collects','खरीदार ले जाएगा','కొనుగోలుదారు తీసుకుంటారు'),
  SELLER_DELIVERY:t('Seller delivers','विक्रेता पहुँचाएगा','విక్రేత అందిస్తారు'),
  BOTH:t('Either','दोनों में से कोई','ఏదైనా'),
 }
 const states:Record<string,string>={
  PUBLISHED:t('Published','प्रकाशित','ప్రకటించారు'),EXPIRED:t('Expired','समय समाप्त','గడువు ముగిసింది'),CLOSED:t('Closed','बंद','ముగిసింది'),
 }
 const anywhere=t('Any locality','कोई भी क्षेत्र','ఏ ప్రాంతమైనా')
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const form=new FormData(e.currentTarget),mode=form.get('scope')
  const payload={commodity_id:crop,variety_id:variety||null,qty_kg:Number(form.get('qty')),needed_by:form.get('date'),pickup_mode:form.get('pickup'),
   expires_at:new Date(String(form.get('expires'))+'T23:59:59.999+05:30').toISOString(),
   locality_scope:mode==='ANY'?{mode,locality_ids:[]}:{mode,locality_ids:[me.locality_id]}}
  void task.run(async()=>review(await request<Review>('/buyer/demand-review',payload)))
 }
 return <section className="stack"><h2>{buyer?t('Public demand','सार्वजनिक माँग','బహిరంగ డిమాండ్'):t('Selling opportunities','बिक्री के अवसर','అమ్మకపు అవకాశాలు')}</h2>
  {buyer&&<details className="card"><summary>{t('Prepare a public request','सार्वजनिक माँग तैयार करें','బహిరంగ అభ్యర్థన సిద్ధం చేయండి')}</summary>
  <form className="stack" onSubmit={submit}>
   <p>{t('Only the crop, quantity, area, dates and collection details will be shared. Your budget stays private.','सिर्फ़ फसल, मात्रा, जगह, तारीख और माल लेने का विवरण दिखेगा। बजट निजी रहेगा।','పంట, పరిమాణం, ప్రాంతం, తేదీలు, సేకరణ వివరాలు మాత్రమే కనిపిస్తాయి. బడ్జెట్ గోప్యం.')}</p>
   <Catalogue value={crop} select={setCrop} variety={{value:variety,select:setVariety}}/>
   <label>{t('Quantity in kg','मात्रा किलो में','పరిమాణం కిలోల్లో')}<input name="qty" type="number" min={1} max={1000000} step={1} required/></label>
   <label>{t('Area','क्षेत्र','ప్రాంతం')}<select name="scope" required defaultValue=""><option value="" disabled>{t('Choose area','क्षेत्र चुनें','ప్రాంతం ఎంచుకోండి')}</option><option value="ONLY">{me.locality.office_name}</option><option value="ANY">{anywhere}</option></select></label>
   <label>{t('Needed by','कब तक चाहिए','కావలసిన తేదీ')}<input name="date" type="date" required/></label>
   <label>{t('Publish through (IST)','प्रकाशन की अंतिम तारीख (भारत)','ప్రకటన గడువు (భారత సమయం)')}<input name="expires" type="date" required/></label>
   <label>{t('Collection','माल प्राप्ति','సేకరణ')}<select name="pickup" required defaultValue=""><option value="" disabled>{t('Choose method','तरीका चुनें','పద్ధతి ఎంచుకోండి')}</option>{Object.entries(modes).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
   <button className="primary" disabled={task.busy}>{t('Review public request','माँग जाँचें','అభ్యర్థన పరిశీలించండి')}</button></form></details>}
  <div className="row">{[false,true].map(all=><button key={String(all)} aria-pressed={browse===all} onClick={()=>{setBrowse(all);paginate([])}}>
    {all?t('All public requests','सभी सार्वजनिक माँग','అన్ని అభ్యర్థనలు'):buyer?t('My requests','मेरी माँग','నా అభ్యర్థనలు'):t('Matches my stock','मेरे माल से मेल','నా నిల్వకు సరిపోయేవి')}
  </button>)}</div>
  <details className="card"><summary>{t('Filter by crop','फसल के अनुसार','పంట ఆధారంగా')}</summary><Catalogue value={filter} select={id=>{setFilter(id);paginate([])}}/></details>
  {filter&&<button onClick={()=>{setFilter('');paginate([])}}>{t('Clear crop filter','फसल फ़िल्टर हटाएँ','పంట ఫిల్టర్ తీసేయండి')}</button>}
  <small>{t('No stock is reserved.','कोई माल आरक्षित नहीं है।','సరుకు కేటాయించలేదు.')}</small>
  <ErrorBox error={task.error||list.error} retry={list.error?list.refresh:undefined}/>
  {list.loading&&<Loading/>}
  {list.data?.items.length===0&&<p>{t('No matching public requests.','मेल खाती सार्वजनिक माँग नहीं है।','సరిపోలే అభ్యర్థనలు లేవు.')}</p>}
  {list.data?.items.map(row=><article className="card" key={row.id}><div className="spread"><h3>{row.commodity} {row.variety}</h3><small>{states[row.status]}</small></div>
   <p>{kg(row.qty_kg)} · {t('Needed by','कब तक चाहिए','కావలసిన తేదీ')} {date(row.needed_by)}</p>
   <small>{row.localities?.map((x:Data)=>x.office_name).join(', ')||anywhere} · {modes[row.pickup_mode]} · {t('Expiry','अंतिम समय','గడువు')} {date(row.expires_at)}</small>
   {buyer&&!browse&&row.status==='PUBLISHED'&&<button disabled={task.busy} onClick={()=>void task.run(async()=>review(await request<Review>('/demands/'+row.id+'/close-review',{expected_revision:row.version})))}>{t('Review closing request','माँग बंद करने की जाँच','ముగింపు పరిశీలించండి')}</button>}
  </article>)}
  <div className="row">{cursors.length>0&&<button onClick={()=>paginate(cursors.slice(0,-1))}>{t('Back','पीछे','వెనుకకు')}</button>}
  {list.data?.next_cursor&&<button onClick={()=>paginate([...cursors,list.data!.next_cursor!])}>{t('Next','आगे','తదుపరి')}</button>}</div>
 </section>
}
type Quote = {supplier_label:string;qty_kg:number|null;price:string;divisible:boolean}
const emptyQuote:Quote={supplier_label:'',qty_kg:null,price:'',divisible:false}

export function Quotes({epoch}:{epoch:number}){
 const list=useQuery<Page<Data>>('/buyer/quotes',epoch),create=useCreate(),task=useAction()
 const [editing,setEditing]=useState<Data>(),[show,setShow]=useState(false),[crop,setCrop]=useState('')
 const [rows,setRows]=useState<Quote[]>([{...emptyQuote}]),[mode,setMode]=useState('UNKNOWN')
 const [plan,setPlan]=useState<Data>()
 function open(row?:Data){
  setEditing(row);setCrop(row?.commodity_id??'');setMode(row?.budget_mode??'UNKNOWN')
  setRows(row?.rows?.map((x:Data)=>({supplier_label:x.supplier_label,qty_kg:x.qty_kg,
    price:rupeeInput(x.rate_paise_per_kg),divisible:x.divisible}))??[{...emptyQuote}])
  setPlan(undefined);setShow(true)
 }
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const f=new FormData(e.currentTarget),q=String(f.get('goal')||'')
  const input={commodity_id:crop,qty_kg:q?Number(q):null,budget_mode:mode,
   budget_paise:mode==='CAPPED'?paise(String(f.get('cap')),'total'):null,allow_multiple:f.get('multiple')==='on',
   rows:rows.map(({price,...row})=>({...row,rate_paise_per_kg:price?paise(price,'rate'):null}))}
  void task.run(async()=>{
   if(editing)await request('/buyer/quotes/'+editing.id,{...input,expected_version:editing.version},{method:'PATCH'})
   else await create('/buyer/quotes',input)
   setShow(false);list.refresh()
  })
 }
 function editRow(i:number,change:Partial<Quote>){setRows(rows.map((row,j)=>i===j?{...row,...change}:row))}
 return <section className="stack"><div className="spread"><h2>Private quotes</h2><button className="primary" onClick={()=>show?setShow(false):open()}>{show?'Cancel':'Add quotes'}</button></div>
  {show&&<form className="card" key={editing?.id??'new'} onSubmit={submit}><Catalogue value={crop} select={setCrop}/>
   <label>Target quantity in kg<input name="goal" type="number" min={1} max={1000000} step={1} defaultValue={editing?.qty_kg}/></label>
   <label>Budget<select value={mode} onChange={e=>setMode(e.target.value)}><option value="UNKNOWN">Undecided</option><option value="CAPPED">Set maximum</option><option value="UNLIMITED">No maximum</option></select></label>
   {mode==='CAPPED'&&<label>Maximum budget (₹ total)<Rupees kind="total" name="cap" required defaultValue={rupeeInput(editing?.budget_paise)}/></label>}
   <label className="check"><input name="multiple" type="checkbox" defaultChecked={editing?.allow_multiple}/>Combine quotes</label>
   {rows.map((row,i)=><fieldset className="card" key={i}><legend>Quote {i+1}</legend>
    <label>Supplier label<input required maxLength={100} value={row.supplier_label} onChange={e=>editRow(i,{supplier_label:e.target.value})}/></label>
    <label>Quantity in kg<input type="number" min={1} max={1000000} step={1} value={row.qty_kg??''} onChange={e=>editRow(i,{qty_kg:e.target.value?Number(e.target.value):null})}/></label>
    <label>Price (₹/kg)<Rupees kind="rate" value={row.price} onChange={e=>editRow(i,{price:e.target.value})}/></label>
    <label className="check"><input type="checkbox" checked={row.divisible} onChange={e=>editRow(i,{divisible:e.target.checked})}/>Partial quantities allowed</label>
    {rows.length>1&&<button type="button" onClick={()=>setRows(rows.filter((_,j)=>i!==j))}>Remove quote</button>}</fieldset>)}
   <div className="row"><button type="button" disabled={rows.length>=100} onClick={()=>setRows([...rows,{...emptyQuote}])}>Add another quote</button>
   <button className="primary" disabled={task.busy}>Save privately</button></div></form>}
  <ErrorBox error={task.error||list.error} retry={list.error?list.refresh:undefined}/>
  {plan&&<article className="card"><h3>Quote plan</h3><p>{kg(plan.qty_kg)} · {money(plan.total_paise)} · remaining {kg(plan.shortage_kg)}</p>
    {plan.selected?.map((row:Data)=><p key={row.quote_id}>{row.supplier_label} · {kg(row.qty_kg)} · {money(row.total_paise)}</p>)}</article>}
  {list.data?.items.length===0&&<p>You have no private quotes yet.</p>}
  {list.data?.items.map(batch=><article className="card" key={batch.id}><div className="spread"><h3>{batch.commodity}</h3><small>{batch.status}</small></div>
   {batch.rows?.map((row:Data)=><div className="spread" key={row.id}><span>{row.supplier_label}</span><span>{kg(row.qty_kg)} · {money(row.rate_paise_per_kg)} / kg</span>
    {row.confirmed?<small>Confirmed</small>:<button disabled={task.busy||!row.qty_kg||!row.rate_paise_per_kg} onClick={()=>void task.run(async()=>{
      await request('/buyer/quotes/'+batch.id+'/confirm',{row_ids:[row.id],expected_version:batch.version});list.refresh()
    })}>Confirm shown terms</button>}</div>)}
   <div className="row"><button onClick={()=>open(batch)}>Edit quotes</button><button disabled={task.busy} onClick={()=>void task.run(async()=>setPlan(await request('/buyer/quotes/'+batch.id+'/plan',{})))}>Calculate plan</button></div>
  </article>)}
 </section>
}
