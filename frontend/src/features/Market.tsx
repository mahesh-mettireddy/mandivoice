import {Rupees,paise,rupeeInput,parseRupees} from '../components/Rupees'
import {useState,type FormEvent} from 'react'
import {ArrowRight, Leaf, MapPin, Sprout} from 'lucide-react'
import {request,useAction,useCreate,useOptions,useQuery,type Page} from '../api'
import {ErrorBox,kg,money,date,Loading,statusText} from '../components/ui'
import {type Data,type Review} from './Review'
import type {Me,Locality} from '../auth/types'
import {useT} from '../i18n'

type ReviewProps = {epoch:number,review:(r:Review)=>void}
type Selector = {value:string;select:(id:string)=>void}
type Crop = {id:string;canonical_name:string;varieties:Array<{id:string;name:string}>}

export function Catalogue({value,select,variety}:{variety?:Selector}&Selector){
 const t=useT(), [filter,setFilter]=useState('')
 const query=useOptions<Crop>('/commodities?query='+encodeURIComponent(filter))
 const all=useOptions<Crop>(value&&filter?'/commodities?query=':null)
 const retained=all.data?.items.find(row=>row.id===value)
 const items=query.data?.items??[]
 const current=items.find(x=>x.id===value)
 const options=(current??retained)?.varieties??[]
 const crop=t('Crop','फसल','పంట')
 return <>
  <label>{t('Find a crop','फसल खोजें','పంట వెతకండి')}
   <input value={filter} maxLength={100} onChange={e=>setFilter(e.target.value)} placeholder={t('Search by crop name','फसल का नाम','పంట పేరు')}/>
  </label>
  <label>{crop}<select aria-label={crop} required value={value} onChange={e=>{select(e.target.value);variety?.select('')}}>
   <option value="">{t('Choose crop','फसल चुनें','పంట ఎంచుకోండి')}</option>
   {!current&&retained&&<option value={retained.id}>{retained.canonical_name}</option>}
   {items.map(row=><option key={row.id} value={row.id}>{row.canonical_name}</option>)}
  </select></label>
  {variety&&value&&<label>{t('Variety, if known','किस्म, यदि ज्ञात हो','తెలిస్తే రకం')}<select value={variety.value} onChange={e=>variety.select(e.target.value)}>
    <option value="">{t('Unspecified','निर्दिष्ट नहीं','పేర్కొనలేదు')}</option>
    {options.map(v=><option key={v.id} value={v.id}>{v.name}</option>)}
  </select></label>}
  <ErrorBox error={query.error||all.error} retry={()=>{query.refresh();all.refresh()}}/>
 </>
}

function Area({me,value,select,current}:{me:Me;current?:Data}&Selector){
 const t=useT(), [pin,setPin]=useState('')
 const matches=useQuery<Page<Locality>>(/^[1-9]\d{5}$/.test(pin)?'/localities?pin='+pin:null)
 const options = new Map<string,string>()
 options.set(me.locality_id,me.locality.office_name+', '+me.locality.district)
 if(current?.locality_id&&current.office_name)options.set(current.locality_id,current.office_name+', '+current.district)
 for(const place of matches.data?.items??[])options.set(place.id,place.office_name+', '+place.district)
 return <>
  <label>{t('Search other PIN (optional)','अन्य पिन खोजें (वैकल्पिक)','ఇతర పిన్ వెతకండి (ఐచ్ఛికం)')}
   <input value={pin} maxLength={6} inputMode="numeric" onChange={e=>{setPin(e.target.value);select('')}}/>
  </label>
  <ErrorBox error={matches.error} retry={matches.refresh}/>
  {matches.data&&!matches.data.items.length&&<small>{t('No matching directory entries.','पिन के लिए कोई स्थान नहीं मिला।','పిన్‌కి సరిపోలే ప్రాంతం లేదు.')}</small>}
  <label>{t('Trading locality','व्यापार का स्थान','వ్యాపార ప్రాంతం')}
   <select required value={value} onChange={e=>select(e.target.value)}>
    <option value="">{t('Choose a locality','स्थान चुनें','ప్రాంతం ఎంచుకోండి')}</option>
    {Array.from(options,([id,name])=><option key={id} value={id}>{name}</option>)}
   </select>
  </label>
 </>
}

function Guidance({crop,place,variety,grade='',brief=false}:{crop:string;place:string;variety:string;grade?:string;brief?:boolean}){
 const t=useT()
 const params=new URLSearchParams({commodity_id:crop,locality_id:place})
 if(variety)params.set('variety_id',variety)
 if(grade.trim())params.set('grade',grade.trim())
 const query=useQuery<Data>(crop&&place?'/market/references?'+params:null)
 if(query.loading)return <Loading/>
 if(query.error)return <ErrorBox error={query.error} retry={query.refresh}/>
 const values=query.data
 if(!values)return null
 if(values.prices.length===0)return <p className="notice">{t('No comparable report. You can still set your own price.','तुलनीय भाव उपलब्ध नहीं। अपना दाम स्वयं तय करें।','పోల్చదగిన ధర లేదు. మీ ధర మీరే నిర్ణయించవచ్చు.')}</p>
 const old=values.kind==='HISTORICAL'
 const status=old?t('Historical','पुराना','గత ధర'):values.kind==='LIVE'?t('New report','नई रिपोर्ट','కొత్త నివేదిక'):t('Recently cached','हाल की रिपोर्ट','ఇటీవలి నివేదిక')
 return <div className="stack compact">
  <div className="spread"><h3>{values.commodity}</h3>
    <strong className={old?'notice':'notice success'}>{status} · {values.age_days} {t('days old','दिन पहले','రోజుల క్రితం')}</strong>
  </div>
  <div className="row"><MapPin size={18}/>{values.geographic_scope==='STATE'?t('State-wide','पूरे राज्य में','రాష్ట్రవ్యాప్తంగా'):values.district} · {values.state} · {values.sample_count} {t('reports','रिपोर्ट','నివేదికలు')}</div>
  <small>{t('Wholesale references, not buyer offers. You choose your own price.','थोक मंडी भाव हैं, खरीदार के प्रस्ताव नहीं। दाम आप तय करें।','ఇవి టోకు ధరలు, కొనుగోలు ఆఫర్లు కావు. ధర మీరే నిర్ణయించండి.')}</small>
  {values.median_paise_per_kg!=null&&<strong>{t('Median of modal rates','प्रचलित भावों की मध्यिका','ప్రధాన ధరల మధ్యస్థం')} · {money(values.median_paise_per_kg)}/kg</strong>}
  <div className="record-grid">{values.prices.slice(0,brief?1:100).map((entry:Data)=><article className="card" key={entry.source_record_key}>
    <h3>{entry.market}</h3>
    <small>{entry.district} · {entry.variety??'—'} · {entry.grade??'—'}</small>
    <div className="spread"><div><small>{t('Minimum','न्यूनतम','కనిష్టం')}</small>{money(entry.min_paise_per_kg)}</div>
      <div><small>{t('Modal','प्रचलित','ప్రధాన ధర')}</small><strong>{money(entry.modal_paise_per_kg)}/kg</strong></div>
      <div><small>{t('Maximum','अधिकतम','గరిష్ఠం')}</small>{money(entry.max_paise_per_kg)}</div>
    </div>
    <small>{date(entry.observed_on)} · {entry.source}</small>
    <details><summary>{t('Source details','स्रोत विवरण','మూల వివరాలు')}</summary>
     <small>{entry.original_unit} · {entry.raw_min} / {entry.raw_modal} / {entry.raw_max}</small>
     <small>{t('Retrieved','प्राप्त','సేకరించిన సమయం')} {date(entry.retrieved_at)}</small>
     {String(entry.source_uri??'').startsWith('https://')&&<a href={entry.source_uri} rel="noreferrer" target="_blank">{entry.source_uri}</a>}
    </details>
  </article>)}</div>
  {(values.truncated||brief&&values.sample_count>1)&&<small>{t('Showing a selection of reports.','कुछ रिपोर्ट दिखाई गई हैं।','కొన్ని నివేదికలు చూపుతున్నాము.')}</small>}
 </div>
}

export function Market({me}:{me:Me}){
 const t=useT(),[crop,setCrop]=useState(''),[place,setPlace]=useState(me.locality_id),[variety,setVariety]=useState(''),[grade,setGrade]=useState('')
 return <section className="stack"><article className="card"><h2>{t('Market prices','मंडी भाव','మార్కెట్ ధరలు')}</h2>
  <div className="record-grid">
   <Catalogue value={crop} select={setCrop} variety={{value:variety,select:setVariety}}/>
   <label>{t('Grade, if known','श्रेणी, यदि ज्ञात हो','తెలిస్తే గ్రేడ్')}<input maxLength={80} value={grade} onChange={e=>setGrade(e.target.value)}/></label>
   <Area me={me} value={place} select={setPlace}/>
  </div>
  <Guidance crop={crop} variety={variety} place={place} grade={grade}/>
 </article></section>
}

function DraftSummary({row,review,edit}:{row:Data;review:ReviewProps['review'];edit:()=>void}){
 const task=useAction(), t=useT()
 const f=row.fields
 const complete=f.commodity_id&&f.qty_kg&&f.ask_rate_paise_per_kg&&f.ready_on&&f.pickup_mode&&f.locality_id&&f.available_until&&f.divisible!=null
 return <article className="card">
  <h3>{t('Draft','मसौदा','ముసాయిదా')} · {row.commodity??t('Unspecified crop','फसल चुनें','పంట ఎంచుకోండి')} {row.variety}</h3>
  <div>{kg(f.qty_kg)} · {money(f.ask_rate_paise_per_kg)}/kg · {row.office_name}</div>
  {complete?<strong>{t('Potential gross','संभावित सकल राशि','సంభావ్య స్థూల విలువ')} · {money(f.qty_kg*f.ask_rate_paise_per_kg)}</strong>:<small>{t('Complete details to publish','प्रकाशन के लिए विवरण भरें','ప్రచురించడానికి వివరాలు పూర్తి చేయండి')}</small>}
  <div className="row">
   {complete&&<button className="primary" disabled={task.busy} onClick={()=>void task.run(async()=>review(await request<Review>('/seller/drafts/'+row.id+'/publication-review',{expected_revision:row.version})))}>{t('Review publication','प्रकाशन की समीक्षा','ప్రచురణ సమీక్ష')}</button>}
   <button onClick={edit}>{t('Edit draft','मसौदा बदलें','ముసాయిదా సవరించండి')}</button>
  </div>
  <ErrorBox error={task.error}/>
 </article>
}

export function ProduceSummary({epoch,review,go}:ReviewProps&{go:(screen:string)=>void}){
 const t=useT(),drafts=useQuery<Page<Data>>('/seller/drafts',epoch),listings=useQuery<Page<Data>>('/seller/listings',epoch)
 const focus=drafts.data?.items.find(row=>row.fields.commodity_id&&row.fields.locality_id)?.fields??listings.data?.items[0]
 return <>
  {drafts.loading&&<Loading/>}
  <ErrorBox error={drafts.error||listings.error}/>
  {!!drafts.data?.items.length&&<section className="stack"><h2>{t('Needs your decision','आपका निर्णय चाहिए','మీ నిర్ణయం అవసరం')}</h2>
   <div className="record-grid">{drafts.data.items.slice(0,2).map(row=><DraftSummary key={row.id} row={row} review={review} edit={()=>go('produce')}/>)}</div>
  </section>}
  <section className="card">
   <div className="spread"><h2>{t('Market guidance','मंडी जानकारी','మార్కెట్ సమాచారం')}</h2><button className="plain" onClick={()=>go('market')}>{t('Check prices','भाव देखें','ధరలు చూడండి')}<ArrowRight size={16}/></button></div>
   {focus?<Guidance brief crop={focus.commodity_id} place={focus.locality_id} variety={focus.variety_id} grade={focus.declared_grade??''}/>:<p>{t('Compare wholesale reports by crop and location.','फसल और स्थान से थोक भाव की तुलना करें।','పంట, ప్రాంతం ప్రకారం టోకు ధరలు పోల్చండి.')}</p>}
  </section>
  <section className="card">
   <div className="spread"><h2>{t('Your recorded produce','आपकी दर्ज उपज','మీ పంటల వివరాలు')}</h2><button className="plain" onClick={()=>go('produce')}>{t('Manage','प्रबंधन','నిర్వహణ')}<ArrowRight size={16}/></button></div>
   {!listings.data?.items.length&&<button onClick={()=>go('produce')}><Sprout/>{t('Prepare a listing','उपज दर्ज करें','పంట నమోదు చేయండి')}</button>}
   {listings.data?.items.slice(0,3).map(row=><div className="spread" key={row.id}>
    <span className="row"><Leaf size={18}/>{row.commodity} {row.variety} · {kg(row.remaining_qty_kg)}</span>
    <strong>{money(row.ask_rate_paise_per_kg)}/kg · {statusText(t,row.status)}</strong>
   </div>)}
  </section>
 </>
}

const endOfDay=(input:FormDataEntryValue|null)=>new Date(String(input)+'T23:59:59+05:30').toISOString()
function indianDay(input:string){
 return input?new Date(Date.parse(input)+19800000).toISOString().slice(0,10):''
}

function ProduceForm({me,editing,review,done}:{me:Me;editing:Data;review:ReviewProps['review'];done:()=>void}){
 const t=useT(),task=useAction(),create=useCreate()
 const replace=editing.remaining_qty_kg!=null
 const f=editing.fields??editing
 const [crop,setCrop]=useState<string>(f.commodity_id??''), [variety,setVariety]=useState<string>(f.variety_id??'')
 const [place,setPlace]=useState<string>(f.locality_id??me.locality_id)
 const [qty,setQty]=useState<string>(String(replace?editing.remaining_qty_kg:f.qty_kg??''))
 const [rate,setRate]=useState<string>(rupeeInput(f.ask_rate_paise_per_kg))
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  const data=new FormData(e.currentTarget)
  void task.run(async()=>{
   const body={commodity_id:crop,variety_id:variety||null,locality_id:place,qty_kg:Number(qty),ask_rate_paise_per_kg:paise(rate,'rate'),
     pickup_mode:data.get('pickup_mode'),declared_grade:String(data.get('grade')||'').trim()||null,ready_on:data.get('ready'),
     available_until:endOfDay(data.get('until')),divisible:data.get('divisible')==='on'}
   if(replace)review(await request<Review>('/listings/'+editing.id+'/replace-review',{replacement:body,expected_revision:editing.version}))
   else if(editing.id)await request('/seller/drafts/'+editing.id,{...body,expected_revision:editing.version},{method:'PATCH'})
   else await create('/seller/drafts',body)
   done()
  })
 }
 return <form className="card" onSubmit={submit}>
  <h3>{replace?t('Replace listing','नई उपज से बदलें','నమోదు మార్చండి'):t('Private draft','निजी मसौदा','ప్రైవేట్ ముసాయిదా')}</h3>
  {replace&&<div className="notice">{t('Confirm actual stock again. This will close the old listing and cancel open offers.','वर्तमान मात्रा जाँचें। पुरानी सूची और उसके खुले प्रस्ताव बंद होंगे।','ప్రస్తుత నిల్వను సరిచూడండి. పాత నమోదు, పెండింగ్ ఆఫర్లు రద్దవుతాయి.')}</div>}
  <div className="record-grid">
   <Catalogue value={crop} select={setCrop} variety={{value:variety,select:setVariety}}/>
   <label>{t('Grade, if known','श्रेणी, यदि ज्ञात हो','తెలిస్తే గ్రేడ్')}<input name="grade" maxLength={80} defaultValue={f.declared_grade??''}/></label>
   <label>{t('Quantity in whole kg','मात्रा पूरे किलो में','పూర్తి కిలోలలో పరిమాణం')}<input name="qty" required type="number" min={1} step={1} max={1000000} value={qty} onChange={e=>setQty(e.target.value)}/></label>
   <label>{t('Asking price (₹/kg)','आपका दाम (₹/किलो)','మీ ధర (₹/కిలో)')}<Rupees kind="rate" name="price" required value={rate} onChange={e=>setRate(e.target.value)}/></label>
  </div>
  {parseRupees(rate,'rate')!==null&&<strong className="notice success">{money(paise(rate,'rate'))}/kg {Number.isInteger(+qty)&&+qty>0&&+qty<=1e6&&<> · {t('Potential gross','संभावित सकल राशि','సంభావ్య స్థూల విలువ')} {money(paise(rate,'rate')*+qty)}</>}</strong>}
  <div className="record-grid">
   <label>{t('Ready date in India','तैयार होने की तारीख','సిద్ధమయ్యే తేదీ')}<input name="ready" required type="date" defaultValue={f.ready_on??''}/></label>
   <label>{t('Available through date in India','अंतिम उपलब्ध तारीख','అందుబాటు చివరి తేదీ')}<input name="until" required type="date" defaultValue={indianDay(f.available_until)}/></label>
   <label>{t('Collection','संग्रह','సేకరణ')}<select name="pickup_mode" defaultValue={f.pickup_mode??'BUYER_PICKUP'}><option value="BUYER_PICKUP">{t('Buyer collects','खरीदार ले जाए','కొనుగోలుదారు సేకరణ')}</option><option value="SELLER_DELIVERY">{t('Seller delivers','विक्रेता पहुँचाए','విక్రేత డెలివరీ')}</option><option value="BOTH">{t('Either','दोनों','ఏదైనా')}</option></select></label>
   <Area me={me} value={place} select={setPlace} current={{...editing,locality_id:f.locality_id}}/>
  </div>
  <label className="check"><input name="divisible" type="checkbox" defaultChecked={f.divisible??false}/>{t('Allow purchase of part of this stock','आंशिक खरीद की अनुमति दें','కొంత భాగం కొనుగోలు చేయవచ్చు')}</label>
  {crop&&place&&<details><summary>{t('See local wholesale reports','स्थानीय थोक भाव देखें','స్థానిక టోకు ధరలు చూడండి')}</summary>
   <Guidance brief crop={crop} place={place} variety={variety}/>
  </details>}
  <ErrorBox error={task.error}/>
  <button className="primary" disabled={task.busy}>{replace?t('Review replacement','बदलाव की समीक्षा','మార్పు సమీక్ష'):t('Save private draft','निजी मसौदा सहेजें','ముసాయిదా భద్రపరచండి')}</button>
 </form>
}

function Listing({row,edit,review}:{row:Data;edit:()=>void;review:ReviewProps['review']}){
 const t=useT(),task=useAction(),[renew,setRenew]=useState(false)
 function requestReview(action:string,body:Data){
  void task.run(async()=>{
   review(await request<Review>('/listings/'+row.id+'/'+action+'-review',{expected_revision:row.version,...body}))
   setRenew(false)
  })
 }
 return <article className="card"><div className="spread"><h3>{row.commodity} {row.variety}</h3><small>{statusText(t,row.status)}</small></div>
  <p>{kg(row.remaining_qty_kg)} {t('available','उपलब्ध','అందుబాటులో ఉంది')} · {money(row.ask_rate_paise_per_kg)} / kg</p>
  <small>{row.office_name}, {row.district} · {date(row.ready_on)} – {date(row.available_until)}</small>
  {row.status==='PUBLISHED'&&<>
   <div className="row">
    <button disabled={task.busy} onClick={()=>setRenew(!renew)}>{renew?t('Cancel','रद्द','రద్దు'):t('Extend availability','अवधि बढ़ाएँ','గడువు పొడిగించండి')}</button>
    <button disabled={task.busy} onClick={edit}>{t('Replace listing','सूची बदलें','నమోదు మార్చండి')}</button>
    <button className="danger" disabled={task.busy} onClick={()=>requestReview('close',{})}>{t('Review closing listing','बंद करने की समीक्षा','ముగింపు సమీక్ష')}</button>
   </div>
   {renew&&<form className="stack" onSubmit={e=>{e.preventDefault();requestReview('renew',{available_until:endOfDay(new FormData(e.currentTarget).get('until'))})}}>
    <label>{t('Extend through','इस तारीख तक','చివరి తేదీ')}<input type="date" name="until" required min={indianDay(row.available_until)}/></label>
    <button disabled={task.busy}>{t('Review extension','विस्तार की समीक्षा','పొడిగింపు సమీక్ష')}</button>
   </form>}
   <ErrorBox error={task.error}/>
  </>}
 </article>
}

export function Produce({me,epoch,review}:ReviewProps&{me:Me}){
 const t=useT(), [editing,setEditing]=useState<Data>()
 const [draftCursor,setDraftCursor]=useState(''),[listingCursor,setListingCursor]=useState('')
 const drafts=useQuery<Page<Data>>('/seller/drafts'+(draftCursor?'?cursor='+draftCursor:''),epoch)
 const rows=useQuery<Page<Data>>('/seller/listings'+(listingCursor?'?cursor='+listingCursor:''),epoch)
 function edit(row:Data){setEditing(row);window.scrollTo(0,0)}
 return <section className="stack">
  <div className="spread"><h2>{t('Your produce','आपकी उपज','మీ పంటలు')}</h2><button className="primary" onClick={()=>setEditing(editing?undefined:{})}>{editing?t('Cancel','रद्द','రద్దు'):t('Add produce','उपज जोड़ें','పంట జోడించండి')}</button></div>
  {editing&&<ProduceForm key={editing.id??'new'} me={me} editing={editing} review={review} done={()=>{setEditing(undefined);setDraftCursor('');drafts.refresh()}}/>}
  <ErrorBox error={drafts.error||rows.error}/>
  {(drafts.loading||rows.loading)&&<Loading/>}
  {!!drafts.data?.items.length&&<div className="stack"><h3>{t('Private drafts','निजी मसौदे','ప్రైవేట్ ముసాయిదాలు')}</h3>
   <div className="record-grid">{drafts.data.items.map(row=><DraftSummary key={row.id} row={row} review={review} edit={()=>edit(row)}/>)}</div>
   <div className="row">{draftCursor&&<button onClick={()=>setDraftCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}
    {drafts.data?.next_cursor&&<button onClick={()=>setDraftCursor(drafts.data!.next_cursor!)}>{t('Next','आगे','తదుపరి')}</button>}</div></div>}
  <h3>{t('Listings','सूचियाँ','నమోదులు')}</h3>
  {rows.data?.items.length===0&&<p>{t('You have no published listings yet.','अभी कोई उपज प्रकाशित नहीं हुई है।','ఇంకా ప్రచురించిన పంటలు లేవు.')}</p>}
  <div className="record-grid">{rows.data?.items.map(row=><Listing key={row.id} row={row} review={review} edit={()=>edit(row)}/>)}</div>
  <div className="row">{listingCursor&&<button onClick={()=>setListingCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}
   {rows.data?.next_cursor&&<button onClick={()=>setListingCursor(rows.data!.next_cursor!)}>{t('Next','आगे','తదుపరి')}</button>}</div>
 </section>
}
