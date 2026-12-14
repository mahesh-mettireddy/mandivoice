// Adapted from CauseCall VoiceLiveBar. Each connection owns its capture and playback.
import {liveSocket} from '../api'
export type LiveState='connecting'|'listening'|'thinking'|'speaking'
export type LiveCaption={user:string;assistant:string}
export function startNative<T extends {proposal_id?:string;outcome:string}>(
 state:(s:LiveState)=>void,artifact:(turn:T)=>void,ended:(failed:boolean)=>void,caption?:(c:LiveCaption)=>void){
 const ctx=new AudioContext()
 const socket=liveSocket()
 socket.binaryType='arraybuffer'
 const sources=new Set<AudioBufferSourceNode>()
 let next=0,closed=false,review=false,ready=false,complete=false
 let stream:MediaStream|undefined,node:AudioWorkletNode|undefined
 const timer=window.setTimeout(()=>stop(true),12000)
 const deadline=window.setTimeout(()=>stop(false),600000)
 function interrupt(){
  for(const src of sources){src.onended=null;src.stop();src.disconnect()}
  sources.clear()
  next=0
 }
 function release(){
  node?.disconnect()
  stream?.getTracks().forEach(track=>track.stop())
 }
 function stop(failed=false){
  if(closed)return
  closed=true
  clearTimeout(timer);clearTimeout(deadline)
  interrupt();release();socket.close();void ctx.close()
  ended(failed&&!review)
 }
 function drained(){
  if(closed||sources.size||!complete)return
  if(review)stop()
  else state('listening')
 }
 function play(raw:ArrayBuffer){
  if(!raw.byteLength||raw.byteLength%2||next-ctx.currentTime>30||sources.size>=1024)return stop(true)
  if(ctx.state==='suspended')void ctx.resume()
  const pcm=new Int16Array(raw)
  const audio=ctx.createBuffer(1,pcm.length,24000)
  const samples=audio.getChannelData(0)
  for(let i=0;i<pcm.length;i++)samples[i]=pcm[i]/32768
  const src=ctx.createBufferSource()
  src.buffer=audio;src.connect(ctx.destination)
  const at=Math.max(ctx.currentTime+.01,next)
  next=at+audio.duration
  sources.add(src)
  src.onended=()=>{sources.delete(src);src.disconnect();drained()}
  src.start(at)
  state('speaking')
 }
 async function capture(){
  await ctx.audioWorklet.addModule('/pcm-worklet.js')
  if(closed)return
  stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
  if(closed){release();return}
  stream.getAudioTracks()[0].onended=()=>stop(true)
  node=new AudioWorkletNode(ctx,'causecall-pcm-processor',{numberOfOutputs:0})
  node.onprocessorerror=()=>stop(true)
  node.port.onmessage=({data})=>{
   if(closed||review||socket.readyState!==WebSocket.OPEN)return
   if(socket.bufferedAmount>65536)return stop(true)
   socket.send(data.buffer)
  }
  ctx.createMediaStreamSource(stream).connect(node)
  state('listening')
 }
 socket.onmessage=({data})=>{
  if(closed)return
  if(data instanceof ArrayBuffer){complete=false;play(data);return}
  const msg=JSON.parse(data)
  if(msg.type==='ready'&&!ready){
   ready=true;clearTimeout(timer)
   void capture().catch(()=>stop(true))
  }else if(msg.type==='interrupt'){
   interrupt();complete=false
   if(review)stop()
   else state('listening')
  }else if(msg.type==='thinking'){
   complete=false;state('thinking')
  }else if(msg.type==='caption'&&caption){
   caption({user:String(msg.user??''),assistant:String(msg.assistant??'')})
  }else if(msg.type==='artifact'){
   const turn:T=msg.turn
   review=!!turn.proposal_id||turn.outcome==='APPROVAL_REQUIRED'
   if(review)release()
   artifact(turn)
  }else if(msg.type==='complete'){complete=true;drained()}
 }
 socket.onerror=()=>stop(true)
 socket.onclose=(ev)=>{
  if(review&&sources.size){complete=true;return}
  stop(ev.code===1000?false:!review)
 }
 void ctx.resume().catch(()=>stop(true))
 return ()=>stop()
}
