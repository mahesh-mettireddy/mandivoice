import {expect,test,type Page,type Locator} from '@playwright/test'
import {randomUUID} from 'node:crypto'

const wishu=(p:Page)=>p.getByRole('region',{name:'Wishu'}).or(p.getByRole('dialog',{name:'Wishu'}))
const day=(offset:number)=>new Date(Date.now()+offset*86400000).toISOString().slice(0,10)

async function register(page:Page,baseURL:string,role:'BUYER'|'SELLER',language='en'){
 const response=await page.request.post('/api/v1/auth/register',{
  headers:{Origin:new URL(baseURL).origin},
  data:{username:'conv_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Conversation fixture',
   role,language,declared_locality:{pin:'999999',office_name:'Fictional office',
    district:'Fixture district',state:'Fixture state',confirmed:true}},
 })
 expect(response.status()).toBe(200)
 await page.goto('/')
}
async function send(page:Page,panel:Locator,text:string){
 await expect(panel.getByRole('textbox').or(panel.getByRole('button',{name:'Type instead'})).first()).toBeVisible()
 if(!await panel.getByRole('textbox').isVisible())await panel.getByRole('button',{name:'Type instead'}).click()
 await panel.getByRole('textbox').fill(text)
 const response=page.waitForResponse(r=>r.url().endsWith('/wishu/turn')&&r.request().method()==='POST')
 await panel.getByRole('button',{name:'Send',exact:true}).click()
 const turn=await response
 expect(turn.status()).toBe(200)
 return turn.json()
}

test('a record Wishu presents can be selected in the conversation, shown as context and cleared',async({page,baseURL})=>{
 await page.setViewportSize({width:1440,height:900})
 await register(page,baseURL!,'SELLER')
 const panel=wishu(page)
 // No record yet: the server asks which record; the picker is honest about having none.
 const target=await send(page,panel,'reject the offer')
 expect(target.error_code).toBe('TARGET')
 await expect(panel.getByTestId('wishu-target-picker')).toBeVisible()
 await expect(panel.getByTestId('wishu-target-empty')).toBeVisible()
 // Publish a listing through the normal reviewed path.
 expect((await send(page,panel,'Sell Tomato 37 kg at ₹24 per kg ready '+day(1)+' available through '+day(4)+' buyer pickup my locality divisible')).outcome).toBe('DRAFT')
 expect((await send(page,panel,'publish')).outcome).toBe('APPROVAL_REQUIRED')
 await panel.getByRole('button',{name:'Review details'}).click()
 const dialog=page.getByRole('dialog',{name:'publish listing'})
 await dialog.getByRole('button',{name:'Approve reviewed terms',exact:true}).click()
 await expect(dialog).toHaveCount(0)
 await expect(page.getByTestId('action-outcome-explained')).toContainText('Listing published')
 // The stock card exposes "Talk about this"; selecting it shows the active context without leaving Wishu.
 await send(page,panel,'show my stock')
 await panel.getByTestId('wishu-talk-about-button').first().click()
 const chip=panel.getByTestId('wishu-selection')
 await expect(chip).toBeVisible()
 await expect(panel.getByTestId('wishu-selection-label')).toContainText('Tomato')
 await expect(panel.getByTestId('wishu-suggestion')).not.toHaveCount(0)
 // The same record now appears in the TARGET picker with the active state.
 await panel.getByTestId('wishu-selection-clear').click()
 await expect(chip).toHaveCount(0)
 const again=await send(page,panel,'reject the offer')
 expect(again.error_code).toBe('TARGET')
 await expect(panel.getByTestId('wishu-target-row')).toHaveCount(1)
 await panel.getByTestId('wishu-target-row').getByTestId('wishu-talk-about-button').click()
 await expect(panel.getByTestId('wishu-selection-label')).toContainText('Tomato')
 // Suggested actions requiring mandatory fields collect them interactively instead of failing with ambiguous input.
 await panel.getByTestId('wishu-suggestion').filter({hasText:'Renew this listing'}).click()
 await expect(panel.getByTestId('wishu-suggestion-prompt')).toBeVisible()
 await panel.getByTestId('suggestion-date').fill(day(6))
 const renewTurn=page.waitForResponse(r=>r.url().endsWith('/wishu/turn')&&r.request().method()==='POST')
 await panel.getByTestId('wishu-suggestion-submit').click()
 const renewRes=await renewTurn
 expect(renewRes.status()).toBe(200)
 expect((await renewRes.json()).outcome).toBe('APPROVAL_REQUIRED')
 // Responsive stability across tablet (1024px) and mobile (390px) viewports without horizontal overflow.
 for(const vp of [{width:1024,height:768},{width:390,height:844}]){
  await page.setViewportSize(vp)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
 }
 // Context never leaks to another account.
 await page.context().clearCookies()
 await register(page,baseURL!,'SELLER')
 await expect(wishu(page)).toBeVisible()
 await expect(page.getByTestId('wishu-selection')).toHaveCount(0)
})

test('planned ecosystem artifacts stay inactive',async({page,baseURL})=>{
 await register(page,baseURL!,'BUYER')
 await page.getByRole('button',{name:'My Workspace'}).click()
 await page.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'Ecosystem'}).click()
 const main=page.getByRole('main')
 await expect(main.getByText('Planned · Not active').first()).toBeVisible()
 await expect(main.getByTestId('ecosystem-page').getByRole('button')).toHaveCount(0)
 await expect(main.getByTestId('ecosystem-page').getByRole('link')).toHaveCount(0)
})
