import {useRef,useState,type FormEvent} from 'react'
import {request,useAction,useQuery} from '../api'
import {Rupees,paise} from '../components/Rupees'
import {ErrorBox,kg,money,Loading} from '../components/ui'
import {useT} from '../i18n'
import type {Me} from '../auth/types'
import type {Data} from './Review'

export function Amounts({data}:{data:Data}){
 const t=useT()
 const format=(value?:number|null)=>value==null?t('Unknown','अज्ञात','తెలియదు'):money(value)
 if('agreed_paise' in data)return <div className="record-grid">
  <article className="card">
   <h3>{t('Agreed sales','तय बिक्री','ఒప్పంద అమ్మకాలు')}</h3>
   <strong>{kg(data.agreed_kg)} · {money(data.agreed_paise)}</strong>
   <p>{data.agreements} {t('agreements · before expenses, payment unverified','समझौते · खर्च से पहले, भुगतान की पुष्टि नहीं','ఒప్పందాలు · ఖర్చులకు ముందు, చెల్లింపు నిర్ధారణ కాలేదు')}</p>
  </article>
  <article className="card">
   <h3>{t('Unsold active stock','बिक्री के लिए बचा स्टॉक','అమ్మకానికి మిగిలిన నిల్వ')}</h3>
   <strong>{kg(data.unsold_kg)} · {money(data.indicative_paise)}</strong>
   <p>{t('Estimate at asking prices','माँगी गई कीमत पर अनुमान','అడిగిన ధరతో అంచనా')}</p>
  </article>
 </div>
 const adjusted='net_paise' in data?t('Estimated net','अनुमानित शुद्ध आय','అంచనా నికర ఆదాయం'):t('Estimated spend','अनुमानित खर्च','అంచనా వ్యయం')
 function row(values:Data,rate:number){
  return <article className="card">
   <h3>{kg(data.qty_kg)} × {money(rate)}/kg</h3>
   <p>{t('Gross','सकल','స్థూల విలువ')} · {format(values.gross_paise)}</p>
   <p>{t('Expenses','खर्च','ఖర్చులు')} · {format(values.expenses_paise)}</p>
   <strong>{adjusted} · {format(values.net_paise??values.expenditure_paise)}</strong>
  </article>
 }
 return <section aria-live="polite">
  <h3>{t('Price comparison','मूल्य तुलना','ధరల పోలిక')}</h3>
  <div className="record-grid">{row(data,data.rate_paise_per_kg)}
   {data.alternative&&row(data.alternative,data.alternative_rate_paise_per_kg)}
  </div>
  {data.alternative&&<p>{t('Alternative minus first','विकल्प में से पहला घटाकर','రెండో దాని నుండి మొదటిది తీసివేస్తే')} · {t('Gross','सकल','స్థూల విలువ')} {format(data.difference_paise)} · {adjusted} {format(data.adjusted_difference_paise)}</p>}
 </section>
}

export function Compare({me,epoch}:{me:Me;epoch:number}){
 const seller=me.role==='SELLER',t=useT(),summary=useQuery<Data>(seller?'/seller/earnings':null,epoch)
 const task=useAction(),[result,setResult]=useState<Data>(),generation=useRef(0)
 function invalidate(){generation.current++;setResult(undefined)}
 function submit(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  invalidate()
  const data=new FormData(e.currentTarget),version=generation.current
  void task.run(async()=>{
   const body=Object.fromEntries(Array.from(data.entries()).filter(([,v])=>v!=='').map(([k,v])=>[k,k==='qty_kg'?Number(v):paise(String(v),k.endsWith('per_kg')?'rate':'total')]))
   const report=await request<Data>('/comparisons/'+(seller?'seller':'buyer'),body)
   if(version===generation.current)setResult({...body,...report})
  })
 }
 return <section className="stack">
  {seller&&<>
   <h1>{t('Earnings','आय','ఆదాయం')}</h1>
   {summary.loading&&<Loading/>}
   <ErrorBox error={summary.error} retry={summary.refresh}/>
   {summary.data&&<Amounts data={summary.data}/>}
  </>}
  <h2>{t('Compare prices','कीमतों की तुलना','ధరలు పోల్చండి')}</h2>
  <form className="card stack" onInput={invalidate} onSubmit={submit}>
   <p>{t('Estimates only. Leave unknown costs blank.','केवल अनुमान। अज्ञात खर्च खाली छोड़ें।','అంచనాలు మాత్రమే. తెలియని ఖర్చులు ఖాళీగా ఉంచండి.')}</p>
   <label>{t('Quantity in kg','मात्रा (किलो)','పరిమాణం (కిలోలు)')}<input name="qty_kg" type="number" min={1} max={1000000} step={1} required/></label>
   <label>{t('Price','भाव','ధర')} (₹/kg)<Rupees kind="rate" name="rate_paise_per_kg" required/></label>
   <label>{t('Known expenses (₹ total)','ज्ञात खर्च (कुल ₹)','తెలిసిన ఖర్చులు (మొత్తం ₹)')}<Rupees kind="total" name="expenses_paise"/></label>
   <label>{t('Alternative price','वैकल्पिक भाव','ప్రత్యామ్నాయ ధర')} (₹/kg)<Rupees kind="rate" name="alternative_rate_paise_per_kg"/></label>
   <label>{t('Alternative known expenses (₹ total)','विकल्प का ज्ञात खर्च (कुल ₹)','ప్రత్యామ్నాయ ఖర్చులు (మొత్తం ₹)')}<Rupees kind="total" name="alternative_expenses_paise"/></label>
   <button className="primary" disabled={task.busy}>{t('Compare','तुलना','పోల్చండి')}</button>
  </form>
  <ErrorBox error={task.error}/>
  {result&&<Amounts data={result}/>}
 </section>
}
