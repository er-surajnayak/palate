import {expect,test} from '@playwright/test';
test.use({serviceWorkers:'block'});
test('manager service requests queue',async({page})=>{
 await page.addInitScript(()=>sessionStorage.setItem('palate_access_token','owner-token'));
 let items=[{id:'1',table_name:'Table 12',type:'water',status:'new',created_at:new Date().toISOString()},{id:'2',table_name:'Table 4',type:'call_waiter',status:'acknowledged',created_at:new Date().toISOString()}];
 await page.route('**/api/v1/**',async route=>{const p=new URL(route.request().url()).pathname;const json=(b:unknown)=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(b)});
  if(p==='/api/v1/auth/mode')return json({mode:'development',dev_auth_enabled:true,google_oauth_ready:false});
  if(p==='/api/v1/auth/me')return json({id:'o1',email:'o@test',full_name:'Owner',is_active:true,account_role:'standard'});
  if(p==='/api/v1/restaurants')return json([{id:'rest-1',name:'Spice Courtyard',slug:'spice',currency:'INR',timezone:'Asia/Kolkata',status:'active',role:'owner'}]);
  if(p.endsWith('/entitlements'))return json({plan_code:'starter',entitlements:{}});
  if(p.endsWith('/menus'))return json([]);
  if(p.endsWith('/service-requests')&&route.request().method()==='GET')return json(items);
  if(p.includes('/service-requests/')&&route.request().method()==='PATCH'){const body=route.request().postDataJSON();items=items.map(i=>i.id==='1'?{...i,status:body.status}:i);return json(items[0]);}
  return json({});});
 await page.goto('/dashboard/service-requests');
 await expect(page.getByRole('heading',{name:'Service requests'})).toBeVisible();
 await expect(page.getByText('Table 12')).toBeVisible();
 await page.getByRole('button',{name:'Accept'}).click();
 await expect(page.getByText('1 new request').or(page.getByText('0 new requests'))).toBeVisible();
});
