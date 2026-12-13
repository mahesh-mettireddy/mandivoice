import {expect,test,type Page} from '@playwright/test'
import {randomUUID} from 'node:crypto'
async function openWorkspace(p:Page){const b=p.getByRole('button',{name:'My Workspace'}),n=p.getByRole('navigation',{name:'Workspace'}).first();await expect(b.or(n).first()).toBeVisible();if(await b.isVisible())await b.click()}
const wishu=(p:Page)=>p.getByRole('region',{name:'Wishu'}).or(p.getByRole('dialog',{name:'Wishu'}))

test('cancel a delayed permission grant and discard oversized capture before upload',async({page,baseURL})=>{
 const response=await page.request.post('/api/v1/auth/register',{
  headers:{Origin:new URL(baseURL!).origin},
  data:{username:'mic_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Microphone fixture',
   role:'SELLER',language:'en',declared_locality:{pin:'999999',office_name:'Synthetic village',
    district:'Example',state:'Synthetic',confirmed:true}},
 })
 expect(response.status()).toBe(200)
 await page.route('**/api/v1/capabilities',route=>route.fulfill({json:{
  recognition_locales:['en'],speech_locales:[],history_retention_days:30,
 }}))
 let uploads=0
 page.on('request',r=>{if(r.url().endsWith('/wishu/turn'))uploads++})
 await page.addInitScript(()=>{
  const fixture=window as typeof window & {grant:()=>void;stoppedTracks:number}
  fixture.stoppedTracks=0
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:()=>new Promise(resolve=>{
   const track={stop:()=>{fixture.stoppedTracks++}}
   fixture.grant=()=>resolve({getTracks:()=>[track],getAudioTracks:()=>[track]})
  })})
  class SyntheticRecorder{
   static isTypeSupported(){return true}
   state='inactive'
   ondataavailable?:(e:{data:Blob})=>void
   start(){
    this.state='recording'
    const data=new Blob([new Uint8Array(3*1024*1024)])
    setTimeout(()=>{this.ondataavailable?.({data});this.ondataavailable?.({data})},10)
   }
   stop(){this.state='inactive'}
  }
  Object.defineProperty(window,'MediaRecorder',{value:SyntheticRecorder})
 })
 await page.goto('/')
 await openWorkspace(page);await page.getByRole('button',{name:'Speak to Wishu',exact:true}).click()
 const start=page.getByRole('button',{name:'Start recording'})
 await start.click()
 await page.getByRole('button',{name:'Cancel microphone request'}).click()
 await page.evaluate(()=>Reflect.get(window,'grant')())
 await expect.poll(()=>page.evaluate(()=>Reflect.get(window,'stoppedTracks'))).toBe(1)
 await start.click()
 await page.evaluate(()=>Reflect.get(window,'grant')())
 await expect(page.getByRole('alert')).toContainText('too large')
 expect(uploads).toBe(0)
})

test('unconfigured Google voice leaves a working typed Wishu route', async ({page,baseURL}) => {
 await page.setViewportSize({width:1100,height:820})
 const register=await page.request.post('/api/v1/auth/register',{
  headers:{Origin:new URL(baseURL!).origin},
  data:{username:'voice_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Voice test fixture',
   role:'SELLER',language:'en',declared_locality:{pin:'999999',office_name:'Fictional office',
    district:'Fixture district',state:'Fixture state',confirmed:true}},
 })
 expect(register.status()).toBe(200)
 await page.goto('/')
 await openWorkspace(page);await page.getByRole('button',{name:'Speak to Wishu',exact:true}).click()
 const dialog=page.getByRole('dialog',{name:'Wishu'})
 await expect(dialog.getByTestId('voice-unavailable')).toBeVisible()
 await expect(dialog.getByRole('button',{name:'Start recording'})).toHaveCount(0)
 await dialog.getByRole('textbox').fill('How can I view my produce?')
 const completed=page.waitForResponse(r=>r.url().endsWith('/api/v1/wishu/turn')&&r.request().method()==='POST')
 await dialog.getByRole('button',{name:'Send',exact:true}).click()
 const response=await completed
 expect(response.status()).toBe(200)
 const result=await response.json()
 expect(result.outcome).not.toBe('EXECUTION_STATUS')
 expect(result.speech_status).toBe('NOT_REQUESTED')
 await expect(dialog.getByRole('status')).toContainText(result.text)
 await dialog.getByRole('button',{name:'Close',exact:true}).click()
 await expect(dialog).toHaveCount(0)
 await openWorkspace(page);await page.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'Activity',exact:true}).click()
 await page.getByRole('main').getByRole('button',{name:'My History',exact:true}).click()
 const history=page.getByRole('region',{name:'My History'})
 await history.getByRole('button',{name:'Conversations',exact:true}).click()
 await expect(history.getByText('How can I view my produce?',{exact:true})).toBeVisible()
 await history.getByRole('button',{name:'Clear conversation entry',exact:true}).click()
 await page.getByRole('dialog',{name:'Clear this entry?'}).getByRole('button',{name:'Clear entry',exact:true}).click()
 await expect(history.getByText('No conversations found.')).toBeVisible()
})

for(const scenario of ['readback','challenge','conflict','missing','terminal','duplicate'])test('review guard '+scenario,async({page,baseURL})=>{
 const origin=new URL(baseURL!).origin
 const signup=await page.request.post('/api/v1/auth/register',{headers:{Origin:origin},
  data:{username:'guard_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Review fixture',
   role:'SELLER',language:'en',declared_locality:{pin:'999999',office_name:'Review ward',
    district:'Example',state:'Synthetic',confirmed:true}}})
 expect(signup.status()).toBe(200)
 const me=await signup.json()
 const catalog=await (await page.request.get('/api/v1/commodities?query=tomato')).json()
 const draft=await page.request.post('/api/v1/seller/drafts',{
  headers:{Origin:origin,'X-CSRF-Token':me.csrf,'Idempotency-Key':randomUUID()},
  data:{commodity_id:catalog.items[0].id,locality_id:me.locality_id,qty_kg:93,divisible:true,
    ask_rate_paise_per_kg:2089,pickup_mode:'BUYER_PICKUP',ready_on:new Date(Date.now()+86400000).toISOString().slice(0,10),
    available_until:new Date(Date.now()+3*86400000).toISOString()}})
 expect(draft.status()).toBe(200)
 // The browser's real MediaRecorder receives a local oscillator. No microphone or cloud speech service.
 await page.addInitScript(()=>{
  const tracks:MediaStreamTrack[]=[]
  Reflect.set(window,'fixtureTracks',tracks)
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
   const ctx=new AudioContext()
   await ctx.resume()
   const tone=ctx.createOscillator(),dest=ctx.createMediaStreamDestination()
   tone.connect(dest);tone.start()
   tracks.push(...dest.stream.getTracks())
   return dest.stream
  }})
 })
 await page.route('**/proposals/*/voice',r=>r.fulfill({json:{available:true}}))
 // Valid 250 ms PCM clip exercises browser playback completion before capture.
 const clip=Buffer.alloc(8044)
 clip.write('RIFF',0);clip.writeUInt32LE(8036,4);clip.write('WAVEfmt ',8);clip.writeUInt32LE(16,16)
 clip.writeUInt16LE(1,20);clip.writeUInt16LE(1,22);clip.writeUInt32LE(16000,24);clip.writeUInt32LE(32000,28)
 clip.writeUInt16LE(2,32);clip.writeUInt16LE(16,34);clip.write('data',36);clip.writeUInt32LE(8000,40)
 await page.route('**/proposals/*/voice/readback',r=>r.fulfill({contentType:'audio/wav',body:clip}))
 await page.route('**/proposals/*/voice/challenge',r=>r.fulfill({json:{
  nonce:randomUUID(),expires_at:new Date(Date.now()+60000).toISOString(),phrases:['Yes I approve','No I reject']}}))
 let captures=0
 await page.route('**/proposals/*/voice/recording',r=>{
  expect(r.request().postDataBuffer()!.length).toBeGreaterThan(0)
  captures++
  return r.fulfill({status:409,json:{code:'VOICE_DUPLICATE_AUDIO'}})
 })
 await page.goto('/')
 await openWorkspace(page);await page.getByRole('navigation').getByRole('button',{name:'Produce',exact:true}).click()
 await page.getByRole('button',{name:'Review publication'}).click()
 const dialog=page.getByRole('dialog').last()
 const approve=dialog.getByRole('button',{name:'Approve reviewed terms'})
 if(scenario==='missing'||scenario==='terminal'){
  await page.route('**/proposals/*/decision',r=>r.fulfill({status:409,json:{code:'VOICE_CAPTURE_PENDING'}}))
  const result=scenario==='terminal'?{recorded_action_outcome:{status:'REJECTED'},current_state_status:'NOT_APPLICABLE'}:null
  await page.route('**/proposals/*/voice/status',r=>r.fulfill({json:{pending:false,result}}))
  await approve.click()
  await dialog.getByText('Check recording status').click()
  if(result)await expect(page.getByTestId('action-outcome')).toContainText('REJECTED',{timeout:1800})
  else await expect(dialog.getByText(/No decision recorded/)).toBeVisible({timeout:1800})
  return
 }
 if(scenario==='conflict'){
  await page.route('**/proposals/*/decision',r=>r.fulfill({status:409,json:{code:'STALE'}}))
  await approve.click()
  await expect(dialog.getByRole('alert')).toBeVisible()
  await expect(dialog.getByText('Check recorded outcome')).toHaveCount(0)
  return
 }
 if(scenario==='readback'||scenario==='challenge'){
  let release!:()=>void
  const wait=new Promise<void>(resolve=>{release=resolve})
  await page.route('**/proposals/*/voice/'+scenario,async r=>{await wait;await r.fallback()})
  const started=page.waitForRequest(r=>r.url().endsWith('/voice/'+scenario))
  await dialog.getByText('Read terms aloud').click()
  if(scenario==='challenge')await dialog.getByText('Consent to recording').click()
  await started
  const locked=await dialog.getByRole('button',{name:'Close'}).isDisabled()
  await page.evaluate(()=>{
   Object.defineProperty(document,'hidden',{value:true,configurable:true})
   document.dispatchEvent(new Event('visibilitychange'))
   Reflect.deleteProperty(document,'hidden')
   document.dispatchEvent(new Event('visibilitychange'))
  })
  release()
  await expect(approve).toBeEnabled()
  await expect(dialog.getByText('Read terms aloud')).toBeVisible({timeout:1500})
  expect(locked).toBe(true)
  return
 }
 await dialog.getByRole('button',{name:'Read terms aloud'}).click()
 await dialog.getByRole('button',{name:'Consent to recording'}).click()
 await dialog.getByRole('button',{name:'Start decision recording'}).click()
 await expect(dialog.getByRole('button',{name:'Approve reviewed terms'})).toBeDisabled()
 await page.waitForFunction(()=>Reflect.get(window,'fixtureTracks')[0]?.readyState==='live')
 await dialog.getByRole('button',{name:'Finish recording'}).click()
 await expect(dialog.getByText(/recording was already used/)).toBeVisible()
 await expect(dialog.getByRole('button',{name:'Approve reviewed terms'})).toBeEnabled()
 expect(captures).toBe(1)
 expect(await page.evaluate(()=>Reflect.get(window,'fixtureTracks').map((t:MediaStreamTrack)=>t.readyState))).toEqual(['ended'])
 const listings=await page.request.get('/api/v1/marketplace/listings?seller_id='+me.user_id)
 expect((await listings.json()).items).toEqual([])
})
