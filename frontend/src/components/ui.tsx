import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { AlertCircle, Leaf, X } from 'lucide-react'
import { useT } from '../i18n'
import { explain } from '../api'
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
