import {Rupees,paise,rupeeInput} from '../components/Rupees'
import {useState,type FormEvent} from 'react'
import {request,useAction,useOptions,useQuery,type Page} from '../api'
import {date,Dialog,ErrorBox,kg,Loading,money} from '../components/ui'
import {Fields,type Data,type Review} from './Review'
import type {Selection} from './WishuCard'
import {useT} from '../i18n'

export function TermsForm({label,initial,submit,busy}:{label:string;initial:Data;submit:(body:Data)=>void;busy:boolean}){
 function save(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const f=new FormData(e.currentTarget)
  submit({qty_kg:Number(f.get('qty')),rate_paise_per_kg:paise(String(f.get('rate')),'rate'),pickup:String(f.get('pickup'))})
 }
 return <form onSubmit={save} className="stack">
  <label>Quantity in kg<input name="qty" type="number" min={1} step={1} max={1000000} defaultValue={initial.qty_kg} required/></label>
  <label>Price (₹/kg)<Rupees kind="rate" name="rate" defaultValue={rupeeInput(initial.rate_paise_per_kg)} required/></label>
  <label>Collection date<input name="pickup" type="date" min={initial.earliest_pickup} max={initial.latest_pickup} defaultValue={initial.pickup} required/></label>
  <button className="primary" disabled={busy}>{label}</button>
 </form>
}
export function Offers({epoch,review,speak}:{epoch:number;review:(r:Review)=>void;speak:(s:Selection)=>void}){
 const offers=useQuery<Page<Data>>('/offers',epoch),task=useAction(),t=useT()
 const [counter,setCounter]=useState<Data>(),[receipt,setReceipt]=useState<Data>()
 function prepare(row:Data,action:string,fields:Data={}){
  void task.run(async()=>{
   const r=await request<Review>('/offers/'+row.id+'/'+action+'-review',{expected_version:row.version,...fields})
   setCounter(undefined)
   review(r)
  })
 }
 return <section className="stack"><div className="spread"><h2>{t('Offers','प्रस्ताव','ఆఫర్లు')}</h2>
  <button disabled={offers.loading} onClick={offers.refresh}>{t('Refresh offers','प्रस्ताव फिर देखें','ఆఫర్లను మళ్లీ చూడండి')}</button></div>
  {offers.loading&&<Loading/>}
  <ErrorBox error={task.error||offers.error} retry={offers.error?offers.refresh:undefined}/>
  {offers.data?.items.length===0&&<article className="card">Offers between buyers and sellers will appear here.</article>}
  {offers.data?.items.map(row=><article className="card" key={row.id}>
   <div className="spread"><h3>{row.commodity}</h3><small>{row.state}</small></div>
   <p>{row.seller} · {row.buyer}</p>
   <p>{kg(row.terms.qty_kg)} × {money(row.terms.rate_paise_per_kg)} / kg · <strong>{money(row.terms.total_paise)}</strong></p>
   <small>Collect {date(row.terms.pickup)} · Terms {row.terms.terms_version}</small>
   <p>Buyer {row.buyer_approved?'approved':'awaiting approval'} · Seller {row.seller_approved?'approved':'awaiting approval'}</p>
   <div className="row">
    <button onClick={()=>speak({kind:'OFFER',id:row.id,version:row.version,label:row.commodity})}>{t('Ask Wishu','Wishu से पूछें','Wishu ను అడగండి')}</button>
    {row.can_approve&&<button className="primary" onClick={()=>prepare(row,'approval')}>Review terms</button>}
    {row.consent_required&&<button onClick={()=>prepare(row,'partial-consent')}>Review partial purchase</button>}
    {row.can_counter&&<button onClick={()=>setCounter(row)}>Counteroffer</button>}
    {row.can_reject&&<button onClick={()=>prepare(row,'reject')}>Review rejection</button>}
    {row.can_withdraw&&<button onClick={()=>prepare(row,'withdraw')}>Review withdrawal</button>}
    {row.agreement_id&&<button onClick={()=>void task.run(async()=>setReceipt(await request('/agreements/'+row.agreement_id)))}>View receipt</button>}
   </div>
  </article>)}
  {counter&&<Dialog title="Propose new terms" close={()=>setCounter(undefined)}><ErrorBox error={task.error}/>
  <TermsForm label="Review counteroffer" initial={counter.terms} busy={task.busy} submit={body=>prepare(counter,'counter',body)}/></Dialog>}
  {receipt&&<Dialog title="Agreement receipt" close={()=>setReceipt(undefined)}><p>Agreement {receipt.id}</p><Fields data={receipt}/></Dialog>}
 </section>
}
export function SupplySearch({epoch,review,speak}:{epoch:number;review:(r:Review)=>void;speak:(s:Selection)=>void}){
 const t=useT(),rows=useOptions<Data>('/marketplace/listings?limit=100',epoch),task=useAction()
 const [chosen,setChosen]=useState<Data>()
 return <section className="stack"><h2>Available produce</h2><ErrorBox error={rows.error} retry={rows.refresh}/>
  {rows.data?.items.length===0&&<p>No produce is currently published.</p>}
  {rows.data?.items.map(row=><article className="card" data-testid={'listing-'+row.id} key={row.id}><h3>{row.commodity}</h3><p>{row.seller_name} · {row.office_name}, {row.district}</p>
   <p>{kg(row.remaining_qty_kg)} · {money(row.ask_rate_paise_per_kg)} / kg</p>
   <button onClick={()=>speak({kind:'LISTING',id:row.id,version:row.version,label:row.commodity})}>{t('Ask Wishu','Wishu से पूछें','Wishu ను అడగండి')}</button>
   <small>Ready {date(row.ready_on)} · available until {date(row.available_until)}</small>
   <button onClick={()=>setChosen(row)}>Prepare independent offer</button></article>)}
  {chosen&&<Dialog title={'Offer for '+chosen.commodity} close={()=>setChosen(undefined)}>
   <p>This purchase is independent of any procurement goal.</p><ErrorBox error={task.error}/>
   <TermsForm label="Review offer" initial={{...chosen,qty_kg:chosen.remaining_qty_kg,rate_paise_per_kg:chosen.ask_rate_paise_per_kg,pickup:chosen.earliest_pickup}}
    busy={task.busy} submit={body=>void task.run(async()=>{
     const r=await request<Review>('/offers/standalone-review',{...body,listing_id:chosen.id,independent:true})
     setChosen(undefined);review(r)
    })}/>
  </Dialog>}
 </section>
}
