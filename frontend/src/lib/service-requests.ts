import { apiFetch } from '@/lib/api-client';
export type ServiceRequestType='call_waiter'|'water'|'bill'|'clean_table'|'custom';
export type ServiceRequestStatus='new'|'acknowledged'|'done';
export interface ServiceRequest{id:string;restaurant_id?:string;table_id?:string|null;table_name?:string|null;table_number?:string|null;session_id?:string|null;type:ServiceRequestType|string;note?:string|null;status:ServiceRequestStatus|string;created_at:string;updated_at?:string}
const base=(id:string)=>`/api/v1/restaurants/${encodeURIComponent(id)}/service-requests`;
export const createServiceRequest=(id:string,body:{table_id?:string|null;session_id:string;type:ServiceRequestType;note?:string|null})=>apiFetch<ServiceRequest>(base(id),{method:'POST',skipAuth:true,body:JSON.stringify(body)});
export const getServiceRequest=(id:string,rid:string,sessionId:string)=>apiFetch<ServiceRequest>(`${base(id)}/${encodeURIComponent(rid)}?session_id=${encodeURIComponent(sessionId)}`,{skipAuth:true});
export const listServiceRequests=(id:string,status?:ServiceRequestStatus)=>apiFetch<ServiceRequest[]>(`${base(id)}${status?`?status=${status}`:''}`);
export const updateServiceRequest=(id:string,rid:string,status:'acknowledged'|'done')=>apiFetch<ServiceRequest>(`${base(id)}/${encodeURIComponent(rid)}`,{method:'PATCH',body:JSON.stringify({status})});
export const SERVICE_REQUEST_LABELS:Record<string,string>={call_waiter:'Call waiter',water:'Water',bill:'Bill please',clean_table:'Clean table',custom:'Custom note'};
