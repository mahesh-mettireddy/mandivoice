import {expect,test,type Page} from '@playwright/test'
import {randomUUID} from 'node:crypto'
async function openWorkspace(p:Page){const b=p.getByRole('button',{name:'My Workspace'}),n=p.getByRole('navigation',{name:'Workspace'}).first();await expect(b.or(n).first()).toBeVisible();if(await b.isVisible())await b.click()}
const wishu=(p:Page)=>p.getByRole('region',{name:'Wishu'}).or(p.getByRole('dialog',{name:'Wishu'}))

test('register, publish produce, extend and close through review',async({page})=>{
 await page.setViewportSize({width:390,height:844})
 await page.goto('/')
 await page.getByRole('button',{name:'Register',exact:true}).click()
 await page.getByRole('radio',{name:'Farmer'}).check()
 await page.getByLabel('Display name').fill('Browser fixture')
 await page.getByLabel('Username').fill('pw_'+randomUUID().replaceAll('-',''))
 await page.getByLabel('Password',{exact:true}).fill(randomUUID())
 await page.getByLabel('PIN code').fill('999999')
 await page.getByRole('button',{name:'Find',exact:true}).click()
 await page.getByLabel('Village or post office').fill('Fictional browser ward')
 await page.getByLabel('District',{exact:true}).fill('Example district')
 await page.getByLabel('State',{exact:true}).fill('Synthetic')
 await page.locator('input[type=checkbox]').check()
 await page.getByRole('button',{name:'Create account',exact:true}).click()
 await expect(page.getByRole('heading',{name:/Namaste, Browser fixture/})).toBeVisible()
 await openWorkspace(page);await page.getByRole('navigation').getByRole('button',{name:'Produce',exact:true}).click()
 await page.getByRole('button',{name:'Add produce',exact:true}).click()
 await page.getByLabel('Find a crop').fill('Tomato')
 await expect(page.getByRole('option',{name:'Tomato',exact:true})).toBeAttached()
 await page.getByRole('combobox',{name:'Crop',exact:true}).selectOption({label:'Tomato'})
 await page.getByLabel('Quantity in whole kg').fill('37')
 await page.getByLabel('Asking price (₹/kg)').fill('26.40')
 const ready=new Date(Date.now()+86400000).toISOString().slice(0,10)
 const until=new Date(Date.now()+3*86400000).toISOString().slice(0,10)
 await page.getByLabel('Ready date in India').fill(ready)
 await page.getByLabel('Available through date in India').fill(until)
 await page.getByRole('button',{name:'Save private draft'}).click()
 await page.getByRole('button',{name:'Review publication'}).click()
 const dialog=page.getByRole('dialog').last()
 await expect(dialog.getByText('37 kg',{exact:true})).toBeVisible()
 await dialog.getByRole('button',{name:'Approve reviewed terms'}).click()
 await expect(page.getByTestId('action-outcome')).toHaveText('PUBLISHED')
 await page.reload()
 await openWorkspace(page);await page.getByRole('navigation').getByRole('button',{name:'Produce',exact:true}).click()
 await expect(page.getByText(/37 kg available/)).toBeVisible()
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
 const me=await (await page.request.get('/api/v1/me')).json()
 const publicPath='/api/v1/marketplace/listings?seller_id='+me.user_id
 const published=(await (await page.request.get(publicPath)).json()).items[0]
 expect(published.remaining_qty_kg).toBe(37)
 expect(published.ask_rate_paise_per_kg).toBe(2640)
 await page.getByRole('button',{name:'Extend availability'}).click()
 await page.getByLabel('Extend through').fill(new Date(Date.now()+5*86400000).toISOString().slice(0,10))
 await page.getByRole('button',{name:'Review extension'}).click()
 await expect(dialog).toBeVisible()
 expect((await (await page.request.get(publicPath)).json()).items[0].version).toBe(published.version)
 await dialog.getByRole('button',{name:'Approve reviewed terms'}).click()
 await expect(page.getByTestId('action-outcome')).toHaveText('RENEWED')
 const renewed=(await (await page.request.get(publicPath)).json()).items[0]
 expect(renewed.id).toBe(published.id)
 expect(renewed.remaining_qty_kg).toBe(37)
 expect(renewed.ask_rate_paise_per_kg).toBe(2640)
 expect(renewed.version).toBe(published.version+1)

 await page.getByRole('button',{name:'Review closing listing'}).click()
 await expect(dialog).toBeVisible()
 expect((await (await page.request.get(publicPath)).json()).items).toHaveLength(1)
 await dialog.getByRole('button',{name:'Approve reviewed terms'}).click()
 await expect(page.getByTestId('action-outcome')).toHaveText('CLOSED')
 expect((await (await page.request.get(publicPath)).json()).items).toHaveLength(0)
 await openWorkspace(page);await page.getByRole('navigation').getByRole('button',{name:'Profile',exact:true}).click()
 await page.getByRole('button',{name:'Sign out',exact:true}).click()
 await expect(page.getByRole('heading',{name:'Welcome back'})).toBeVisible()
})

test('separate buyer and farmer sessions and switch accounts without private state', async ({ browser, baseURL }) => {
 const sellerContext = await browser.newContext({ baseURL })
 const buyerContext = await browser.newContext({ baseURL })
 const seller = await sellerContext.newPage()
 const buyer = await buyerContext.newPage()

 const password = randomUUID()
 async function account(context: typeof sellerContext, name: string, role: 'SELLER' | 'BUYER') {
  const username = 'id_' + randomUUID().replaceAll('-', '')
  const response = await context.request.post('/api/v1/auth/register', {
   headers: { Origin: new URL(baseURL!).origin },
   data: { username, password, display_name: name, role, language: 'en',
    declared_locality: { pin: '999999', office_name: 'Fictional Office', district: 'Example District',
     state: 'Synthetic', confirmed: true } }
  })
  expect(response.status()).toBe(200)
  return username
 }

 try {
  await account(sellerContext, 'Seller isolation fixture', 'SELLER')
  const buyerUsername = await account(buyerContext, 'Buyer isolation fixture', 'BUYER')
  await Promise.all([seller.goto('/'), buyer.goto('/')])
  await expect(seller.getByRole('heading', { name: /Namaste, Seller isolation fixture/ })).toBeVisible()
  await expect(buyer.getByRole('heading', { name: /Namaste, Buyer isolation fixture/ })).toBeVisible()
  expect((await buyer.request.get('/api/v1/admin/stats')).status()).toBe(403)
  expect((await buyer.request.get('/api/v1/seller/drafts')).status()).toBe(403)

  await openWorkspace(seller);await seller.getByRole('navigation', { name: 'Account' }).getByRole('button', { name: 'Profile', exact: true }).click()
  await seller.getByRole('button', { name: 'Sign out', exact: true }).click()
  await expect(seller.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  expect((await seller.request.get('/api/v1/me')).status()).toBe(401)
  await seller.getByLabel('Username').fill(buyerUsername)
  await seller.getByLabel('Password', { exact: true }).fill(password)
  await seller.locator('form').getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(seller.getByRole('heading', { name: /Namaste, Buyer isolation fixture/ })).toBeVisible()
  await expect(seller.getByText('Seller isolation fixture', { exact: true })).toHaveCount(0)
  await expect(seller.getByRole('navigation', { name: 'Workspace' }).getByRole('button', { name: 'Produce', exact: true })).toHaveCount(0)
  await expect(buyer.getByRole('heading', { name: /Namaste, Buyer isolation fixture/ })).toBeVisible()
 } finally {
  await sellerContext.close()
  await buyerContext.close()
 }
})
