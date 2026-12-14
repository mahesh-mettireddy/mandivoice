import words from '../../../backend/authorization/review_text.json'
import {useT} from '../i18n'
import {useRef,useState} from 'react'
import {Failure,key,request,useAction,useQuery} from '../api'
import {date,Dialog,ErrorBox,kg,Loading,money,sentence,statusText} from '../components/ui'
import {RecordedReview} from './RecordedReview'
import {Badge} from '../components/commerce'

export type Data = Record<string, any>
export type Review = {id:string;action:string;canonical_display:Data;hash:string;expires_at:string;state:string;consequences:string}
const human = (key:string) => key.replaceAll('_',' ').toLowerCase()
type Translate=ReturnType<typeof useT>
function localized(t:Translate,labels:Record<string,string[]>,key:string){
 const label=labels[key]
 return label?t(label[0],label[1],label[2]):human(key)
}
const EXTRA_FIELDS:Record<string,[string,string,string]>={
 action:['Action','कार्रवाई','చర్య'],
 status:['Status','स्थिति','స్థితి'],
 locale:['Language','भाषा','భాష'],
 consent_at:['Consent time','सहमति का समय','సమ్మతి సమయం'],
 captured_at:['Captured at','रिकॉर्ड समय','రికార్డు చేసిన సమయం'],
 length:['Recording size (bytes)','रिकॉर्डिंग आकार (बाइट्स)','రికార్డింగ్ పరిమాణం (బైట్లు)'],
 mime:['Audio format','ऑडियो प्रारूप','ఆడియో ఫార్మాట్'],
 sha256:['SHA-256 digest','SHA-256 हैश','SHA-256 హాష్'],
 decision:['Decision','निर्णय','నిర్ణయం'],
 finished_at:['Finished at','पूरा होने का समय','పూర్తయిన సమయం'],
 normalized:['Normalized speech','मानकीकृत वाक्य','ప్రామాణిక వాక్యం'],
 transcript_origin:['Transcript source','लिप्यंतरण स्रोत','ట్రాన్స్క్రిప్ట్ మూలం'],
 provider:['Speech provider','आवाज़ सेवा','వాయిస్ సేవ'],
 model:['Model','मॉडल','మోడల్'],
 confidence:['Confidence','विश्वास स्तर','నమ్మకం స్థాయి'],
 provider_transcript:['Provider transcript','सेवा से प्राप्त वाक्य','సేవ గుర్తించిన వాక్యం'],
 recognized_text:['Recognized text','पहचाना गया पाठ','గుర్తించిన వచనం'],
 outcome:['Outcome','परिणाम','ఫలితం'],
 verified:['Verified','सत्यापित','ధృవీకరించబడింది'],
}
function label(t:Translate,key:string){
 const name=(words.aliases as Record<string,string>)[key]??key
 if(Object.hasOwn(words.fields,name))return localized(t,words.fields,name)
 const extra=EXTRA_FIELDS[name]
 return extra?t(extra[0],extra[1],extra[2]):human(key)
}
export function isShown(key:string){return shown(key)}
export function fieldLabel(t:Translate,key:string){return label(t,key)}
export function actionLabel(t:Translate,action:string){const v=localized(t,words.actions,action);return v.charAt(0).toUpperCase()+v.slice(1)}
function shown(key:string){
 return key!=='id'&&!key.endsWith('_id')&&!key.endsWith('_hash')&&!key.endsWith('_ids')
}
function rendered(t:Translate,key:string,value:unknown):string {
 if(value==null)return '—'
 if(typeof value==='boolean')return value?t('Yes','हाँ','అవును'):t('No','नहीं','లేదు')
 if(typeof value==='number')return key.includes('paise')?money(value)+(key.endsWith('_kg')?'/kg':''):key.endsWith('_kg')?kg(value):String(value)
 if(Array.isArray(value))return value.map(item=>rendered(t,key,item)).join(' · ')
 if(typeof value==='object')return Object.entries(value).filter(([k])=>shown(k)).map(([k,v])=>label(t,k)+' · '+rendered(t,k,v)).join(' · ')
 if(typeof value==='string'&&/^\d{4}-\d\d-\d\d/.test(value))return date(value)
 if(typeof value==='string'&&key==='action'&&Object.hasOwn(words.actions,value))return actionLabel(t,value)
 if(typeof value==='string'&&key==='status')return statusText(t,value)
 if(typeof value==='string'&&key==='decision'&&(value==='APPROVE'||value==='REJECT'))return value==='APPROVE'?t('Approve','मंज़ूर','ఆమోదించండి'):t('Reject','अस्वीकार','తిరస్కరించండి')
 if(typeof value==='string'&&key==='transcript_origin'&&value==='RECOGNIZED')return t('Recognized','पहचाना गया','గుర్తించబడింది')
 if(typeof value==='string'&&key==='locale'){
  if(value==='en')return 'English'
  if(value==='hi')return 'हिन्दी'
  if(value==='te')return 'తెలుగు'
 }
 if(typeof value==='string'&&['pickup_mode','mode','pickup_origin','locality_origin'].includes(key)&&Object.hasOwn(words.values,value))return localized(t,words.values,value)
 return String(value)
}
export function Changes({current}:{current:Data}){
 const t=useT(),prev:Data|undefined=current.previous_terms
 if(!prev||typeof prev!=='object')return null
 const keys=Object.keys(prev).filter(k=>shown(k)&&k!=='terms_version'&&k!=='expires_at'&&JSON.stringify(prev[k])!==JSON.stringify(current[k]))
 if(!keys.length)return null
 return <div className="changes" data-testid="review-changes"><strong>{t('What changed','क्या बदला','ఏమి మారింది')}</strong>
  <ul>{keys.map(k=><li key={k}><span>{label(t,k)}</span><s>{rendered(t,k,prev[k])}</s><b>{rendered(t,k,current[k])}</b></li>)}</ul></div>
}
export function Fields({data}:{data:Data}){
 const t=useT()
 return <dl className="facts">{Object.entries(data).filter(([k,v])=>v!=null&&shown(k)).map(([k,v])=>
 <div key={k}><dt>{label(t,k)}</dt><dd>{rendered(t,k,v)}</dd></div>)}</dl>
}
export function ReviewDialog({initial,close,done}:{initial:Review;close:()=>void;done:(result:Data)=>void}){
 const query=useQuery<Review>('/proposals/'+initial.id), task=useAction()
 const attempt=useRef<{id:string;decision:'APPROVE'|'REJECT'} | undefined>(undefined)
 const [uncertain,setUncertain]=useState(false)
 const [voiceBusy,setVoiceBusy]=useState(false)
 const [voiceLocked,setVoiceLocked]=useState(false)
 const [missing,setMissing]=useState(false)
 const [pending,setPending]=useState(false)
 async function checkVoice(){
  const status=await request<Data>('/proposals/'+initial.id+'/voice/status',{})
  setPending(status.pending)
  if(status.pending)return
  const outcome=status.result?.recorded_action_outcome?.status
  if(outcome&&!outcome.startsWith('VOICE_')){done(status.result);return}
  setMissing(true)
  query.refresh()
 }
 const view=query.data
 async function reconcile(){
  if(!attempt.current)return
  const result=await request<Data>('/actions/'+attempt.current.id)
  if(!result?.recorded_action_outcome?.status)return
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
    if(!result?.recorded_action_outcome?.status){setUncertain(true);return}
    setUncertain(false)
    done(result)
   }catch(error){
    if(error instanceof Failure&&error.code==='VOICE_CAPTURE_PENDING'){
     attempt.current=undefined;setPending(true);return
    }
    if(error instanceof Failure&&error.status>=400&&error.status<500&&error.status!==408){
     attempt.current=undefined;setUncertain(false);query.refresh()
    }
    else setUncertain(true)
    throw error
   }
  })
 }
 const t=useT(),partial=view?.action==='PARTIAL_CONSENT'
 const expired=view&&Date.parse(view.expires_at)<=Date.now()
 return <Dialog title={sentence(localized(t,words.actions,initial.action))} close={close} locked={task.busy||voiceLocked}>
  {query.loading&&<Loading/>}
  <ErrorBox error={query.error} retry={query.refresh}/>
  {view&&<><div className="review-head"><Badge tone="deep" testid="review-action-kind">{actionLabel(t,view.action)}</Badge>
   <p className="small">{t('Only your explicit decision below is recorded. Closing this window, a timeout or unclear speech never counts as approval.','केवल नीचे दिया आपका स्पष्ट निर्णय दर्ज होता है। विंडो बंद करना, समय समाप्ति या अस्पष्ट आवाज़ कभी स्वीकृति नहीं मानी जाती।','కింద మీరు స్పష్టంగా తీసుకునే నిర్ణయమే నమోదవుతుంది. విండో మూసివేయడం, గడువు ముగియడం లేదా అస్పష్టమైన మాట ఆమోదంగా పరిగణించబడవు.')}</p></div>
   
   <Changes current={view.canonical_display}/>
   <p className="notice" data-testid="review-state">{expired?t('Review expired','जाँच का समय समाप्त','సమీక్ష గడువు ముగిసింది'):localized(t,{
    PENDING:['Pending','लंबित','పెండింగ్'],REJECTED:['Rejected','अस्वीकृत','తిరస్కరించారు'],STALE:['Changed','बदला हुआ','మారింది'],EXECUTED:['Completed','पूरा हुआ','పూర్తయింది']
   },view.state)} · {!expired&&<>{t('Expires','समय सीमा','గడువు')} </>}{date(view.expires_at)}</p><Fields data={view.canonical_display}/>
   <p className="notice">{localized(t,words.effects,view.action)}</p></>}
  <ErrorBox error={task.error}/>
  {missing&&<p role="status">{t('No decision recorded. Review the terms again.','निर्णय दर्ज नहीं हुआ। शर्तें फिर जाँचें।','నిర్ణయం నమోదు కాలేదు. నిబంధనలు మళ్లీ చూడండి.')}</p>}
  {pending&&<button disabled={task.busy} onClick={()=>void task.run(checkVoice)}>{t('Check recording status','रिकॉर्डिंग की स्थिति देखें','రికార్డింగ్ స్థితి చూడండి')}</button>}
  {uncertain&&<button disabled={task.busy} onClick={()=>void task.run(reconcile)}>{t('Check recorded outcome','दर्ज परिणाम देखें','నమోదైన ఫలితం చూడండి')}</button>}
  {view?.state==='PENDING'&&!expired&&!pending&&!uncertain&&<RecordedReview refresh={query.refresh} onBusy={setVoiceBusy} onLock={setVoiceLocked} key={view.id+view.hash} view={view} done={done} manualBusy={task.busy}/>}
  {view?.state==='PENDING'&&!expired&&<div className="row review-actions"><button data-testid="review-approve-button" className="primary" disabled={task.busy||voiceBusy||pending||attempt.current?.decision==='REJECT'} onClick={()=>decide('APPROVE')}>{partial?t('Allow independent offer','स्वतंत्र प्रस्ताव की अनुमति दें','వేరే ఆఫర్‌కు అనుమతించు'):t('Approve reviewed terms','जाँची गई शर्तें स्वीकार करें','పరిశీలించిన షరతులు ఆమోదించండి')}</button>
   <button data-testid="review-reject-button" disabled={task.busy||voiceBusy||pending||attempt.current?.decision==='APPROVE'} onClick={()=>decide('REJECT')}>{partial?t('Decline — keep plan','अस्वीकार करें, योजना रखें','తిరస్కరించి ప్రణాళిక ఉంచండి'):t('Reject','अस्वीकार करें','తిరస్కరించు')}</button></div>}
 </Dialog>
}
