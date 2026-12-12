import {test,expect} from '@playwright/test'
import {paise,parseRupees,rupeeInput} from '../src/components/Rupees'

test('INR entry is exact to a paisa and preserves zero vs unknown',()=>{
 for(const [text,value] of [['25',2500],['0.25',25],['9.3',930],['0.29',29],['10000.00',1000000]] as const){
  expect(paise(text,'rate')).toBe(value)
  expect(paise(rupeeInput(value),'rate')).toBe(value)
 }
 for(const text of ['','-5','0','0.00','10000.01','1e3','2.300','2.',' 9','0xFF','+5','2,500','1\n']){
  expect(parseRupees(text,'rate')).toBeNull()
 }
 expect(parseRupees('','total')).toBeNull()
 expect(paise('0','total')).toBe(0)
 expect(paise('10000000000.00','total')).toBe(1000000000000)
 expect(parseRupees('10000000000.01','total')).toBeNull()
 expect(()=>paise('10.005','rate')).toThrow()
})
