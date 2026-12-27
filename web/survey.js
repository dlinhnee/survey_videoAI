'use strict';
const page=document.querySelector('#page'),progress=document.querySelector('#progress'),demo=document.querySelector('#demo'),withdraw=document.querySelector('#withdraw');
let state=null,pending=false,timer=null;
function el(tag,txt,cls){const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e;}
function appendLines(container,lines){for(const x of lines||[])container.append(el('p',x));}
async function api(path,body){
 const opts=body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json','X-Survey-Request':'1'},body:JSON.stringify(body),cache:'no-store'};
 const controller=new AbortController();opts.signal=controller.signal;const timeout=setTimeout(()=>controller.abort(),25000);
 try{const res=await fetch(path,opts);let data;try{data=await res.json()}catch{throw Error('Máy chủ chưa phản hồi. Vui lòng thử lại.')}
 if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Chưa xác nhận được dữ liệu. Vui lòng thử lại.');
 return data;}catch(err){if(err.name==='AbortError'||err instanceof TypeError)throw Error('Kết nối gián đoạn. Vui lòng thử lại; nếu dữ liệu đã lưu, hệ thống sẽ tiếp tục đúng bước.');throw err;}finally{clearTimeout(timeout);}
}
function field(q,form){
 const f=el('fieldset');const semantic=q.type==='scale'&&q.left&&q.right&&q.id.startsWith('BA');
 const legend=el('legend',q.text);if(semantic)legend.className='sr-only';f.append(legend);
 if(q.left&&q.right){const ends=el('div',undefined,'ends');ends.append(el('span',q.left),el('span',q.right));f.append(ends);}
 if(q.type==='text'){
  const inp=el('input');inp.type='text';inp.name=q.id;inp.placeholder=q.placeholder||'';inp.maxLength=q.max_length||100;inp.required=true;inp.autocomplete='off';inp.setAttribute('aria-label',q.text);
  f.append(inp);if(q.help)f.append(el('span',q.help,'help'));form.append(f);return;
 }
 const scale=q.type==='scale',wrap=el('div',undefined,scale?'scale'+(q.max===10?' ten':''):'choices');
 if(scale)wrap.style.setProperty('--n',q.max-q.min+1);
 const options=scale?Array.from({length:q.max-q.min+1},(_,i)=>({value:i+q.min,label:i+q.min})):q.options;
 let otherInput=null,otherWrap=null;
 if(q.other_id){otherWrap=el('label',undefined,'other');otherWrap.hidden=true;otherWrap.append(el('span','Vui lòng ghi rõ (không nhập thông tin định danh):','help'));otherInput=el('input');otherInput.type='text';otherInput.name=q.other_id;otherInput.maxLength=100;otherInput.disabled=true;otherWrap.append(otherInput);}
 for(const o of options){
  const label=el('label',undefined,scale?'':'choice'),input=el('input');input.type='radio';input.name=q.id;input.value=String(o.value);input.required=true;input.setAttribute('aria-label',q.text+': '+o.label);
  label.append(input,el('span',String(o.label)));wrap.append(label);
  if(otherInput)input.addEventListener('change',()=>{const show=input.value==='other';otherWrap.hidden=!show;otherInput.disabled=!show;otherInput.required=show;});
 }
 f.append(wrap);if(otherWrap)f.append(otherWrap);form.append(f);
}
function message(e,txt,error=false){e.textContent=txt;e.className='message'+(error?' error':'');}
async function submit(stage,data,button,msg,form){
 if(pending)return;pending=true;const label=button.textContent;
 button.disabled=true;button.replaceChildren(el('span',undefined,'spinner'),document.createTextNode(stage==='h'?' Đang nộp khảo sát…':' Đang lưu và chuyển bước…'));
 if(form)form.querySelectorAll('fieldset').forEach(f=>f.disabled=true);
 message(msg,stage==='h'?'Vui lòng chờ xác nhận đã lưu trước khi đóng trang.':'Đang xử lý, bạn không cần bấm lại.');
 timer=setTimeout(()=>message(msg,'Kết nối đang chậm. Vui lòng không đóng trang; hệ thống vẫn đang xử lý.'),5000);
 try{const next=await api('/api/step',{stage,data});render(next);}
 catch(err){message(msg,err.message||'Lỗi kết nối. Vui lòng thử lại.',true);button.disabled=false;button.textContent=label;if(form)form.querySelectorAll('fieldset').forEach(f=>f.disabled=false);}
 finally{clearTimeout(timer);pending=false;}
}
function formView(s){
 const form=el('form',undefined,'form');for(const q of s.questions)field(q,form);
 const b=el('button',s.stage==='h'?'Nộp khảo sát':'Tiếp tục','primary');b.type='submit';const msg=el('p','','message');msg.setAttribute('role','status');form.append(b,msg);
 form.addEventListener('submit',e=>{e.preventDefault();if(!form.reportValidity())return;const data=Object.fromEntries(new FormData(form));submit(s.stage,data,b,msg,form);});
 page.append(form);
}
function playerView(s){
 const v=el('video');v.controls=true;v.playsInline=true;v.preload='metadata';v.disablePictureInPicture=true;v.setAttribute('controlslist','nodownload noremoteplayback nofullscreen noplaybackrate');v.src=s.video_url;
 const status=el('p','Vui lòng bật âm thanh và xem hết video.','video-status');status.setAttribute('role','status');
 const next=el('button','Tiếp tục','primary');next.hidden=true;next.disabled=true;const msg=el('p','','message');msg.setAttribute('role','status');
 let ended=false,watched=0,coverage=0;
 function measure(){if(!Number.isFinite(v.duration)||v.duration<=0)return;watched=0;for(let i=0;i<v.played.length;i++)watched+=v.played.end(i)-v.played.start(i);coverage=Math.min(1,watched/v.duration);if(pending)return;const ok=ended&&coverage>=.95;next.hidden=!ok;next.disabled=!ok;status.textContent=ok?'Đã xem xong video. Bạn có thể tiếp tục.':'Đã phát: '+Math.floor(coverage*100)+'%';}
 v.addEventListener('timeupdate',measure);v.addEventListener('ended',()=>{ended=true;measure()});v.addEventListener('play',()=>{if(v.currentTime<.1)ended=false;measure()});v.addEventListener('ratechange',()=>{if(v.playbackRate!==1)v.playbackRate=1;});v.addEventListener('error',()=>{status.textContent='Không tải được video. Vui lòng tải lại trang để thử lại.';});
 next.addEventListener('click',()=>{if(!next.disabled)submit('video',{watched,coverage,duration:v.duration,ended},next,msg);});
 page.append(v,status,next,msg);
}
function render(s){
 state=s;pending=false;page.replaceChildren();page.className='card'+(s.stage==='consent'?' intro':'');
 demo.hidden=s.phase!=='demo';progress.hidden=!s.progress;withdraw.hidden=!s.can_withdraw;
 if(s.progress){const [n,name]=s.progress;document.querySelector('#step-name').textContent=name;document.querySelector('#step-count').textContent=n+'/9';document.querySelector('#bar').style.width=(n/9*100)+'%';}
 if(s.stage==='consent'){page.append(el('h1',s.title));appendLines(page,s.introduction);if(s.research_contact)page.append(el('p','Liên hệ: '+s.research_contact,'help'));formView(s);}
 else if(s.stage==='video'){page.append(el('h1',s.title),el('p',s.instructions,'instruction'));playerView(s);}
 else if(s.stage==='done'){page.append(el('div','✓','done-mark'),el('h1','Đã nộp khảo sát thành công'));appendLines(page,s.debriefing);if(s.gift_url&&/^https:\/\//.test(s.gift_url)){const a=el('a','Tài liệu cảm ơn');a.href=s.gift_url;a.rel='noopener';page.append(a);}if(s.research_contact)page.append(el('p','Liên hệ: '+s.research_contact,'help'));}
 else if(s.message){page.append(el('h1',s.stage==='withdrawn'?'Đã xóa dữ liệu':'Cảm ơn bạn'),el('p',s.message));}
 else {page.append(el('h1',s.title));if(s.instructions)page.append(el('p',s.instructions,'instruction'));if(s.scale_note)page.append(el('div',s.scale_note,'note'));formView(s);}
 window.scrollTo({top:0,behavior:'instant'});
}
async function start(){try{render(await api('/api/state'));}catch(err){page.replaceChildren(el('h1','Chưa mở được khảo sát'),el('p',err.message));const b=el('button','Thử lại','primary');b.onclick=start;page.append(b);}}
document.querySelector('#withdraw-btn').onclick=async()=>{if(pending||!confirm('Bạn chắc chắn muốn xóa toàn bộ dữ liệu của phiên này?'))return;pending=true;const b=document.querySelector('#withdraw-btn');b.disabled=true;try{render(await api('/api/withdraw',{confirm:true}));}catch(e){alert(e.message);}finally{b.disabled=false;pending=false;}};
window.addEventListener('pageshow',e=>{if(e.persisted)start();});
window.addEventListener('beforeunload',e=>{if(pending){e.preventDefault();e.returnValue='';}});
start();
