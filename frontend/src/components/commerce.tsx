import type {ReactNode} from 'react'
import {Lock} from 'lucide-react'
import {useT} from '../i18n'
import {kg,money} from './ui'

type Data=Record<string,any>
type Translate=ReturnType<typeof useT>
export type Figure={label:string;value:string;strong?:boolean;testid?:string}

export function Badge({tone='neutral',children,testid}:{tone?:'neutral'|'brand'|'attention'|'danger'|'deep';children:ReactNode;testid?:string}){
 return <span className={'badge '+tone} data-testid={testid}>{children}</span>
}
export function Figures({items,headings=false}:{items:Figure[],headings?:boolean}){
 if(!items.length)return null
 return <dl className="figures">{items.map(f=><div key={f.label} className={f.strong?'strong':undefined}>
  <dt>{f.label}</dt><dd data-testid={f.testid}>{headings?<h3 className="figure-value">{f.value}</h3>:f.value}</dd></div>)}</dl>
}
/** Server terms on one line: quantity × rate = authoritative total. No client arithmetic. */
export function TermLine({d,testid}:{d:Data,testid:string}){
 return <div className="spread offer-terms" data-testid={testid}><p className="num">{kg(Number(d.qty_kg))} × {money(Number(d.rate_paise_per_kg))}/kg · <b>{money(Number(d.total_paise))}</b></p></div>
}
export function Private({children}:{children:ReactNode}){
 return <span className="private"><Lock size={14} aria-hidden="true"/>{children}</span>
}
/* Headline figures straight from server-provided fields; no arithmetic is done here. */
export function termFigures(t:Translate,d:Data):Figure[]{
 const out:Figure[]=[]
 if(d.qty_kg!=null)out.push({label:t('Weight','वज़न','బరువు'),value:kg(d.qty_kg),testid:'figure-quantity'})
 const rate=d.rate_paise_per_kg??d.ask_rate_paise_per_kg
 if(rate!=null)out.push({label:t('Price per kg','प्रति किलो दाम','కిలోకు ధర'),value:money(rate)+'/kg',testid:'figure-rate'})
 const total=d.total_paise??d.agreed_paise
 if(total!=null)out.push({label:t('Amount','राशि','మొత్తం విలువ'),value:money(total),strong:true,testid:'figure-total'})
 return out
}
/* Segmented bar. Widths are presentational shares of server quantities. */
export function Allocation({parts,label,of}:{parts:{value:number;tone:string;label:string}[];label:string;of?:number}){
 const total=of??parts.reduce((s,p)=>s+Math.max(0,p.value),0)
 if(!total)return null
 return <div className="stack compact">
  <div className="bar" role="img" aria-label={label+': '+parts.map(p=>p.label+' '+kg(p.value)).join(', ')}>
   {parts.map((p,i)=>p.value>0&&!(of&&p.tone==='seg-empty')&&<span key={i} className={p.tone} style={{width:(p.value/total*100)+'%'}}/>)}
  </div>
  <ul className="legend">{parts.map((p,i)=><li key={i}><i className={p.tone} aria-hidden="true"/>{p.label}<b>{kg(p.value)}</b></li>)}</ul>
 </div>
}
export function PriceRange({row}:{row:Data}){
 const t=useT(),{min_paise_per_kg:min,modal_paise_per_kg:modal,max_paise_per_kg:max}=row
 const span=max-min,pos=span>0?((modal-min)/span)*100:50
 return <div className="stack compact">
  <div className="triad">
   <div><small>{t('Min','न्यूनतम','కనిష్ఠ')}</small><strong>{money(min)}</strong></div>
   <div className="modal"><small>{t('Modal','प्रचलित','సాధారణ')}</small><strong data-testid="market-modal-price">{money(modal)}</strong></div>
   <div><small>{t('Max','अधिकतम','గరిష్ఠ')}</small><strong>{money(max)}</strong></div>
  </div>
  <div className="range" aria-hidden="true"><span style={{left:pos+'%'}}/></div>
  <small>₹ / kg</small>
 </div>
}
