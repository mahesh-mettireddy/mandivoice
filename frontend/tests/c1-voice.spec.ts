import {expect,test} from '@playwright/test'
import {randomUUID} from 'node:crypto'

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
 await page.getByRole('button',{name:'Speak to Wishu',exact:true}).click()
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
 await page.getByRole('button',{name:'Speak to Wishu',exact:true}).click()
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
 await page.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'Activity',exact:true}).click()
 await page.getByRole('main').getByRole('button',{name:'My History',exact:true}).click()
 const history=page.getByRole('region',{name:'My History'})
 await history.getByRole('button',{name:'Conversations',exact:true}).click()
 await expect(history.getByText('How can I view my produce?',{exact:true})).toBeVisible()
 await history.getByRole('button',{name:'Clear conversation entry',exact:true}).click()
 await page.getByRole('dialog',{name:'Clear this entry?'}).getByRole('button',{name:'Clear entry',exact:true}).click()
 await expect(history.getByText('No conversations found.')).toBeVisible()
})
