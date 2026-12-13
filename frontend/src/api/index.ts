import { useEffect, useRef, useState } from 'react'
import type { Language } from '../auth/types'
export type Page<T> = { items:T[]; next_cursor:string|null }
export class Failure extends Error {
 constructor(readonly status:number, readonly code:string, readonly fields:string[]=[], readonly info:Record<string,unknown>={}){super(code)}
}
let csrf=''
let scope = new AbortController()
export function session(value='') {
 if (!value || csrf!==value) { scope.abort(); scope = new AbortController() }
 csrf=value
}
export function key(){ return crypto.randomUUID() }
export async function request<T>(path:string, body?:unknown, opts:{method?:'GET'|'POST'|'PATCH'|'DELETE',id?:string,signal?:AbortSignal,blob?:boolean,voiceChallenge?:string}={}):Promise<T> {
 const method=opts.method??(body===undefined?'GET':'POST')
 const headers = new Headers()
 if(method!=='GET'){
  if(csrf) headers.set('X-CSRF-Token',csrf)
  headers.set('Idempotency-Key',opts.id??key())
  if(opts.voiceChallenge) headers.set('X-Voice-Challenge',opts.voiceChallenge)
  if(body instanceof Blob) headers.set('Content-Type',body.type)
  else if(body!==undefined && !(body instanceof FormData))headers.set('Content-Type','application/json')
 }
 const signals=[scope.signal,AbortSignal.timeout(60000)]
 if(opts.signal) signals.push(opts.signal)
 const signal=AbortSignal.any(signals)
 const r=await fetch('/api/v1'+path,{method,signal,headers,cache:'no-store',credentials:'same-origin',body:body instanceof FormData||body instanceof Blob?body:JSON.stringify(body)})
 signal.throwIfAborted()
 if(!r.ok) {
  const e=await r.json().catch(()=>({}))
  if(r.status===401 && csrf && !signal.aborted) window.dispatchEvent(new Event('expired'))
  throw new Failure(r.status,e?.code??'ERROR',Object.keys(e.field_errors??{}),e??{})
 }
 const data=opts.blob?await r.blob():r.status===204?undefined:await r.json()
 signal.throwIfAborted()
 return data as T
}
export type Translate=(en:string,hi:string,te:string)=>string
export const translate=(lang:Language):Translate=>(en,hi,te)=>lang==='hi'?hi:lang==='te'?te:en
export function explain(error:unknown,t:Translate){
 if(!(error instanceof Failure))return t('Connection interrupted. Check the latest status before trying again.','कनेक्शन टूट गया। दोबारा प्रयास से पहले स्थिति देखें।','కనెక్షన్ ఆగింది. మళ్ళీ ప్రయత్నించే ముందు స్థితి చూడండి.')
 const inr=(p:number)=>new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:p%100?2:0}).format(p/100)
 switch(error.status){
 case 401:return t('Check your username and password.','यूज़रनेम और पासवर्ड जाँचें।','వాడుకరి పేరు, పాస్‌వర్డ్ తనిఖీ చేయండి.')
 case 409:{
  if(/USERNAME/.test(error.code))return t('Choose another username.','दूसरा यूज़रनेम चुनें।','మరో పేరు వాడండి.')
  if(error.code==='INSUFFICIENT_STOCK'){
   const avail=typeof error.info.available_qty_kg==='number'?error.info.available_qty_kg:null
   return avail===0
    ?t('This lot is sold out.','यह उपज बिक चुकी है।','ఈ సరుకు అమ్ముడైపోయింది.')
    :avail!=null
     ?t(`Only ${avail.toLocaleString('en-IN')} kg available.`,`केवल ${avail.toLocaleString('en-IN')} किलो उपलब्ध हैं।`,`కేవలం ${avail.toLocaleString('en-IN')} కిలోలు మాత్రమే అందుబాటులో ఉన్నాయి.`)
     :t('Requested quantity exceeds available stock.','माँगी गई मात्रा उपलब्ध स्टॉक से अधिक है।','కోరిన పరిమాణం అందుబాటులో ఉన్న నిల్వ కంటే ఎక్కువ.')
  }
  if(error.code==='BUDGET_EXCEEDED'){
   const rem=typeof error.info.remaining_budget_paise==='number'?error.info.remaining_budget_paise:null
   return rem!=null
    ?t(`This exceeds your remaining budget of ${inr(rem)}.`,`यह आपके शेष बजट ${inr(rem)} से अधिक है।`,`ఇది మీ మిగిలిన బడ్జెట్ ${inr(rem)} కంటే ఎక్కువ.`)
    :t('This exceeds your remaining budget.','यह आपके शेष बजट से अधिक है।','ఇది మీ మిగిలిన బడ్జెట్ కంటే ఎక్కువ.')
  }
  return t('This record changed. Refresh and review the latest details.','विवरण बदल गए। ताज़ा जानकारी की जाँच करें।','వివరాలు మారాయి. తాజా వివరాలు చూడండి.')
 }
 case 403:return t('This action is not permitted.','इस कार्रवाई की अनुमति नहीं है।','ఈ చర్యకు అనుమతి లేదు.')
 case 404:return t('Record unavailable.','रिकॉर्ड उपलब्ध नहीं है।','రికార్డు లేదు.')
 case 429:return t('Too many requests. Try again later.','कुछ समय बाद प्रयास करें।','కాసేపటికి ప్రయత్నించండి.')
 case 422:return t('Please check your entries.','विवरण जाँचें।','వివరాలు తనిఖీ చేయండి.')+' '+(error.fields.join(', ')||error.code.replaceAll('_',' ').toLowerCase())
 default:return t('Service unavailable. Please try again later.','सेवा उपलब्ध नहीं। बाद में प्रयास करें।','సేవ అందుబాటులో లేదు. తర్వాత ప్రయత్నించండి.')
 }
}
export function useAction(){
 const [busy,setBusy]=useState(false), [error,setError]=useState<unknown>(null)
 const running=useRef(false)
 async function run(fn:()=>Promise<void>){
  if(running.current)return
  running.current=true;setBusy(true);setError(null)
  try { await fn() } catch(e){ if(!(e instanceof DOMException && e.name==='AbortError')) setError(e) }
  finally {setBusy(false);running.current=false}
 }
 return {busy,error,run,clear:()=>setError(null)}
}
export function useQuery<T>(path:string|null,epoch=0){
 const [result,set]=useState<{path:string,epoch:number,data?:T,error?:unknown}>()
 const [tick,refresh]=useState(0)
 useEffect(()=>{
  if(!path)return
  const ac=new AbortController()
  request<T>(path,undefined,{signal:ac.signal}).then(data=>{if(!ac.signal.aborted)set({path,epoch,data})},error=>{if(!ac.signal.aborted)set({path,epoch,error})})
  return ()=>ac.abort()
 },[path,epoch,tick])
 const latest=result?.path===path&&result?.epoch===epoch?result:undefined
 return {data:latest?.data,error:latest?.error,loading:!!path&&!latest,refresh:()=>refresh(v=>v+1)}
}
// Keep the key when transport fails. A changed payload must get a different key.
export function useCreate(){
 const last=useRef<{input:string,id:string}|null>(null)
 return async <T,>(path:string,body:unknown):Promise<T>=>{
  const input=JSON.stringify([path,body])
  if(last.current?.input!==input) last.current={input,id:key()}
  const result=await request<T>(path,body,{id:last.current.id})
  last.current=null
  return result
 }
}

// Catalogue constraints must survive pagination and late responses from a previous crop.
export function useOptions<T>(path:string|null,epoch=0){
 const [result,set]=useState<{path:string;items:T[];error?:unknown}>()
 const [tick,refresh]=useState(0)
 useEffect(()=>{
  if(!path)return
  const ac=new AbortController(),url=path
  async function read(){
   const items:T[]=[],seen=new Set<string>()
   try{
    let cursor:string|number|null=null
    do{
     const suffix=cursor==null?'':'&cursor='+encodeURIComponent(cursor)
     if(seen.has(suffix))throw new Error('Invalid page cursor')
     seen.add(suffix)
     const page:{items:T[];next_cursor:string|number|null}=await request(url+suffix,undefined,{signal:ac.signal})
     items.push(...page.items)
     cursor=page.next_cursor
    }while(cursor!=null)
    if(!ac.signal.aborted)set({path:url,items})
   }catch(error){if(!ac.signal.aborted)set({path:url,items:[],error})}
  }
  void read()
  return ()=>ac.abort()
 },[path,tick,epoch])
 const latest=result?.path===path?result:undefined
 return {data:latest,error:latest?.error,loading:!!path&&!latest,refresh:()=>refresh(v=>v+1)}
}

// Use the same session lifetime as HTTP. Never put the CSRF token in a URL.
export function liveSocket(){
 const url=new URL('/api/v1/wishu/live',location.href)
 url.protocol=location.protocol==='https:'?'wss:':'ws:'
 const socket=new WebSocket(url)
 const signal=scope.signal
 const close=()=>socket.close()
 signal.addEventListener('abort',close,{once:true})
 socket.addEventListener('close',()=>signal.removeEventListener('abort',close),{once:true})
 socket.onopen=()=>{if(!signal.aborted)socket.send(csrf)}
 return socket
}
