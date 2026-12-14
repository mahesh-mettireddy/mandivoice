import {Rupees,paise,rupeeInput} from '../components/Rupees'
import {useState,type FormEvent} from 'react'
import {request,useAction,useOptions,useQuery,type Page} from '../api'
import {date,Dialog,ErrorBox,kg,Loading,money,statusText} from '../components/ui'
import {Fields,type Data,type Review} from './Review'
import type {Selection} from './WishuCard'
import {useT} from '../i18n'
import {CircleCheck,Clock3} from 'lucide-react'
import {Badge,TermLine} from '../components/commerce'

export function TermsForm({label,initial,submit,busy}:{label:string;initial:Data;submit:(body:Data)=>void;busy:boolean}){
 const t=useT()
 function save(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const f=new FormData(e.currentTarget)
  submit({qty_kg:Number(f.get('qty')),rate_paise_per_kg:paise(String(f.get('rate')),'rate'),pickup:String(f.get('pickup'))})
 }
 return <form onSubmit={save} className="stack">
  <label>{t('Quantity in kg','मात्रा किलो में','పరిమాణం కిలోల్లో')}<input name="qty" type="number" min={1} step={1} max={1000000} defaultValue={initial.qty_kg} required/></label>
  <label>{t('Price (₹/kg)','भाव (₹/किलो)','ధర (₹/కిలో)')}<Rupees kind="rate" name="rate" defaultValue={rupeeInput(initial.rate_paise_per_kg)} required/></label>
  <label>{t('Collection date','माल उठाने की तारीख','సేకరణ తేదీ')}<input name="pickup" type="date" min={initial.earliest_pickup} max={initial.latest_pickup} defaultValue={initial.pickup} required/></label>
  <button className="primary" disabled={busy}>{label}</button>
 </form>
}
export function Offers({epoch,review,speak}:{epoch:number;review:(r:Review)=>void;speak:(s:Selection)=>void}){
 const [cursor,setCursor]=useState('')
 const offers=useQuery<Page<Data>>('/offers'+(cursor?'?cursor='+cursor:''),epoch),task=useAction(),t=useT()
 const [counter,setCounter]=useState<Data>(),[receipt,setReceipt]=useState<Data>()
 function prepare(row:Data,action:string,fields:Data={}){
  void task.run(async()=>{
   const r=await request<Review>('/offers/'+row.id+'/'+action+'-review',{expected_version:row.version,...fields})
   setCounter(undefined)
   review(r)
  })
 }
 return <section className="stack"><div className="spread"><h2>{t('Offers','प्रस्ताव','ఆఫర్లు')}</h2>
  <button disabled={offers.loading} onClick={()=>{task.clear();offers.refresh()}}>{t('Refresh offers','प्रस्ताव फिर देखें','ఆఫర్లను మళ్లీ చూడండి')}</button></div>
  {offers.loading&&<Loading/>}
  <ErrorBox error={task.error||offers.error} retry={offers.error?()=>{task.clear();offers.refresh()}:undefined}/>
  {offers.data?.items.length===0&&<article className="card">{t('Offers between buyers and sellers will appear here.','खरीदारों और विक्रेताओं के प्रस्ताव यहाँ दिखेंगे।','కొనుగోలుదారులు, రైతుల ఆఫర్లు ఇక్కడ కనిపిస్తాయి.')}</article>}
  {offers.data?.items.map(row=><article className={'card offer-card'+(row.can_approve?' decision':'')} key={row.id} data-testid="offer-card">
   <div className="card-head"><div><p className="eyebrow">{row.seller} → {row.buyer}</p><h3>{row.commodity}</h3></div>
    <div className="row tight"><Badge testid="offer-terms-version">{t('Terms','शर्तें','నిబంధనలు')} v{row.terms.terms_version}</Badge><Badge tone={row.state==='OPEN'?'brand':row.state==='AGREED'?'deep':'neutral'} testid="offer-state">{statusText(t,row.state)}</Badge></div></div>
   <TermLine d={row.terms} testid="offer-terms"/>
   <small>{t('Collect','माल उठाना','సేకరణ')} {date(row.terms.pickup)}{row.terms.expires_at&&<> · {t('Expires','समाप्ति','గడువు')} {date(row.terms.expires_at)}</>}</small>
   <ul className="approvals" aria-label={t('Approvals for this version','इस संस्करण की स्वीकृतियाँ','ఈ సంస్కరణ ఆమోదాలు')}>
    {([[t('Buyer','खरीदार','కొనుగోలుదారు'),row.buyer_approved],[t('Seller','विक्रेता','రైతు'),row.seller_approved]] as const).map(([who,ok])=>
     <li key={who} className={ok?'ok':''} data-testid="offer-approval">{ok?<CircleCheck size={16} aria-hidden="true"/>:<Clock3 size={16} aria-hidden="true"/>}{who} · {ok?t('approved','स्वीकृत','ఆమోదించారు'):t('not approved','स्वीकृति नहीं','ఆమోదం లేదు')}</li>)}
   </ul>
   <div className="row">
    <button onClick={()=>speak({kind:'OFFER',id:row.id,version:row.version,label:row.commodity})}>{t('Ask Wishu','Wishu से पूछें','Wishu ను అడగండి')}</button>
    {row.can_approve&&<button className="primary" onClick={()=>prepare(row,'approval')}>{t('Review terms','शर्तें जाँचें','నిబంధనలు చూడండి')}</button>}
    {row.consent_required&&<button onClick={()=>prepare(row,'partial-consent')}>{t('Review partial purchase','आंशिक खरीद जाँचें','పాక్షిక కొనుగోలు చూడండి')}</button>}
    {row.can_counter&&<button onClick={()=>{task.clear();setCounter(row)}}>{t('Counteroffer','जवाबी प्रस्ताव','ప్రతి ఆఫర్')}</button>}
    {row.can_reject&&<button onClick={()=>prepare(row,'reject')}>{t('Review rejection','अस्वीकृति जाँचें','తిరస్కరణ చూడండి')}</button>}
    {row.can_withdraw&&<button onClick={()=>prepare(row,'withdraw')}>{t('Review withdrawal','वापसी जाँचें','ఉపసంహరణ చూడండి')}</button>}
    {row.agreement_id&&<button onClick={()=>void task.run(async()=>setReceipt(await request('/agreements/'+row.agreement_id)))}>{t('View receipt','रसीद देखें','రసీదు చూడండి')}</button>}
   </div>
  </article>)}
  <div className="row">{cursor&&<button onClick={()=>setCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}
   {offers.data?.next_cursor&&<button onClick={()=>setCursor(offers.data!.next_cursor!)}>{t('Next offers','अगले प्रस्ताव','తదుపరి ఆఫర్లు')}</button>}</div>
  {counter&&<Dialog title={t('Propose new terms','नई शर्तें रखें','కొత్త నిబంధనలు సూచించండి')} close={()=>{task.clear();setCounter(undefined)}}><ErrorBox error={task.error}/>
  <TermsForm label={t('Review counteroffer','जवाबी प्रस्ताव जाँचें','ప్రతి ఆఫర్ చూడండి')} initial={counter.terms} busy={task.busy} submit={body=>prepare(counter,'counter',body)}/></Dialog>}
  {receipt&&<Dialog title={t('Agreement receipt','समझौते की रसीद','ఒప్పంద రసీదు')} close={()=>setReceipt(undefined)}><p>{t('Agreement','समझौता','ఒప్పందం')} {receipt.id}</p><Fields data={receipt}/></Dialog>}
 </section>
}
export function SupplySearch({epoch,review,speak}:{epoch:number;review:(r:Review)=>void;speak:(s:Selection)=>void}){
 const t=useT(),rows=useOptions<Data>('/marketplace/listings?limit=100',epoch),task=useAction()
 const [chosen,setChosen]=useState<Data>()
 return <section className="stack"><h2>{t('Available produce','उपलब्ध उपज','అందుబాటులో ఉన్న పంట')}</h2><ErrorBox error={rows.error} retry={rows.refresh}/>
  {rows.data?.items.length===0&&<p>{t('No produce is currently published.','अभी कोई उपज प्रकाशित नहीं है।','ప్రస్తుతం ఏ పంట ప్రచురించబడలేదు.')}</p>}
  {rows.data?.items.map(row=><article className="card" data-testid={'listing-'+row.id} key={row.id}><h3>{row.commodity}</h3><p>{row.seller_name} · {row.office_name}, {row.district}</p>
   <p>{kg(row.remaining_qty_kg)} · {money(row.ask_rate_paise_per_kg)} / kg</p>
   <button onClick={()=>speak({kind:'LISTING',id:row.id,version:row.version,label:row.commodity})}>{t('Ask Wishu','Wishu से पूछें','Wishu ను అడగండి')}</button>
   <small>{t('Ready','तैयार','సిద్ధం')} {date(row.ready_on)} · {t(`available until ${date(row.available_until)}`,`${date(row.available_until)} तक उपलब्ध`,`${date(row.available_until)} వరకు అందుబాటులో`)}</small>
   <button onClick={()=>{task.clear();setChosen(row)}}>{t('Prepare independent offer','स्वतंत्र प्रस्ताव तैयार करें','స్వతంత్ర ఆఫర్ సిద్ధం చేయండి')}</button></article>)}
  {chosen&&<Dialog title={t(`Offer for ${chosen.commodity}`,`${chosen.commodity} के लिए प्रस्ताव`,`${chosen.commodity} కోసం ఆఫర్`)} close={()=>{task.clear();setChosen(undefined)}}>
   <p>{t('This purchase is independent of any procurement goal.','यह खरीद किसी भी खरीद लक्ष्य से स्वतंत्र है।','ఈ కొనుగోలు ఏ కొనుగోలు లక్ష్యానికి సంబంధం లేనిది.')}</p><ErrorBox error={task.error}/>
   <TermsForm label={t('Review offer','प्रस्ताव जाँचें','ఆఫర్ చూడండి')} initial={{...chosen,qty_kg:chosen.remaining_qty_kg,rate_paise_per_kg:chosen.ask_rate_paise_per_kg,pickup:chosen.earliest_pickup}}
    busy={task.busy} submit={body=>void task.run(async()=>{
     const r=await request<Review>('/offers/standalone-review',{...body,listing_id:chosen.id,independent:true})
     setChosen(undefined);review(r)
    })}/>
  </Dialog>}
 </section>
}
