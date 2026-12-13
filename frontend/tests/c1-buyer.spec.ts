import {expect,test,type Page} from '@playwright/test'
import {randomUUID} from 'node:crypto'
async function openWorkspace(p:Page){const b=p.getByRole('button',{name:'My Workspace'}),n=p.getByRole('navigation',{name:'Workspace'}).first();await expect(b.or(n).first()).toBeVisible();if(await b.isVisible())await b.click()}
const wishu=(p:Page)=>p.getByRole('region',{name:'Wishu'}).or(p.getByRole('dialog',{name:'Wishu'}))

// Fictional seller fixture uses the ordinary API, including review and explicit approval.
test('buyer recovers the plan, exchanges terms and receives a bilateral receipt',async({page,browser,request,baseURL})=>{
  const day=(n:number)=>new Date(Date.now()+n*86400000).toISOString().slice(0,10)
  const api='/api/v1'
  const seller='Synthetic grower '+randomUUID().slice(0,8)
  let csrf=''
  async function post(path:string, data:unknown) {
    const result=await request.post(api+path,{data,headers:{
      Origin:new URL(baseURL!).origin,'X-CSRF-Token':csrf,'Idempotency-Key':randomUUID(),
    }})
    expect(result.status(),path).toBe(200)
    return result.json()
  }
  const profile=await post('/auth/register',{
    role:'SELLER',username:'pw_'+randomUUID().replaceAll('-',''),password:randomUUID(),
    display_name:seller,language:'en',declared_locality:{
      pin:'999999',office_name:'Fictional grower ward',district:'Example district',state:'Synthetic',confirmed:true,
    },
  })
  csrf=profile.csrf
  const crops=await (await request.get(api+'/commodities?query=Tomato')).json()
  const crop=crops.items.find((r:{canonical_name:string})=>r.canonical_name==='Tomato')
  expect(crop).toBeDefined()
  const draft=await post('/seller/drafts',{
    commodity_id:crop.id,locality_id:profile.locality_id,pickup_mode:'BUYER_PICKUP',ready_on:day(-2),
    available_until:day(2)+'T00:00:00Z',qty_kg:39,ask_rate_paise_per_kg:933,divisible:true,
  })
  const review=await post('/seller/drafts/'+draft.id+'/publication-review',{expected_revision:draft.version})
  const published=await post('/proposals/'+review.id+'/decision',{decision:'APPROVE',expected_hash:review.hash})
  expect(published.recorded_action_outcome.status).toBe('PUBLISHED')

  const button=(name:string)=>page.getByRole('button',{name,exact:true})
  const field=(name:string)=>page.locator('[name="'+name+'"]')
  const nav=(name:string)=>page.getByRole('navigation').getByRole('button',{name,exact:true})
  const dialog=page.getByRole('dialog').last()
  const approve=dialog.getByRole('button',{name:'Approve reviewed terms'})
  await page.setViewportSize({width:1440,height:900})
  await page.goto('/')
  await button('Register').click()
  await page.getByRole('radio',{name:'Buyer'}).check()
  await page.getByLabel('Display name').fill('Browser buyer')
  await page.getByLabel('Username').fill('pw_'+randomUUID().replaceAll('-',''))
  await page.getByLabel('Password',{exact:true}).fill(randomUUID())
  await page.getByLabel('PIN code').fill('999999')
  await button('Find').click()
  await page.getByLabel('Village or post office').fill('Fictional browser ward')
  await page.getByLabel('District',{exact:true}).fill('Example district')
  await page.getByLabel('State',{exact:true}).fill('Synthetic')
  await page.locator('input[type=checkbox]').check()
  await button('Create account').click()
  await openWorkspace(page);await nav('My Plan').click()
  await button('New goal').click()
  await page.getByLabel('Find a crop').fill('Tomato')
  await page.getByRole('combobox',{name:'Crop',exact:true}).selectOption({label:'Tomato'})
  await field('qty_kg').fill('64')
  await field('needed_by').fill(day(3))
  await field('budget_mode').selectOption('CAPPED')
  await field('budget').fill('420.7')
  await field('locality_scope').selectOption('ANY')
  await field('supplier_mode').selectOption('ONLY')
  await page.getByLabel(new RegExp(seller)).check()
  await field('pickup_mode').selectOption('BUYER_PICKUP')
  await field('grade_mode').selectOption('ANY')
  await field('allow_multiple').selectOption('YES')
  const response=page.waitForResponse(r=>r.url().endsWith('/plan')&&r.request().method()==='POST')
  await button('Save and plan').click()
  const plan=await (await response).json()
  expect(plan).toMatchObject({qty_kg:39,total_paise:36387,shortage_kg:25,inventory_kind:'LISTING'})
  expect(plan.limitations).toContain('NO_RESERVATION')
  expect(plan.selected[0].listing_id).toBe(published.recorded_action_outcome.listing_id)
  await expect(page.getByRole('heading',{name:'₹363.87',exact:true})).toBeVisible()
  await expect(page.getByText(/No stock or budget is reserved/)).toBeVisible()
  const checkout=await page.getByRole('button',{name:/checkout|pay now/i}).count()
  expect(checkout).toBe(0)
  await page.getByText(/Supply considered/).click()
  await expect(page.locator('details').filter({hasText:'Supply considered'})).toContainText(seller)

  await expect(page.getByText(/25 kg short/)).toBeVisible()
  await expect(page.getByRole('heading',{name:'39 kg'})).toBeVisible()
  // A separate tab changes the cap. Refresh must replace the editor's revision too.
  const current=(await (await page.request.get(api+'/buyer/goals')).json()).items[0]
  const identity=await (await page.request.get(api+'/me')).json()
  const changed=await page.request.patch(api+'/buyer/goals/'+current.id,{
    headers:{Origin:new URL(baseURL!).origin,'X-CSRF-Token':identity.csrf},
    data:{expected_revision:current.revision,budget_paise:42105},
  })
  expect(changed.status()).toBe(200)
  await button('Refresh').click()
  await expect(page.getByRole('heading',{name:'39 kg'})).toBeVisible()
  await button('Revise goal').click()
  await expect(field('budget')).toHaveValue('421.05')
  await field('budget').fill('186.60')
  await button('Preview changes').click()
  await expect(page.getByText(/44 kg short/)).toBeVisible()
  await expect(page.getByRole('heading',{name:'39 kg'})).toBeVisible()
  await button('Apply changes').click()
  await expect(page.getByRole('heading',{name:'20 kg'})).toBeVisible()
  await button('Prepare offer').click()
  const todayIST=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
  await expect(dialog.locator('input[name=pickup]')).toHaveValue(todayIST)
  await expect(dialog.locator('input[name=pickup]')).toHaveAttribute('max',day(2))
  await dialog.getByRole('button',{name:'Review purchase'}).click()
  await expect(dialog).toContainText('20 kg')
  await dialog.getByRole('button',{name:'Allow independent offer'}).click()
  await expect(page.getByText('Consent recorded. Offer not sent.')).toBeVisible()
  const afterConsent=await (await request.get(api+'/offers')).json()
  expect(afterConsent.items).toHaveLength(0)
  const marketplace=api+'/marketplace/listings?seller_id='+profile.user_id
  const beforeOffer=(await (await request.get(marketplace)).json()).items[0].remaining_qty_kg
  expect(beforeOffer).toBe(39)
  await button('Review offer').click()
  await expect(dialog).toContainText('20 kg')
  await approve.click()
  const action=page.getByTestId('action-outcome')
  await expect(action).toContainText('Current offer · OPEN')
  await expect(action).toContainText('Recorded action · SUBMITTED')
  await openWorkspace(page);await nav('Offers').click()
  await expect(page.getByText(/20 kg ×/)).toBeVisible()
  const offers=await (await request.get(api+'/offers')).json()
  expect(offers.items).toHaveLength(1)
  expect(offers.items[0].terms.total_paise).toBe(18660)
  expect(offers.items[0].state).toBe('OPEN')
  expect(offers.items[0].buyer_approved).toBe(false)
  expect(offers.items[0].seller_approved).toBe(false)
  expect((await (await request.get(marketplace)).json()).items[0].remaining_qty_kg).toBe(39)
  expect(JSON.stringify(offers)).not.toMatch(/budget|goal_id|supplier_ids/)
  expect((await (await page.request.get(api+'/agreements')).json()).items).toHaveLength(0)

  const oid=offers.items[0].id
  const farmer=await browser.newPage({baseURL,storageState:await request.storageState()})
  try {
    await farmer.goto('/')
    await openWorkspace(farmer);await farmer.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'Offers',exact:true}).click()
    await farmer.getByRole('button',{name:'Counteroffer',exact:true}).click()
    const farmerDialog=farmer.getByRole('dialog')
    await farmerDialog.getByLabel('Quantity in kg').fill('19')
    await farmerDialog.getByLabel('Price (₹/kg)').fill('9.30')
    await farmerDialog.getByRole('button',{name:'Review counteroffer'}).click()
    await expect(farmerDialog).toContainText('₹176.70')
    await farmerDialog.getByRole('button',{name:'Approve reviewed terms'}).click()
    const farmerAction=farmer.getByTestId('action-outcome')
    await expect(farmerAction).toContainText('Recorded action · COUNTERED')
    const revised=(await (await farmer.request.get(api+'/offers/'+oid)).json())
    expect(revised.terms.terms_version).toBe(2)
    expect(revised.buyer_approved).toBe(false)
    expect(revised.seller_approved).toBe(false)

    await button('Refresh offers').click()
    await expect(button('Review terms')).toHaveCount(0)
    await button('Review partial purchase').click()
    await expect(dialog).toContainText('19 kg')
    await dialog.getByRole('button',{name:'Allow independent offer'}).click()
    await button('Review terms').click()
    await expect(dialog).toContainText('₹176.70')
    await approve.click()
    await expect(action).toContainText('Recorded action · PENDING_OTHER_PARTY')
    expect((await (await request.get(api+'/offers/'+oid)).json()).agreement_id).toBeNull()
    expect((await (await request.get(marketplace)).json()).items[0].remaining_qty_kg).toBe(39)

    await farmer.getByRole('button',{name:'Refresh offers',exact:true}).click()
    await farmer.getByRole('button',{name:'Review terms',exact:true}).click()
    await expect(farmerDialog).toContainText('19 kg')
    await farmerDialog.getByRole('button',{name:'Approve reviewed terms'}).click()
    await expect(farmerAction).toContainText('Current offer · COMMITTED')
    await button('Refresh offers').click()
    await button('View receipt').click()
    await expect(dialog).toContainText('₹176.70')
    const committed=await (await farmer.request.get(api+'/offers/'+oid)).json()
    const receiptPath=api+'/agreements/'+committed.agreement_id
    const receipt=await (await farmer.request.get(receiptPath)).json()
    const buyerReceipt=await (await page.request.get(receiptPath)).json()
    expect(buyerReceipt).toEqual(receipt)
    const progress=(await (await page.request.get(api+'/buyer/goals/'+current.id)).json()).progress
    expect(progress).toMatchObject({remaining_qty_kg:45,remaining_budget_paise:990,committed_qty_kg:19,committed_paise:17670})
    expect(committed.state).toBe('COMMITTED')
    expect(receipt).toMatchObject({offer_id:oid,terms:{qty_kg:19,rate_paise_per_kg:930,total_paise:17670,terms_version:2}})
    expect(receipt.terms.terms_hash).toMatch(/^[a-f0-9]{64}$/)
    const afterApproval=(await (await request.get(marketplace)).json()).items[0].remaining_qty_kg
    expect(afterApproval).toBe(20)
    expect(JSON.stringify(receipt)).not.toMatch(/budget|goal_id|supplier_ids/)
    await dialog.getByRole('button',{name:'Close',exact:true}).click()
    for(const participant of [page,farmer]){
      await openWorkspace(participant);await participant.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'Orders',exact:true}).click()
      await expect(participant.getByRole('heading',{name:'Orders',exact:true})).toBeVisible()
      await expect(participant.getByText(/19 kg ×.*176.70/)).toBeVisible()
      const orders=await (await participant.request.get(api+'/agreements')).json()
      expect(orders.items).toHaveLength(1)
      expect(orders.items[0].id).toBe(committed.agreement_id)
    }
    const safeTerms=(r:typeof receipt)=>({agreement_id:r.id,qty_kg:r.terms.qty_kg,rate_paise_per_kg:r.terms.rate_paise_per_kg,total_paise:r.terms.total_paise,terms_hash:r.terms.terms_hash})
    const orders=await (await farmer.request.get(api+'/agreements')).json()
    await test.info().attach('commercial-observations',{contentType:'application/json',body:Buffer.from(JSON.stringify({
      plan:{advisory_only:plan.limitations.includes('NO_RESERVATION'),shortfall_kg:plan.shortage_kg,
        supplier_exclusions:plan.considered.filter((l:{reason:string})=>l.reason==='SUPPLIER_SCOPE').length},
      checkout,planTotal:plan.total_paise,stockBefore:beforeOffer,stockAfter:afterApproval,offersAfterConsent:afterConsent.items.length,offersAfterSubmit:offers.items.length,manualQty:offers.items[0].terms.qty_kg,
      buyer:safeTerms(buyerReceipt),seller:safeTerms(receipt),
      orders:orders.items.map((row:{id:string})=>({...row,state:row.id===committed.agreement_id?committed.state:null})),
      privateLeak:/budget|goal_id|supplier_ids/.test(JSON.stringify([receipt,orders]))
    }))})
    await openWorkspace(page);await nav('My History').click()
    const history=page.getByRole('region',{name:'My History'})
    await history.getByRole('button',{name:'Agreements',exact:true}).click()
    await expect(history.getByText(/Tomato · 19 kg · ₹176.70/)).toBeVisible()
    const inbox=await (await page.request.get(api+'/activity')).json()
    expect(inbox.items.some((event:{entity_id:string,safe_payload:{status:string}})=>
      event.entity_id===oid&&event.safe_payload.status==='COMMITTED')).toBe(true)
  } finally {
    await farmer.context().close()
  }
})
