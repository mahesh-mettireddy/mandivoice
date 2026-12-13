import {useEffect,useRef,useState,type FormEvent,type ReactNode} from 'react'
import {Mic,Square,Trash2,Volume2,X,Keyboard,ChevronDown,MessageCircle} from 'lucide-react'
import {request,useAction,useQuery} from '../api'
import {useRecorder} from '../audio'
import {Dialog,ErrorBox,money} from '../components/ui'
import {Waveform} from '../components/Waveform'
import {Badge} from '../components/commerce'
import {useT} from '../i18n'
import {WishuCard,TalkButton,selectionLabel,type Card,type Selection,type TaskRef} from './WishuCard'
import type {Data} from './Review'
import type {OpenReview} from './Goals'
import type {Review} from './Review'
import type {Me} from '../auth/types'

type VoiceCapabilities = {recognition_locales:string[];speech_locales:string[];history_retention_days:number}
type Context={active_task:TaskRef|null;active_card?:Card;items:TaskRef[];conversation_id:string|null;generation:number;next_cursor:string|null}
type Turn = {error_code?:string|null;cards:Card[];proposal_id?:string;generation:number;client_turn_id:string;outcome:string;text:string;transcript?:string|null;speech_status:string}
type Phase='loading'|'idle'|'unavailable'|'permission'|'recording'|'processing'|'speaking'|'clarify'|'review'|'result'|'failed'

/* One Wishu controller. mode="home" renders the voice-first stage in the page; mode="sheet" renders the same
   controller inside a dialog for the detailed workspace. Shell mounts at most one at a time. */
type VoiceProps={me:Me;close:()=>void;mode:'home'|'sheet';review:OpenReview;epoch:number;changed:()=>void;selection?:Selection;select:(s?:Selection)=>void;greeting?:ReactNode;hints?:string[]}
export function Voice({me,close,mode,review,epoch,changed,selection,select,greeting,hints=[]}:VoiceProps){
 const home=mode==='home'
 const [page,setPage]=useState(''),[generation,reload]=useState(0),[cached,setCached]=useState<{page:string;data:Context}>()
 const context=useQuery<Context>('/wishu/tasks'+(page?'?cursor='+page:''),epoch+generation)
 useEffect(()=>{if(context.data)setCached({page,data:context.data});else if(context.error)setCached(undefined)},[page,context.data,context.error])
 const session=context.data??(cached?.page===page?cached.data:undefined)
 const editor=useRef<HTMLTextAreaElement>(null),zone=useRef<HTMLDivElement>(null)
 const [typing,setTyping]=useState(false)
 function openTyping(){setTyping(true);requestAnimationFrame(()=>editor.current?.focus())}
 function reset(){setReply(undefined);setInput('');stopSpeech();task.clear()}
 async function resume(ref:TaskRef){
  await request('/wishu/tasks/'+ref.id+'/resume',ref)
  if(!active.current)return
  reset();select();setPage('');reload(n=>n+1);openTyping()
 }
 async function openReview(card:Review){
  stopSpeech()
  const proposal=await request<Review>('/proposals/'+card.id)
  if(!active.current)return
  if(proposal.id!==card.id||proposal.hash!==card.hash||proposal.action!==card.action){
   setWarning(t('Terms changed. Request a fresh review.','शर्तें बदली हैं। फिर जाँच करें।','నిబంధనలు మారాయి. మళ్లీ సమీక్షించండి.'))
   return
  }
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

 /* Suggested commands are ordinary typed turns: the server interprets them and any consequential step still opens a review. */
 function ask(text:string){
  if(busy||recorder.recording||recorder.pending)return
  stopSpeech()
  const id=crypto.randomUUID()
  void task.run(()=>send(id,{client_turn_id:id,modality:'TEXT',locale_hint:me.language,text}))
 }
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
 const processing=task.busy&&!!inFlight.current
 const needsReview=!!reply?.cards.some(c=>c.kind==='REVIEW')
 const failedTurn=!!reply&&['FAILED','EXPIRED','STALE','UNCERTAIN','CANCELLED','REJECTED'].includes(reply.outcome)
 const phase:Phase=!cap.data||!session?'loading':recorder.pending?'permission':recorder.recording?'recording':processing?'processing'
  :playing?'speaking':(task.error||recorder.error||warning||failedTurn)?'failed':needsReview?'review':reply?.outcome==='CLARIFICATION'?'clarify':reply?'result':!available?'unavailable':'idle'
 const showComposer=typing||!available||reply?.outcome==='CLARIFICATION'

 function tapMic(){
  if(recorder.recording){recorder.stop();return}
  if(recorder.pending){recorder.discard();return}
  if(!available){openTyping();return}
  stopSpeech();setWarning('');void recorder.start()
 }
 const caption:Record<Phase,[string,string]>={
  loading:[t('Getting Wishu ready…','Wishu तैयार हो रहा है…','Wishu సిద్ధమవుతోంది…'),''],
  idle:[t('Tap to speak','बोलने के लिए दबाएँ','మాట్లాడటానికి నొక్కండి'),t('Speak in your language. You can also type.','अपनी भाषा में बोलें। लिख भी सकते हैं।','మీ భాషలో మాట్లాడండి. టైప్ కూడా చేయవచ్చు.')],
  unavailable:[t('Voice is not available right now','अभी आवाज़ उपलब्ध नहीं है','ప్రస్తుతం వాయిస్ అందుబాటులో లేదు'),t('Speech service is not configured for this language. Typing works fully.','इस भाषा के लिए आवाज़ सेवा चालू नहीं है। लिखकर सब कुछ कर सकते हैं।','ఈ భాషకు వాయిస్ సేవ సెటప్ కాలేదు. టైప్ చేసి అన్నీ చేయవచ్చు.')],
  permission:[t('Allow microphone access','माइक्रोफ़ोन की अनुमति दें','మైక్రోఫోన్ అనుమతి ఇవ్వండి'),t('Your browser is asking for permission.','ब्राउज़र अनुमति माँग रहा है।','మీ బ్రౌజర్ అనుమతి అడుగుతోంది.')],
  recording:[t('Listening — tap to finish','सुन रहा है — पूरा करने के लिए दबाएँ','వింటోంది — ముగించడానికి నొక్కండి'),t('Up to 30 seconds.','अधिकतम 30 सेकंड।','గరిష్ఠంగా 30 సెకన్లు.')],
  processing:[t('Wishu is working on it','Wishu काम कर रहा है','Wishu పని చేస్తోంది'),t('You can cancel this request.','आप यह अनुरोध रद्द कर सकते हैं।','ఈ అభ్యర్థనను రద్దు చేయవచ్చు.')],
  speaking:[t('Wishu is speaking','Wishu बोल रहा है','Wishu మాట్లాడుతోంది'),''],
  clarify:[t('Wishu needs one more detail','Wishu को एक और जानकारी चाहिए','Wishu కి మరో వివరం కావాలి'),t('Answer by voice or correct the text below.','बोलकर बताएँ या नीचे लिखा सुधारें।','మాట్లాడి చెప్పండి లేదా కింద సరిచేయండి.')],
  review:[t('Your decision is needed','आपका निर्णय चाहिए','మీ నిర్ణయం కావాలి'),t('Nothing is committed until you approve.','आपकी स्वीकृति तक कुछ तय नहीं होता।','మీరు ఆమోదించే వరకు ఏదీ ఖరారు కాదు.')],
  result:available?[t('Tap to speak again','फिर बोलने के लिए दबाएँ','మళ్లీ మాట్లాడటానికి నొక్కండి'),'']:[t('Type your next message','अगला संदेश लिखें','తదుపరి సందేశం టైప్ చేయండి'),t('Voice is not configured here; typing works fully.','यहाँ आवाज़ चालू नहीं है; लिखकर सब कुछ कर सकते हैं।','ఇక్కడ వాయిస్ సెటప్ కాలేదు; టైప్ చేసి అన్నీ చేయవచ్చు.')],
  failed:[t('That did not go through','यह पूरा नहीं हुआ','అది పూర్తి కాలేదు'),t('Nothing was changed. Try again or type.','कुछ नहीं बदला। फिर कोशिश करें या लिखें।','ఏదీ మారలేదు. మళ్లీ ప్రయత్నించండి లేదా టైప్ చేయండి.')],
 }
 const outcomeLabel:Record<string,string>={
  INFORMATION:t('Information','जानकारी','సమాచారం'),DRAFT:t('Private draft saved','निजी मसौदा सहेजा','ప్రైవేట్ ముసాయిదా సేవ్ అయింది'),
  CLARIFICATION:t('Needs a detail','जानकारी चाहिए','వివరం కావాలి'),APPROVAL_REQUIRED:t('Review required','जाँच ज़रूरी','సమీక్ష అవసరం'),
  RECOMMENDATION:t('Recommendation','सुझाव','సూచన'),FAILED:t('Not completed','पूरा नहीं हुआ','పూర్తి కాలేదు')}
 const micLabel=recorder.recording?t('Finish recording','रिकॉर्डिंग पूरी करें','రికార్డింగ్ ముగించండి'):recorder.pending?t('Cancel microphone request','माइक्रोफ़ोन अनुरोध रद्द करें','మైక్రోఫోన్ అభ్యర్థన రద్దు చేయండి')
  :available?t('Start recording','रिकॉर्डिंग शुरू करें','రికార్డింగ్ ప్రారంభించండి'):t('Type to Wishu','Wishu को लिखें','Wishu కి టైప్ చేయండి')

 const content=<div className={'stage wishu-workspace '+(home?'home':'compact')} data-phase={phase} data-testid="wishu-stage">
  <ErrorBox error={context.error} retry={context.refresh}/>
  {home&&greeting}
  {selection&&<div className="context-panel rise" data-testid="wishu-selection">
   <div className="context-chip"><MessageCircle size={16} aria-hidden="true"/><span><small>{t('Discussing','चर्चा में','చర్చలో ఉంది')} · {selection.kind==='OFFER'?t('Offer','प्रस्ताव','ఆఫర్'):t('Listing','बिक्री','ప్రకటన')} · v{selection.version}</small><strong data-testid="wishu-selection-label">{selection.label}</strong></span>
    <button className="plain" aria-label={t('Clear selection','चयन हटाएँ','ఎంపిక తొలగించు')} disabled={busy} onClick={()=>{reset();select()}} data-testid="wishu-selection-clear"><X size={18}/></button></div>
   <div className="suggestions" role="group" aria-label={t('Suggested requests','सुझाए गए अनुरोध','సూచించిన అభ్యర్థనలు')}>
    {suggestions(t,selection.kind,me.role==='SELLER').map(text=><button key={text} type="button" className="suggestion" disabled={busy||recorder.recording} onClick={()=>ask(text)} data-testid="wishu-suggestion">{text}</button>)}
   </div>
   <small className="muted">{t('Suggestions only prepare a review. Nothing is sent until you approve.','सुझाव केवल समीक्षा तैयार करते हैं। आपकी मंज़ूरी तक कुछ नहीं भेजा जाता।','సూచనలు సమీక్షను మాత్రమే సిద్ధం చేస్తాయి. మీరు ఆమోదించే వరకు ఏదీ పంపబడదు.')}</small>
  </div>}
  <div className={'mic-zone '+phase} ref={zone}>
   <button type="button" className={'mic '+phase+(cap.data&&!available?' unavailable':'')} aria-label={micLabel} aria-pressed={recorder.recording} disabled={phase==='loading'||processing}
    onClick={tapMic} data-testid="wishu-mic-button">
    {recorder.recording?<Square size={34} fill="currentColor" aria-hidden="true"/>:available||!cap.data?<Mic size={44} aria-hidden="true"/>:<Keyboard size={40} aria-hidden="true"/>}
   </button>
  </div>
  <div className="mic-status" aria-live="polite" data-testid="wishu-status">
   <p className="mic-caption" data-testid={cap.data&&!available?'voice-unavailable':undefined}>{caption[phase][0]}</p>
   <p className="mic-sub">{caption[phase][1]}</p>
  </div>
  {recorder.recording&&<><Waveform level={recorder.level} zone={zone}/>
   <meter className="sr-only" ref={meter} min={0} max={1} value={0} aria-label={t('Microphone level','माइक्रोफ़ोन स्तर','మైక్రోఫోన్ స్థాయి')}/></>}
  <div className="stage-controls">
   {recorder.recording&&<><button type="button" onClick={recorder.stop} data-testid="wishu-finish-button"><Square size={16} aria-hidden="true"/>{t('Finish','पूरा करें','ముగించండి')}</button>
    <button type="button" className="danger" onClick={recorder.discard} data-testid="wishu-discard-button"><Trash2 size={16} aria-hidden="true"/>{t('Discard','हटाएँ','తీసివేయండి')}</button></>}
   {recorder.pending&&<button type="button" onClick={recorder.discard}>{t('Cancel','रद्द करें','రద్దు')}</button>}
   {processing&&<button type="button" onClick={cancelTurn} data-testid="wishu-cancel-request-button">{t('Cancel request','अनुरोध रद्द करें','అభ్యర్థన రద్దు చేయండి')}</button>}
   {playing&&<button type="button" onClick={stopSpeech}>{t('Stop playback','चलाना रोकें','ప్లేబ్యాక్ ఆపండి')}</button>}
   {available&&!showComposer&&!recorder.recording&&!recorder.pending&&!processing&&
    <button type="button" className="type-toggle" onClick={openTyping} data-testid="wishu-type-instead-button"><Keyboard size={16} aria-hidden="true"/>{t('Type instead','लिखकर पूछें','టైప్ చేయండి')}</button>}
  </div>
  {recorder.error&&<p role="alert" className="notice danger">{recorder.error==='oversize'||recorder.error==='empty'
    ?t('Recording empty or too large. Please record again.','रिकॉर्डिंग खाली या बहुत बड़ी है। दोबारा रिकॉर्ड करें।','రికార్డింగ్ ఖాళీగా లేదా చాలా పెద్దగా ఉంది. మళ్లీ రికార్డ్ చేయండి.')
    :t('The microphone is unavailable. Check permissions or type instead.','माइक्रोफ़ोन उपलब्ध नहीं है। अनुमति जाँचें या लिखें।','మైక్రోఫోన్ అందుబాటులో లేదు. అనుమతులను చూడండి లేదా టైప్ చేయండి.')}</p>}
  {warning&&<p role="alert" className="notice">{warning}</p>}
  <ErrorBox error={cap.error} retry={cap.refresh}/>

  {!reply&&hints.length>0&&!processing&&!recorder.recording&&!recorder.pending&&<div className="hints" aria-label={t('Examples','उदाहरण','ఉదాహరణలు')}>
   {hints.map(h=><button key={h} type="button" className="hint" onClick={()=>{setInput(h);openTyping()}}>“{h}”</button>)}</div>}

  <ErrorBox error={task.error}/>
  {reply&&<section className="conversation" aria-label={t('Wishu reply','Wishu का जवाब','Wishu సమాధానం')} data-testid="wishu-reply">
   {reply.transcript&&<div className="said rise"><small>{t('You said','आपने कहा','మీరు చెప్పింది')}</small><p>{reply.transcript}</p>
    <button type="button" className="plain" onClick={()=>{setInput(reply.transcript??'');openTyping()}}>{t('Edit','सुधारें','సవరించండి')}</button></div>}
   <div className="wishu-says rise"><span className="wishu-mark" aria-hidden="true">W</span><div className="stack compact">
    <Badge tone={failedTurn?'danger':reply.outcome==='APPROVAL_REQUIRED'||reply.outcome==='CLARIFICATION'?'attention':'brand'} testid="wishu-outcome-badge">{outcomeLabel[reply.outcome]??reply.outcome}</Badge>
    <p role="status" data-testid="wishu-reply-text">{reply.text}</p>
    {reply.transcript&&reply.outcome==='DRAFT'&&<small>{t('Draft saved. Say or type only the change.','मसौदा सहेजा गया। सिर्फ़ बदलाव बोलें या लिखें।','ముసాయిదా సేవ్ అయింది. మార్పు మాత్రమే చెప్పండి లేదా రాయండి.')}</small>}
    {!playing&&['AVAILABLE','FAILED'].includes(reply.speech_status)&&cap.data?.speech_locales?.includes(me.language)&&
     <button type="button" disabled={task.busy||recorder.recording||recorder.pending} onClick={()=>void task.run(()=>listen())}><Volume2 size={18} aria-hidden="true"/>{t('Listen','सुनें','వినండి')}</button>}
   </div></div>
   {reply.cards.map((card,i)=><WishuCard key={reply.client_turn_id+i} card={card} busy={busy}
    review={card.kind==='REVIEW'&&card.data.id===reply.proposal_id?()=>void task.run(()=>openReview(card.data)):undefined}
    select={s=>{reset();select(s);openTyping()}} edit={openTyping} current={selection?.id}/>)}
   {reply.error_code==='TARGET'&&<TargetPicker seller={me.role==='SELLER'} busy={busy} current={selection?.id} select={s=>{reset();select(s);openTyping()}}/>}
  </section>}
  {showComposer&&<form className="composer rise" onSubmit={type} data-testid="wishu-composer">
   <label>{reply?.outcome==='CLARIFICATION'&&reply.transcript?t('Correct what Wishu heard','Wishu ने जो सुना उसे सुधारें','Wishu విన్నదాన్ని సరిచేయండి'):t('Type to Wishu or edit the transcript','Wishu को लिखें या ट्रांसक्रिप्ट संपादित करें','Wishu కి టైప్ చేయండి లేదా లిప్యంతరీకరణను సవరించండి')}
   <textarea ref={editor} disabled={task.busy} rows={2} maxLength={4000} value={input} onChange={e=>setInput(e.target.value)} data-testid="wishu-text-input"
    onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit()}}}/></label>
   <div className="spread"><small>{cap.data&&t(
    'Kept in your private history for '+cap.data.history_retention_days+' days.',
    'आपके निजी इतिहास में '+cap.data.history_retention_days+' दिन तक रहता है।',
    'మీ ప్రైవేట్ చరిత్రలో '+cap.data.history_retention_days+' రోజులు ఉంటుంది.')}</small>
    <button className="primary" disabled={!input.trim()||busy} data-testid="wishu-send-button">{t('Send','भेजें','పంపండి')}</button></div>
  </form>}
  {session?.active_card&&!reply?.cards.some(c=>c.kind===session.active_card?.kind)&&
   <details className="more task-current"><summary>{t('Current task','मौजूदा काम','ప్రస్తుత పని')}<ChevronDown size={16} aria-hidden="true"/></summary>
    <WishuCard card={session.active_card} busy={busy} edit={openTyping}/>
   </details>}
  {session&&session.items.length>0&&<details className="more tasks"><summary data-testid="wishu-saved-tasks">{t('Saved tasks','सहेजे काम','సేవ్ చేసిన పనులు')} ({session.items.length}{session.next_cursor?'+':''})<ChevronDown size={16} aria-hidden="true"/></summary>
   <label>{t('Continue a task','काम जारी रखें','పని కొనసాగించండి')}
    <select disabled={busy} value={session.active_task?.id??''} onChange={e=>{
      const next=session.items.find(r=>r.id===e.target.value)
      if(next)void task.run(()=>resume(next))
    }}>
     <option value="" disabled>{t('Choose a task','काम चुनें','పని ఎంచుకోండి')}</option>
     {session.items.map(item=><option key={item.id} value={item.id}>{item.kind.replaceAll('_',' ')} · {item.id.slice(0,6)} · v{item.revision}</option>)}
    </select>
   </label>
   <div className="row">{page&&<button disabled={busy} onClick={()=>setPage('')}>{t('First page','पहला पृष्ठ','మొదటి పేజీ')}</button>}
   {session.next_cursor&&<button disabled={busy} onClick={()=>setPage(session.next_cursor!)}>{t('More tasks','और काम','మరిన్ని పనులు')}</button>}</div>
  </details>}
 </div>
 return home?<section className="wishu-home" aria-label="Wishu">{content}</section>
  :<Dialog title={t('Wishu · your agent','Wishu · आपका सहायक','Wishu · మీ సహాయకుడు')} close={close}>{content}</Dialog>
}

/* Wording uses the server's own action vocabulary; the server still decides and every consequential step is a review. */
function suggestions(t:ReturnType<typeof useT>,kind:Selection['kind'],seller:boolean):string[]{
 if(kind==='OFFER')return [t('Explain these terms','ये शर्तें समझाएँ','ఈ నిబంధనలు వివరించండి'),t('Approve these terms','ये शर्तें मंजूर करें','ఈ నిబంధనలు ఆమోదించు'),t('Make a counteroffer','जवाबी प्रस्ताव दें','కౌంటర్ ఆఫర్ ఇవ్వండి'),t('Reject this offer','यह प्रस्ताव अस्वीकार करें','ఈ ఆఫర్ తిరస్కరించు')]
 if(seller)return [t('Show my stock','मेरा स्टॉक दिखाएँ','నా స్టాక్ చూపించు'),t('Renew this listing','इस बिक्री की अवधि बढ़ाएँ','ఈ ప్రకటన గడువు పొడిగించండి'),t('Close this listing','यह बिक्री बंद करें','ఈ ప్రకటన మూసివేయి')]
 return [t('Give consent for this lot','इस लॉट के लिए सहमति दें','ఈ లాట్‌కు సమ్మతి ఇవ్వండి'),t('Make an offer for this lot','इस लॉट के लिए प्रस्ताव दें','ఈ లాట్‌కు ఆఫర్ ఇవ్వండి')]
}

/* Shown only when the server answers with error_code TARGET. Candidates come from existing authorized list endpoints;
   no client-side entity resolution. */
function TargetPicker({seller,busy,current,select}:{seller:boolean;busy:boolean;current?:string;select:(s:Selection)=>void}){
 const t=useT()
 const offers=useQuery<{items:Data[]}>('/offers')
 const listings=useQuery<{items:Data[]}>(seller?'/seller/listings':null)
 const rows:{kind:Selection['kind'];row:Data}[]=[
  ...(listings.data?.items??[]).filter(l=>l.status==='PUBLISHED').map(row=>({kind:'LISTING' as const,row})),
  ...(offers.data?.items??[]).filter(o=>o.state==='OPEN').map(row=>({kind:'OFFER' as const,row}))].slice(0,6)
 const loading=!offers.data&&!offers.error
 return <article className="card stack wishu-result rise target-picker" aria-label={t('Choose what to discuss','किस पर बात करनी है चुनें','దేని గురించి మాట్లాడాలో ఎంచుకోండి')} data-testid="wishu-target-picker">
  <div className="card-head"><h3>{t('Which one do you mean?','आप किसकी बात कर रहे हैं?','మీరు దేని గురించి అంటున్నారు?')}</h3></div>
  {loading&&<p className="muted">{t('Loading your records…','आपके रिकॉर्ड लोड हो रहे हैं…','మీ రికార్డులు లోడ్ అవుతున్నాయి…')}</p>}
  {!loading&&!rows.length&&<p className="muted" data-testid="wishu-target-empty">{t('No open listings or offers to choose from. Open My Workspace for drafts, goals and history.','चुनने के लिए कोई खुली बिक्री या प्रस्ताव नहीं है। मसौदे, लक्ष्य और इतिहास के लिए मेरा कार्यक्षेत्र खोलें।','ఎంచుకోవడానికి తెరిచిన ప్రకటనలు లేదా ఆఫర్లు లేవు. ముసాయిదాలు, లక్ష్యాలు, చరిత్ర కోసం నా వర్క్‌స్పేస్ తెరవండి.')}</p>}
  <ul className="target-list">{rows.map(({kind,row})=>{const label=selectionLabel(t,kind,row);return <li key={kind+row.id} className="target-row" data-testid="wishu-target-row">
   <span className={'kind-tag '+kind.toLowerCase()}>{kind==='OFFER'?t('Offer','प्रस्ताव','ఆఫర్'):t('Listing','बिक्री','ప్రకటన')}</span>
   <span className="target-label">{label}</span>
   <TalkButton busy={busy} active={current===row.id} name={label} onClick={()=>select({kind,id:row.id,version:row.version,label})}/></li>})}</ul>
  <small className="muted">{t('Offers shown are the latest page only.','केवल नवीनतम पेज के प्रस्ताव दिखाए गए हैं।','తాజా పేజీలోని ఆఫర్లు మాత్రమే చూపబడ్డాయి.')}</small>
 </article>
}
