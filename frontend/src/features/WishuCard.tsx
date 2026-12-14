import {History,CircleCheck,Clock3,MessageCircle} from 'lucide-react'
import {Amounts} from './Earnings'
import {BeyondAgreement} from './Ecosystem'
import {useT} from '../i18n'
import {Fields,actionLabel,fieldLabel,isShown,type Data,type Review} from './Review'
import {Allocation,Badge,Figures,PriceRange,Private,termFigures} from '../components/commerce'
import {date,kg,money,statusText} from '../components/ui'
import type {Me} from '../auth/types'

export type Selection={kind:'LISTING'|'OFFER';id:string;version:number;label:string}
export type TaskRef={kind:'PRODUCE_DRAFT'|'GOAL'|'QUOTE_BATCH';id:string;revision:number}
type Info='MARKET'|'STOCK'|'DEMAND'|'SUPPLY'|'PLAN'|'OFFER'|'RECEIPT'|'PROFILE'|'ACTIVITY'|'HISTORY'|'COMPARISON'
export type Card={kind:'REVIEW';data:Review}|{kind:TaskRef['kind']|Info;data:Data}
type Props={card:Card;busy:boolean;role?:Me['role'];review?:()=>void;select?:(row:Selection)=>void;edit:()=>void;current?:string}
type T=ReturnType<typeof useT>
/** Human-readable, server-valued label for a selectable record. No client arithmetic. */
export function selectionLabel(t:T,kind:Selection['kind'],row:Data,role?:Me['role']):string{
 if(kind==='OFFER'){
  const terms=row.terms??row
  const who=role==='SELLER'?(row.buyer??row.seller??row.seller_name):(row.seller??row.buyer??row.seller_name)
  return [row.commodity,t('offer','प्रस्ताव','ఆఫర్'),terms.rate_paise_per_kg!=null?money(Number(terms.rate_paise_per_kg))+'/kg':'',terms.qty_kg!=null?kg(Number(terms.qty_kg)):'',typeof who==='string'?who:''].filter(Boolean).join(' · ')
 }
 const qty=row.remaining_qty_kg??row.qty_kg
 return [row.commodity,t('listing','बिक्री','ప్రకటన'),qty!=null?kg(Number(qty)):'',row.ask_rate_paise_per_kg!=null?money(Number(row.ask_rate_paise_per_kg))+'/kg':'',typeof row.seller_name==='string'?row.seller_name:''].filter(Boolean).join(' · ')
}
export function TalkButton({busy,active,onClick,name}:{busy:boolean;active:boolean;onClick:()=>void;name:string}){
 const t=useT()
 return <button type="button" className={'talk-btn'+(active?' active':'')} aria-pressed={active} disabled={busy} onClick={onClick} data-testid="wishu-talk-about-button">
  <MessageCircle size={16} aria-hidden="true"/>{active?t('Discussing','चर्चा में','చర్చలో ఉంది'):t('Talk about this','इस पर बात करें','దీని గురించి మాట్లాడండి')}<span className="sr-only"> · {name}</span></button>
}

export function visible(data:Data):Data{
 return Object.fromEntries(Object.entries(data).filter(([key])=>!/(^id$|_ids?$|hash|cursor|token|_key$)/.test(key))
  .map(([key,value])=>[key,Array.isArray(value)?value.map(item=>typeof item==='object'&&item?visible(item):item)
    :value&&typeof value==='object'?visible(value):value]))
}

function marketKind(t:T,kind?:string){
 if(kind==='HISTORICAL')return t('Historical','ऐतिहासिक','చారిత్రక')
 if(kind==='LIVE')return t('New report','नई रिपोर्ट','కొత్త నివేదిక')
 if(kind==='RECENT_CACHED')return t('Recently cached','हाल की रिपोर्ट','ఇటీవలి నివేదిక')
 if(kind==='UNAVAILABLE')return t('Unavailable','उपलब्ध नहीं','అందుబాటులో లేదు')
 return kind??''
}
function marketScope(t:T,scope?:string){
 if(scope==='LOCAL')return t('Local','स्थानीय','స్థానిక')
 if(scope==='DISTRICT')return t('District','ज़िला स्तर','జిల్లా స్థాయి')
 if(scope==='STATE')return t('State-wide','पूरे राज्य में','రాష్ట్రవ్యాప్తంగా')
 if(scope==='NONE')return t('Unavailable','उपलब्ध नहीं','అందుబాటులో లేదు')
 return scope??''
}
function MarketCard({data}:{data:Data}){
 const t=useT(),rows:Data[]=data.prices??[]
 const head=rows.slice(0,3),rest=rows.slice(3),first=rows[0]
 return <article className="card wishu-result rise" aria-label={t('Market prices','मंडी भाव','మార్కెట్ ధరలు')} data-testid="market-card">
  <div className="card-head">
   <div><p className="eyebrow">{t('Market reference','मंडी संदर्भ','మార్కెట్ సూచన')}</p><h3>{data.commodity}</h3>
    <small>{[data.district,data.state].filter(Boolean).join(', ')}</small></div>
   <Badge tone="attention" testid="market-historical-badge"><History size={14} aria-hidden="true"/>{marketKind(t,data.kind)}</Badge>
  </div>
  <p className="source-line" data-testid="market-source-date">{t('Reported','दर्ज','నమోదు')} {date(data.observed_on)}{data.age_days!=null&&<> · {data.age_days} {t('days old','दिन पुराना','రోజుల క్రితం')}</>} · {t('Not a live price or an offer','यह लाइव भाव या प्रस्ताव नहीं है','ఇది ప్రత్యక్ష ధర లేదా ఆఫర్ కాదు')}</p>
  {data.median_paise_per_kg!=null&&<Figures items={[{label:t('Median','माध्यिका','మధ్యస్థ'),value:money(data.median_paise_per_kg)+'/kg',strong:true}]}/>}
  {rows.length===0&&<p>{t('No observations for this place.','इस जगह के लिए कोई भाव नहीं।','ఈ ప్రాంతానికి ధరలు లేవు.')}</p>}
  <ul className="price-rows">{head.map((r,i)=><li key={i}><div className="spread"><strong>{r.market}</strong><small>{r.variety}{r.grade&&r.grade!==r.variety?' · '+r.grade:''}</small></div><PriceRange row={r}/></li>)}</ul>
  {rest.length>0&&<details className="more"><summary>{t('More markets','और मंडियाँ','మరిన్ని మార్కెట్లు')} ({rest.length})</summary>
   <ul className="price-rows">{rest.map((r,i)=><li key={i}><div className="spread"><strong>{r.market}</strong><small>{r.variety}</small></div><PriceRange row={r}/></li>)}</ul></details>}
  {first&&<details className="more"><summary>{t('Source details','स्रोत विवरण','మూల వివరాలు')}</summary>
   <dl className="facts">
    <div><dt>{t('Source','स्रोत','మూలం')}</dt><dd>{first.source}</dd></div>
    <div><dt>{t('Original unit','मूल इकाई','అసలు యూనిట్')}</dt><dd>{first.original_unit} · {first.raw_min} / {first.raw_modal} / {first.raw_max}</dd></div>
    <div><dt>{t('Retrieved','प्राप्त','పొందినది')}</dt><dd>{date(first.retrieved_at)}</dd></div>
    {data.sample_count!=null&&<div><dt>{t('Observations','अवलोकन','పరిశీలనలు')}</dt><dd>{data.sample_count}</dd></div>}
    <div><dt>{t('Scope','दायरा','పరిధి')}</dt><dd>{marketScope(t,data.geographic_scope)}</dd></div>
   </dl></details>}
 </article>
}

function DraftCard({data,busy,edit}:{data:Data;busy:boolean;edit:()=>void}){
 const t=useT(),f:Data=data.fields??{},draft=data.state==='DRAFT'
 const names:Record<string,string>={can_split:t('Splitting','बँटवारा','విభజన'),variety_id:t('Variety','किस्म','రకం'),locality_id:t('Location','स्थान','ప్రాంతం'),collection:t('Collection','संग्रह स्थान','సేకరణ'),declared_grade:t('Grade','ग्रेड','గ్రేడ్'),available_until:t('Available until','कब तक उपलब्ध','ఎప్పటి వరకు'),ready_on:t('Ready date','तैयार तिथि','సిద్ధ తేదీ')}
 const missing=Object.entries(f).filter(([k,v])=>v==null&&(isShown(k)||k in names)).map(([k])=>names[k]??fieldLabel(t,k))
 return <article className="card wishu-result rise" aria-label={t('Produce draft','उपज का मसौदा','పంట ముసాయిదా')} data-testid="produce-draft-card">
  <div className="card-head"><div><p className="eyebrow">{t('Your produce','आपकी उपज','మీ పంట')}</p><h3>{data.commodity}</h3></div>
   {draft?<Badge testid="draft-state-badge"><Private>{t('Private draft · not published','निजी मसौदा · प्रकाशित नहीं','ప్రైవేట్ ముసాయిదా · ప్రచురించలేదు')}</Private></Badge>
    :<Badge tone="brand" testid="draft-state-badge">{statusText(t,data.state)}</Badge>}</div>
  <Figures items={[
   ...(f.qty_kg!=null?[{label:t('Quantity','मात्रा','పరిమాణం'),value:kg(f.qty_kg)}]:[]),
   ...(f.ask_rate_paise_per_kg!=null?[{label:t('Asking price','माँगा गया दाम','అడిగే ధర'),value:money(f.ask_rate_paise_per_kg)+'/kg',strong:true}]:[]),
   ...(f.ready_on?[{label:t('Ready','तैयार','సిద్ధం'),value:date(f.ready_on)}]:[]),
   ...(f.available_until?[{label:t('Available until','कब तक उपलब्ध','ఎప్పటి వరకు'),value:date(f.available_until)}]:[]),
  ]}/>
  {missing.length>0&&<p className="notice" data-testid="draft-missing"><Clock3 size={18} aria-hidden="true"/>{t('Still needed','अभी चाहिए','ఇంకా కావాలి')}: {missing.join(', ')}</p>}
  <button disabled={busy} onClick={edit} data-testid="draft-continue-button">{t('Continue with Wishu','Wishu के साथ जारी रखें','Wishu తో కొనసాగించండి')}</button>
 </article>
}

function GoalCard({data,busy,edit}:{data:Data;busy:boolean;edit:()=>void}){
 const t=useT(),p:Data=data.progress??{}
 return <article className="card wishu-result rise" aria-label={t('Purchase goal','खरीद लक्ष्य','కొనుగోలు లక్ష్యం')} data-testid="goal-card">
  <div className="card-head"><div><p className="eyebrow">{t('Purchase goal','खरीद लक्ष्य','కొనుగోలు లక్ష్యం')}</p><h3>{data.commodity} · {kg(data.qty_kg)}</h3></div>
   <Badge tone={data.status==='DRAFT'?'neutral':'brand'}>{statusText(t,data.status)}</Badge></div>
  {data.budget_paise!=null&&<Figures items={[
   {label:t('Budget cap','बजट सीमा','బడ్జెట్ పరిమితి'),value:money(data.budget_paise)},
   ...(p.remaining_budget_paise!=null?[{label:t('Remaining budget','बचा बजट','మిగిలిన బడ్జెట్'),value:money(p.remaining_budget_paise),strong:true}]:[]),
  ]}/>}
  <Private>{t('Budget is visible only to you','बजट सिर्फ़ आपको दिखता है','బడ్జెట్ మీకు మాత్రమే కనిపిస్తుంది')}</Private>
  <Allocation of={data.qty_kg} label={t('Goal progress','लक्ष्य प्रगति','లక్ష్య పురోగతి')} parts={[
   {value:p.committed_qty_kg??0,tone:'seg-0',label:t('Agreed','सहमत','ఒప్పందం')},
   {value:p.pending_qty_kg??0,tone:'seg-pending',label:t('Pending','लंबित','పెండింగ్')},
   {value:p.remaining_qty_kg??0,tone:'seg-empty',label:t('Remaining','बाकी','మిగిలినది')}]}/>
  <button disabled={busy} onClick={edit}>{t('Continue with Wishu','Wishu के साथ जारी रखें','Wishu తో కొనసాగించండి')}</button>
 </article>
}

function PlanCard({data,busy,select,current}:{data:Data;busy:boolean;select?:(row:Selection)=>void;current?:string}){
 const t=useT(),lots:Data[]=data.selected??[]
 const tones=['seg-0','seg-1','seg-2','seg-3']
 return <article className="card wishu-result rise" aria-label={t('Purchase plan','खरीद योजना','కొనుగోలు ప్రణాళిక')} data-testid="plan-card">
  <div className="card-head"><div><p className="eyebrow">{data.preview?t('Recovery preview','पुनर्योजना पूर्वावलोकन','పునఃప్రణాళిక ముందుచూపు'):t('Purchase plan','खरीद योजना','కొనుగోలు ప్రణాళిక')}</p>
   <h3>{lots.length} {t('suppliers','आपूर्तिकर्ता','సరఫరాదారులు')}</h3></div>
   <Badge tone="attention">{t('Advisory · nothing reserved','सलाह · कुछ आरक्षित नहीं','సలహా · ఏదీ రిజర్వ్ కాలేదు')}</Badge></div>
  <Figures items={[
   {label:t('Eligible allocation','योग्य आवंटन','అర్హ కేటాయింపు'),value:kg(data.qty_kg)},
   {label:t('Goods cost','माल लागत','సరుకు ఖర్చు'),value:money(data.total_paise),strong:true,testid:'plan-total'},
   ...(data.shortage_kg?[{label:t('Short','कमी','కొరత'),value:kg(data.shortage_kg)}]:[]),
   ...(data.unused_budget_paise!=null?[{label:t('Unused budget (private)','बचा बजट (निजी)','మిగిలిన బడ్జెట్ (ప్రైవేట్)'),value:money(data.unused_budget_paise)}]:[]),
  ]}/>
  <Allocation label={t('Allocation','आवंटन','కేటాయింపు')} parts={[
   ...lots.map((l,i)=>({value:l.qty_kg??0,tone:tones[i%4],label:l.seller_name??'—'})),
   ...(data.shortage_kg?[{value:data.shortage_kg,tone:'seg-short',label:t('Short','कमी','కొరత')}]:[])]}/>
  <div>{lots.map((l,i)=><div className="supplier" key={l.listing_id??i}>
   <i className={'swatch '+tones[i%4]} aria-hidden="true"/>
   <div><strong>{l.seller_name}</strong><small>{kg(l.qty_kg)} × {money(l.rate_paise_per_kg)} / kg</small></div>
   <div className="stack compact end"><strong>{money(l.total_paise)}</strong>
    {select&&l.listing_id&&l.version&&<TalkButton busy={busy} active={current===l.listing_id} name={l.seller_name}
     onClick={()=>select({kind:'LISTING',id:l.listing_id,version:l.version,label:selectionLabel(t,'LISTING',{...l,commodity:l.commodity??data.commodity,remaining_qty_kg:undefined})})}/>}</div>
  </div>)}</div>
 </article>
}

export function WishuCard({card,busy,role,review,select,edit,current}:Props){
 const t=useT()
 const labels={
  PRODUCE_DRAFT:t('Produce draft','उपज का मसौदा','పంట ముసాయిదా'),GOAL:t('Purchase goal','खरीद लक्ष्य','కొనుగోలు లక్ష్యం'),
  QUOTE_BATCH:t('Private quotes','निजी भाव','వ్యక్తిగత కోట్స్'),REVIEW:t('Ready for review','जाँच के लिए तैयार','సమీక్షకు సిద్ధం'),
  MARKET:t('Market prices','मंडी भाव','మార్కెట్ ధరలు'),STOCK:t('My stock','मेरा स्टॉक','నా నిల్వ'),
  DEMAND:t('Demand','माँग','డిమాండ్'),SUPPLY:t('Supply','आपूर्ति','సరఫరా'),PLAN:t('Purchase plan','खरीद योजना','కొనుగోలు ప్రణాళిక'),
  OFFER:t('Offer','प्रस्ताव','ఆఫర్'),RECEIPT:t('Receipt','रसीद','రసీదు'),PROFILE:t('Profile','प्रोफ़ाइल','ప్రొఫైల్'),
  ACTIVITY:t('Activity','गतिविधि','కార్యకలాపం'),HISTORY:t('Orders','ऑर्डर','ఆర్డర్లు'),COMPARISON:t('Comparison','तुलना','పోలిక')
 }
 if(card.kind==='COMPARISON')return <Amounts data={card.data}/>
 if(card.kind==='MARKET'&&Array.isArray(card.data.prices))return <MarketCard data={card.data}/>
 if(card.kind==='PRODUCE_DRAFT'&&card.data.fields)return <DraftCard data={card.data} busy={busy} edit={edit}/>
 if(card.kind==='GOAL'&&card.data.progress)return <GoalCard data={card.data} busy={busy} edit={edit}/>
 if(card.kind==='PLAN'&&card.data.inventory_kind==='LISTING'&&Array.isArray(card.data.selected))return <PlanCard data={card.data} busy={busy} select={select} current={current}/>
 if(card.kind==='REVIEW'){
  const d=card.data.canonical_display
  return <article className="card wishu-result review-card rise" aria-label={labels.REVIEW} data-testid="wishu-review-card">
   <div className="card-head"><div><p className="eyebrow">{t('Your decision is needed','आपका निर्णय चाहिए','మీ నిర్ణయం కావాలి')}</p><h3>{actionLabel(t,card.data.action)}</h3></div>
    <Badge tone="attention"><Clock3 size={14} aria-hidden="true"/>{date(card.data.expires_at)}</Badge></div>
   <Figures items={termFigures(t,d)}/>
   <p className="small">{t('Nothing happens until you review the exact terms and decide.','जब तक आप सटीक शर्तें जाँचकर निर्णय नहीं लेते, कुछ नहीं होगा।','మీరు ఖచ్చితమైన నిబంధనలు చూసి నిర్ణయించే వరకు ఏమీ జరగదు.')}</p>
   {review&&<button disabled={busy} className="primary" onClick={review} data-testid="wishu-review-open-button">{t('Review details','विवरण जाँचें','వివరాలు పరిశీలించండి')}</button>}
  </article>
 }
 const data:Data=card.data
 const {items,prices,fields,selected,...summary}=data
 const plan=card.kind==='PLAN'&&data.inventory_kind==='LISTING'&&!data.preview
 if(!plan&&selected)summary.selected=selected
 const rows:Data[]=items??prices??[]
 const task=['PRODUCE_DRAFT','GOAL','QUOTE_BATCH'].includes(card.kind)
 return <article className="card stack wishu-result rise" aria-label={labels[card.kind]} data-testid={'wishu-card-'+card.kind.toLowerCase()}>
  <div className="card-head"><h3>{labels[card.kind]}</h3>{card.kind==='RECEIPT'&&<Badge tone="brand"><CircleCheck size={14} aria-hidden="true"/>{t('Recorded agreement','दर्ज समझौता','నమోదైన ఒప్పందం')}</Badge>}</div>
  <Figures items={termFigures(t,summary)}/>
  <Fields data={visible({...summary,...fields})}/>
  {card.kind==='RECEIPT'&&<BeyondAgreement/>}
  {plan&&selected?.map((lot:Data)=> <div className="stack" key={lot.listing_id}>
   <Fields data={visible(lot)}/>
   {select&&lot.listing_id&&lot.version&&<TalkButton busy={busy} active={current===lot.listing_id} name={lot.seller_name}
    onClick={()=>select({kind:'LISTING',id:lot.listing_id,version:lot.version,label:selectionLabel(t,'LISTING',{...lot,commodity:lot.commodity??summary.commodity})})}/>}
  </div>)}
  {rows.map((row,i)=><div key={row.id??i} className="stack row-block">
   <Fields data={visible(row)}/>
   {select&&['STOCK','SUPPLY','OFFER'].includes(card.kind)&&row.version&&row.id&&
     <TalkButton busy={busy} active={current===row.id} name={String(row.commodity)}
      onClick={()=>{const kind=card.kind==='OFFER'?'OFFER':'LISTING';select({kind,id:row.id,version:row.version,label:selectionLabel(t,kind,row,role)})}}/>}
  </div>)}
  {task&&<button disabled={busy} onClick={edit}>{t('Continue editing','संपादन जारी रखें','సవరించడం కొనసాగించండి')}</button>}
  {review&&<button disabled={busy} className="primary" onClick={review}>{t('Review details','विवरण जाँचें','వివరాలు పరిశీలించండి')}</button>}
 </article>
}
