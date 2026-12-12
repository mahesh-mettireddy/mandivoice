import {useState, type FormEvent} from 'react'
import {Plus,ShieldCheck,RefreshCw} from 'lucide-react'
import {request,useAction,useCreate,useQuery,type Page} from '../api'
import type {GoalInput, GoalOffer} from '../api/procurement'
import {date,Dialog,ErrorBox,kg,money,Loading} from '../components/ui'
import {useT} from '../i18n'
import type {Me} from '../auth/types'
import {Catalogue} from './Market'
import type {Review, Data} from './Review'
import {TermsForm} from './Offers'
type Input=GoalInput
type Goal=Input & {
 id:string;revision:number;commodity:string|null;variety:string|null;localities:{id:string;office_name:string}[];suppliers:{id:string;display_name:string}[]
 progress:{committed_qty_kg:number;committed_paise:number;remaining_qty_kg:number;remaining_budget_paise:number|null;pending_qty_kg:number;pending_paise:number}
}
type Lot={listing_id:string;seller_id:string;seller_name:string;stock_kg:number;rate_paise_per_kg:number;office_name:string;district:string;state:string;ready_on:string;available_until:string;eligibility:string;reason:string;variety?:string;declared_grade?:string}
type Selected=Lot&{qty_kg:number;total_paise:number}
type Plan={goal:Goal;qty_kg:number;total_paise:number;shortage_kg:number;extra_budget_paise:number|null;supply_gap_kg:number;budget_gap_kg:number;unused_budget_paise:number|null;selected:Selected[];considered:Lot[]}
export type OpenReview=(r:Review,after?:(outcome:Data)=>void)=>void
type Props={me:Me;review:OpenReview;epoch:number}
const base='/buyer/goals'
export function paise(input:string){
 const [whole,fraction='']=input.split('.')
 return Number(whole+fraction.padEnd(2,'0'))
}
function GoalForm({initial,me,save,busy}:{initial?:Goal,me:Me,save:(body:Input)=>void,busy:boolean}){
 const t=useT(),[crop,setCrop]=useState(initial?.commodity_id??'')
 const [budget,setBudget]=useState<Input['budget_mode']>(initial?.budget_mode??'UNKNOWN')
 const [suppliers,setSuppliers]=useState<Input['supplier_mode']>(initial?.supplier_mode??'ANY')
 const [scope,setScope]=useState(initial?.locality_scope?.mode??'UNKNOWN')
 const [policy,setPolicy]=useState(initial?.grade_policy?.mode??'UNKNOWN')
 const lots=useQuery<Page<Data>>('/marketplace/listings?limit=100'+(crop?'&commodity_id='+crop:''))
 const listing=lots.data?.items??[]
 const places=new Map([...listing.map(l=>[l.locality_id,l.office_name+', '+l.district] as const),...[me.locality,...(initial?.localities??[])].map(l=>[l.id,l.office_name] as const)])
 const sellers=new Map([...listing.map(l=>[l.seller_id,l.seller_name] as const),...(initial?.suppliers??[]).map(s=>[s.id,s.display_name] as const)])
 const varieties=useQuery<Page<Data>>(crop?'/commodities?query='+encodeURIComponent(initial?.commodity_id===crop?initial.commodity??'':''):null)
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const f=new FormData(e.currentTarget),v=(name:string)=>String(f.get(name)??'')
  const status=(e.nativeEvent as SubmitEvent).submitter?.getAttribute('value')==='draft'?'DRAFT':'ACTIVE'
  save({commodity_id:crop,qty_kg:Number(v('qty_kg')),budget_mode:budget,budget_paise:budget==='CAPPED'?paise(v('budget')):null,
   variety_id:v('variety_id')||null,locality_scope:{mode:scope,locality_ids:f.getAll('locality').map(String)},supplier_mode:suppliers,
   supplier_ids:f.getAll('seller').map(String),needed_by:v('needed_by')||null,pickup_mode:(v('pickup_mode')||null) as Input['pickup_mode'],
   grade_policy:{mode:policy,grade:v('grade')||null},allow_multiple:v('allow_multiple')?v('allow_multiple')==='YES':null,status})
 }
 const choose=t('Choose','चुनें','ఎంచుకోండి')
 return <form className="stack card" onSubmit={submit}>
 <h2>{initial?t('Revise goal','लक्ष्य बदलें','లక్ష్యం మార్చండి'):t('New goal','नया लक्ष्य','కొత్త లక్ష్యం')}</h2>
 <div className="form-grid">
 <Catalogue value={crop} select={setCrop}/>
 <label>{t('Variety','किस्म','రకం')}<select name="variety_id" key={crop} defaultValue={initial?.commodity_id===crop?initial.variety_id??'':''}>
 <option value="">{t('Any variety','सभी किस्में','ఏ రకమైనా')}</option>
 {varieties.data?.items.find(c=>c.id===crop)?.varieties?.map((r:Data)=><option key={r.id} value={r.id}>{r.name}</option>)}
 </select></label>
 <label>{t('Whole kilograms','पूरे किलो','పూర్తి కిలోలు')}<input type="number" min="1" max="1000000" name="qty_kg" defaultValue={initial?.qty_kg??''} required/></label>
 <label>{t('Needed by','इस तारीख तक','అవసరమైన తేదీ')}<input type="date" name="needed_by" defaultValue={initial?.needed_by??''}/></label>
 <label>{t('Maximum goods cost','माल की अधिकतम लागत','సరుకు గరిష్ఠ వ్యయం')}<select name="budget_mode" value={budget} onChange={e=>setBudget(e.target.value as typeof budget)}>
 <option value="UNKNOWN">{t('Unspecified','तय नहीं','నిర్ణయించలేదు')}</option><option value="CAPPED">{t('Set a cap','सीमा तय करें','పరిమితి')}</option><option value="UNLIMITED">{t('No limit','कोई सीमा नहीं','పరిమితి లేదు')}</option></select></label>
 {budget==='CAPPED'&&<label>{t('Private limit (₹)','निजी सीमा (₹)','వ్యక్తిగత పరిమితి (₹)')}<input name="budget" required inputMode="decimal" pattern="[0-9]{1,11}([.][0-9]{1,2})?" defaultValue={initial?.budget_paise==null?'':(initial.budget_paise/100).toFixed(2)}/></label>}
 <label>{t('Source area','खरीद क्षेत्र','కొనుగోలు ప్రాంతం')}<select name="locality_scope" value={scope} onChange={e=>setScope(e.target.value as typeof scope)}><option value="UNKNOWN">{choose}</option><option value="ANY">{t('Any area','सभी क्षेत्र','అన్ని ప్రాంతాలు')}</option><option value="ONLY">{t('Selected places','चुने क्षेत्र','ఎంచుకున్న ప్రాంతాలు')}</option></select></label>
 {scope==='ONLY'&&<fieldset>{Array.from(places,([id,label])=><label key={id} className="check"><input type="checkbox" name="locality" value={id} defaultChecked={initial?.locality_scope?.locality_ids?.includes(id)}/>{label}</label>)}</fieldset>}
 <label>{t('Suppliers','विक्रेता','సరఫరాదారులు')}<select name="supplier_mode" value={suppliers} onChange={e=>setSuppliers(e.target.value as typeof suppliers)}><option value="ANY">{t('Any seller','कोई भी','ఎవరైనా')}</option><option value="ONLY">{t('Only selected','केवल चयनित','ఎంచుకున్నవారే')}</option><option value="EXCLUDE">{t('Exclude selected','चयनित को हटाएँ','ఎంచుకున్నవారు వద్దు')}</option></select></label>
 {suppliers!=='ANY'&&<fieldset>{Array.from(sellers,([id,label])=><label key={id} className="check"><input type="checkbox" name="seller" value={id} defaultChecked={initial?.supplier_ids?.includes(id)}/>{label} · {id.slice(0,6)}</label>)}</fieldset>}
 <label>{t('Collection','माल प्राप्ति','సేకరణ')}<select name="pickup_mode" defaultValue={initial?.pickup_mode??''}><option value="">{choose}</option><option value="BUYER_PICKUP">{t('I collect','खुद लूँगा','నేను తీసుకుంటాను')}</option><option value="SELLER_DELIVERY">{t('Seller delivers','विक्रेता पहुँचाएगा','రైతు అందిస్తారు')}</option><option value="BOTH">{t('Either','कोई भी','ఏదైనా')}</option></select></label>
 <label>{t('Quality','गुणवत्ता','నాణ్యత')}<select name="grade_mode" value={policy} onChange={e=>setPolicy(e.target.value as typeof policy)}><option value="UNKNOWN">{choose}</option><option value="ANY">{t('Any, including unverified','असत्यापित सहित सभी','ధ్రువీకరించనివి కూడా')}</option><option value="EXACT">{t('Exact grade','खास ग्रेड','నిర్దిష్ట గ్రేడ్')}</option></select></label>
 {policy==='EXACT'&&<label>{t('Grade','ग्रेड','గ్రేడ్')}<input name="grade" required maxLength={100} defaultValue={initial?.grade_policy?.grade??''}/></label>}
 <label>{t('Allow multiple lots?','एक से ज़्यादा लॉट?','అనేక లాట్లు?')}<select name="allow_multiple" defaultValue={initial?.allow_multiple==null?'':initial.allow_multiple?'YES':'NO'}><option value="">{choose}</option><option value="YES">{t('Yes','हाँ','అవును')}</option><option value="NO">{t('No','नहीं','లేదు')}</option></select></label>
 </div><ErrorBox error={lots.error||varieties.error}/>
 <small>{t('Confirm the date, scope, budget, quality and collection before planning. Sellers cannot see your budget.','योजना के लिए सभी शर्तें चुनें। आपका बजट निजी है।','ప్రణాళికకు అన్ని షరతులు ఎంచుకోండి. మీ బడ్జెట్ గోప్యం.')}</small>
 <div className="row"><button className="primary" disabled={busy}>{initial?.status==='ACTIVE'?t('Preview changes','बदलाव देखें','మార్పులు చూడండి'):t('Save and plan','सहेजें और योजना बनाएँ','సేవ్ చేసి ప్లాన్ చేయండి')}</button>
 {initial?.status!=='ACTIVE'&&<button value="draft" disabled={busy}>{t('Save draft','मसौदा सहेजें','చిత్తుప్రతి సేవ్')}</button>}</div></form>
}
function Summary({plan}:{plan:Plan}){
 const t=useT()
 return <div className="stack compact"><div className="record-grid">
 <div><small>{t('Available plan','उपलब्ध','అందుబాటు')}</small><h3>{kg(plan.qty_kg)}</h3></div>
 <div><small>{t('Goods cost','माल की लागत','సరుకు ఖర్చు')}</small><h3>{money(plan.total_paise)}</h3></div>
 <div><small>{t('Unused budget','बचा बजट','మిగిలిన బడ్జెట్')}</small><h3>{money(plan.unused_budget_paise)}</h3></div></div>
 {plan.shortage_kg>0&&<div className="notice"><div><b>{kg(plan.shortage_kg)} {t('short','कम','తక్కువ')}</b>
 <p>{t('Supply gap','आपूर्ति में कमी','సరఫరా లోటు')} {kg(plan.supply_gap_kg)} · {t('Budget gap','बजट से कमी','బడ్జెట్ లోటు')} {kg(plan.budget_gap_kg)}</p>
 {!!plan.extra_budget_paise&&<p>{t('Extra budget needed','अतिरिक्त बजट','అదనపు బడ్జెట్')} {money(plan.extra_budget_paise)}</p>}</div></div>}
 </div>
}
function GoalSummary({goal:g}:{goal:Goal}){
 const t=useT(),p=g.progress
 return <><div className="spread"><h3>{g.commodity??t('Unspecified crop','फ़सल तय नहीं','పంట నిర్ణయించలేదు')} · {kg(g.qty_kg)}</h3><small>{g.status} · {date(g.needed_by)}</small></div>
 <p>{t('Agreed','सहमति','ఒప్పందం')} {kg(p.committed_qty_kg)} · {money(p.committed_paise)}</p>
 {g.qty_kg&&<progress max={g.qty_kg} value={p.committed_qty_kg} aria-label={t('Agreed quantity','सहमत मात्रा','ఒప్పంద పరిమాణం')}/>}
 <p>{t('Remaining','शेष','మిగిలినది')} {kg(p.remaining_qty_kg)} · {g.budget_mode==='CAPPED'?money(p.remaining_budget_paise):g.budget_mode}</p>
 <small>{t('Pending offers','लंबित प्रस्ताव','పెండింగ్ ఆఫర్లు')} {kg(p.pending_qty_kg)} · {money(p.pending_paise)}</small></>
}
export function Goals({me,epoch,review}:Props){
 const t=useT(),goals=useQuery<Page<Goal>>(base,epoch),task=useAction(),create=useCreate()
 const [active,setActive]=useState<Goal>(),[editing,edit]=useState(false),[plan,setPlan]=useState<Plan>(),[preview,setPreview]=useState<{body:Input;plan:Plan}>()
 const [lot,choose]=useState<Selected>(),[allowed,allow]=useState<GoalOffer>()
 const path=base+'/'+active?.id
 async function load(g:Goal){
  setPlan(undefined);setPreview(undefined);allow(undefined);edit(false);setActive(g)
  if(g.status==='ACTIVE')setPlan(await request<Plan>(base+'/'+g.id+'/plan',{}))
 }
 async function save(body:Input){
  if(active?.status==='ACTIVE'){
   setPreview({body,plan:await request<Plan>(path+'/recovery-preview',{patch:body,expected_revision:active.revision})})
   edit(false);return
  }
  const goal=active?await request<Goal>(path,{...body,expected_revision:active.revision},{method:'PATCH'}):await create<Goal>(base,body)
  goals.refresh();await load(goal)
 }
 function submitOffer(terms:Data){
  if(!active||!lot)return
  const body={qty_kg:terms.qty_kg,rate_paise_per_kg:terms.rate_paise_per_kg,pickup:terms.pickup,listing_id:lot.listing_id,expected_revision:active.revision}
  const partial=body.qty_kg<active.progress.remaining_qty_kg
  void task.run(async()=>{
   const r=await request<Review>(path+(partial?'/partial-consent-review':'/offer-review'),body)
   choose(undefined)
   review(r,result=>{if(partial&&result.consent_id)allow({...body,consent_id:result.consent_id});else if(result.offer_id)setPlan(undefined)})
  })
 }
 return <section className="stack">
 <div className="spread"><h1>{t('My Plan','मेरी योजना','నా ప్రణాళిక')}</h1><button onClick={()=>{task.clear();setActive(undefined);edit(!editing);setPlan(undefined);setPreview(undefined);allow(undefined)}}>{!editing&&<Plus size={18}/>}{editing?t('Cancel','रद्द करें','రద్దు'):t('New goal','नया लक्ष्य','కొత్త లక్ష్యం')}</button></div>
 <small><ShieldCheck size={17} className="inline"/> {t('Private procurement plan. No stock or budget is reserved.','निजी योजना। माल या बजट आरक्षित नहीं होता।','వ్యక్తిగత ప్రణాళిక. సరుకు లేదా బడ్జెట్ రిజర్వ్ కాదు.')}</small>
 {editing&&<GoalForm me={me} initial={active} busy={task.busy} save={b=>void task.run(()=>save(b))}/>}
 <ErrorBox error={task.error||goals.error}/>
 {!editing&&active&&<article className="card"><GoalSummary goal={plan?.goal??active}/>
 <div className="row"><button disabled={task.busy} onClick={()=>void task.run(()=>load(active))}><RefreshCw size={15}/>{t('Refresh','ताज़ा करें','తాజాగా చూడండి')}</button>
 {active.status!=='CLOSED'&&<button onClick={()=>{setPreview(undefined);edit(true)}}>{t('Revise goal','लक्ष्य बदलें','లక్ష్యం మార్చండి')}</button>}
 <button onClick={()=>{setActive(undefined);setPlan(undefined);setPreview(undefined);allow(undefined)}}>{t('All goals','सभी लक्ष्य','అన్ని లక్ష్యాలు')}</button></div>
 {plan&&<><h3>{t('Current plan','वर्तमान योजना','ప్రస్తుత ప్రణాళిక')}</h3><Summary plan={plan}/></>}
 {preview&&<><h3>{t('Proposed plan','प्रस्तावित योजना','ప్రతిపాదిత ప్రణాళిక')}</h3><Summary plan={preview.plan}/>
 <p>{kg(preview.body.qty_kg)} · {preview.body.budget_mode==='CAPPED'?money(preview.body.budget_paise):preview.body.budget_mode} · {preview.body.supplier_mode}</p>
 <button className="primary" disabled={task.busy} onClick={()=>void task.run(async()=>{const goal=await request<Goal>(path,{...preview.body,expected_revision:active.revision},{method:'PATCH'});goals.refresh();await load(goal)})}>{t('Apply changes','बदलाव लागू करें','మార్పులు వర్తింపజేయండి')}</button><button onClick={()=>setPreview(undefined)}>{t('Keep current plan','वर्तमान योजना रखें','ప్రస్తుత ప్రణాళిక ఉంచండి')}</button></>}
 </article>}
 {allowed&&<article className="card"><h3>{t('Consent recorded. Offer not sent.','सहमति दर्ज हुई। प्रस्ताव नहीं भेजा।','సమ్మతి నమోదైంది. ఆఫర్ పంపలేదు.')}</h3>
 <button className="primary" disabled={task.busy} onClick={()=>void task.run(async()=>{const r=await request<Review>(path+'/offer-review',allowed);review(r,result=>{allow(undefined);if(result.offer_id)setPlan(undefined)})})}>{t('Review offer','प्रस्ताव जाँचें','ఆఫర్ పరిశీలించండి')}</button></article>}
 {active&&!editing&&plan&&!preview&&!allowed&&<>
 {plan.selected.map(l=><article className="card" key={l.listing_id}><h3>{l.seller_name} · {l.office_name}</h3><p>{kg(l.qty_kg)} × {money(l.rate_paise_per_kg)}/kg · <b>{money(l.total_paise)}</b></p><small>{date(l.ready_on)} — {date(l.available_until)} · {l.variety} {l.declared_grade}</small>
 <button onClick={()=>choose(l)}>{t('Prepare offer','प्रस्ताव तैयार करें','ఆఫర్ సిద్ధం చేయండి')}</button></article>)}
 <details className="card"><summary>{t('Supply considered','उपलब्ध माल','సరఫరా పరిశీలన')} ({plan.considered.length})</summary>
 {plan.considered.map(l=><p key={l.listing_id}>{l.seller_name} · {kg(l.stock_kg)} · {money(l.rate_paise_per_kg)}/kg · {l.eligibility} · {l.reason.replaceAll('_',' ')}</p>)}</details></>}
 {lot&&<Dialog title={lot.seller_name} close={()=>choose(undefined)}><ErrorBox error={task.error}/><TermsForm label={t('Review purchase','खरीद जाँचें','కొనుగోలు పరిశీలించండి')} initial={{...lot,pickup:lot.ready_on}} submit={submitOffer} busy={task.busy}/></Dialog>}
 {!active&&!editing&&<>
 {goals.loading&&<Loading/>}
 {goals.data?.items.length===0&&<p className="card">{t('No goals yet. Create one to compare available lots.','लॉट देखने के लिए लक्ष्य बनाएँ।','లాట్లు పోల్చడానికి లక్ష్యం సృష్టించండి.')}</p>}
 {goals.data?.items.map(g=><article key={g.id} className="card"><GoalSummary goal={g}/>
 <div className="row">{g.status!=='CLOSED'&&<button className="primary" disabled={task.busy} onClick={()=>void task.run(async()=>{await load(g);if(g.status==='DRAFT')edit(true)})}>{g.status==='ACTIVE'?t('View plan','योजना देखें','ప్రణాళిక చూడండి'):t('Edit draft','मसौदा बदलें','చిత్తుప్రతి మార్చండి')}</button>}
 <button disabled={task.busy} onClick={()=>void task.run(async()=>{const fresh=await create<Goal>(base+'/'+g.id+'/clone',{expected_revision:g.revision});goals.refresh();await load(fresh);edit(true)})}>{t('Repeat as draft','दोबारा बनाएँ','మళ్లీ సృష్టించు')}</button></div></article>)}</>}
 </section>
}
