import {expect,test} from '@playwright/test'
import {randomUUID} from 'node:crypto'

test('Live worklet streams across a 15 second pause, interrupts queued PCM and releases capture',async({page,baseURL})=>{
 const signup=await page.request.post('/api/v1/auth/register',{headers:{Origin:new URL(baseURL!).origin},data:{
  role:'SELLER',username:'pcm_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'PCM fixture',
  language:'en',declared_locality:{pin:'999999',office_name:'Loop ward',district:'Example',state:'Synthetic',confirmed:true}}})
 expect(signup.status()).toBe(200)
 await page.route('**/api/v1/capabilities',r=>r.fulfill({json:{native_live:true,recognition_locales:['en'],speech_locales:['en'],history_retention_days:30}}))
 await page.addInitScript(()=>{
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
   const ctx=new AudioContext(),stream=ctx.createMediaStreamDestination()
   const oscillator=ctx.createOscillator()
   oscillator.connect(stream);oscillator.start()
   Reflect.set(window,'micTrack',stream.stream.getTracks()[0])
   return stream.stream
  }})
 })
 let frames=0,interrupt=()=>{}
 await page.routeWebSocket('**/api/v1/wishu/live',socket=>{
  interrupt=()=>socket.send(JSON.stringify({type:'interrupt'}))
  socket.onMessage(data=>{
   if(typeof data==='string'){
    expect(data.length).toBeGreaterThan(0)
    socket.send(JSON.stringify({type:'ready'}))
   }else{
    expect(data.length).toBe(1024)
    if(++frames===5){
     socket.send(JSON.stringify({type:'thinking'}))
     for(let i=0;i<4;i++)socket.send(Buffer.alloc(48000,3))
    }
   }
  })
 })
 await page.goto('/')
 await page.getByTestId('wishu-live').click()
 const status=page.getByTestId('native-state')
 await expect(status).toHaveText('Wishu is speaking')
 interrupt()
 await expect(status).toHaveText('Listening')
 const start=frames
 await page.waitForTimeout(15100)
 expect(frames-start).toBeGreaterThan(300)
 await page.getByTestId('wishu-session-stop').click()
 await expect(page.getByTestId('wishu-session-start')).toBeEnabled()
 expect(await page.evaluate(()=>Reflect.get(window,'micTrack').readyState)).toBe('ended')
})
