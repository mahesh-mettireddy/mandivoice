import {createContext,useContext} from 'react'
import { translate } from '../api'
export const Locale=createContext(translate("en"))
export const useT=()=>useContext(Locale)
