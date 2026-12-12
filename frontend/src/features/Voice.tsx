import {useEffect,useRef,useState,type FormEvent} from 'react'
import {Mic,Square,Volume2} from 'lucide-react'
import {request,useAction,useQuery} from '../api'
import {useRecorder} from '../audio'
import {Dialog,ErrorBox} from '../components/ui'
import {useT} from '../i18n'
import type {Me} from '../auth/types'

type VoiceCapabilities = {recognition_locales:string[];speech_locales:string[];history_retention_days:number}
type Turn = {client_turn_id:string;outcome:string;text:string;transcript?:string|null;speech_status:string}

export function Voice({me,close}:{me:Me;close:()=>void}){
 const t=useT(),cap=useQuery<VoiceCapabilities>('/capabilities'),task=useAction()
 const [input,setInput]=useState(''),[reply,setReply]=useState<Turn>(),[playing,setPlaying]=useState(false)
 const [warning,setWarning]=useState('')
 const inFlight=useRef<{id:string;abort:AbortController} | undefined>(undefined)
 const player=useRef<{node:HTMLAudioElement;url:string}|null>(null)
 const active=useRef(true)
 const playbackGeneration=useRef(0)

 function stopSpeech(){
  playbackGeneration.current++
  const current=player.current
  player.current=null
  if(current){
   current.node.pause()
   URL.revokeObjectURL(current.url)
  }
  if(active.current)setPlaying(false)
 }

 async function send(id:string,body:unknown){
  if(inFlight.current)return
  setWarning('')
  const abort=new AbortController()
  inFlight.current={id,abort}
  try{
   const value=await request<Turn>('/wishu/turn',body,{signal:abort.signal})
   if(active.current&&!abort.signal.aborted){
    setReply(value)
    if(value.transcript)setInput(value.transcript)
   }
  }finally{
   if(inFlight.current?.id===id)inFlight.current=undefined
  }
 }

 const meter=useRef<HTMLMeterElement>(null)
 const recorder=useRecorder(30,blob=>{
  if(blob.size>5*1024*1024){
   setWarning(t('The recording is too large. Try a shorter clip or type.','रिकॉर्डिंग बड़ी है। छोटा संदेश रिकॉर्ड करें या लिखें।','రికార్డింగ్ పెద్దది. చిన్న సందేశాన్ని రికార్డ్ చేయండి లేదా టైప్ చేయండి.'))
   return
  }
  const id=crypto.randomUUID(), form=new FormData()
  form.set('audio',blob,'recording');form.set('modality','AUDIO')
  form.set('client_turn_id',id);form.set('locale_hint',me.language)
  void task.run(()=>send(id,form))
 })

 useEffect(()=>{
  if(!recorder.recording)return
  let frame=0
  function update(){
   if(meter.current)meter.current.value=recorder.level.current
   frame=requestAnimationFrame(update)
  }
  frame=requestAnimationFrame(update)
  return ()=>cancelAnimationFrame(frame)
 },[recorder.recording,recorder.level])

 function cancelTurn(){
  const current=inFlight.current
  if(!current)return
  current.abort.abort()
  inFlight.current=undefined
  void request('/wishu/turns/'+current.id+'/cancel',{}).catch(()=>undefined)
 }
 useEffect(()=>{
  active.current=true
  function stopAudio(){recorder.discard();stopSpeech()}
  function hidden(){if(document.hidden)stopAudio()}
  document.addEventListener('visibilitychange',hidden)
  window.addEventListener('review-voice-active',stopAudio)
  return ()=>{
   active.current=false
   document.removeEventListener('visibilitychange',hidden)
   window.removeEventListener('review-voice-active',stopAudio)
   cancelTurn()
   stopSpeech()
  }
 },[recorder.discard])

 function type(event:FormEvent){
  event.preventDefault()
  const text=input.trim()
  if(!text||recorder.recording||recorder.pending)return
  stopSpeech()
  const id=crypto.randomUUID()
  void task.run(()=>send(id,{client_turn_id:id,modality:'TEXT',locale_hint:me.language,text,...(reply?.transcript?{correction_of:reply.client_turn_id}:{})}))
 }

 async function listen(){
  if(!reply||recorder.recording||recorder.pending)return
  stopSpeech()
  const generation=playbackGeneration.current
  const audio=await request<Blob>('/wishu/turns/'+reply.client_turn_id+'/speech',{}, {blob:true})
  if(!active.current||generation!==playbackGeneration.current)return
  const url=URL.createObjectURL(audio)
  const node=new Audio(url)
  player.current={node,url}
  const finished=()=>{if(player.current?.node===node)stopSpeech()}
  node.addEventListener('ended',finished,{once:true})
  node.addEventListener('error',finished,{once:true})
  try{
   await node.play()
   if(active.current&&player.current?.node===node)setPlaying(true)
  }catch(error){finished();throw error}
 }

 const available=cap.data?.recognition_locales?.includes(me.language)===true
 return <Dialog title="Wishu" close={close}>
  <ErrorBox error={cap.error} retry={cap.refresh}/>
  {cap.data&&<small>{t(
    'Wishu text stays in your private history for up to '+cap.data.history_retention_days+' days.',
    'Wishu का लेख '+cap.data.history_retention_days+' दिनों तक आपके निजी इतिहास में रहता है।',
    'Wishu వచనం '+cap.data.history_retention_days+' రోజుల వరకు మీ ప్రైవేట్ చరిత్రలో ఉంటుంది.',
  )}</small>}
  {!available&&<p className="notice" data-testid="voice-unavailable">{t('Voice is unavailable for this language. Type instead.','इस भाषा में आवाज़ उपलब्ध नहीं है। लिखकर पूछें।','ఈ భాషలో వాయిస్ అందుబాటులో లేదు. టైప్ చేయండి.')}</p>}
  {available&&<div className="row">
   {recorder.pending?<button onClick={recorder.discard}>{t('Cancel microphone request','माइक्रोफ़ोन अनुरोध रद्द करें','మైక్రోఫోన్ అభ్యర్థన రద్దు చేయండి')}</button>:
   recorder.recording?<><button type="button" onClick={recorder.stop}><Square size={18}/>{t('Finish recording','रिकॉर्डिंग पूरी करें','రికార్డింగ్ ముగించండి')}</button>
   <button type="button" onClick={recorder.discard}>{t('Discard recording','रिकॉर्डिंग हटाएँ','రికార్డింగ్ తీసివేయండి')}</button>
   <meter ref={meter} min={0} max={1} value={0} aria-label={t('Microphone level','माइक्रोफ़ोन स्तर','మైక్రోఫోన్ స్థాయి')}/></>:
   <button type="button" disabled={task.busy} onClick={()=>{stopSpeech();void recorder.start()}}><Mic size={20}/>{t('Start recording','रिकॉर्डिंग शुरू करें','రికార్డింగ్ ప్రారంభించండి')}</button>}
  </div>}
  {recorder.error&&<p role="alert">{recorder.error==='oversize'||recorder.error==='empty'
    ?t('Recording empty or too large. Please record again.','रिकॉर्डिंग खाली या बहुत बड़ी है। दोबारा रिकॉर्ड करें।','రికార్డింగ్ ఖాళీగా లేదా చాలా పెద్దగా ఉంది. మళ్లీ రికార్డ్ చేయండి.')
    :t('The microphone is unavailable. Check permissions or type instead.','माइक्रोफ़ोन उपलब्ध नहीं है। अनुमति जाँचें या लिखें।','మైక్రోఫోన్ అందుబాటులో లేదు. అనుమతులను చూడండి లేదా టైప్ చేయండి.')}</p>}
  {warning&&<p role="alert">{warning}</p>}
  <form className="stack" onSubmit={type}>
   <label>{t('Type to Wishu or edit the transcript','Wishu को लिखें या ट्रांसक्रिप्ट संपादित करें','Wishu కి టైప్ చేయండి లేదా లిప్యంతరీకరణను సవరించండి')}
   <textarea rows={3} maxLength={4000} value={input} onChange={e=>setInput(e.target.value)}/></label>
   <div className="row"><button className="primary" disabled={!input.trim()||task.busy||recorder.recording||recorder.pending}>{t('Send','भेजें','పంపండి')}</button>
    {task.busy&&inFlight.current&&<button type="button" onClick={cancelTurn}>{t('Cancel request','अनुरोध रद्द करें','అభ్యర్థన రద్దు చేయండి')}</button>}</div>
  </form>
  <ErrorBox error={task.error}/>
  {reply&&<div className="card" role="status"><p>{reply.text}</p>
   {playing?<button type="button" onClick={stopSpeech}>{t('Stop playback','चलाना रोकें','ప్లేబ్యాక్ ఆపండి')}</button>:
    reply.speech_status==='AVAILABLE'&&!reply.transcript&&cap.data?.speech_locales?.includes(me.language)&&
    <button type="button" disabled={task.busy||recorder.recording||recorder.pending} onClick={()=>void task.run(listen)}><Volume2 size={18}/>{t('Listen','सुनें','వినండి')}</button>}
  </div>}
 </Dialog>
}
