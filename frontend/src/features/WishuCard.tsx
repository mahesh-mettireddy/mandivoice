import {Amounts} from './Earnings'
import {useT} from '../i18n'
import {Fields,type Data,type Review} from './Review'

export type Selection={kind:'LISTING'|'OFFER';id:string;version:number;label:string}
export type TaskRef={kind:'PRODUCE_DRAFT'|'GOAL'|'QUOTE_BATCH';id:string;revision:number}
type Info='MARKET'|'STOCK'|'DEMAND'|'SUPPLY'|'PLAN'|'OFFER'|'RECEIPT'|'PROFILE'|'ACTIVITY'|'HISTORY'|'COMPARISON'
export type Card={kind:'REVIEW';data:Review}|{kind:TaskRef['kind']|Info;data:Data}
type Props={card:Card;busy:boolean;review?:()=>void;select?:(row:Selection)=>void;edit:()=>void}

export function visible(data:Data):Data{
 return Object.fromEntries(Object.entries(data).filter(([key])=>!/(^id$|_ids?$|hash|cursor|token|_key$)/.test(key))
  .map(([key,value])=>[key,Array.isArray(value)?value.map(item=>typeof item==='object'&&item?visible(item):item)
    :value&&typeof value==='object'?visible(value):value]))
}

export function WishuCard({card,busy,review,select,edit}:Props){
 const t=useT()
 const labels={
  PRODUCE_DRAFT:t('Produce draft','उपज का मसौदा','పంట ముసాయిదా'),GOAL:t('Purchase goal','खरीद लक्ष्य','కొనుగోలు లక్ష్యం'),
  QUOTE_BATCH:t('Private quotes','निजी भाव','వ్యక్తిగత కోట్స్'),REVIEW:t('Ready for review','जाँच के लिए तैयार','సమీక్షకు సిద్ధం'),
  MARKET:t('Market prices','मंडी भाव','మార్కెట్ ధరలు'),STOCK:t('My stock','मेरा स्टॉक','నా నిల్వ'),
  DEMAND:t('Demand','माँग','డిమాండ్'),SUPPLY:t('Supply','आपूर्ति','సరఫరా'),PLAN:t('Purchase plan','खरीद योजना','కొనుగోలు ప్రణాళిక'),
  OFFER:t('Offer','प्रस्ताव','ఆఫర్'),RECEIPT:t('Receipt','रसीद','రసీదు'),PROFILE:t('Profile','प्रोफ़ाइल','ప్రొఫైల్'),
  ACTIVITY:t('Activity','गतिविधि','కార్యకలాపం'),HISTORY:t('Orders','ऑर्डर','ఆర్డర్లు'),COMPARISON:t('Comparison','तुलना','పోలిక')
 }
 const data:Data=card.kind==='REVIEW'?card.data.canonical_display:card.data
 if(card.kind==='COMPARISON')return <Amounts data={data}/>
 const {items,prices,fields,selected,...summary}=data
 const plan=card.kind==='PLAN'&&data.inventory_kind==='LISTING'&&!data.preview
 if(!plan&&selected)summary.selected=selected
 const rows:Data[]=items??prices??[]
 const task=['PRODUCE_DRAFT','GOAL','QUOTE_BATCH'].includes(card.kind)
 return <article className="card stack wishu-result" aria-label={labels[card.kind]}>
  <h3>{labels[card.kind]}</h3>
  <Fields data={visible({...summary,...fields})}/>
  {plan&&selected?.map((lot:Data)=> <div className="stack" key={lot.listing_id}>
   <Fields data={visible(lot)}/>
   {select&&lot.listing_id&&lot.version&&<button disabled={busy} onClick={()=>select({kind:'LISTING',id:lot.listing_id,version:lot.version,label:lot.seller_name})}>
    {t('Select lot','लॉट चुनें','లాట్ ఎంచుకోండి')} · {lot.seller_name}
   </button>}
  </div>)}
  {rows.map((row,i)=><div key={row.id??i} className="stack">
   <Fields data={visible(row)}/>
   {select&&['STOCK','SUPPLY','OFFER'].includes(card.kind)&&row.version&&row.id&&
     <button disabled={busy} onClick={()=>select({kind:card.kind==='OFFER'?'OFFER':'LISTING',id:row.id,version:row.version,label:row.commodity})}>
      {t('Select','चुनें','ఎంచుకోండి')} · {row.commodity}
     </button>}
  </div>)}
  {task&&<button disabled={busy} onClick={edit}>{t('Continue editing','संपादन जारी रखें','సవరించడం కొనసాగించండి')}</button>}
  {review&&<button disabled={busy} className="primary" onClick={review}>{t('Review details','विवरण जाँचें','వివరాలు పరిశీలించండి')}</button>}
 </article>
}
