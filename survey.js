'use strict';
const content = document.querySelector('#content');
const errorBox = document.querySelector('#error');
const withdraw = document.querySelector('#withdraw');
let current = 'consent';
function error(message){errorBox.textContent=message;errorBox.hidden=false;}
function clearError(){errorBox.hidden=true;}
async function api(path, data){
  clearError();
  const options = data===undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)};
  const r=await fetch('/api/'+path,options);
  if(!r.ok) throw new Error('Không thể lưu dữ liệu. Vui lòng thử lại.');
  return r.json();
}
function stage(step){
  current=step;
  const stages={consent:['Giới thiệu',1,25],video:['Xem quảng cáo',2,50],questions:['Trả lời câu hỏi',3,75],done:['Hoàn thành',4,100]};
  const [name,n,percent]=stages[step];
  document.querySelector('#stage').textContent=name;
  document.querySelector('#step-number').textContent=n+' / 4';
  document.querySelector('#progress').style.width=percent+'%';
  document.querySelector('.track').setAttribute('aria-valuenow',percent);
  withdraw.hidden=step==='consent';
}
function render(s){
  clearError();stage(s.step);
  // V1.6: configuration text; use textContent, never insert user-configured HTML.
  document.title=s.title;
  document.querySelector('header small').textContent=s.title;
  if(s.step==='consent'){
    content.innerHTML=`<h1>Chào mừng bạn!</h1><p>Khảo sát này tìm hiểu cảm nhận của người xem đối với quảng cáo video.</p><div class="notice"><strong>Bản thử nghiệm giao diện</strong><p>Video và câu hỏi hiện tại chỉ dùng để kiểm thử, chưa phải tài liệu khảo sát chính thức.</p></div><h2>Thông tin tham gia</h2><p>Bạn sẽ xem một video ngắn và trả lời một số câu hỏi. Hệ thống lưu câu trả lời, thông tin nhân khẩu học tùy chọn, thời điểm và tiến trình phát video; không yêu cầu tên hay email. Bạn có thể rút khỏi nghiên cứu và xóa phiên hiện tại.</p><label class="consent"><input type="checkbox" id="agree"><span>Tôi đã đọc thông tin trên, đủ 18 tuổi và tự nguyện đồng ý tham gia.</span></label><button id="start" class="primary" disabled>Bắt đầu khảo sát</button>`;
    content.querySelector('h1 + p').textContent=s.introduction;
    if(!s.demo)content.querySelector('.notice').remove();
    const agree=document.querySelector('#agree'),button=document.querySelector('#start');
    agree.onchange=()=>button.disabled=!agree.checked;
    button.onclick=async()=>{button.disabled=true;try{render(await api('start',{agreed:true}));}catch(e){error(e.message);button.disabled=!agree.checked;}};
  }else if(s.step==='video'){
    content.innerHTML=`<h1>Xem video quảng cáo</h1><p>Vui lòng bấm phát và xem hết video trước khi tiếp tục. Hãy bật âm thanh nếu video có tiếng.</p><div class="player"><video id="video" controls playsinline preload="metadata" disablepictureinpicture controlslist="nodownload noremoteplayback nofullscreen"><source type="video/mp4">Trình duyệt không hỗ trợ video.</video>${s.disclosure?'<span class="disclosure"></span>':''}</div><p id="watch-status" class="watch-status">Chưa hoàn thành video.</p><button id="next" class="primary" disabled>Tiếp tục khảo sát</button>`;
    const v=document.querySelector('#video'),next=document.querySelector('#next'),status=document.querySelector('#watch-status');
    v.querySelector('source').src=s.video_url;v.load();
    if(s.disclosure)content.querySelector('.disclosure').textContent=s.ai_label;
    // Use the browser's union of played time ranges, not just currentTime.
    // This is client-reported telemetry, not proof of actual attention.
    let completed=false,watched=0,coverage=0;
    const measure=()=>{
      if(!Number.isFinite(v.duration)||v.duration<=0)return;
      watched=0;for(let i=0;i<v.played.length;i++)watched+=v.played.end(i)-v.played.start(i);
      coverage=Math.min(1,watched/v.duration);
      status.textContent='Đã phát: '+Math.floor(coverage*100)+'%';
      if(completed&&coverage>=0.95){next.disabled=false;status.textContent='Đã hoàn thành video. Bạn có thể tiếp tục.';}
      else if(v.ended){status.textContent='Vui lòng phát lại các đoạn chưa xem để tiếp tục.';}
    };
    v.addEventListener('timeupdate',measure);v.addEventListener('ended',()=>{completed=true;measure();});
    v.addEventListener('error',()=>error('Không tải được video. Vui lòng kiểm tra kết nối hoặc tải lại trang.'));
    next.onclick=async()=>{next.disabled=true;try{render(await api('video-complete',{watched_seconds:watched,coverage,ended:true}));}catch(e){error(e.message);next.disabled=false;}};
  }else if(s.step==='questions'){
    content.innerHTML='<h1>Cảm nhận của bạn</h1><p>Hãy đánh giá mức độ đồng ý với mỗi phát biểu dựa trên quảng cáo vừa xem.</p><form id="answers"></form>';
    const form=document.querySelector('#answers');
    for(const q of s.questions){
      const field=document.createElement('fieldset'),legend=document.createElement('legend');
      legend.textContent=q.text;field.append(legend);
      const scale=document.createElement('div');scale.className='scale';
      for(let n=1;n<=7;n++){const label=document.createElement('label');const input=document.createElement('input');input.type='radio';input.name=q.id;input.value=n;input.required=true;input.setAttribute('aria-label',String(n));const span=document.createElement('span');span.textContent=n;label.append(input,span);scale.append(label);}
      field.append(scale);const anchors=document.createElement('div');anchors.className='anchors';anchors.innerHTML='<span>Hoàn toàn không đồng ý</span><span>Hoàn toàn đồng ý</span>';field.append(anchors);form.append(field);
    }
    form.insertAdjacentHTML('beforeend','<fieldset><legend>Bạn có nhìn thấy thông báo rằng quảng cáo được tạo bằng AI không?</legend><label class="choice"><input type="radio" name="manipulation" value="yes" required>Có</label><label class="choice"><input type="radio" name="manipulation" value="no" required>Không</label><label class="choice"><input type="radio" name="manipulation" value="unsure" required>Không chắc</label></fieldset><button class="primary" type="submit">Gửi câu trả lời</button>');
    // V1.3: demographic questions
    const heading=document.createElement('h2');heading.textContent='Thông tin chung';
    const hint=document.createElement('p');hint.className='muted';hint.textContent='Bạn có thể chọn “Không muốn trả lời” ở bất kỳ câu hỏi nào.';
    const submitButton=form.querySelector('button[type="submit"]');
    form.insertBefore(heading,submitButton);form.insertBefore(hint,submitButton);
    for(const q of s.demographics){
      const field=document.createElement('fieldset'),legend=document.createElement('legend');
      legend.textContent=q.text;field.append(legend);
      const select=document.createElement('select');select.className='demographic-select';select.name='demo_'+q.id;select.required=true;select.setAttribute('aria-label',q.text);
      const placeholder=new Option('Chọn câu trả lời','',true,true);placeholder.disabled=true;select.append(placeholder);
      for(const o of q.options)select.append(new Option(o.label,o.value));
      field.append(select);form.insertBefore(field,submitButton);
    }
    // V1.4: answer progress and validation
    // Count answered fields only; keep original question order and submission contract.
    const fields=Array.from(form.querySelectorAll('fieldset'));
    const first=fields[0];
    const meter=document.createElement('div');meter.className='answer-progress';
    meter.innerHTML='<div class="answer-progress-label"><span>Tiến độ trả lời</span><span class="answer-count" aria-live="polite"></span></div><div class="answer-track" role="progressbar" aria-label="Câu hỏi đã trả lời" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><div class="answer-fill"></div></div>';
    form.insertBefore(meter,first);
    const section=document.createElement('h2');section.className='form-section';section.textContent='Phần 1 · Cảm nhận về quảng cáo';form.insertBefore(section,first);
    const manipulation=form.querySelector('input[name="manipulation"]');
    if(manipulation){const h=document.createElement('h2');h.className='form-section';h.textContent='Phần 2 · Thông tin về video';form.insertBefore(h,manipulation.closest('fieldset'));}
    if(heading){heading.textContent='Phần 3 · Thông tin chung';heading.classList.add('form-section');}
    const alertBox=document.createElement('p');alertBox.className='form-alert';alertBox.setAttribute('role','alert');alertBox.hidden=true;
    form.insertBefore(alertBox,submitButton);
    const answered=field=>Array.from(field.querySelectorAll('input:checked,select')).some(el=>Boolean(el.value));
    function updateProgress(){
      const count=fields.filter(answered).length;
      const percent=fields.length?Math.round(100*count/fields.length):0;
      meter.querySelector('.answer-count').textContent=count+' / '+fields.length+' câu';
      meter.querySelector('.answer-fill').style.width=percent+'%';
      meter.querySelector('.answer-track').setAttribute('aria-valuenow',percent);
      fields.forEach(field=>{if(answered(field))field.classList.remove('field-missing');});
      if(!alertBox.hidden){const remaining=fields.length-count;alertBox.hidden=remaining===0;alertBox.textContent='Vui lòng trả lời '+remaining+' câu còn thiếu trước khi gửi khảo sát.';}
    }
    form.addEventListener('change',updateProgress);
    // Native required validation still blocks incomplete submissions.
    form.addEventListener('invalid',()=>{fields.forEach(field=>field.classList.toggle('field-missing',!answered(field)));alertBox.hidden=false;updateProgress();},true);
    updateProgress();
    form.onsubmit=async e=>{e.preventDefault();const b=form.querySelector('button');b.disabled=true;const data=new FormData(form),answers={};for(const q of s.questions)answers[q.id]=Number(data.get(q.id));const demographics={};for(const q of s.demographics)demographics[q.id]=data.get('demo_'+q.id);try{render(await api('submit',{answers,manipulation:data.get('manipulation'),demographics}));}catch(e){error(e.message);b.disabled=false;}};
  }else if(s.step==='done'){
    content.innerHTML='<div class="success" aria-hidden="true">✓</div><h1>Cảm ơn bạn đã tham gia!</h1><p>Câu trả lời đã được lưu thành công.</p><div class="notice"><strong>Giải thích sau khảo sát</strong><p>Thiết kế thử nghiệm phân người tham gia ngẫu nhiên vào hai điều kiện: cùng một video có hoặc không có nhãn công khai AI. Bản hiện tại sử dụng video minh họa để kiểm thử hệ thống.</p></div><p class="muted">Bạn có thể đóng trang này hoặc sử dụng nút rút khỏi nghiên cứu phía dưới để xóa phiên hiện tại.</p>';
    content.querySelector('.notice p').textContent=s.debriefing+(s.demo?' Bản hiện tại chỉ dùng để kiểm thử hệ thống.':'');
  }
  window.scrollTo({top:0,behavior:'instant'});
}
withdraw.onclick=async()=>{if(!confirm('Bạn muốn xóa toàn bộ dữ liệu của phiên khảo sát này?'))return;try{render(await api('withdraw',{}));}catch(e){error(e.message);}};
api('state').then(render).catch(e=>error(e.message));
