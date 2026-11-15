export interface Risk {mode:'amount'|'percent';target:number;stop:number}
export interface Fees {brokerage:number;exchange:number;sebi:number;gst:number;stamp:number;stt:number;total:number}
export interface Trade {signal_time:string;entry_time:string;exit_time:string;side:'CALL'|'PUT';strike:number;expiry:string;entry:number;exit:number;target_price:number;stop_price:number;target_amount:number;stop_amount:number;reason:string;ambiguous:boolean;gross:number;fees:number;net:number;balance:number;charges:{buy:Fees;sell:Fees}}
export interface Month {month:string;trades:number;tp:number;sl:number;time_exits:number;ambiguous:number;gross:number;fees:number;net:number;opening:number|null;closing:number|null;incomplete:boolean}
export interface Scenario {ambiguity:string;status:string;ending_balance:number|null;trades:Trade[];skipped:{timestamp:string;reason:string}[];halted:null|{reason:string;signal:{timestamp:string}};monthly:Month[]}
export interface PremiumResult {range:{from_date:string;to_date:string};signals:number;lot_size:number;target:number;stop:number;settings:Risk;initial_capital:number;scenarios:Scenario[];assumptions:string[];sources:string[]}
export interface PremiumState {state:'idle'|'loading'|'complete'|'error';result?:PremiumResult;message?:string;processed?:number;total?:number}
export const defaultRisk:Risk={mode:'amount',target:10,stop:5};
export const validRisk=(r:Risk)=>Number.isFinite(r.target)&&Number.isFinite(r.stop)&&r.target>0&&r.stop>0&&(r.mode!=='percent'||r.stop<100);
export const money=(n:number|null|undefined)=>n==null?'Unavailable':new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:2}).format(n);
