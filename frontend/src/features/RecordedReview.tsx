import {useEffect,useRef,useState} from 'react'
import {Failure,key,request,useAction,useQuery} from '../api'
import {micSupport,useRecorder} from '../audio'
import {ErrorBox} from '../components/ui'
import type {Data,Review} from './Review'

type Challenge = {nonce:string;expires_at:string;phrases:[string,string]}
type Readback = {url:string;node:HTMLAudioElement}

export function RecordedReview({view,done,manualBusy,onBusy}:{onBusy:(busy:boolean)=>void;view:Review;done:(result:Data)=>void;manualBusy:boolean}){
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
  return ()=>{controller.abort();releaseReadback()}
 },[])

 function readback(){
  window.dispatchEvent(new Event('review-voice-active'))
  setPlayed(false);setReady(false);setMessage('');setCanRetry(false)
  previous.current=null;capture.current=null
  const signal=active.current?.signal
  void task.run(async()=>{
   const blob=await request<Blob>(path+'/readback',{expected_hash:view.hash},{blob:true,signal})
   if(signal?.aborted)return
   const url=URL.createObjectURL(blob),node=new Audio(url)
   playback.current={url,node}
   node.onerror=()=>{if(playback.current?.node===node){releaseReadback();setPlaying(false);setMessage('Playback unavailable. Use manual review.')}}
   node.onended=()=>{if(playback.current?.node===node){releaseReadback();setPlaying(false);setPlayed(true)}}
   try{await node.play();if(playback.current?.node===node)setPlaying(true)}catch(error){releaseReadback();throw error}
  })
 }
 function consent(){
  if(!played||playing)return
  void task.run(async()=>{
   capture.current=await request<Challenge>(path+'/challenge',{
    expected_hash:view.hash,consent_to_record:true,
   },{signal:active.current?.signal})
   setReady(true)
  })
 }
 function checkOutcome(){
  void task.run(async()=>{
   const status=await request<Data>(path+'/status',{action_key:previous.current?.id},{signal:active.current?.signal})
    .catch(async error=>{
     if(!(error instanceof Failure)||error.code!=='ACTION_UNKNOWN')throw error
     return request<Data>(path+'/status',{},{signal:active.current?.signal})
    })
   if(status.pending){setMessage('Still processing. Check again shortly.');return}
   previous.current=null;setCanRetry(false)
   if(status.result&&!status.result.recorded_action_outcome.status.startsWith('VOICE_'))done(status.result)
   else setMessage('No decision recorded. Review again or use the manual controls.')
  })
 }
 function send(attempt:{id:string;blob:Blob;challenge:Challenge}){
  void task.run(async()=>{
   const result=await request<Data>(path+'/recording',attempt.blob,{
    id:attempt.id,voiceChallenge:attempt.challenge.nonce,signal:active.current?.signal,
   })
   const status=String(result.recorded_action_outcome?.status||'')
   if(status==='VOICE_CAPTURE_PENDING'){
    setMessage('Recording received. Check the recorded outcome again.');return
   }
   setCanRetry(false);previous.current=null
   if(status.startsWith('VOICE_')){
    setMessage('No decision was recorded. Review the terms again or use the manual controls.');return
   }
   done(result)
  })
 }
 const recorder=useRecorder(9,blob=>{
  const challenge=capture.current
  setReady(false);setPlayed(false);capture.current=null
  if(!challenge)return
  attempts.current++
  const attempt={id:key(),blob,challenge}
  previous.current={id:attempt.id};setCanRetry(true);send(attempt)
 })
 useEffect(()=>{
  onBusy(task.busy||playing||recorder.pending||recorder.recording||canRetry)
  return ()=>onBusy(false)
 },[onBusy,task.busy,playing,recorder.pending,recorder.recording,canRetry])
 useEffect(()=>{
  if(manualBusy){recorder.discard();releaseReadback();setPlaying(false);setPlayed(false);setReady(false)}
 },[manualBusy,recorder.discard])
 useEffect(()=>{
  function hidden(){if(document.hidden){recorder.discard();releaseReadback();setPlaying(false);setPlayed(false);setReady(false)}}
  document.addEventListener('visibilitychange',hidden)
  return ()=>document.removeEventListener('visibilitychange',hidden)
 },[recorder.discard])

 if(!capability.data?.available||micSupport()!=='ok')return null
 return <section className="stack" aria-label="Recorded decision">
  <ErrorBox error={task.error}/>
  {message&&<p role="status">{message}</p>}
  {recorder.error&&<p role="status">Microphone unavailable. You can still use the manual controls.</p>}
  {playing?<button onClick={()=>{releaseReadback();setPlaying(false)}}>Stop reading terms</button>:
   !canRetry&&!played&&!ready&&!recorder.recording&&attempts.current<2&&<button disabled={task.busy||manualBusy} onClick={readback}>Read terms aloud</button>}
  {played&&!ready&&<><p>You can access the original decision recording privately for 30 days.</p>
   <button disabled={task.busy||manualBusy} onClick={consent}>Consent to recording</button></>}
  {ready&&<p>Say “{capture.current?.phrases[0]}” or “{capture.current?.phrases[1]}”.</p>}
  {ready&&(recorder.pending?<button onClick={recorder.discard}>Cancel microphone request</button>:
   recorder.recording?<><button onClick={recorder.stop}>Finish recording</button>
   <button onClick={recorder.discard}>Discard recording</button></>:
   <button disabled={manualBusy} onClick={()=>{
    if(!capture.current||Date.parse(capture.current.expires_at)<=Date.now()){
     setReady(false);setPlayed(false);setMessage('Recording expired. Review the terms again.');return
    }
    releaseReadback();void recorder.start()
   }}>Start decision recording</button>)}
  {canRetry&&<button disabled={task.busy||manualBusy} onClick={checkOutcome}>Check recorded outcome</button>}
 </section>
}
