import {useEffect,useLayoutEffect,useRef,useState} from 'react'
import {Failure,key,request,useAction,useQuery} from '../api'
import {micSupport,useRecorder} from '../audio'
import {useT} from '../i18n'
import {ErrorBox} from '../components/ui'
import type {Data,Review} from './Review'

type Challenge = {nonce:string;expires_at:string;phrases:[string,string]}
type Readback = {url:string;node:HTMLAudioElement}

export function RecordedReview({view,done,manualBusy,onBusy,onLock,refresh}:{onLock:(busy:boolean)=>void;refresh:()=>void;onBusy:(busy:boolean)=>void;view:Review;done:(result:Data)=>void;manualBusy:boolean}){
 const t=useT()
 const path='/proposals/'+view.id+'/voice'
 const capability=useQuery<{available:boolean}>(path)
 const task=useAction()
 const active=useRef<AbortController|null>(null)
 const playback=useRef<Readback|null>(null)
 const capture=useRef<Challenge|null>(null)
 const previous=useRef<{id:string}|null>(null)
 const [played,setPlayed]=useState(false)
 const [playing,setPlaying]=useState(false)
 const [ready,setReady]=useState(false)
 const [message,setMessage]=useState('')
 const [canRetry,setCanRetry]=useState(false)
 const attempts=useRef(0)

 function releaseReadback(){
  const current=playback.current
  if(!current)return
  current.node.pause()
  current.node.removeAttribute('src')
  current.node.load()
  URL.revokeObjectURL(current.url)
  playback.current=null
 }
 useEffect(()=>{
  const controller=new AbortController()
  active.current=controller
  return ()=>{active.current?.abort();active.current=null;capture.current=null;releaseReadback()}
 },[view.id,view.hash])

 function current(signal?:AbortSignal){
  return !!signal&&!signal.aborted&&active.current?.signal===signal&&!document.hidden&&!manualBusy&&Date.parse(view.expires_at)>Date.now()
 }

 function readback(){
  window.dispatchEvent(new Event('review-voice-active'))
  setPlayed(false);setReady(false);setMessage('');setCanRetry(false)
  previous.current=null;capture.current=null
  const signal=active.current?.signal
  void task.run(async()=>{
   const blob=await request<Blob>(path+'/readback',{expected_hash:view.hash},{blob:true,signal})
   if(!current(signal))return
   const url=URL.createObjectURL(blob),node=new Audio(url)
   playback.current={url,node}
   node.onerror=()=>{if(current(signal)&&playback.current?.node===node){releaseReadback();setPlaying(false);setMessage(t('Playback unavailable. Use manual review.','आवाज़ उपलब्ध नहीं है। बटन से जाँचें।','ఆడియో అందుబాటులో లేదు. బటన్లతో సమీక్షించండి.'))}}
   node.onended=()=>{if(current(signal)&&playback.current?.node===node){releaseReadback();setPlaying(false);setPlayed(true)}}
   try{await node.play();if(current(signal)&&playback.current?.node===node)setPlaying(true)}catch(error){if(playback.current?.node===node)releaseReadback();if(current(signal))throw error}
  })
 }
 function consent(){
  if(!played||playing)return
  void task.run(async()=>{
   const signal=active.current?.signal
   const challenge=await request<Challenge>(path+'/challenge',{
    expected_hash:view.hash,consent_to_record:true,
   },{signal})
   if(!current(signal))return
   capture.current=challenge
   setReady(true)
  })
 }
 function checkOutcome(){
  void task.run(async()=>{
   const signal=active.current?.signal
   const status=await request<Data>(path+'/status',{action_key:previous.current?.id},{signal})
    .catch(error=>{
     if(!(error instanceof Failure)||error.code!=='ACTION_UNKNOWN')throw error
     return {pending:false,result:null}
    })
   if(!signal||signal.aborted||document.hidden)return
   if(status.pending){setMessage(t('Still processing. Check again shortly.','प्रक्रिया जारी है। फिर जाँचें।','ప్రక్రియ జరుగుతోంది. మళ్లీ చూడండి.'));return}
   previous.current=null;setCanRetry(false)
   const outcome=status.result?.recorded_action_outcome?.status
   if(outcome&&!outcome.startsWith('VOICE_'))done(status.result)
   else setMessage(t('No decision recorded. Review again or use the manual controls.','निर्णय दर्ज नहीं हुआ। दोबारा जाँचें या बटन इस्तेमाल करें।','నిర్ణయం నమోదు కాలేదు. మళ్లీ చూడండి లేదా బటన్లను వాడండి.'))
  })
 }
 function send(attempt:{id:string;blob:Blob;challenge:Challenge}){
  void task.run(async()=>{
   const signal=active.current?.signal
   const result=await request<Data>(path+'/recording',attempt.blob,{
    id:attempt.id,voiceChallenge:attempt.challenge.nonce,signal,
   }).catch(error=>{
    if(!signal||signal.aborted||document.hidden)return null
    if(error instanceof Failure&&error.status>=400&&error.status<500&&error.status!==408&&error.code!=='VOICE_CAPTURE_PENDING'){
     previous.current=null;setCanRetry(false)
    }
    if(!(error instanceof Failure)||error.status!==409)throw error
    if(error.code==='VOICE_DUPLICATE_AUDIO'){
     previous.current=null;setCanRetry(false)
     setMessage(t('This recording was already used. Record a new response or decide manually.',
      'यह रिकॉर्डिंग पहले इस्तेमाल हुई थी। नया जवाब रिकॉर्ड करें या बटन इस्तेमाल करें।',
      'ఈ రికార్డింగ్ ఇప్పటికే వాడారు. కొత్త సమాధానాన్ని రికార్డ్ చేయండి లేదా బటన్లను వాడండి.'))
     return null
    }
    if(error.code==='STALE'||error.code==='EXPIRED'){
     previous.current=null;setCanRetry(false);refresh()
     return null
    }
    throw error
   })
   if(!result||!signal||signal.aborted||document.hidden)return
   const status=String(result.recorded_action_outcome?.status||'')
   if(!status||status==='VOICE_CAPTURE_PENDING'){
    setMessage(t('Recording received. Check the recorded outcome again.','रिकॉर्डिंग मिली। परिणाम दोबारा जाँचें।','రికార్డింగ్ అందింది. ఫలితం మళ్లీ చూడండి.'));return
   }
   setCanRetry(false);previous.current=null
   if(status.startsWith('VOICE_')){
    setMessage(t('No decision was recorded. Review the terms again or use the manual controls.','निर्णय दर्ज नहीं हुआ। शर्तें फिर जाँचें या बटन इस्तेमाल करें।','నిర్ణయం నమోదు కాలేదు. నిబంధనలు మళ్లీ చూడండి లేదా బటన్లను వాడండి.'));return
   }
   done(result)
  })
 }
 const recorder=useRecorder(9,blob=>{
  const challenge=capture.current
  setReady(false);setPlayed(false);capture.current=null
  if(!challenge||!current(active.current?.signal))return
  attempts.current++
  const attempt={id:key(),blob,challenge}
  previous.current={id:attempt.id};setCanRetry(true);send(attempt)
 })
 useLayoutEffect(()=>{
  const locked=task.busy||playing||recorder.pending||recorder.recording
  onBusy(locked||canRetry)
  onLock(locked)
  return ()=>{onBusy(false);onLock(false)}
 },[onBusy,onLock,task.busy,playing,recorder.pending,recorder.recording,canRetry])
 useEffect(()=>{
  function invalidate(){
   active.current?.abort()
   active.current=new AbortController()
   capture.current=null
   recorder.discard();releaseReadback();setPlaying(false);setPlayed(false);setReady(false)
  }
  if(manualBusy)invalidate()
  function hidden(){if(document.hidden)invalidate()}
  document.addEventListener('visibilitychange',hidden)
  return ()=>document.removeEventListener('visibilitychange',hidden)
 },[manualBusy,recorder.discard])

 if(!capability.data?.available||micSupport()!=='ok')return null
 return <section className="stack" aria-label={t('Recorded decision','रिकॉर्ड किया निर्णय','నమోదైన నిర్ణయం')}>
  <ErrorBox error={task.error}/>
  {message&&<p role="status">{message}</p>}
  {recorder.error&&<p role="status">{t('Microphone unavailable. You can still use the manual controls.','माइक्रोफ़ोन उपलब्ध नहीं। बटन का उपयोग कर सकते हैं।','మైక్రోఫోన్ అందుబాటులో లేదు. బటన్లను ఉపయోగించవచ్చు.')}</p>}
  {playing?<button onClick={()=>{releaseReadback();setPlaying(false)}}>{t('Stop reading terms','पढ़ना रोकें','చదవడం ఆపండి')}</button>:
   !canRetry&&!played&&!ready&&!recorder.recording&&attempts.current<2&&<button disabled={task.busy||manualBusy} onClick={readback}>{t('Read terms aloud','शर्तें सुनें','నిబంధనలు వినండి')}</button>}
  {played&&!ready&&<><p>{t('You can access the original decision recording privately for 30 days.','निर्णय की मूल रिकॉर्डिंग आप निजी तौर पर 30 दिन तक सुन सकते हैं।','అసలు నిర్ణయ రికార్డింగ్‌ను మీరు 30 రోజుల పాటు ప్రైవేట్‌గా వినవచ్చు.')}</p>
   <button disabled={task.busy||manualBusy} onClick={consent}>{t('Consent to recording','रिकॉर्डिंग की सहमति दें','రికార్డింగ్‌కు సమ్మతించండి')}</button></>}
  {ready&&<p>{t('Say','बोलें','చెప్పండి')} “{capture.current?.phrases[0]}” {t('or','या','లేదా')} “{capture.current?.phrases[1]}”</p>}
  {ready&&(recorder.pending?<button onClick={recorder.discard}>{t('Cancel microphone request','माइक्रोफ़ोन अनुरोध रद्द करें','మైక్రోఫోన్ అభ్యర్థన రద్దు చేయండి')}</button>:
   recorder.recording?<><button onClick={recorder.stop}>{t('Finish recording','रिकॉर्डिंग पूरी करें','రికార్డింగ్ ముగించండి')}</button>
   <button onClick={recorder.discard}>{t('Discard recording','रिकॉर्डिंग हटाएँ','రికార్డింగ్ తీసివేయండి')}</button></>:
   <button disabled={manualBusy} onClick={()=>{
    if(!capture.current||Date.parse(capture.current.expires_at)<=Date.now()){
     setReady(false);setPlayed(false);setMessage(t('Recording expired. Review the terms again.','समय समाप्त। शर्तें फिर जाँचें।','గడువు ముగిసింది. నిబంధనలు మళ్లీ చూడండి.'));return
    }
    releaseReadback();void recorder.start()
   }}>{t('Start decision recording','निर्णय रिकॉर्ड करना शुरू करें','నిర్ణయం రికార్డ్ చేయండి')}</button>)}
  {canRetry&&<button disabled={task.busy||manualBusy} onClick={checkOutcome}>{t('Check recorded outcome','दर्ज परिणाम जाँचें','నమోదైన ఫలితం చూడండి')}</button>}
 </section>
}
