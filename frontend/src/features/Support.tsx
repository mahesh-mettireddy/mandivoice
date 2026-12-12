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
  const body=Object.fromEntries(Array.from(data.entries()).filter(([,v])=>v!=='').map(([k,v])=>[k,Number(v)]))
  void task.run(async()=>setResult(await request('/comparisons/'+(me.role==='SELLER'?'seller':'buyer'),body)))
 }
 return <section className="stack"><h2>Compare prices</h2><form className="card" onSubmit={submit}>
  <label>Quantity in kg<input name="qty_kg" type="number" min={1} max={1000000} step={1} required/></label>
  <label>Price in paise per kg<input name="rate_paise_per_kg" type="number" min={1} max={1000000} step={1} required/></label>
  <label>Known expenses in paise<input name="expenses_paise" type="number" min={0} max={1000000000000} step={1}/></label>
  <label>Alternative price in paise per kg<input name="alternative_rate_paise_per_kg" type="number" min={1} max={1000000} step={1}/></label>
  <label>Alternative known expenses in paise<input name="alternative_expenses_paise" type="number" min={0} max={1000000000000} step={1}/></label>
  <button className="primary" disabled={task.busy}>Compare</button></form><ErrorBox error={task.error}/>
  {result&&<article className="card"><h3>Comparison</h3><Fields data={result}/></article>}
 </section>
}

export function Demand({me,epoch,review}:{me:Me;epoch:number;review:(r:Review)=>void}){
 const task=useAction(),[crop,setCrop]=useState('')
 const buyer=me.role==='BUYER'
 const list=useQuery<Page<Data>>(buyer?'/buyer/demands':'/seller/opportunities',epoch)
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const form=new FormData(e.currentTarget)
  const mode=form.get('scope')
  const payload={commodity_id:crop,qty_kg:Number(form.get('qty')),needed_by:form.get('date'),pickup_mode:form.get('pickup'),
   expires_at:new Date(String(form.get('expires'))+'T23:59:59+05:30').toISOString(),
   locality_scope:mode==='ANY'?{mode,locality_ids:[]}:{mode,locality_ids:[me.locality_id]}}
  void task.run(async()=>review(await request<Review>('/buyer/demand-review',payload)))
 }
 return <section className="stack"><h2>{buyer?'Public demand':'Selling opportunities'}</h2>
  {buyer&&<form className="card" onSubmit={submit}><h3>Prepare a public request</h3>
   <p>Public requests share a crop, quantity, area and collection details.</p><Catalogue value={crop} select={setCrop}/>
   <label>Quantity in kg<input name="qty" type="number" min={1} max={1000000} step={1} required/></label>
   <label>Area<select name="scope" required defaultValue=""><option value="" disabled>Choose an area</option><option value="ONLY">{me.locality.office_name}</option><option value="ANY">Any locality</option></select></label>
   <label>Needed by<input name="date" type="date" required/></label>
   <label>Publish through<input name="expires" type="date" required/></label>
   <label>Collection<select name="pickup" required defaultValue=""><option value="" disabled>Choose collection method</option><option value="BUYER_PICKUP">Buyer collects</option><option value="SELLER_DELIVERY">Seller delivers</option><option value="BOTH">Either</option></select></label>
   <button className="primary" disabled={task.busy}>Review public request</button></form>}
  <ErrorBox error={task.error||list.error} retry={list.error?list.refresh:undefined}/>
  {list.data?.items.length===0&&<p>No matching public requests.</p>}
  {list.data?.items.map(row=><article className="card" key={row.id}><div className="spread"><h3>{row.commodity}</h3><small>{row.status}</small></div>
   <p>{kg(row.qty_kg)} · needed by {date(row.needed_by)}</p>
   <small>{row.localities?.map((x:Data)=>x.office_name).join(', ')||'Any locality'} · {row.pickup_mode?.replaceAll('_',' ').toLowerCase()}</small>
   {buyer&&row.status==='PUBLISHED'&&<button disabled={task.busy} onClick={()=>void task.run(async()=>review(await request<Review>('/demands/'+row.id+'/close-review',{expected_revision:row.version})))}>Review closing request</button>}
  </article>)}
 </section>
}

type Quote = {supplier_label:string;qty_kg:number|null;rate_paise_per_kg:number|null;divisible:boolean}
const emptyQuote:Quote={supplier_label:'',qty_kg:null,rate_paise_per_kg:null,divisible:false}

export function Quotes({epoch}:{epoch:number}){
 const list=useQuery<Page<Data>>('/buyer/quotes',epoch),create=useCreate(),task=useAction()
 const [editing,setEditing]=useState<Data>(),[show,setShow]=useState(false),[crop,setCrop]=useState('')
 const [rows,setRows]=useState<Quote[]>([{...emptyQuote}]),[mode,setMode]=useState('UNKNOWN')
 const [plan,setPlan]=useState<Data>()
 function open(row?:Data){
  setEditing(row);setCrop(row?.commodity_id??'');setMode(row?.budget_mode??'UNKNOWN')
  setRows(row?.rows?.map((x:Quote)=>({supplier_label:x.supplier_label,qty_kg:x.qty_kg,
    rate_paise_per_kg:x.rate_paise_per_kg,divisible:x.divisible}))??[{...emptyQuote}])
  setPlan(undefined);setShow(true)
 }
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const f=new FormData(e.currentTarget),q=String(f.get('goal')||'')
  const input={commodity_id:crop,qty_kg:q?Number(q):null,budget_mode:mode,
   budget_paise:mode==='CAPPED'?Number(f.get('cap')):null,allow_multiple:f.get('multiple')==='on',rows}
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
   {mode==='CAPPED'&&<label>Maximum in paise<input name="cap" type="number" min={0} max={1000000000000} step={1} required defaultValue={editing?.budget_paise}/></label>}
   <label className="check"><input name="multiple" type="checkbox" defaultChecked={editing?.allow_multiple}/>Combine quotes</label>
   {rows.map((row,i)=><fieldset className="card" key={i}><legend>Quote {i+1}</legend>
    <label>Supplier label<input required maxLength={100} value={row.supplier_label} onChange={e=>editRow(i,{supplier_label:e.target.value})}/></label>
    <label>Quantity in kg<input type="number" min={1} max={1000000} step={1} value={row.qty_kg??''} onChange={e=>editRow(i,{qty_kg:e.target.value?Number(e.target.value):null})}/></label>
    <label>Price in paise per kg<input type="number" min={1} max={1000000} step={1} value={row.rate_paise_per_kg??''} onChange={e=>editRow(i,{rate_paise_per_kg:e.target.value?Number(e.target.value):null})}/></label>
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
