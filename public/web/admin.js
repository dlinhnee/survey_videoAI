'use strict';
const by=id=>document.getElementById(id);let data=null;
function el(tag,txt,cls){const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e;}
function status(txt,error=false){by('status').textContent=txt;by('status').className='message'+(error?' error':'');}
function kpi(name,value){const box=el('div',undefined,'kpi');box.append(el('span',name),el('strong',String(value)));return box;}
function render(){
 const d=data,counts=Object.values(d.counts),sum=k=>counts.reduce((a,b)=>a+b[k],0),target=d.target_per_cell*6,primary=sum('primary'),q=d.rows.filter(r=>r.completed&&r.quality_flags).length;
 by('storage').textContent=(d.storage==='sqlite'?'SQLite · Demo trên máy':'TiDB Cloud · '+d.active_phase)+' | '+d.rows.length+' phiên đã đồng ý';
 by('kpis').replaceChildren(kpi('Mẫu chính theo quota',primary+'/'+target),kpi('Đã phân nhóm',sum('assigned')),kpi('Đã nộp',sum('completed')),kpi('Đã nộp · có cờ xem xét',q));
 const a=Object.entries(d.counts).filter(([k])=>k.endsWith('_A')).reduce((v,[k,c])=>v+c.primary,0),b=primary-a;
 by('split').textContent='Nhóm A: '+a+'/'+(d.target_per_cell*3)+' · Nhóm B: '+b+'/'+(d.target_per_cell*3)+' · Không đạt sàng lọc: '+d.rows.filter(r=>r.stage==='screenout').length;
 by('cells').replaceChildren();
 for(const p of ['nord','lx','netviet'])for(const g of ['A','B']){
  const c=d.counts[p+'_'+g],card=el('article',undefined,'cell group-'+g.toLowerCase());card.append(el('h3',d.brands[p]+' · '+(g==='A'?'Có nhãn AI':'Không nhãn AI')),el('strong',c.primary+'/'+d.target_per_cell),el('span',' mẫu chính'));
  const track=el('div',undefined,'track'),bar=el('div');bar.style.width=Math.min(100,c.primary/d.target_per_cell*100)+'%';track.append(bar);card.append(track,el('p','Đã nộp: '+c.completed+' · Đang giữ: '+c.reserved),el('p','Hết hạn: '+c.expired+' · Bổ sung: '+c.extra));by('cells').append(card);
 }
 by('rev').textContent='Revision hiện tại: '+d.revision+(d.frozen_revision?' · Giai đoạn đã khóa: '+d.frozen_revision:'');
 const revSel=by('revision');revSel.replaceChildren(new Option('Tất cả revision',''));for(const rev of new Set(d.rows.map(r=>r.config_revision)))revSel.append(new Option(rev.slice(0,12)+'…',rev));table();
}
function table(){
 if(!data)return;const filters={group:by('group').value,product_category:by('product').value,config_revision:by('revision').value},done=by('completed').value;
 const rows=data.rows.filter(r=>Object.entries(filters).every(([k,v])=>!v||r[k]===v)&&(!done||(done==='screenout'?r.stage==='screenout':String(r.completed)===done)));
 by('rowcount').textContent=rows.length+' / '+data.rows.length+' phiên';
 const preferred=['respondent_id','brand','group','completed','stage','quota_status','BR1','BR1_correct','MC1','MC2','quality_flags','watch_seconds','coverage'];const headers=[...preferred,...data.headers.filter(h=>!preferred.includes(h))];
 const thead=el('thead'),head=el('tr');for(const h of headers)head.append(el('th',h));thead.append(head);const tbody=el('tbody');
 for(const r of rows){const tr=el('tr');for(const h of headers){const v=r[h]??'';const td=el('td',String(v));td.title=String(v);tr.append(td);}tbody.append(tr);}
 by('table').replaceChildren(thead,tbody);
}
let loadId=0;
async function load(){const id=++loadId,p=by('phase').value;data=null;by('csv').removeAttribute('href');by('xlsx').removeAttribute('href');by('kpis').replaceChildren();by('cells').replaceChildren();by('table').replaceChildren();by('rev').textContent='';by('split').textContent='';by('rowcount').textContent='';status('Đang tải dữ liệu…');by('refresh').disabled=true;
 try{const res=await fetch('/api/admin/'+p,{cache:'no-store'});if(!res.ok)throw Error('Chưa đọc được dữ liệu. Kiểm tra cấu hình database và quyền truy cập.');const next=await res.json();if(id!==loadId)return;data=next;by('csv').href='/api/admin/'+p+'/export/csv';by('xlsx').href='/api/admin/'+p+'/export/xlsx';render();status('Cập nhật '+new Date().toLocaleTimeString('vi-VN'));}
 catch(e){if(id===loadId)status(e.message,true);}finally{if(id===loadId)by('refresh').disabled=false;}
}
by('phase').onchange=load;by('refresh').onclick=load;for(const k of ['group','product','completed','revision'])by(k).onchange=table;load();
