import {useState} from 'react'
import {ArrowRight,RefreshCw,Mic,Handshake,CircleCheck,Send,Repeat2,Megaphone,UserCheck,Clock3,Compass} from 'lucide-react'
import {request,useAction,useQuery,type Page} from '../api'
import {useT} from '../i18n'
import {Dialog,ErrorBox,Loading,date,kg,money,statusText} from '../components/ui'
import {Allocation,Badge,Figures,TermLine,termFigures} from '../components/commerce'
import {Fields,type Data} from './Review'
import {Market,ProduceSummary} from './Market'
import type {OpenReview} from './Goals'
import type {Me} from '../auth/types'
import {BeyondAgreement} from './Ecosystem'

type Navigate=(screen:string)=>void
type Translate=ReturnType<typeof useT>

function eventInfo(t:Translate,type:string){
 const map:Record<string,[string,typeof Send]>={
  SUBMITTED:[t('Offer submitted','प्रस्ताव भेजा गया','ఆఫర్ పంపబడింది'),Send],
  PENDING_OTHER_PARTY:[t('Your approval recorded · waiting for the other party','आपकी स्वीकृति दर्ज · दूसरे पक्ष की प्रतीक्षा','మీ ఆమోదం నమోదైంది · అవతలి పక్షం కోసం వేచి ఉంది'),Clock3],
  COMMITTED:[t('Agreement committed','समझौता दर्ज हुआ','ఒప్పందం నమోదైంది'),CircleCheck],
  CONSENT_GRANTED:[t('Independent consent recorded','स्वतंत्र सहमति दर्ज','స్వతంత్ర సమ్మతి నమోదైంది'),UserCheck],
  PUBLISH_LISTING:[t('Produce published','उपज प्रकाशित','పంట ప్రచురించబడింది'),Megaphone],
  CLOSE_LISTING:[t('Listing closed','बिक्री बंद की गई','ప్రకటన మూసివేయబడింది'),Handshake],
  REPLACE_LISTING:[t('Listing replaced','बिक्री बदली गई','ప్రకటన మార్చబడింది'),Repeat2],
  RENEW_LISTING:[t('Listing renewed','बिक्री की अवधि बढ़ाई गई','ప్రకటన గడువు పొడిగించబడింది'),Clock3],
  COUNTERED:[t('Counteroffer made','जवाबी प्रस्ताव दिया','ప్రతిపాదన మార్పు చేశారు'),Repeat2],
  REJECTED:[t('Offer rejected','प्रस्ताव अस्वीकार किया गया','ఆఫర్ తిరస్కరించబడింది'),Handshake],
  WITHDRAWN:[t('Offer withdrawn','प्रस्ताव वापस लिया गया','ఆఫర్ ఉపసంహరించబడింది'),Handshake],
  OFFER_CANCELLED:[t('Offer cancelled','प्रस्ताव रद्द हुआ','ఆఫర్ రద్దు చేయబడింది'),Handshake],
  DEMAND_PUBLISHED:[t('Public request published','सार्वजनिक माँग प्रकाशित','బహిరంగ అభ్యర్థన ప్రచురించబడింది'),Megaphone],
  DEMAND_CLOSED:[t('Public request closed','सार्वजनिक माँग बंद','బహిరంగ అభ్యర్థన మూసివేయబడింది'),Handshake],
  VOICE_EVIDENCE_READ:[t('Decision recording opened','निर्णय रिकॉर्डिंग खोली गई','నిర్ణయ రికార్డింగ్ తెరవబడింది'),Handshake],
  VOICE_HOLD:[t('Decision recording held','निर्णय रिकॉर्डिंग रोकी गई','నిర్ణయ రికార్డింగ్ నిలిపివేయబడింది'),Clock3],
  VOICE_RELEASE:[t('Decision recording released','निर्णय रिकॉर्डिंग मुक्त की गई','నిర్ణయ రికార్డింగ్ విడుదలైంది'),Handshake],
  VOICE_INTERRUPTED:[t('Voice confirmation interrupted','आवाज़ की पुष्टि बाधित हुई','వాయిస్ నిర్ధారణ అంతరాయం'),Clock3],
  VOICE_PURGED:[t('Decision recording expired','निर्णय रिकॉर्डिंग समाप्त हुई','నిర్ణయ రికార్డింగ్ గడువు ముగిసింది'),Clock3],
 }
 return map[type]??[type.replaceAll('_',' ').toLowerCase(),Handshake] as const
}

export function Receipt({data}:{data:Data}){
 const t=useT()
 return <div className="stack" data-testid="agreement-receipt">
  <div className="receipt-head"><Badge tone="brand"><CircleCheck size={14} aria-hidden="true"/>{t('Recorded agreement','दर्ज समझौता','నమోదైన ఒప్పందం')}</Badge>
   {data.committed_at&&<small>{date(data.committed_at)}</small>}</div>
  <Figures items={termFigures(t,data.terms??data)}/>
  {data.terms&&<dl className="facts receipt-terms">
   {data.buyer&&<div><dt>{t('Buyer','खरीदार','కొనుగోలుదారు')}</dt><dd>{data.buyer}</dd></div>}
   {data.seller&&<div><dt>{t('Farmer','किसान','రైతు')}</dt><dd>{data.seller}</dd></div>}
   <div><dt>{t('Crop','फ़सल','పంట')}</dt><dd>{[data.commodity??data.terms.commodity,data.variety??data.terms.variety,data.declared_grade??data.terms.declared_grade].filter(v=>typeof v==='string'&&v).join(' · ')}</dd></div>
   <div><dt>{t('Collection','संग्रह','సేకరణ')}</dt><dd>{[data.terms.pickup&&date(data.terms.pickup),typeof data.locality==='string'&&data.locality,data.terms.pickup_mode&&String(data.terms.pickup_mode).replaceAll('_',' ').toLowerCase()].filter(Boolean).join(' · ')}</dd></div>
   <div><dt>{t('Terms version','शर्त संस्करण','నిబంధన సంస్కరణ')}</dt><dd>v{data.terms.terms_version}</dd></div>
   {data.id&&<div><dt>{t('Reference','संदर्भ','సూచిక')}</dt><dd className="mono">{String(data.id).slice(0,8).toUpperCase()}</dd></div>}
  </dl>}
  <p className="notice">{t('This records agreed terms only. It is not proof of payment, delivery, tax compliance or verified quality.','यह केवल सहमत शर्तों का रिकॉर्ड है। यह भुगतान, डिलीवरी, कर अनुपालन या जाँची गुणवत्ता का प्रमाण नहीं है।','ఇది అంగీకరించిన నిబంధనల రికార్డు మాత్రమే. చెల్లింపు, డెలివరీ, పన్ను అనుసరణ లేదా నాణ్యత ధృవీకరణకు రుజువు కాదు.')}</p>
  <details className="more"><summary>{t('All recorded fields','सभी दर्ज विवरण','అన్ని నమోదైన వివరాలు')}</summary><Fields data={data}/></details>
 </div>
}

export function Activity({go,epoch,orders=false}:{go:Navigate;epoch:number;orders?:boolean}){
 const t=useT(),[cursor,setCursor]=useState('')
 const q=useQuery<Page<Data>>((orders?'/agreements':'/activity')+(cursor?'?cursor='+cursor:''),epoch)
 const [receipt,view]=useState<Data>(),task=useAction()
 const open=(id:string)=>void task.run(async()=>view(await request('/agreements/'+id)))
 return <section className="stack">
  <div className="page-head"><div><p className="eyebrow">{t('My Workspace','मेरा कार्यक्षेत्र','నా వర్క్‌స్పేస్')}</p>
   <h1>{orders?t('Orders','ऑर्डर','ఆర్డర్లు'):t('Activity','गतिविधि','కార్యకలాపం')}</h1>
   {!orders&&<small>{t('Only recorded events from your own account.','केवल आपके खाते की दर्ज घटनाएँ।','మీ ఖాతాలో నమోదైన సంఘటనలు మాత్రమే.')}</small>}</div>
   <div className="row"><button onClick={q.refresh} data-testid="activity-refresh-button"><RefreshCw size={17} aria-hidden="true"/>{t('Refresh','ताज़ा करें','మళ్లీ చూడండి')}</button>
   {!orders&&<button onClick={()=>go('history')}>{t('My History','मेरा इतिहास','నా చరిత్ర')}</button>}</div></div>
  <ErrorBox error={q.error||task.error}/>{q.loading&&<Loading/>}
  {q.data?.items.length===0&&<article className="card empty">{t('No records yet.','अभी कोई रिकॉर्ड नहीं है।','ఇంకా రికార్డులు లేవు.')}</article>}
  <ol className="timeline">{q.data?.items.map(r=>{
   if(orders)return <li key={r.id} className="card order-row" data-testid="order-row">
    <div className="spread"><h3>{r.commodity}</h3><small>{date(r.committed_at)}</small></div>
    <TermLine d={r.terms??r} testid="order-terms"/>
    <button disabled={task.busy} onClick={()=>open(r.id)}>{t('View receipt','रसीद देखें','రసీదు చూడండి')}</button></li>
   const [label,Icon]=eventInfo(t,r.event_type),payload:Data=r.safe_payload??{}
   return <li key={r.id} className="event" data-testid="activity-event">
    <span className="event-icon" aria-hidden="true"><Icon size={18}/></span>
    <div className="stack compact">
     <div className="spread"><strong>{label}</strong><small>{date(r.created_at)}</small></div>
     {(payload.commodity||payload.qty_kg)&&<p className="small">{[payload.commodity,payload.qty_kg!=null&&kg(payload.qty_kg),payload.total_paise!=null&&money(payload.total_paise)].filter(Boolean).join(' · ')}</p>}
     <details className="more"><summary>{t('Details','विवरण','వివరాలు')}</summary><Fields data={payload}/></details>
     {r.entity_kind==='AGREEMENT'?<button onClick={()=>open(r.entity_id)}>{t('View receipt','रसीद देखें','రసీదు చూడండి')}</button>:r.entity_kind==='OFFER'?<button onClick={()=>go('offers')}>{t('Offers','प्रस्ताव','ఆఫర్లు')}</button>:null}
    </div></li>
  })}</ol>
  <div className="row">{cursor&&<button onClick={()=>setCursor('')}>{t('Latest','नवीनतम','తాజావి')}</button>}{q.data?.next_cursor&&<button onClick={()=>setCursor(q.data!.next_cursor!)}>{t('Next','आगे','తదుపరి')}</button>}</div>
  {receipt&&<Dialog title={t('Agreement receipt','समझौता रसीद','ఒప్పంద రసీదు')} close={()=>view(undefined)}><Receipt data={receipt}/><BeyondAgreement note={false}/></Dialog>}
 </section>
}

export function Overview({me,epoch,go,review,talk}:{me:Me;epoch:number;go:Navigate;review:OpenReview;talk:()=>void}){
 const t=useT(),seller=me.role==='SELLER'
 const offers=useQuery<Page<Data>>('/offers',epoch),goals=useQuery<Page<Data>>(seller?null:'/buyer/goals',epoch)
 const recent=useQuery<Page<Data>>('/activity',epoch)
 const pending=offers.data?.items.filter(r=>r.state==='OPEN'&&(r.can_approve||r.consent_required))??[]
 return <div className="stack overview">
  <div className="page-head"><div><p className="eyebrow">{t('My Workspace','मेरा कार्यक्षेत्र','నా వర్క్‌స్పేస్')}</p><h1>{me.display_name}</h1>
   <small>{me.locality.office_name}, {me.locality.state}</small></div>
   <button onClick={talk} data-testid="overview-talk-button"><Mic size={18} aria-hidden="true"/>{t('Back to Wishu','Wishu पर लौटें','Wishu కి తిరిగి')}</button></div>
  <ErrorBox error={offers.error||goals.error||recent.error}/>
  <section className="stack" aria-labelledby="decisions-h">
   <div className="spread"><h2 id="decisions-h">{t('Offers awaiting you','आपकी प्रतीक्षा में प्रस्ताव','మీ కోసం వేచి ఉన్న ఆఫర్లు')}</h2><Badge tone={pending.length?'attention':'neutral'} testid="pending-count">{pending.length}</Badge></div>
   {offers.loading&&<Loading/>}
   {offers.data&&pending.length===0&&<p className="card empty">{t('Nothing is waiting for you right now.','अभी आपके लिए कुछ लंबित नहीं है।','ప్రస్తుతం మీ కోసం ఏదీ వేచి లేదు.')}</p>}
   <div className="decision-grid">{pending.map(r=><article className="card decision" key={r.id} data-testid="pending-decision">
    <div className="card-head"><div><p className="eyebrow">{seller?r.buyer:r.seller}</p><h3>{r.commodity}</h3></div><Badge tone="attention"><Clock3 size={14} aria-hidden="true"/>{date(r.terms.expires_at)}</Badge></div>
    <Figures items={termFigures(t,r.terms)}/>
    <button className="primary" onClick={()=>go('offers')}>{t('Review offer','प्रस्ताव जाँचें','ఆఫర్ చూడండి')}<ArrowRight size={18} aria-hidden="true"/></button></article>)}</div>
  </section>
  <div className="overview-grid">
   <section className="stack">
    {seller?<ProduceSummary epoch={epoch} review={review} go={go}/>:<article className="card stack">
     <div className="spread"><h2>{t('Your goals','आपके लक्ष्य','మీ లక్ష్యాలు')}</h2><button onClick={()=>go('goals')}>{t('My Plan','मेरी योजना','నా ప్రణాళిక')}<ArrowRight size={16} aria-hidden="true"/></button></div>
     {goals.data?.items.length===0&&<p>{t('No goals yet. Tell Wishu what you want to buy.','अभी कोई लक्ष्य नहीं। Wishu को बताएँ क्या खरीदना है।','ఇంకా లక్ష్యాలు లేవు. ఏమి కొనాలో Wishu కి చెప్పండి.')}</p>}
     {goals.data?.items.slice(0,4).map(g=><div key={g.id} className="goal-row" data-testid="overview-goal">
      <div className="spread"><strong>{g.commodity} · {kg(g.qty_kg)}</strong><Badge>{statusText(t,g.status)}</Badge></div>
      <Allocation of={g.qty_kg} label={g.commodity} parts={[
       {value:g.progress.committed_qty_kg??0,tone:'seg-0',label:t('Agreed','सहमत','ఒప్పందం')},
       {value:g.progress.pending_qty_kg??0,tone:'seg-pending',label:t('Pending','लंबित','పెండింగ్')},
       {value:g.progress.remaining_qty_kg??0,tone:'seg-empty',label:t('Remaining','बाकी','మిగిలినది')}]}/></div>)}
    </article>}
   </section>
   <section className="card stack" aria-labelledby="recent-h">
    <div className="spread"><h2 id="recent-h">{t('Recent activity','हाल की गतिविधि','ఇటీవలి కార్యకలాపం')}</h2><button onClick={()=>go('activity')}>{t('All','सभी','అన్నీ')}<ArrowRight size={16} aria-hidden="true"/></button></div>
    {recent.data?.items.length===0&&<p>{t('No records yet.','अभी कोई रिकॉर्ड नहीं है।','ఇంకా రికార్డులు లేవు.')}</p>}
    <ol className="timeline compact">{recent.data?.items.slice(0,5).map(r=>{const [label,Icon]=eventInfo(t,r.event_type);return <li key={r.id} className="event">
     <span className="event-icon" aria-hidden="true"><Icon size={16}/></span><div><strong>{label}</strong><small>{date(r.created_at)}</small></div></li>})}</ol>
   </section>
  </div>
  {seller&&<Market me={me}/>}
  <button className="card eco-teaser" onClick={()=>go('ecosystem')} data-testid="overview-ecosystem-link">
   <Compass size={22} aria-hidden="true"/><span><strong>{t('MandiVoice Ecosystem','MandiVoice इकोसिस्टम','MandiVoice ఎకోసిస్టమ్')}</strong>
   <small>{t('Logistics, payments, quality and more — planned, not active yet.','लॉजिस्टिक्स, भुगतान, गुणवत्ता और अधिक — योजना में, अभी सक्रिय नहीं।','లాజిస్టిక్స్, చెల్లింపులు, నాణ్యత మరిన్ని — ప్రణాళికలో ఉన్నాయి, ఇంకా సక్రియం కాలేదు.')}</small></span><ArrowRight size={18} aria-hidden="true"/></button>
 </div>
}
