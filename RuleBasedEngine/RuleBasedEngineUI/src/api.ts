export async function api<T>(path:string,method='GET',data?:unknown,signal?:AbortSignal):Promise<T>{
 const response=await fetch('/api'+path,{method,signal,headers:{'Content-Type':'application/json'},...(data===undefined?{}:{body:JSON.stringify(data)})});
 const body=await response.json();if(!response.ok)throw new Error(body.error?.message||body.detail||'Request failed');return body as T;
}
export function socket(path:string){return new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws/${path}`)}
