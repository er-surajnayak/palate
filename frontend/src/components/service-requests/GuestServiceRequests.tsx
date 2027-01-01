'use client';
import React,{useEffect,useMemo,useState} from 'react';
import {CheckCircle2,Loader2} from 'lucide-react';
import {createServiceRequest,getServiceRequest,type ServiceRequest,type ServiceRequestType} from '@/lib/service-requests';
import {ServiceRequestIcon} from './ServiceRequestIcon';
const OPTIONS:{type:ServiceRequestType;label:string;sub:string}[]=[
 {type:'call_waiter',label:'Call waiter',sub:'Someone will come to your table'},
 {type:'water',label:'Water',sub:'Request drinking water'},
 {type:'bill',label:'Bill please',sub:'Ask for the bill'},
 {type:'clean_table',label:'Clean table',sub:'Clear plates and reset table'}];
export function GuestServiceRequests({restaurantId,tableId,tableLabel,sessionId:providedSessionId}:{restaurantId:string;tableId?:string|null;tableLabel?:string|null;sessionId?:string}){
 const sessionId=useMemo(()=>{if(providedSessionId)return providedSessionId;const key=`palate:service-session:${restaurantId}`;let v=sessionStorage.getItem(key);if(!v){v=crypto.randomUUID();sessionStorage.setItem(key,v);}return v;},[providedSessionId,restaurantId]);
 const [selected,setSelected]=useState<ServiceRequestType>('water');
 const [note,setNote]=useState(''); const [sending,setSending]=useState(false);
 const [request,setRequest]=useState<ServiceRequest|null>(null); const [error,setError]=useState<string|null>(null);
 useEffect(()=>{ if(!request||request.status==='done')return; const t=setInterval(async()=>{try{setRequest(await getServiceRequest(restaurantId,request.id));}catch{}},10000); return ()=>clearInterval(t);},[restaurantId,request]);
 async function send(){setSending(true);setError(null);try{const type=note.trim()&&selected==='custom'?'custom':selected;setRequest(await createServiceRequest(restaurantId,{table_id:tableId??null,session_id:sessionId,type,note:note.trim()||null}));}catch{setError('Service requests are not available yet. Please call a team member.');}finally{setSending(false);}}
 return <section aria-label="Service requests" className="mx-auto mt-4 max-w-2xl px-4" data-testid="guest-service-requests">
  <div className="rounded-3xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-4 shadow-sm sm:p-5">
   <div className="flex items-start justify-between gap-3"><div><h2 className="font-display text-2xl font-medium text-[var(--palate-ink)]">Need something?</h2><p className="mt-1 text-sm text-[var(--palate-ink-muted)]">Tap once. We’ll let the team know.</p></div>{tableLabel&&<span className="shrink-0 rounded-full bg-[var(--palate-surface-muted)] px-3 py-1 text-xs font-bold text-[#A83F28]">{tableLabel}</span>}</div>
   <div className="mt-4 grid gap-2.5">{OPTIONS.map(o=><button key={o.type} type="button" onClick={()=>setSelected(o.type)} aria-pressed={selected===o.type} className={`flex min-h-16 items-center gap-3 rounded-2xl border p-3 text-left transition ${selected===o.type?'border-[#A83F28] bg-[#A83F28]/5':'border-[var(--palate-border)] bg-white hover:border-[#A83F28]/40'}`}><span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#EADDD0] text-[#A83F28]"><ServiceRequestIcon type={o.type}/></span><span><span className="block font-semibold text-[var(--palate-ink)]">{o.label}</span><span className="block text-sm text-[var(--palate-ink-muted)]">{o.sub}</span></span></button>)}</div>
   <label className="mt-3 block"><span className="text-sm font-semibold text-[var(--palate-ink)]">Something else?</span><input value={note} onChange={e=>{setNote(e.target.value);if(e.target.value.trim())setSelected('custom');}} placeholder="Write a short note…" className="mt-1.5 min-h-11 w-full rounded-2xl border border-[var(--palate-border)] bg-white px-3.5 text-sm outline-none focus:border-[#A83F28]"/></label>
   {error&&<p role="alert" className="mt-3 rounded-xl bg-[#A83F28]/10 px-3 py-2 text-sm text-[#A83F28]">{error}</p>}
   {request&&<div className="mt-3 flex items-start gap-2 rounded-2xl border border-[#536B50]/30 bg-[#536B50]/10 px-3.5 py-3 text-sm" role="status"><CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#536B50]"/><span><strong>Request sent</strong><span className="block text-[var(--palate-ink-muted)]">{tableLabel?`${tableLabel} · `:''}{request.status==='new'?'Waiting for team':request.status==='acknowledged'?'Team acknowledged':'Done'}</span></span></div>}
   <button type="button" disabled={sending} onClick={send} className="mt-4 flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-[#A83F28] px-5 font-semibold text-white transition hover:opacity-90 disabled:opacity-60">{sending&&<Loader2 className="h-4 w-4 animate-spin"/>}{sending?'Sending…':'Send request'}</button>
  </div></section>;
}
