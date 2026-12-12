import {useT} from '../i18n'
import {useState,type FormEvent} from 'react'
import {request,useAction,useQuery,type Page} from '../api'
import {ErrorBox,kg,date,Loading} from '../components/ui'
import type {Me} from '../auth/types'
import {Catalogue} from './Market'
import type {Data,Review} from './Review'

export function Admin(){
 const t=useT(),[cursor,setCursor]=useState('')
 const stats=useQuery<Data>('/admin/stats'), requests=useQuery<Page<Data>>('/admin/requests?limit=20'+(cursor?'&cursor='+cursor:'')), providers=useQuery<Page<Data>>('/admin/providers')
 const labels:Record<string,string>={
  buyers:t('Buyers','खरीदार','కొనుగోలుదారులు'),sellers:t('Sellers','विक्रेता','అమ్మకందారులు'),
  listings:t('Active listings','सक्रिय उपज','క్రియాశీల ప్రకటనలు'),agreements:t('Agreements','समझौते','ఒప్పందాలు'),
  requests:t('Requests','अनुरोध','అభ్యర్థనలు'),failures:t('Server errors','सर्वर त्रुटियाँ','సర్వర్ లోపాలు'),
  wishu_requests:t('Wishu turns','Wishu संवाद','Wishu సంభాషణలు'),failure_percent:t('Error rate (%)','त्रुटि दर (%)','లోపాలు (%)'),
  p50_ms:'P50 (ms)',p95_ms:'P95 (ms)',market_date:t('Latest market report','नवीनतम मंडी रिपोर्ट','తాజా మార్కెట్ నివేదిక')
 }
 const fmt=(n:unknown)=>n==null?'—':Number(n).toLocaleString('en-IN',{maximumFractionDigits:2})
 const refresh=()=>{stats.refresh();requests.refresh();providers.refresh()}
 return <section className="stack">
  <div className="spread"><h1>{t('Operations','संचालन','నిర్వహణ')}</h1>
   <button onClick={refresh}>{t('Refresh','ताज़ा करें','మళ్లీ చూడండి')}</button></div>
  <p>{t('Traffic and provider metrics cover the last seven days.','अनुरोध और सेवा आँकड़े पिछले सात दिन के हैं।','అభ్యర్థనలు, సేవల గణాంకాలు గత ఏడు రోజులవి.')}</p>
  <ErrorBox error={stats.error||requests.error||providers.error} retry={refresh}/>
  {(stats.loading||requests.loading||providers.loading)&&<Loading/>}
  {stats.data&&<div className="record-grid">{Object.entries(stats.data).map(([label,value])=>
   <article className="card" key={label}><small>{labels[label]}</small><h2>{label==='market_date'?date(value):fmt(value)}</h2></article>)}</div>}
  <article className="card stack"><h2>{t('Provider activity','सेवा गतिविधि','సేవల వినియోగం')}</h2>
   {providers.data?.items.length===0&&<p>{t('No recorded provider requests.','कोई सेवा अनुरोध दर्ज नहीं है।','సేవా అభ్యర్థనలు లేవు.')}</p>}
   {providers.data?.items.map(row=><div key={row.provider}>
    <strong>{row.provider}</strong>
    <p>{labels.requests} {fmt(row.requests)} · {t('Failures','विफल','విఫలాలు')} {fmt(row.failures)} · {t('Fallbacks','वैकल्पिक प्रयास','ప్రత్యామ్నాయ ప్రయత్నాలు')} {fmt(row.fallbacks)} · P95 {fmt(row.p95_ms)} ms</p>
    <small>{t('Tokens in / out','टोकन इन / आउट','ఇన్ / అవుట్ టోకెన్లు')} {fmt(row.tokens_in)} / {fmt(row.tokens_out)} · {row.errors.join(', ')}</small>
   </div>)}
  </article>
  <article className="card stack"><h2>{t('Recent requests','हाल के अनुरोध','ఇటీవలి అభ్యర్థనలు')}</h2>
   {requests.data?.items.length===0&&<p>{t('No recorded requests.','कोई अनुरोध दर्ज नहीं है।','అభ్యర్థనలు లేవు.')}</p>}
   {requests.data?.items.map(row=><div key={row.id} style={{overflowWrap:'anywhere'}}>
    <div className="spread"><span>{row.route_kind}</span><strong className={row.status>=400?'danger':''}>{row.status} · {row.duration_ms} ms</strong></div>
    <small>{date(row.created_at)} · {row.request_id}</small>
   </div>)}
   <div className="row">
    {cursor&&<button onClick={()=>setCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}
    {requests.data?.next_cursor&&<button onClick={()=>setCursor(requests.data!.next_cursor!)}>{t('Next','आगे','తదుపరి')}</button>}
   </div>
  </article>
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
