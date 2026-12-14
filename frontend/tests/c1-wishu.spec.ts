import {expect,test,type Page,type Locator} from '@playwright/test'
import {randomUUID} from 'node:crypto'
async function openWorkspace(p:Page){const b=p.getByRole('button',{name:'My Workspace'}),n=p.getByRole('navigation',{name:'Workspace'}).first();await expect(b.or(n).first()).toBeVisible();if(await b.isVisible())await b.click()}
const wishu=(p:Page)=>p.getByRole('region',{name:'Wishu'}).or(p.getByRole('dialog',{name:'Wishu'}))

async function register(page:Page,baseURL:string,role:'BUYER'|'SELLER',language='en'){
 const response=await page.request.post('/api/v1/auth/register',{
  headers:{Origin:new URL(baseURL).origin},
  data:{username:'wishu_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Wishu browser fixture',
   role,language,declared_locality:{pin:'999999',office_name:'Fictional office',
    district:'Fixture district',state:'Fixture state',confirmed:true}},
 })
 expect(response.status()).toBe(200)
 await page.goto('/')
}
async function send(page:Page,panel:Locator,text:string,kind:string){
 await expect(panel.getByRole('textbox').or(panel.getByRole('button',{name:'Type instead'})).first()).toBeVisible()
 if(!await panel.getByRole('textbox').isVisible())await panel.getByRole('button',{name:'Type instead'}).click()
 await panel.getByRole('textbox').fill(text)
 const response=page.waitForResponse(r=>r.url().endsWith('/wishu/turn')&&r.request().method()==='POST')
 await panel.getByRole('button',{name:'Send',exact:true}).click()
 const turn=await response
 expect(turn.status()).toBe(200)
 const data=await turn.json()
 expect(data.outcome,data.text).toBe(kind)
 await expect(panel.getByRole('status')).toContainText(data.text)
 return data
}
const day=(offset:number)=>new Date(Date.now()+offset*86400000).toISOString().slice(0,10)
test('desktop Wishu restores the saved draft, corrects terms and prepares a human-only review',async({page,baseURL})=>{
 await page.setViewportSize({width:1440,height:900})
 await register(page,baseURL!,'SELLER')
 const panel=wishu(page)
 await send(page,panel,'Sell Tomato 37 kg at ₹24 per kg ready '+day(1)+' available through '+day(4)+' buyer pickup my locality divisible','DRAFT')
 await expect(panel.getByRole('article',{name:'Produce draft'})).toContainText('37 kg')
 await page.reload()
 await panel.getByText('Current task',{exact:true}).click()
 await expect(panel.getByRole('article',{name:'Produce draft'})).toContainText('37 kg')
 await send(page,panel,'at ₹25 per kg','DRAFT')
 await expect(panel.getByRole('article',{name:'Produce draft'})).toContainText('₹25/kg')
 await send(page,panel,'Tomato market price','INFORMATION')
 await expect(panel.getByRole('article',{name:'Market prices'})).toBeVisible()
 for(const decision of ['Reject','Approve reviewed terms']){
  const review=await send(page,panel,'publish','APPROVAL_REQUIRED')
  expect(review.cards[0].data.canonical_display.gross_paise).toBe(92500)
  await panel.getByRole('button',{name:'Review details'}).click()
  const dialog=page.getByRole('dialog',{name:'publish listing'})
  await expect(dialog).toContainText('₹925')
  await dialog.getByRole('button',{name:decision,exact:true}).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByTestId('action-outcome')).toBeVisible()
  const active=(await (await page.request.get('/api/v1/wishu/tasks')).json()).active_task
  expect(Boolean(active)).toBe(decision==='Reject')
 }
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
})
test('compact Wishu activates a real buyer goal and returns the computed plan',async({page,baseURL})=>{
 await page.setViewportSize({width:390,height:844})
 await register(page,baseURL!,'BUYER')
 await openWorkspace(page);await page.getByRole('button',{name:'Speak to Wishu'}).click()
 const panel=page.getByRole('dialog',{name:'Wishu'})
 await send(page,panel,'Buy Tomato 59 kg budget ₹0 needed by '+day(3)+' buyer pickup any grade any location multiple sellers','DRAFT')
 await expect(panel.getByRole('article',{name:'Purchase goal'})).toContainText('59 kg')
 await send(page,panel,'activate goal any supplier','DRAFT')
 await expect(panel.getByRole('article',{name:'Purchase goal'})).toContainText(/active/i)
 const plan=await send(page,panel,'plan','RECOMMENDATION')
 expect(plan.cards[0].data.shortage_kg).toBe(59)
 await expect(panel.getByRole('article',{name:'Purchase plan'})).toContainText('59 kg')
 expect(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true)
 await page.keyboard.press('Escape')
 await expect(panel).toHaveCount(0)
 await expect(page.getByRole('button',{name:'Speak to Wishu'})).toBeFocused()
})

test('after a lost decision response the owner recovers the recorded outcome without resubmitting',async({page,baseURL})=>{
 await page.setViewportSize({width:1440,height:900})
 await register(page,baseURL!,'SELLER')
 const panel=wishu(page)
 await send(page,panel,'Sell Tomato 31 kg at ₹23 per kg ready '+day(1)+' available through '+day(4)+' buyer pickup my locality divisible','DRAFT')
 await send(page,panel,'publish','APPROVAL_REQUIRED')
 await panel.getByRole('button',{name:'Review details'}).click()
 let submissions=0
 await page.route('**/api/v1/proposals/*/decision',async route=>{
  submissions++
  const response=await route.fetch()
  expect(response.status()).toBe(200)
  await route.abort('failed')
 })
 const dialog=page.getByRole('dialog',{name:'publish listing'})
 await dialog.getByRole('button',{name:'Approve reviewed terms'}).click()
 await expect(dialog.getByRole('button',{name:'Check recorded outcome'})).toBeVisible()
 await page.reload()
 await openWorkspace(page);await page.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'My History'}).click()
 const history=page.getByRole('region',{name:'My History'})
 await history.getByRole('button',{name:'Decisions'}).click()
 await history.getByText('Recover recent reviews').click()
 await history.getByRole('button',{name:'PUBLISHED',exact:true}).click()
 await expect(page.getByTestId('action-outcome')).toContainText('PUBLISHED')
 expect(submissions).toBe(1)
})

test('history renders a read-only snapshot and resumes a current task',async({page,baseURL})=>{
 await page.setViewportSize({width:1440,height:900})
 await register(page,baseURL!,'SELLER')
 const panel=wishu(page)
 await send(page,panel,'Sell Tomato 73 kg at ₹9 per kg','DRAFT')
 await page.reload()
 await openWorkspace(page);await page.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'My History'}).click()
 const history=page.getByRole('region',{name:'My History'})
 await history.getByText('Historical result').click()
 await expect(history.locator('article details')).toContainText('73 kg')
 await expect(history.locator('article details button')).toHaveCount(0)
 await history.getByRole('button',{name:'Resume in Wishu'}).click()
 await panel.getByText('Current task',{exact:true}).click()
 await expect(panel.getByRole('article',{name:'Produce draft'})).toContainText('73 kg')
})

test('partial consent preserves the selected lot but requires a separate offer review',async({page,browser,baseURL})=>{
 await page.setViewportSize({width:1440,height:900})
 const supplier=await browser.newPage({baseURL,viewport:{width:1440,height:900}})
 try{
  await register(supplier,baseURL!,'SELLER')
  const sell=wishu(supplier)
  await send(supplier,sell,'Sell Tomato 39 kg at ₹23.45 per kg ready '+day(1)+' available through '+day(4)+' buyer pickup my locality divisible','DRAFT')
  await send(supplier,sell,'publish','APPROVAL_REQUIRED')
  await sell.getByRole('button',{name:'Review details'}).click()
  await supplier.getByRole('button',{name:'Approve reviewed terms'}).click()
  await expect(supplier.getByTestId('action-outcome')).toContainText('PUBLISHED')
  await register(page,baseURL!,'BUYER')
  const panel=wishu(page)
  await send(page,panel,'Buy Tomato 59 kg budget ₹2000 needed by '+day(3)+' buyer pickup any grade any location multiple sellers','DRAFT')
  await send(page,panel,'activate goal any supplier','DRAFT')
  await openWorkspace(page);await page.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'Find produce'}).click()
  const listing=(await (await supplier.request.get("/api/v1/seller/listings")).json()).items[0]
  const lot=page.getByTestId("listing-"+listing.id)
  await expect(lot).toContainText("39 kg · ₹23.45")
  await lot.getByRole('button',{name:'Ask Wishu'}).click()
  const terms=' 39 kg at ₹23.45 per kg pickup '+day(2)
  for(const [request,action] of [['partial consent','PARTIAL_CONSENT'],['offer','SUBMIT_OFFER']]){
   const answer=await send(page,panel,request+terms,'APPROVAL_REQUIRED')
   expect(answer.cards[0].data.action).toBe(action)
   await panel.getByRole('button',{name:'Review details'}).click()
   const dialog=page.getByRole('dialog').filter({has:page.getByTestId('review-approve-button')})
   await expect(dialog).toContainText('₹914.55')
   expect((await (await supplier.request.get('/api/v1/offers')).json()).items).toHaveLength(0)
   await dialog.getByRole('button',{name:action==='PARTIAL_CONSENT'?'Allow independent offer':'Approve reviewed terms',exact:true}).click()
   await expect(dialog).toHaveCount(0)
   if(action==='PARTIAL_CONSENT')await expect(page.getByTestId('action-outcome')).toContainText('Consent recorded')
  }
  expect((await (await supplier.request.get('/api/v1/offers')).json()).items).toHaveLength(1)
 }finally{await supplier.close()}
})

for(const [lang,submit,review,title,price,effect,reject] of [
 ['hi','भेजें','विवरण जाँचें','उपज प्रकाशित करें','दाम','अभी बिक्री तय नहीं हुई है।','अस्वीकार करें'],
 ['te','పంపండి','వివరాలు పరిశీలించండి','పంటను ప్రకటించండి','ధర','అమ్మకం ఇంకా ఖరారు కాలేదు.','తిరస్కరించు']
]){
 test('localized canonical review '+lang,async({page,baseURL})=>{
  await page.setViewportSize({width:1440,height:900})
  await register(page,baseURL!,'SELLER',lang)
  const panel=wishu(page)
  for(const msg of ['Sell Tomato 37 kg at ₹24 per kg ready '+day(1)+' available through '+day(4)+' buyer pickup my locality divisible','publish']){
   await panel.getByRole('textbox').fill(msg)
   const result=page.waitForResponse(r=>r.url().endsWith('/wishu/turn'))
   await panel.getByRole('button',{name:submit,exact:true}).click()
   expect((await result).status()).toBe(200)
  }
  await panel.getByRole('button',{name:review}).click()
  const dialog=page.getByRole('dialog',{name:title})
  await expect(dialog.getByText(price,{exact:true})).toBeVisible()
  await expect(dialog).toContainText('₹24/kg')
  await expect(dialog).toContainText(effect)
  await dialog.getByRole('button',{name:reject,exact:true}).click()
  await expect(dialog).toHaveCount(0)
  expect((await (await page.request.get('/api/v1/seller/listings')).json()).items).toHaveLength(0)
 })
}

test('confirmed produce defaults are opt-in and visible at publication review',async({page,baseURL})=>{
 await page.setViewportSize({width:1440,height:900})
 await register(page,baseURL!,'SELLER')
 await openWorkspace(page);await page.getByRole('navigation',{name:'Account'}).getByRole('button',{name:'Profile'}).click()
 const location=page.getByLabel('Use my registered locality as the produce location')
 const collection=page.getByLabel('Default collection method')
 await expect(location).not.toBeChecked()
 await expect(collection).toHaveValue('')
 await location.check()
 await collection.selectOption('BUYER_PICKUP')
 await page.getByRole('button',{name:'Save preferences'}).click()
 await expect(page.getByText('Saved',{exact:true})).toBeVisible()
 await page.reload()
 const panel=wishu(page)
 await send(page,panel,'Sell Tomato 37 kg at ₹24 per kg ready '+day(1)+' available through '+day(4)+' divisible','DRAFT')
 await send(page,panel,'publish','APPROVAL_REQUIRED')
 await panel.getByRole('button',{name:'Review details'}).click()
 const dialog=page.getByRole('dialog',{name:'publish listing'})
 await expect(dialog.getByText('Confirmed profile preference',{exact:true})).toHaveCount(2)
 await expect(dialog.getByText('Fictional office',{exact:true})).toBeVisible()
 await expect(dialog.getByText('CONFIRMED_PROFILE')).toHaveCount(0)
 await dialog.getByRole('button',{name:'Reject',exact:true}).click()
 await expect(dialog).toBeHidden()
})
