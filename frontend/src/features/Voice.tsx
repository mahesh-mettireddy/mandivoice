import {useEffect,useRef,useState,type FormEvent} from 'react'
import {Mic,Square,Volume2} from 'lucide-react'
import {request,useAction,useQuery} from '../api'
import {useRecorder} from '../audio'
import {Dialog,ErrorBox,money} from '../components/ui'
import {useT} from '../i18n'
import {WishuCard,type Card,type Selection,type TaskRef} from './WishuCard'
import type {OpenReview} from './Goals'
import type {Review} from './Review'
import type {Me} from '../auth/types'

type VoiceCapabilities = {recognition_locales:string[];speech_locales:string[];history_retention_days:number}
type Context={active_task:TaskRef|null;active_card?:Card;items:TaskRef[];conversation_id:string|null;generation:number;next_cursor:string|null}
type Turn = {cards:Card[];proposal_id?:string;generation:number;client_turn_id:string;outcome:string;text:string;transcript?:string|null;speech_status:string}

type VoiceProps={me:Me;close:()=>void;docked:boolean;review:OpenReview;epoch:number;changed:()=>void;selection?:Selection;select:(s?:Selection)=>void}
export function Voice({me,close,docked,review,epoch,changed,selection,select}:VoiceProps){
 const [page,setPage]=useState(''),[generation,reload]=useState(0),[cached,setCached]=useState<{page:string;data:Context}>()
 const context=useQuery<Context>('/wishu/tasks'+(page?'?cursor='+page:''),epoch+generation)
 useEffect(()=>{if(context.data)setCached({page,data:context.data});else if(context.error)setCached(undefined)},[page,context.data,context.error])
 const session=context.data??(cached?.page===page?cached.data:undefined)
 const editor=useRef<HTMLTextAreaElement>(null)
 function reset(){setReply(undefined);setInput('');stopSpeech();task.clear()}
 async function resume(ref:TaskRef){
  await request('/wishu/tasks/'+ref.id+'/resume',ref)
  if(!active.current)return
  reset();select();setPage('');reload(n=>n+1);editor.current?.focus()
 }
 async function openReview(card:Review){
  stopSpeech()
  const proposal=await request<Review>('/proposals/'+card.id)
  if(!active.current)return
  if(proposal.id!==card.id||proposal.hash!==card.hash||proposal.action!==card.action){
   setWarning(t('Terms changed. Request a fresh review.','शर्तें बदली हैं। फिर जाँच करें।','నిబంధనలు మారాయి. మళ్లీ సమీక్షించండి.'))
   return
  }
  if(!docked)close()
  review(proposal,result=>{
   if(active.current)reset()
   if(proposal.action==='PARTIAL_CONSENT'&&result?.status==='CONSENT_GRANTED'&&selection?.kind==='LISTING'){
    const terms=proposal.canonical_display
    select({...selection,label:selection.label+' · '+terms.qty_kg+' kg · '+money(terms.rate_paise_per_kg)+'/kg · '+terms.pickup})
   }else select()
  })
 }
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
  if(inFlight.current||!session)return
  const {conversation_id,generation,active_task}=session
  const info={conversation_id,expected_generation:generation,task_ref:active_task,ui_context:selection?{kind:selection.kind,id:selection.id,version:selection.version}:undefined}
  if(body instanceof FormData){
   for(const [key,value] of Object.entries(info)){
    if(value!=null)body.set(key,typeof value==='string'?value:JSON.stringify(value))
   }
  }else body={...(body as object),...info}
  setWarning('')
  const abort=new AbortController()
  inFlight.current={id,abort}
  try{
   const value=await request<Turn>('/wishu/turn',body,{signal:abort.signal})
   if(active.current&&!abort.signal.aborted){
    setReply(value)
    setInput(value.outcome==='CLARIFICATION'?(value.transcript??''):'')
    if(value.outcome==='DRAFT')changed()
    if(value.transcript&&value.speech_status==='AVAILABLE'&&cap.data?.speech_locales?.includes(me.language)&&!document.hidden){
     void listen(value).catch(()=>{
      if(active.current)setWarning(t('Audio unavailable. Read the reply or tap Listen again.','आवाज़ उपलब्ध नहीं है। जवाब पढ़ें या फिर सुनें।','ఆడియో అందుబాటులో లేదు. సమాధానం చదవండి లేదా మళ్లీ వినండి.'))
     })
    }
   }
  }finally{
   if(inFlight.current?.id===id)inFlight.current=undefined
   if(active.current)reload(n=>n+1)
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
  void request('/wishu/turns/'+current.id+'/cancel',{}).catch(()=>undefined).finally(()=>{if(active.current)reload(n=>n+1)})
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
  void task.run(()=>send(id,{client_turn_id:id,modality:'TEXT',locale_hint:me.language,text,...(reply?.transcript&&reply.outcome==='CLARIFICATION'?{correction_of:reply.client_turn_id}:{})}))
 }

 async function listen(answer=reply){
  if(!answer||recorder.recording||recorder.pending)return
  stopSpeech()
  const generation=playbackGeneration.current
  const audio=await request<Blob>('/wishu/turns/'+answer.client_turn_id+'/speech',{}, {blob:true})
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
 const busy=task.busy||recorder.recording||recorder.pending||!session
 const content=<div className="stack wishu-workspace">
  <ErrorBox error={context.error} retry={context.refresh}/>
  {session&&session.items.length>0&&<div className="stack">
   <label>{t('Continue a task','काम जारी रखें','పని కొనసాగించండి')}
    <select disabled={busy} value={session.active_task?.id??''} onChange={e=>{
      const next=session.items.find(r=>r.id===e.target.value)
      if(next)void task.run(()=>resume(next))
    }}>
     <option value="" disabled>{t('Choose a task','काम चुनें','పని ఎంచుకోండి')}</option>
     {session.items.map(item=><option key={item.id} value={item.id}>{item.kind.replaceAll('_',' ')} · {item.id.slice(0,6)} · v{item.revision}</option>)}
    </select>
   </label>
   {page&&<button disabled={busy} onClick={()=>setPage('')}>{t('First page','पहला पृष्ठ','మొదటి పేజీ')}</button>}
   {session.next_cursor&&<button disabled={busy} onClick={()=>setPage(session.next_cursor!)}>{t('More tasks','और काम','మరిన్ని పనులు')}</button>}
  </div>}
  {selection&&<div className="spread"><strong>{selection.label} · v{selection.version}</strong>
   <button disabled={busy} onClick={()=>{reset();select()}}>{t('Clear selection','चयन हटाएँ','ఎంపిక తొలగించు')}</button></div>}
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
   <button type="button" disabled={busy} onClick={()=>{stopSpeech();void recorder.start()}}><Mic size={20}/>{t('Start recording','रिकॉर्डिंग शुरू करें','రికార్డింగ్ ప్రారంభించండి')}</button>}
  </div>}
  {recorder.error&&<p role="alert">{recorder.error==='oversize'||recorder.error==='empty'
    ?t('Recording empty or too large. Please record again.','रिकॉर्डिंग खाली या बहुत बड़ी है। दोबारा रिकॉर्ड करें।','రికార్డింగ్ ఖాళీగా లేదా చాలా పెద్దగా ఉంది. మళ్లీ రికార్డ్ చేయండి.')
    :t('The microphone is unavailable. Check permissions or type instead.','माइक्रोफ़ोन उपलब्ध नहीं है। अनुमति जाँचें या लिखें।','మైక్రోఫోన్ అందుబాటులో లేదు. అనుమతులను చూడండి లేదా టైప్ చేయండి.')}</p>}
  {warning&&<p role="alert">{warning}</p>}
  <form className="stack" onSubmit={type}>
   <label>{t('Type to Wishu or edit the transcript','Wishu को लिखें या ट्रांसक्रिप्ट संपादित करें','Wishu కి టైప్ చేయండి లేదా లిప్యంతరీకరణను సవరించండి')}
   <textarea ref={editor} disabled={task.busy} rows={3} maxLength={4000} value={input} onChange={e=>setInput(e.target.value)}/></label>
   <div className="row"><button className="primary" disabled={!input.trim()||busy}>{t('Send','भेजें','పంపండి')}</button>
    {task.busy&&inFlight.current&&<button type="button" onClick={cancelTurn}>{t('Cancel request','अनुरोध रद्द करें','అభ్యర్థన రద్దు చేయండి')}</button>}</div>
  </form>
  <ErrorBox error={task.error}/>
  {reply&&<div className="card" role="status"><p>{reply.text}</p>
   {reply.transcript&&<p>{t('You said','आपने कहा','మీరు చెప్పింది')} · {reply.transcript}</p>}
   {reply.transcript&&reply.outcome==='DRAFT'&&<small>{t('Draft saved. Type only the change below.','मसौदा सहेजा गया। नीचे सिर्फ़ बदलाव लिखें।','ముసాయిదా సేవ్ అయింది. మార్పు మాత్రమే రాయండి.')}</small>}
   {playing?<button type="button" onClick={stopSpeech}>{t('Stop playback','चलाना रोकें','ప్లేబ్యాక్ ఆపండి')}</button>:
    ['AVAILABLE','FAILED'].includes(reply.speech_status)&&cap.data?.speech_locales?.includes(me.language)&&
    <button type="button" disabled={task.busy||recorder.recording||recorder.pending} onClick={()=>void task.run(()=>listen())}><Volume2 size={18}/>{t('Listen','सुनें','వినండి')}</button>}
  </div>}
  {reply?.cards.map((card,i)=><WishuCard key={reply.client_turn_id+i} card={card} busy={busy}
   review={card.kind==='REVIEW'&&card.data.id===reply.proposal_id?()=>void task.run(()=>openReview(card.data)):undefined}
   select={s=>{reset();select(s);editor.current?.focus()}} edit={()=>editor.current?.focus()}/>)}
  {session?.active_card&&!reply?.cards.some(c=>c.kind===session.active_card?.kind)&&
   <details><summary>{t('Current task','मौजूदा काम','ప్రస్తుత పని')}</summary>
    <WishuCard card={session.active_card} busy={busy} edit={()=>editor.current?.focus()}/>
   </details>}
 </div>
 return docked?<section className="wishu-panel" aria-label="Wishu"><h2>Wishu</h2>{content}</section>
  :<Dialog title="Wishu" close={close}>{content}</Dialog>
}
