import {expect,test} from '@playwright/test'
import {randomUUID} from 'node:crypto'

test('unconfigured Google voice leaves a working typed Wishu route', async ({page,baseURL}) => {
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
