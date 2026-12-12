import {useT} from '../i18n'
import {useRef,useState} from 'react'
import {Failure,key,request,useAction,useQuery} from '../api'
import {date,Dialog,ErrorBox,kg,Loading,money} from '../components/ui'
import {RecordedReview} from './RecordedReview'

export type Data = Record<string, any>
export type Review = {id:string;action:string;canonical_display:Data;hash:string;expires_at:string;state:string;consequences:string}
const human = (key:string) => key.replaceAll('_',' ').toLowerCase()
function rendered(key:string,value:unknown):string {
 if(value==null)return '—'
 if(typeof value==='boolean')return value?'Yes':'No'
 if(typeof value==='number')return key.includes('paise')?money(value)+(key.endsWith('_kg')?'/kg':''):key.endsWith('_kg')?kg(value):String(value)
 if(typeof value==='object')return Object.entries(value).filter(([k])=>!k.endsWith('_id')&&!k.endsWith('_hash')).map(([k,v])=>human(k)+': '+rendered(k,v)).join(' · ')
 if(typeof value==='string'&&/^\d{4}-\d\d-\d\d/.test(value))return date(value)
 return String(value)
}
export function Fields({data}:{data:Data}){
 return <dl className="facts">{Object.entries(data).filter(([k,v])=>v!=null&&!k.endsWith('_id')&&!k.endsWith('_hash')).map(([k,v])=>
 <div key={k}><dt>{human(k)}</dt><dd>{rendered(k,v)}</dd></div>)}</dl>
}
export function ReviewDialog({initial,close,done}:{initial:Review;close:()=>void;done:(result:Data)=>void}){
 const query=useQuery<Review>('/proposals/'+initial.id), task=useAction()
 const attempt=useRef<{id:string;decision:'APPROVE'|'REJECT'} | undefined>(undefined)
 const [uncertain,setUncertain]=useState(false)
 const [voiceBusy,setVoiceBusy]=useState(false)
 const [pending,setPending]=useState(false)
 async function checkVoice(){
  const status=await request<Data>('/proposals/'+initial.id+'/voice/status',{})
  setPending(status.pending)
  if(!status.pending)query.refresh()
 }
 const view=query.data
 async function reconcile(){
  if(!attempt.current)return
  const result=await request<Data>('/actions/'+attempt.current.id)
  setUncertain(false)
  done(result)
 }
 function decide(decision:'APPROVE'|'REJECT'){
  if(voiceBusy||pending||!view||view.state!=='PENDING'||Date.parse(view.expires_at)<=Date.now())return
  if(!attempt.current)attempt.current={id:key(),decision}
  if(attempt.current.decision!==decision)return
  const id=attempt.current.id
  void task.run(async()=>{
   try{
    const result=await request<Data>('/proposals/'+view.id+'/decision',{decision,expected_hash:view.hash},{id})
    setUncertain(false)
    done(result)
   }catch(error){
    if(error instanceof Failure&&error.code==='VOICE_CAPTURE_PENDING'){
     attempt.current=undefined;setPending(true);return
    }
    if(error instanceof Failure&&error.status===409){setUncertain(true);query.refresh()}
    else setUncertain(true)
    throw error
   }
  })
 }
 const t=useT(),partial=view?.action==='PARTIAL_CONSENT'
 const expired=view&&Date.parse(view.expires_at)<=Date.now()
 return <Dialog title={human(initial.action)} close={close} locked={task.busy}>
  {query.loading&&<Loading/>}
  <ErrorBox error={query.error} retry={query.refresh}/>
  {view&&<><p className="notice">{expired?'Review expired':human(view.state)} · {date(view.expires_at)}</p><Fields data={view.canonical_display}/>
   {partial&&<p className="notice">{t('Allow this independent purchase even if the other lots fall through. This does not send an offer or approve an agreement.','अन्य सौदे न हों तब भी इस अलग खरीद की अनुमति दें। अभी खरीद या प्रस्ताव पक्का नहीं होगा।','ఇతర ఒప్పందాలు ఆగినా ఈ కొనుగోలుకు అనుమతి ఇవ్వండి. ఆఫర్ లేదా ఒప్పందం ఖరారు కాదు.')}</p>}
   {view.action==='APPROVE_OFFER'&&<p>Both parties must approve the current terms before an agreement is recorded.</p>}</>}
  <ErrorBox error={task.error}/>
  {pending&&<button disabled={task.busy} onClick={()=>void task.run(checkVoice)}>Check recording status</button>}
  {uncertain&&<button disabled={task.busy} onClick={()=>void task.run(reconcile)}>Check recorded outcome</button>}
  {view?.state==='PENDING'&&!expired&&!pending&&!uncertain&&<RecordedReview onBusy={setVoiceBusy} key={view.hash} view={view} done={done} manualBusy={task.busy}/>}
  {view?.state==='PENDING'&&!expired&&<div className="row"><button className="primary" disabled={task.busy||voiceBusy||pending||attempt.current?.decision==='REJECT'} onClick={()=>decide('APPROVE')}>{partial?t('Allow independent offer','स्वतंत्र प्रस्ताव की अनुमति दें','వేరే ఆఫర్‌కు అనుమతించు'):t('Approve reviewed terms','जाँची गई शर्तें स्वीकार करें','పరిశీలించిన షరతులు ఆమోదించండి')}</button>
   <button disabled={task.busy||voiceBusy||pending||attempt.current?.decision==='APPROVE'} onClick={()=>decide('REJECT')}>{partial?t('Decline — keep plan','अस्वीकार करें, योजना रखें','తిరస్కరించి ప్రణాళిక ఉంచండి'):t('Reject','अस्वीकार करें','తిరస్కరించు')}</button></div>}
 </Dialog>
}
