import {test,expect,type Page} from '@playwright/test'
import {randomUUID} from 'node:crypto'

async function buyer(page:Page,baseURL:string){
 const response=await page.request.post('/api/v1/auth/register',{headers:{Origin:new URL(baseURL).origin},
  data:{username:'buyer_'+randomUUID().replaceAll('-',''),password:randomUUID(),display_name:'Synthetic buyer',
  role:'BUYER',language:'en',declared_locality:{pin:'999999',state:'Example',district:'Synthetic',office_name:'Test village',confirmed:true}}})
 expect(response.status()).toBe(200)
 await page.goto('/')
}
const day=(n:number)=>new Date(Date.now()+86400000*n).toISOString().slice(0,10)

test('public demand needs separate reviewed decisions for publication and closure',async({page,baseURL})=>{
 await buyer(page,baseURL!)
 await page.getByRole('navigation',{name:'Workspace'}).getByRole('button',{name:'Public demand'}).click()
 const main=page.getByRole('main')
 await main.getByText('Prepare a public request').click()
 const form=main.locator('form')
 await form.getByLabel('Find a crop').fill('Tomato')
 await form.getByRole('combobox',{name:'Crop',exact:true}).selectOption({label:'Tomato'})
 await form.getByLabel('Quantity in kg').fill('63')
 await form.locator('[name=scope]').selectOption('ONLY')
 await form.locator('[name=pickup]').selectOption('BUYER_PICKUP')
 await form.locator('[name=date]').fill(day(3))
 await form.locator('[name=expires]').fill(day(2))
 await form.getByRole('button',{name:'Review public request'}).click()
 const publish=page.getByRole('dialog',{name:'publish demand'})
 await expect(publish).toContainText('63 kg')
 await expect(publish).not.toContainText(/budget|supplier/i)
 expect((await (await page.request.get('/api/v1/buyer/demands')).json()).items).toHaveLength(0)
 await publish.getByRole('button',{name:'Approve reviewed terms'}).click()
 const row=main.getByRole('article').filter({hasText:'63 kg'})
 await expect(row).toContainText('Published')
 await row.getByRole('button',{name:'Review closing request'}).click()
 await page.getByRole('dialog',{name:'close demand'}).getByRole('button',{name:'Approve reviewed terms'}).click()
 await expect(row).toContainText('Closed')
 await expect(row.getByRole('button')).toHaveCount(0)
})
