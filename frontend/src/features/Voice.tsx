import {useEffect,useRef,useState,type FormEvent,type ReactNode} from 'react'
import {Mic,Square,Trash2,Volume2,X,Keyboard,ChevronDown,MessageCircle} from 'lucide-react'
import {request,useAction,useQuery} from '../api'
import {startNative,type LiveState} from './nativeVoice'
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

function setting(value:unknown,fallback:number,min:number,max:number){
 const n=Number(value)
 return Number.isInteger(n)&&n>=min&&n<=max?n:fallback
}
const initialWait=setting(import.meta.env.VITE_WISHU_WAIT_MS,20000,1000,25000)
const silence=setting(import.meta.env.VITE_WISHU_SILENCE_MS,1500,500,3000)
const sessionMs=setting(import.meta.env.VITE_WISHU_SESSION_MS,600000,30000,600000)
const maxTurns=setting(import.meta.env.VITE_WISHU_TURNS,50,1,100)

type VoiceCapabilities = {
 native_live?:boolean
 recognition_locales:string[]
 speech_locales:string[]
 history_retention_days:number
 ai_provider?:string
 ai_mode?:string
 ai_status?:string
 simulated?:boolean
 ai_notice?:string
 text_model?:string|null
 live_model?:string|null
 voice_session_max_minutes?:number
 market_live?:boolean
}
type Context={active_task:TaskRef|null;active_card?:Card;items:TaskRef[];conversation_id:string|null;generation:number;next_cursor:string|null}
type Turn = {error_code?:string|null;cards:Card[];proposal_id?:string;task_ref?:TaskRef|null;generation:number;client_turn_id:string;outcome:string;text:string;transcript?:string|null;speech_status:string}
type Phase='loading'|'idle'|'unavailable'|'permission'|'recording'|'processing'|'speaking'|'clarify'|'review'|'result'|'failed'
type SuggestionKind='COUNTER'|'RENEW'|'CONSENT'|'OFFER'
type Suggestion={label:string;kind?:SuggestionKind}

function silentWavBlob():Blob{
 const buf=new ArrayBuffer(46),view=new DataView(buf),str=(off:number,s:string)=>{for(let i=0;i<s.length;i++)view.setUint8(off+i,s.charCodeAt(i))}
 str(0,'RIFF');view.setUint32(4,38,true);str(8,'WAVEfmt ');view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true)
 view.setUint32(24,16000,true);view.setUint32(28,32000,true);view.setUint16(32,2,true);view.setUint16(34,16,true)
 str(36,'data');view.setUint32(40,2,true)
 return new Blob([buf],{type:'audio/wav'})
}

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
  stopLoop()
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
 const [input,setInput]=useState(''),[reply,setReply]=useState<Turn>(),[playing,setPlaying]=useState(false),[speechBusy,setSpeechBusy]=useState(false)
 const [soundBlocked,setSoundBlocked]=useState(false),[warning,setWarning]=useState('')
 const [promptKind,setPromptKind]=useState<SuggestionKind|null>(null)
 const [sQty,setSQty]=useState(''),[sRate,setSRate]=useState(''),[sDate,setSDate]=useState('')
 useEffect(()=>{setPromptKind(null);setSQty('');setSRate('');setSDate('')},[selection?.kind,selection?.id])
 const inFlight=useRef<{id:string;abort:AbortController} | undefined>(undefined)
 const player=useRef<{node:HTMLAudioElement;url:string}|null>(null)
 const audioNode=useRef<HTMLAudioElement|null>(null)
 const audioUnlocked=useRef(false)
 const pendingSpeech=useRef<{id:string;url:string}|null>(null)
 const recordingRef=useRef(false)
 const active=useRef(true)
 const playbackGeneration=useRef(0)

 const loop=useRef<{turns:number;timer:number;retry?:string;lastPrompt?:string;heard?:boolean}|null>(null)
 const [ordinary,setHandsFree]=useState(false)
 const [native,setNative]=useState<LiveState>()
 const [liveCaption,setLiveCaption]=useState<{user:string;assistant:string}>()
 const liveStop=useRef<(()=>void)|undefined>(undefined)
 const handsFree=ordinary||!!native
 function beginLive(){
  if(busy||liveStop.current||document.hidden||selection||needsReview)return
  stopSpeech();task.clear();setWarning('');setLiveCaption(undefined);setNative('connecting')
  const finish=(failed:boolean)=>{
   liveStop.current=undefined
   if(!active.current)return
   setNative(undefined);setLiveCaption(undefined);reload(n=>n+1)
   if(failed)setWarning(t('Live voice stopped. Check saved tasks, then use the regular microphone or type.',
     'लाइव आवाज़ रुक गई। सहेजे काम देखें, फिर माइक या लिखकर जारी रखें।',
     'లైవ్ వాయిస్ ఆగింది. సేవ్ చేసిన పనులు చూసి మైక్ లేదా టైపింగ్ వాడండి.'))
  }
  try{
   liveStop.current=startNative<Turn>(setNative,turn=>{
    setReply(turn);setInput('');reload(n=>n+1)
    if(turn.outcome==='DRAFT')changed()
   },finish,c=>setLiveCaption(c))
  }catch{finish(true)}
 }
 const [resumeAt,setResumeAt]=useState<number|null>(null)
 function endLoop(){
  if(!loop.current)return
  window.clearTimeout(loop.current.timer)
  loop.current=null
  if(active.current){setHandsFree(false);setResumeAt(null)}
 }
 function stopLoop(){
  liveStop.current?.()
  endLoop()
  recorder.discard()
  cancelTurn()
  stopSpeech()
 }
 function startLoop(){
  if(loop.current||busy||document.hidden||needsReview)return
  stopSpeech();unlockPlayer();task.clear();setWarning('')
  loop.current={turns:0,timer:window.setTimeout(stopLoop,sessionMs)}
  setHandsFree(true)
  void recorder.start()
 }

 function unlockPlayer(){
  if(typeof Audio==='undefined')return
  const node=audioNode.current??new Audio()
  audioNode.current=node
  if(audioUnlocked.current)return
  const silentUrl=URL.createObjectURL(silentWavBlob())
  node.muted=true
  node.src=silentUrl
  audioUnlocked.current=true
  void node.play().then(()=>{
   if(!player.current&&node.src===silentUrl){node.pause();node.muted=false;node.removeAttribute('src')}
   URL.revokeObjectURL(silentUrl)
  }).catch(()=>{
   if(node.src===silentUrl){audioUnlocked.current=false;node.muted=false;node.removeAttribute('src')}
   URL.revokeObjectURL(silentUrl)
  })
 }

 function stopSpeech(){
  playbackGeneration.current++
  const current=player.current
  player.current=null
  if(current){
   current.node.onended=null
   current.node.onerror=null
   current.node.pause()
   current.node.removeAttribute('src')
   URL.revokeObjectURL(current.url)
  }
  if(pendingSpeech.current){
   if(audioNode.current?.src===pendingSpeech.current.url)audioNode.current.removeAttribute('src')
   URL.revokeObjectURL(pendingSpeech.current.url)
   pendingSpeech.current=null
  }
  if(active.current){setPlaying(false);setSoundBlocked(false);setSpeechBusy(false)}
 }

 async function send(id:string,body:unknown,voiceTurn=false){
  const fresh=context.data
  if(inFlight.current||!fresh)return
  const {conversation_id,generation,active_task}=fresh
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
    if((voiceTurn||!!value.transcript)&&value.speech_status==='AVAILABLE'&&cap.data?.speech_locales?.includes(me.language)&&!document.hidden){
     const token=loop.current
     void listen(value,false).catch((error)=>{
      if(!active.current||(token&&loop.current!==token))return
      endLoop()
      if(error instanceof DOMException&&(error.name==='NotAllowedError'||error.name==='AbortError'))return
      setWarning(t('Audio unavailable. Read the reply or tap Listen again.','आवाज़ उपलब्ध नहीं है। जवाब पढ़ें या फिर सुनें।','ఆడియో అందుబాటులో లేదు. సమాధానం చదవండి లేదా మళ్లీ వినండి.'))
     })
    }else endLoop()
   }
  }finally{
   if(inFlight.current?.id===id)inFlight.current=undefined
   if(active.current)reload(n=>n+1)
  }
 }

 const meter=useRef<HTMLMeterElement>(null)
 const recorder=useRecorder(30,blob=>{
  if(document.hidden||!active.current)return
  if(loop.current&&!loop.current.heard){endLoop();return}
  if(blob.size>5*1024*1024){
   setWarning(t('The recording is too large. Try a shorter clip or type.','रिकॉर्डिंग बड़ी है। छोटा संदेश रिकॉर्ड करें या लिखें।','రికార్డింగ్ పెద్దది. చిన్న సందేశాన్ని రికార్డ్ చేయండి లేదా టైప్ చేయండి.'))
   return
  }
  const id=crypto.randomUUID(), form=new FormData()
  form.set('audio',blob,'recording');form.set('modality','AUDIO')
  if(loop.current?.retry)form.set('correction_of',loop.current.retry)
  form.set('client_turn_id',id);form.set('locale_hint',me.language)
  void task.run(()=>send(id,form,true))
 })
 recordingRef.current=recorder.recording||recorder.pending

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
  function stopAudio(){stopLoop()}
  function hidden(){if(document.hidden)stopAudio()}
  document.addEventListener('visibilitychange',hidden)
  window.addEventListener('review-voice-active',stopAudio)
  return ()=>{
   active.current=false
   liveStop.current?.()
   endLoop()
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
  unlockPlayer()
  const id=crypto.randomUUID()
  void task.run(()=>send(id,{client_turn_id:id,modality:'TEXT',locale_hint:me.language,text},false))
 }
 function type(event:FormEvent){
  event.preventDefault()
  const text=input.trim()
  if(!text||busy)return
  const voiceConfirm=Boolean(reply?.transcript&&(reply.outcome==='CLARIFICATION'||(reply.outcome==='FAILED'&&!reply.task_ref))&&reply.generation===context.data?.generation)
  stopSpeech()
  unlockPlayer()
  const id=crypto.randomUUID()
  void task.run(()=>send(id,{client_turn_id:id,modality:'TEXT',locale_hint:me.language,text,...(voiceConfirm?{correction_of:reply!.client_turn_id}:{})},voiceConfirm))
 }

 async function listen(answer=reply,userGesture=false){
  if(!answer||recordingRef.current)return
  const cached=pendingSpeech.current?.id===answer.client_turn_id?pendingSpeech.current:null
  if(cached)pendingSpeech.current=null
  if(userGesture&&!cached)unlockPlayer()
  stopSpeech()
  const generation=playbackGeneration.current
  if(active.current)setSpeechBusy(true)
  let url=cached?.url
  try{
   if(!url){
    const audio=await request<Blob>('/wishu/turns/'+answer.client_turn_id+'/speech',{}, {blob:true})
    if(!active.current||generation!==playbackGeneration.current||recordingRef.current)return
    url=URL.createObjectURL(audio)
   }
   const node=audioNode.current??new Audio()
   audioNode.current=node
   node.muted=false
   node.src=url
   player.current={node,url}
   const token=loop.current
   const finished=()=>{
    if(player.current?.node!==node||generation!==playbackGeneration.current)return
    stopSpeech()
    endLoop()
   }
   node.onended=()=>{
    if(player.current?.node!==node||generation!==playbackGeneration.current)return
    stopSpeech()
    if(!token||loop.current!==token)return
    const prompt=answer.outcome==='CLARIFICATION'?answer.text:undefined
    const repeated=!!prompt&&prompt===token.lastPrompt
    token.lastPrompt=prompt
    token.retry=prompt&&answer.transcript?answer.client_turn_id:undefined
    if(++token.turns>=maxTurns||repeated||answer.error_code==='RETRY_LIMIT'||document.hidden||answer.proposal_id||answer.cards.some(c=>c.kind==='REVIEW')
       ||!['INFORMATION','DRAFT','CLARIFICATION','RECOMMENDATION'].includes(answer.outcome)){
     endLoop()
     return
    }
    setResumeAt(answer.generation)
   }
   node.onerror=finished
   try{
    await node.play()
    audioUnlocked.current=true
    if(active.current&&player.current?.node===node&&generation===playbackGeneration.current){setSoundBlocked(false);setPlaying(true)}
   }catch(error){
    if(!active.current||generation!==playbackGeneration.current){
     if(player.current?.node===node)stopSpeech()
     return
    }
    if(error instanceof DOMException&&error.name==='NotAllowedError'){
     node.onended=null;node.onerror=null
     player.current=null
     pendingSpeech.current={id:answer.client_turn_id,url}
     setPlaying(false)
     setSoundBlocked(true)
     if(userGesture)return
    }else{
     finished()
     if(error instanceof DOMException&&error.name==='AbortError')return
     if(userGesture&&error instanceof DOMException){
      setWarning(t('Audio unavailable. Read the reply or tap Listen again.','आवाज़ उपलब्ध नहीं है। जवाब पढ़ें या फिर सुनें।','ఆడియో అందుబాటులో లేదు. సమాధానం చదవండి లేదా మళ్లీ వినండి.'))
      return
     }
    }
    throw error
   }
  }finally{
   if(active.current&&generation===playbackGeneration.current)setSpeechBusy(false)
  }
 }

 const available=cap.data?.recognition_locales?.includes(me.language)===true
 const syncing=Boolean(reply&&context.data&&context.data.generation<reply.generation)
 const busy=handsFree||task.busy||recorder.recording||recorder.pending||!context.data||syncing
 const processing=task.busy&&!!inFlight.current
 const needsReview=!!reply?.cards.some(c=>c.kind==='REVIEW')
 const failedTurn=!!reply&&['FAILED','EXPIRED','STALE','UNCERTAIN','CANCELLED','REJECTED'].includes(reply.outcome)
 const phase:Phase=!cap.data||!context.data?'loading':recorder.pending?'permission':recorder.recording?'recording':processing?'processing'
  :playing?'speaking':(task.error||recorder.error||warning||failedTurn)?'failed':needsReview?'review':reply?.outcome==='CLARIFICATION'?'clarify':reply?'result':!available?'unavailable':'idle'
 const showComposer=typing||!available||!handsFree&&reply?.outcome==='CLARIFICATION'

 // Wait for both completed playback and a fresh, matching task snapshot.
 useEffect(()=>{
  const token=loop.current
  if(!token)return
  if(recorder.error||task.error||context.error){stopLoop();return}
  if(resumeAt===null||!context.data||task.busy)return
  if(context.data.generation!==resumeAt||!available||needsReview||document.hidden){stopLoop();return}
  const timer=window.setTimeout(()=>{
   if(loop.current!==token||!active.current||document.hidden||player.current||recordingRef.current||inFlight.current)return
   token.heard=false
   setResumeAt(null)
   void recorder.start()
  },350)
  return ()=>window.clearTimeout(timer)
 },[resumeAt,context.data,context.error,task.busy,task.error,recorder.error,available,needsReview])

 useEffect(()=>{
  if(!handsFree||!recorder.recording)return
  const token=loop.current
  const began=performance.now()
  let onset=0,last=0
  const timer=window.setInterval(()=>{
   if(!token||token!==loop.current||document.hidden)return
   const now=performance.now()
   if(recorder.level.current>0.065){
    if(!onset||now-last>160)onset=now
    last=now
    if(now-onset>=120)token.heard=true
   }
   if(token.heard&&now-last>=silence){
    window.clearInterval(timer)
    recorder.stop()
   }else if(!token.heard&&now-began>=initialWait){
    stopLoop()
   }
  },40)
  return ()=>window.clearInterval(timer)
 },[handsFree,recorder.recording,recorder.level,recorder.stop])

 function tapMic(){
  if(loop.current){stopLoop();return}
  if(recorder.recording){unlockPlayer();recorder.stop();return}
  if(recorder.pending){recorder.discard();return}
  if(!available){openTyping();return}
  stopSpeech();unlockPlayer();setWarning('');void recorder.start()
 }
 const caption:Record<Phase,[string,string]>={
  loading:[t('Getting Wishu ready…','Wishu तैयार हो रहा है…','Wishu సిద్ధమవుతోంది…'),''],
  idle:[t('Tap to speak','बोलने के लिए दबाएँ','మాట్లాడటానికి నొక్కండి'),t('Speak in your language. You can also type.','अपनी भाषा में बोलें। लिख भी सकते हैं।','మీ భాషలో మాట్లాడండి. టైప్ కూడా చేయవచ్చు.')],
  unavailable:[t('Voice is not available right now','अभी आवाज़ उपलब्ध नहीं है','ప్రస్తుతం వాయిస్ అందుబాటులో లేదు'),t('Speech service is not configured for this language. Typing works fully.','इस भाषा के लिए आवाज़ सेवा चालू नहीं है। लिखकर सब कुछ कर सकते हैं।','ఈ భాషకు వాయిస్ సేవ సెటప్ కాలేదు. టైప్ చేసి అన్నీ చేయవచ్చు.')],
  permission:[t('Allow microphone access','माइक्रोफ़ोन की अनुमति दें','మైక్రోఫోన్ అనుమతి ఇవ్వండి'),t('Your browser is asking for permission.','ब्राउज़र अनुमति माँग रहा है।','మీ బ్రౌజర్ అనుమతి అడుగుతోంది.')],
  recording:handsFree?[t('Listening for speech','सुन रहा हूँ','వింటున్నాను'),t('Pause to send. Up to 30 seconds.','भेजने के लिए रुकें। अधिकतम 30 सेकंड।','పంపడానికి ఆగండి. గరిష్ఠంగా 30 సెకన్లు.')]:[t('Listening — tap to finish','सुन रहा है — पूरा करने के लिए दबाएँ','వింటోంది — ముగించడానికి నొక్కండి'),t('Up to 30 seconds.','अधिकतम 30 सेकंड।','గరిష్ఠంగా 30 సెకన్లు.')],
  processing:[t('Wishu is working on it','Wishu काम कर रहा है','Wishu పని చేస్తోంది'),t('You can cancel this request.','आप यह अनुरोध रद्द कर सकते हैं।','ఈ అభ్యర్థనను రద్దు చేయవచ్చు.')],
  speaking:[t('Wishu is speaking','Wishu बोल रहा है','Wishu మాట్లాడుతోంది'),''],
  clarify:[t('Could you say that again?','फिर से बताएँगे?','మళ్లీ చెబుతారా?'),t('Answer by voice or type if you prefer.','बोलकर या लिखकर जवाब दें।','మాట్లాడండి లేదా టైప్ చేయండి.')],
  review:[t('Your decision is needed','आपका निर्णय चाहिए','మీ నిర్ణయం కావాలి'),t('Nothing is committed until you approve.','आपकी स्वीकृति तक कुछ तय नहीं होता।','మీరు ఆమోదించే వరకు ఏదీ ఖరారు కాదు.')],
  result:available?[t('Tap to speak again','फिर बोलने के लिए दबाएँ','మళ్లీ మాట్లాడటానికి నొక్కండి'),'']:[t('Type your next message','अगला संदेश लिखें','తదుపరి సందేశం టైప్ చేయండి'),t('Voice is not configured here; typing works fully.','यहाँ आवाज़ चालू नहीं है; लिखकर सब कुछ कर सकते हैं।','ఇక్కడ వాయిస్ సెటప్ కాలేదు; టైప్ చేసి అన్నీ చేయవచ్చు.')],
  failed:[t('That did not go through','यह पूरा नहीं हुआ','అది పూర్తి కాలేదు'),t('Nothing was changed. Try again or type.','कुछ नहीं बदला। फिर कोशिश करें या लिखें।','ఏదీ మారలేదు. మళ్లీ ప్రయత్నించండి లేదా టైప్ చేయండి.')],
 }
 const outcomeLabel:Record<string,string>={
  INFORMATION:t('Information','जानकारी','సమాచారం'),DRAFT:t('Private draft saved','निजी मसौदा सहेजा','ప్రైవేట్ ముసాయిదా సేవ్ అయింది'),
  CLARIFICATION:t('Needs a detail','जानकारी चाहिए','వివరం కావాలి'),APPROVAL_REQUIRED:t('Review required','जाँच ज़रूरी','సమీక్ష అవసరం'),
  RECOMMENDATION:t('Recommendation','सुझाव','సూచన'),FAILED:t('Not completed','पूरा नहीं हुआ','పూర్తి కాలేదు'),
  CANCELLED:t('Cancelled','रद्द','రద్దు చేయబడింది'),EXECUTION_STATUS:t('Processing','प्रक्रिया जारी','ప్రక్రియలో ఉంది')}
 const hasActiveGoal=session?.active_task?.kind==='GOAL'
 const suggestionItems=selection?suggestions(t,selection.kind,me.role==='SELLER',hasActiveGoal):[]
 const micLabel=recorder.recording?t('Finish recording','रिकॉर्डिंग पूरी करें','రికార్డింగ్ ముగించండి'):recorder.pending?t('Cancel microphone request','माइक्रोफ़ोन अनुरोध रद्द करें','మైక్రోఫోన్ అభ్యర్థన రద్దు చేయండి')
  :available?t('Start recording','रिकॉर्डिंग शुरू करें','రికార్డింగ్ ప్రారంభించండి'):t('Type to Wishu','Wishu को लिखें','Wishu కి టైప్ చేయండి')

 const content=<div className={'stage wishu-workspace '+(home?'home':'compact')} data-phase={phase} data-testid="wishu-stage">
  <ErrorBox error={context.error} retry={context.refresh}/>
  {home&&greeting}
  {selection&&<div className="context-panel rise" data-testid="wishu-selection">
   <div className="context-chip"><MessageCircle size={16} aria-hidden="true"/><span><small>{t('Discussing','चर्चा में','చర్చలో ఉంది')} · {selection.kind==='OFFER'?t('Offer','प्रस्ताव','ఆఫర్'):t('Listing','बिक्री','ప్రకటన')} · v{selection.version}</small><strong data-testid="wishu-selection-label">{selection.label}</strong></span>
    <button className="plain" aria-label={t('Clear selection','चयन हटाएँ','ఎంపిక తొలగించు')} disabled={busy} onClick={()=>{reset();select()}} data-testid="wishu-selection-clear"><X size={18}/></button></div>
   {suggestionItems.length>0&&<div className="suggestions" role="group" aria-label={t('Suggested requests','सुझाए गए अनुरोध','సూచించిన అభ్యర్థనలు')}>
    {suggestionItems.map(item=><button key={item.label} type="button" className={'suggestion'+(promptKind&&promptKind===item.kind?' active':'')} disabled={busy||recorder.recording} onClick={()=>{
     if(item.kind){setPromptKind(k=>k===item.kind?null:item.kind!);setSQty('');setSRate('');setSDate('')}else{setPromptKind(null);ask(item.label)}
    }} data-testid="wishu-suggestion">{item.label}</button>)}
   </div>}
   {selection.kind==='LISTING'&&me.role!=='SELLER'&&session&&!hasActiveGoal&&<p className="muted" data-testid="wishu-goal-required">{t('Create or resume a purchase goal first to give consent or make an offer on this lot.','इस लॉट पर सहमति देने या प्रस्ताव भेजने के लिए पहले एक खरीद लक्ष्य बनाएँ या जारी रखें।','ఈ లాట్‌కు సమ్మతి ఇవ్వడానికి లేదా ఆఫర్ చేయడానికి ముందు కొనుగోలు లక్ష్యాన్ని సృష్టించండి లేదా కొనసాగించండి.')}</p>}
   {promptKind&&(promptKind==='RENEW'||promptKind==='COUNTER'||hasActiveGoal)&&<form className="suggestion-prompt card rise" data-testid="wishu-suggestion-prompt" onSubmit={e=>{
    e.preventDefault()
    if(busy)return
    let cmd=''
    const qty=sQty.trim(),rate=sRate.trim(),dayVal=sDate.trim()
    if(promptKind==='RENEW'){
     if(!dayVal)return
     cmd=t('renew available until '+dayVal,'अवधि बढ़ाएँ उपलब्ध तक '+dayVal,'గడువు పొడిగించండి అందుబాటు వరకు '+dayVal)
    }else if(promptKind==='COUNTER'){
     if(!rate||Number(rate)<=0)return
     if(me.language==='hi')cmd='जवाबी प्रस्ताव '+(qty?qty+' किलो ':'')+'₹'+rate+' प्रति किलो'+(dayVal?' '+dayVal:'')
     else if(me.language==='te')cmd='కౌంటర్ ఆఫర్ '+(qty?qty+' కిలోలు ':'')+'కిలో ₹'+rate+(dayVal?' '+dayVal:'')
     else cmd='counteroffer '+(qty?qty+' kg ':'')+'at ₹'+rate+' per kg'+(dayVal?' '+dayVal:'')
    }else{
     if(!qty||Number(qty)<1||!rate||Number(rate)<=0||!dayVal)return
     const verb=promptKind==='CONSENT'?t('consent','सहमति','సమ్మతి'):t('offer','प्रस्ताव','ఆఫర్')
     if(me.language==='hi')cmd=verb+' '+qty+' किलो ₹'+rate+' प्रति किलो '+dayVal
     else if(me.language==='te')cmd=verb+' '+qty+' కిలోలు కిలో ₹'+rate+' '+dayVal
     else cmd=verb+' '+qty+' kg at ₹'+rate+' per kg '+dayVal
    }
    setPromptKind(null)
    ask(cmd)
   }}>
    <div className="suggestion-fields">
     {(promptKind==='CONSENT'||promptKind==='OFFER'||promptKind==='COUNTER')&&<>
      <label>{t('Rate (₹/kg)','दाम (₹/किलो)','ధర (₹/కిలో)')}
       <input type="number" step="0.01" min="0.01" required value={sRate} onChange={e=>setSRate(e.target.value)} data-testid="suggestion-rate"/>
      </label>
      <label>{promptKind==='COUNTER'?t('Quantity (kg, optional)','मात्रा (किलो, वैकल्पिक)','పరిమాణం (కిలోలు, ఐచ్ఛికం)'):t('Quantity (whole kg)','मात्रा (पूरे किलो)','పరిమాణం (పూర్తి కిలోలు)')}
       <input type="number" step="1" min="1" required={promptKind!=='COUNTER'} value={sQty} onChange={e=>setSQty(e.target.value)} data-testid="suggestion-qty"/>
      </label>
     </>}
     <label>{promptKind==='RENEW'?t('Available until','कब तक उपलब्ध','ఎప్పటి వరకు అందుబాటు'):promptKind==='COUNTER'?t('Collection date (optional)','उठाव तिथि (वैकल्पिक)','సేకరణ తేదీ (ఐచ్ఛికం)'):t('Collection date','उठाव तिथि','సేకరణ తేదీ')}
      <input type="date" required={promptKind!=='COUNTER'} value={sDate} onChange={e=>setSDate(e.target.value)} data-testid="suggestion-date"/>
     </label>
    </div>
    <div className="row">
     <button type="submit" className="primary" disabled={busy} data-testid="wishu-suggestion-submit">{t('Prepare review','समीक्षा तैयार करें','సమీక్ష సిద్ధం చేయండి')}</button>
     <button type="button" className="plain" onClick={()=>setPromptKind(null)}>{t('Cancel','रद्द करें','రద్దు')}</button>
    </div>
   </form>}
   {suggestionItems.length>0&&<small className="muted">{t('Suggestions only prepare a review. Nothing is sent until you approve.','सुझाव केवल समीक्षा तैयार करते हैं। आपकी मंज़ूरी तक कुछ नहीं भेजा जाता।','సూచనలు సమీక్షను మాత్రమే సిద్ధం చేస్తాయి. మీరు ఆమోదించే వరకు ఏదీ పంపబడదు.')}</small>}
  </div>}
  <div className={'mic-zone '+phase} ref={zone}>
   <button type="button" className={'mic '+phase+(cap.data&&!available?' unavailable':'')} aria-label={micLabel} aria-pressed={recorder.recording} disabled={handsFree||phase==='loading'||processing||syncing||task.busy}
    onClick={tapMic} data-testid="wishu-mic-button">
    {recorder.recording?<Square size={34} fill="currentColor" aria-hidden="true"/>:available||!cap.data?<Mic size={44} aria-hidden="true"/>:<Keyboard size={40} aria-hidden="true"/>}
   </button>
  </div>
  <div className="mic-status" aria-live="polite" data-testid="wishu-status">
   {cap.data?.ai_mode&&<p className="mic-sub" data-testid="ai-mode-badge">
    <Badge tone={cap.data.simulated?'neutral':'brand'}>
     {cap.data.ai_mode==='OFFLINE_DEMO'?t('Offline demo · simulated, no external AI','ऑफ़लाइन डेमो · कोई बाहरी AI नहीं','ఆఫ్‌లైన్ డెమో · బాహ్య AI లేదు')
      :cap.data.ai_mode==='GEMINI_BYOK'?t('Gemini BYOK · ','Gemini BYOK · ','Gemini BYOK · ')+(cap.data.text_model??'gemini')
      :cap.data.ai_mode==='OLLAMA_LOCAL'?t('Ollama local · ','Ollama लोकल · ','Ollama లోకల్ · ')+(cap.data.text_model??'local')
      :t('Vertex legacy','Vertex लीगेसी','Vertex లీగసీ')}
    </Badge>
    {cap.data.ai_status&&cap.data.ai_status!=='READY'&&<span> · {cap.data.ai_status}</span>}
   </p>}
   {native?<p className="mic-caption" data-testid="native-state">{{
    connecting:t('Connecting…','जुड़ रहे हैं…','కనెక్ట్ అవుతోంది…'),
    listening:t('Listening','सुन रहा हूँ','వింటున్నాను'),
    thinking:t('Thinking…','सोच रहा हूँ…','ఆలోచిస్తున్నాను…'),
    speaking:t('Wishu is speaking','Wishu बोल रहा है','Wishu మాట్లాడుతోంది')
   }[native]}</p>:<><p className="mic-caption"  data-testid={cap.data&&!available?'voice-unavailable':undefined}>{caption[phase][0]}</p>
   <p className="mic-sub">{caption[phase][1]}</p></>}
  </div>
  {recorder.recording&&<><Waveform level={recorder.level} zone={zone}/>
   <meter className="sr-only" ref={meter} min={0} max={1} value={0} aria-label={t('Microphone level','माइक्रोफ़ोन स्तर','మైక్రోఫోన్ స్థాయి')}/></>}
  <div className="stage-controls">
   {cap.data?.native_live&&!handsFree&&!selection&&!needsReview&&!playing&&
    <button type="button" className="primary" disabled={busy} data-testid="wishu-live" onClick={beginLive}>{t('Talk live with Wishu','Wishu से लाइव बात करें','Wishuతో లైవ్ మాట్లాడండి')}</button>}
   {handsFree?<button type="button" className="danger" onClick={stopLoop} data-testid="wishu-session-stop">{t('Stop conversation','बातचीत रोकें','సంభాషణ ఆపండి')}</button>:
    available&&cap.data?.speech_locales?.includes(me.language)&&!needsReview&&!playing&&
    <button type="button" disabled={busy} onClick={startLoop} data-testid="wishu-session-start">{t('Start hands-free conversation','हाथ लगाए बिना बातचीत शुरू करें','హ్యాండ్స్ ఫ్రీ సంభాషణ ప్రారంభించండి')}</button>}
   {!handsFree&&recorder.recording&&<><button type="button" onClick={recorder.stop} data-testid="wishu-finish-button"><Square size={16} aria-hidden="true"/>{t('Finish','पूरा करें','ముగించండి')}</button>
    <button type="button" className="danger" onClick={recorder.discard} data-testid="wishu-discard-button"><Trash2 size={16} aria-hidden="true"/>{t('Discard','हटाएँ','తీసివేయండి')}</button></>}
   {!handsFree&&recorder.pending&&<button type="button" onClick={recorder.discard}>{t('Cancel','रद्द करें','రద్దు')}</button>}
   {!handsFree&&processing&&<button type="button" onClick={cancelTurn} data-testid="wishu-cancel-request-button">{t('Cancel request','अनुरोध रद्द करें','అభ్యర్థన రద్దు చేయండి')}</button>}
   {!handsFree&&playing&&<button type="button" onClick={stopSpeech}>{t('Stop playback','चलाना रोकें','ప్లేబ్యాక్ ఆపండి')}</button>}
   {!handsFree&&available&&!showComposer&&!recorder.recording&&!recorder.pending&&!processing&&
    <button type="button" className="type-toggle" onClick={openTyping} data-testid="wishu-type-instead-button"><Keyboard size={16} aria-hidden="true"/>{t('Type instead','लिखकर पूछें','టైప్ చేయండి')}</button>}
  </div>
  {recorder.error&&<p role="alert" className="notice danger">{recorder.error==='oversize'||recorder.error==='empty'
    ?t('Recording empty or too large. Please record again.','रिकॉर्डिंग खाली या बहुत बड़ी है। दोबारा रिकॉर्ड करें।','రికార్డింగ్ ఖాళీగా లేదా చాలా పెద్దగా ఉంది. మళ్లీ రికార్డ్ చేయండి.')
    :t('The microphone is unavailable. Check permissions or type instead.','माइक्रोफ़ोन उपलब्ध नहीं है। अनुमति जाँचें या लिखें।','మైక్రోఫోన్ అందుబాటులో లేదు. అనుమతులను చూడండి లేదా టైప్ చేయండి.')}</p>}
  {warning&&<p role="alert" className="notice">{warning}</p>}
  <ErrorBox error={cap.error} retry={cap.refresh}/>

  {native&&liveCaption&&(liveCaption.user||liveCaption.assistant)&&<section className="conversation" aria-live="polite" data-testid="live-caption">
   {liveCaption.user&&<div className="said rise"><small>{t('You said','आपने कहा','మీరు చెప్పింది')}</small><p>{liveCaption.user}</p></div>}
   {liveCaption.assistant&&<div className="wishu-says rise"><span className="wishu-mark" aria-hidden="true">W</span><div className="stack compact"><p>{liveCaption.assistant}</p></div></div>}
  </section>}

  {!handsFree&&!reply&&hints.length>0&&!processing&&!recorder.recording&&!recorder.pending&&<div className="hints" aria-label={t('Examples','उदाहरण','ఉదాహరణలు')}>
   {hints.map(h=><button key={h} type="button" className="hint" onClick={()=>{setInput(h);openTyping()}}>“{h}”</button>)}</div>}

  <ErrorBox error={task.error}/>
  {reply&&<section className="conversation" aria-label={t('Wishu reply','Wishu का जवाब','Wishu సమాధానం')} data-testid="wishu-reply">
   {reply.transcript&&<div className="said rise"><small>{t('You said','आपने कहा','మీరు చెప్పింది')}</small><p>{reply.transcript}</p>
    {!handsFree&&(reply.outcome==='CLARIFICATION'||(reply.outcome==='FAILED'&&!reply.task_ref))&&<button type="button" className="plain" onClick={()=>{setInput(reply.transcript??'');openTyping()}}>{t('Edit','सुधारें','సవరించండి')}</button>}</div>}
   <div className="wishu-says rise"><span className="wishu-mark" aria-hidden="true">W</span><div className="stack compact">
    <Badge tone={failedTurn?'danger':reply.outcome==='APPROVAL_REQUIRED'||reply.outcome==='CLARIFICATION'?'attention':'brand'} testid="wishu-outcome-badge">{outcomeLabel[reply.outcome]??reply.outcome}</Badge>
    <p role="status" data-testid="wishu-reply-text">{reply.text}</p>
    {reply.transcript&&reply.outcome==='DRAFT'&&<small>{t('Draft saved. Say or type only the change.','मसौदा सहेजा गया। सिर्फ़ बदलाव बोलें या लिखें।','ముసాయిదా సేవ్ అయింది. మార్పు మాత్రమే చెప్పండి లేదా రాయండి.')}</small>}
    {!handsFree&&!playing&&['AVAILABLE','FAILED'].includes(reply.speech_status)&&cap.data?.speech_locales?.includes(me.language)&&
     (soundBlocked
      ?<button type="button" className="primary" data-testid="wishu-enable-sound-button" disabled={task.busy||speechBusy||recorder.recording||recorder.pending} onClick={()=>void task.run(()=>listen(reply,true))}><Volume2 size={18} aria-hidden="true"/>{t('Enable sound & play','आवाज़ चालू करें और सुनें','ధ్వని ఆన్ చేసి వినండి')}</button>
      :<button type="button" data-testid="wishu-listen-button" disabled={task.busy||speechBusy||recorder.recording||recorder.pending} onClick={()=>void task.run(()=>listen(reply,true))}><Volume2 size={18} aria-hidden="true"/>{t('Listen','सुनें','వినండి')}</button>)}
    {!handsFree&&soundBlocked&&<p className="notice" data-testid="wishu-audio-blocked">{t('Sound playback was blocked by your browser. Tap "Enable sound & play" or allow audio for this site.','ब्राउज़र ने आवाज़ रोकी है। "आवाज़ चालू करें और सुनें" दबाएँ या साइट के लिए आवाज़ की अनुमति दें।','బ్రౌజర్ ఆడియోను నిరోధించింది. "ధ్వని ఆన్ చేసి వినండి" నొక్కండి లేదా ఈ సైట్‌కు ఆడియో అనుమతి ఇవ్వండి.')}</p>}
   </div></div>
   {reply.cards.map((card,i)=><WishuCard key={reply.client_turn_id+i} card={card} busy={busy} role={me.role}
    review={card.kind==='REVIEW'&&card.data.id===reply.proposal_id?()=>void task.run(()=>openReview(card.data)):undefined}
    select={s=>{reset();select(s);openTyping()}} edit={openTyping} current={selection?.id}/>)}
   {reply.error_code==='TARGET'&&<TargetPicker seller={me.role==='SELLER'} busy={busy} current={selection?.id} select={s=>{reset();select(s);openTyping()}}/>}
  </section>}
  {!handsFree&&showComposer&&<form className="composer rise" onSubmit={type} data-testid="wishu-composer">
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
    <WishuCard card={session.active_card} busy={busy} role={me.role} edit={openTyping}/>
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
function suggestions(t:ReturnType<typeof useT>,kind:Selection['kind'],seller:boolean,hasActiveGoal:boolean):Suggestion[]{
 if(kind==='OFFER')return [{label:t('Explain these terms','ये शर्तें समझाएँ','ఈ నిబంధనలు వివరించండి')},{label:t('Approve these terms','ये शर्तें मंजूर करें','ఈ నిబంధనలు ఆమోదించు')},{label:t('Make a counteroffer','जवाबी प्रस्ताव दें','కౌంటర్ ఆఫర్ ఇవ్వండి'),kind:'COUNTER'},{label:t('Reject this offer','यह प्रस्ताव अस्वीकार करें','ఈ ఆఫర్ తిరస్కరించు')}]
 if(seller)return [{label:t('Show my stock','मेरा स्टॉक दिखाएँ','నా స్టాక్ చూపించు')},{label:t('Renew this listing','इस बिक्री की अवधि बढ़ाएँ','ఈ ప్రకటన గడువు పొడిగించండి'),kind:'RENEW'},{label:t('Close this listing','यह बिक्री बंद करें','ఈ ప్రకటన మూసివేయి')}]
 if(!hasActiveGoal)return []
 return [{label:t('Give consent for this lot','इस लॉट के लिए सहमति दें','ఈ లాట్‌కు సమ్మతి ఇవ్వండి'),kind:'CONSENT'},{label:t('Make an offer for this lot','इस लॉट के लिए प्रस्ताव दें','ఈ లాట్‌కు ఆఫర్ ఇవ్వండి'),kind:'OFFER'}]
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
  <ul className="target-list">{rows.map(({kind,row})=>{const label=selectionLabel(t,kind,row,seller?'SELLER':'BUYER');return <li key={kind+row.id} className="target-row" data-testid="wishu-target-row">
   <span className={'kind-tag '+kind.toLowerCase()}>{kind==='OFFER'?t('Offer','प्रस्ताव','ఆఫర్'):t('Listing','बिक्री','ప్రకటన')}</span>
   <span className="target-label">{label}</span>
   <TalkButton busy={busy} active={current===row.id} name={label} onClick={()=>select({kind,id:row.id,version:row.version,label})}/></li>})}</ul>
  <small className="muted">{t('Offers shown are the latest page only.','केवल नवीनतम पेज के प्रस्ताव दिखाए गए हैं।','తాజా పేజీలోని ఆఫర్లు మాత్రమే చూపబడ్డాయి.')}</small>
 </article>
}
