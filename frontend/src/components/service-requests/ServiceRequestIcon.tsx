import {Droplets,Hand,ReceiptText,Sparkles,MessageSquare} from 'lucide-react';
export function ServiceRequestIcon({type,className='h-5 w-5'}:{type:string;className?:string}){
 const Icon=type==='call_waiter'?Hand:type==='water'?Droplets:type==='bill'?ReceiptText:type==='clean_table'?Sparkles:MessageSquare;
 return <Icon className={className} aria-hidden/>;
}
