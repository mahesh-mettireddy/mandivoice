export type Language='en'|'te'|'hi'
export type Place={pin:string;office_name:string;district:string;state:string}
export type Locality=Place & {id:string;source_version:string}
export type Area={locality_id:string;declared_locality?:never}|{declared_locality:Place & {confirmed:true};locality_id?:never}
export type Register=Area & {username:string;password:string;role:'BUYER'|'SELLER';display_name:string;language:Language}
export type Preferences={business_name?:string;commodities?:string[];communication_style?:string}
export type Patch=Partial<{language:Language;display_name:string;locality_id:string;declared_locality:Place&{confirmed:true};business_name:string|null;commodities:string[]|null;communication_style:string|null}>
export type Me={id:string;user_id:string;username:string;role:'BUYER'|'SELLER'|'ADMIN';display_name:string;language:Language;locality_id:string;locality:Locality;preferences:Preferences;version:number;csrf:string}
