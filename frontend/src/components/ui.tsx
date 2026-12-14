import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { AlertCircle, Leaf, X } from 'lucide-react'
import { useT } from '../i18n'
import { explain, type Translate } from '../api'
import type { Language } from '../auth/types'
export function Brand(){return <div className="brand"><span><Leaf size={25}/></span><div>MandiVoice<small>Powered by Wishu</small></div></div>}
export function Languages({lang,set}:{lang:Language,set:(l:Language)=>void}){
 return <select aria-label="Language" className="language" value={lang} onChange={e=>set(e.target.value as Language)}><option value="en">English</option><option value="hi">हिन्दी</option><option value="te">తెలుగు</option></select>
}
export function ErrorBox({error,retry}:{error:unknown,retry?:()=>void}){
 const t=useT()
 if(!error)return null
 return <div role="alert" className="notice danger"><AlertCircle size={20}/><span>{explain(error,t)}</span>{retry&&<button type="button" onClick={retry}>{t('Retry','फिर कोशिश करें','మళ్లీ ప్రయత్నించండి')}</button>}</div>
}
export function Dialog({title,close,children,locked=false}:{title:string,close:()=>void,children:ReactNode,locked?:boolean}){
 const ref=useRef<HTMLDialogElement>(null),t=useT()
 useLayoutEffect(()=>{
  const node=ref.current!,trigger=document.activeElement
  node.showModal()
  return ()=>{node.close();if(trigger instanceof HTMLElement&&trigger.isConnected)trigger.focus({preventScroll:true})}
 },[])
 return <dialog ref={ref} aria-label={title} onCancel={e=>{e.preventDefault();if(!locked)close()}}>
 <div className="dialog-top spread"><h2>{title}</h2><button type="button" className="plain" disabled={locked} aria-label={t('Close','बंद करें','మూసివేయి')} onClick={close}><X/></button></div>
 <div className="stack dialog-body">{children}</div></dialog>
}
export function Loading(){const t=useT();return <p role="status">{t('Loading…','लोड हो रहा है…','లోడ్ అవుతోంది…')}</p>}
export const money=(p?:number|null)=>p==null?'—':new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:p%100?2:0}).format(p/100)
export const kg=(q?:number|null)=>q==null?'—':q.toLocaleString('en-IN')+' kg'
export const date=(iso?:string|null)=>iso?new Date(iso).toLocaleString('en-IN',{dateStyle:'medium',timeZone:'Asia/Kolkata',...iso.includes('T')?{timeStyle:'short'}:{}})+(iso.includes('T')?' IST':''):'—'
export const sentence=(text:string)=>text?text.charAt(0).toUpperCase()+text.slice(1):text
const STATUS_LABELS:Record<string,[string,string,string]>={
 ACTIVE:['Active','सक्रिय','క్రియాశీలం'],
 DRAFT:['Draft','मसौदा','చిత్తుప్రతి'],
 CLOSED:['Closed','बंद','మూసివేయబడింది'],
 PUBLISHED:['Published','प्रकाशित','ప్రచురించబడింది'],
 SOLD_OUT:['Sold out','बिक चुका','అమ్ముడైంది'],
 EXPIRED:['Expired','समाप्त','గడువు ముగిసింది'],
 OPEN:['Open','खुला','తెరిచి ఉంది'],
 COMMITTED:['Committed','पक्का','నిర్ధారించబడింది'],
 REJECTED:['Rejected','अस्वीकृत','తిరస్కరించబడింది'],
 WITHDRAWN:['Withdrawn','वापस लिया','వెనక్కి తీసుకున్నారు'],
 CANCELLED:['Cancelled','रद्द','రద్దు చేయబడింది'],
 RUNNING:['Running','जारी','జరుగుతోంది'],
 COMPLETED:['Completed','पूरा हुआ','పూర్తయింది'],
 FAILED:['Failed','विफल','విఫలమైంది'],
 STALE:['Changed','बदला हुआ','మారింది'],
 SUBMITTED:['Submitted','भेजा गया','పంపబడింది'],
 COUNTERED:['Countered','जवाबी प्रस्ताव दिया','కౌంటర్ ఆఫర్ పంపబడింది'],
 PENDING_OTHER_PARTY:['Pending other party','दूसरे पक्ष की प्रतीक्षा','అవతలి పక్షం కోసం వేచి ఉంది'],
 CONSENT_GRANTED:['Consent granted','सहमति दर्ज','సమ్మతి నమోదైంది'],
 RENEWED:['Renewed','अवधि बढ़ाई गई','గడువు పొడిగించబడింది'],
 REPLACED:['Replaced','बदला गया','మార్చబడింది'],
 OFFER_CANCELLED:['Offer cancelled','प्रस्ताव रद्द','ఆఫర్ రద్దు చేయబడింది'],
 DEMAND_PUBLISHED:['Public request published','सार्वजनिक माँग प्रकाशित','బహిరంగ అభ్యర్థన ప్రచురించబడింది'],
 DEMAND_CLOSED:['Public request closed','सार्वजनिक माँग बंद','బహిరంగ అభ్యర్థన మూసివేయబడింది'],
 PUBLISH_LISTING:['Produce published','उपज प्रकाशित','పంట ప్రచురించబడింది'],
 CLOSE_LISTING:['Listing closed','बिक्री बंद','ప్రకటన మూసివేయబడింది'],
 REPLACE_LISTING:['Listing replaced','बिक्री बदली गई','ప్రకటన మార్చబడింది'],
 RENEW_LISTING:['Listing renewed','बिक्री की अवधि बढ़ाई गई','ప్రకటన గడువు పొడిగించబడింది'],
 VOICE_INTERRUPTED:['Voice interrupted','आवाज़ बाधित हुई','వాయిస్ అంతరాయం'],
 VOICE_UNCLEAR:['Speech unclear','आवाज़ स्पष्ट नहीं','మాట స్పష్టంగా లేదు'],
 VOICE_TRANSCRIPTION_UNAVAILABLE:['Speech recognition unavailable','आवाज़ पहचान उपलब्ध नहीं','వాయిస్ గుర్తింపు అందుబాటులో లేదు'],
 VOICE_DUPLICATE_AUDIO:['Duplicate recording','दोहराई गई रिकॉर्डिंग','పునరావృత రికార్డింగ్'],
 UNLIMITED:['No limit','कोई सीमा नहीं','పరిమితి లేదు'],
 UNKNOWN:['Unspecified','तय नहीं','నిర్ణయించలేదు'],
}
export function statusText(t:Translate,code?:string|null){
 if(!code)return ''
 const row=STATUS_LABELS[code]
 return row?t(row[0],row[1],row[2]):code.replaceAll('_',' ').toLowerCase()
}
