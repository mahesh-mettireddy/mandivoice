import {useEffect, useState} from 'react'
import {Failure,request,session,translate,useAction} from './api'
import {Locale} from './i18n'
import type {Me,Language} from './auth/types'
import {SignIn} from './auth/Account'
import {ErrorBox,Loading} from './components/ui'
import Shell from './layouts/Shell'
export default function App(){
 const [me,setMe]=useState<Me|null>(),[lang,setLang]=useState<Language>('en'),[expired,setExpired]=useState(false)
 const task=useAction()
 function signedIn(profile:Me){
  session(profile.csrf);setLang(profile.language);setMe(profile);setExpired(false)
 }
 function clear(){session();setMe(null)}
 function check(){
  return task.run(async()=>{
   try { signedIn(await request<Me>('/me')) }
   catch(e){if(e instanceof Failure&&e.status===401)clear();else throw e}
  })
 }
 useEffect(()=>{
  function expire(){setExpired(true);clear()}
  function restored(e:PageTransitionEvent){if(e.persisted)location.reload()}
  window.addEventListener('expired',expire);window.addEventListener('pageshow',restored)
  void check()
  return ()=>{window.removeEventListener('expired',expire);window.removeEventListener('pageshow',restored)}
 },[])
 useEffect(()=>{document.documentElement.lang=lang},[lang])
 function logout(){void task.run(async()=>{await request('/auth/logout',{});clear()})}
 return <Locale.Provider value={translate(lang)}>
 <ErrorBox error={task.error} retry={me?logout:check}/>
 {me===undefined?(!task.error&&<Loading/>):me?<Shell key={me.id} me={me} onSession={signedIn} logout={logout}/>:<SignIn lang={lang} setLang={setLang} onSession={signedIn} expired={expired}/>}
 </Locale.Provider>
}
