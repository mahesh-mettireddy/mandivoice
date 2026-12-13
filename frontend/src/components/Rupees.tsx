import type {InputHTMLAttributes} from 'react'
import {useT} from '../i18n'

export type AmountKind='rate'|'total'
const decimal=/^([0-9]{1,11})(?:\.([0-9]{1,2}))?$/

export function parseRupees(input:string,kind:AmountKind):number|null{
 const match=decimal.exec(input)
 if(!match||match[0]!==input)return null
 const amount=Number(match[1]+(match[2]??'').padEnd(2,'0'))
 return (kind==='rate'?amount>=1&&amount<=1_000_000:amount<=1_000_000_000_000)?amount:null
}

export function paise(input:string,kind:AmountKind){
 const amount=parseRupees(input,kind)
 if(amount===null)throw new RangeError('Invalid INR amount')
 return amount
}

export function rupeeInput(value?:number|null){
 if(value==null)return ''
 const digits=String(value).padStart(3,'0')
 return digits.slice(0,-2)+'.'+digits.slice(-2)
}

export function Rupees({kind,...props}:InputHTMLAttributes<HTMLInputElement>&{kind:AmountKind}){
 const t=useT()
 const hint=kind==='rate'
  ?t('Enter ₹0.01 to ₹10,000 per kg, up to two decimal places.','₹0.01 से ₹10,000 प्रति किलो तक दो दशमलव अंकों में लिखें।','కిలోకు ₹0.01 నుండి ₹10,000 వరకు రెండు దశాంశాలతో నమోదు చేయండి.')
  :t('Enter ₹0 to ₹10,00,00,00,000, up to two decimal places.','₹0 से ₹10,00,00,00,000 तक दो दशमलव अंकों में लिखें।','₹0 నుండి ₹10,00,00,00,000 వరకు రెండు దశాంశాలతో నమోదు చేయండి.')
 return <input {...props} inputMode="decimal" type="text" title={hint}
  ref={node=>{if(node)node.setCustomValidity(node.value!==''&&parseRupees(node.value,kind)===null?hint:'')}}
  onInput={event=>{const field=event.currentTarget;field.setCustomValidity(field.value!==''&&parseRupees(field.value,kind)===null?hint:'')}}/>
}
