"""V3.0.4: browser-first form feedback; committed session snapshots, never optimistic success."""
import re
from datetime import datetime, timezone
from time import monotonic
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from config import ROOT, load_config, PRE_QUESTIONS, DEMO_QUESTIONS, file_hash
import session_manager as sm

st.set_page_config(page_title='Khảo sát trải nghiệm quảng cáo',page_icon='📋',layout='centered',initial_sidebar_state='collapsed')
identity=components.declare_component('survey_browser_identity',path=str(ROOT/'session_component'))
player=components.declare_component('survey_video_player',path=str(ROOT/'video_component'))
form_ui=components.declare_component('survey_fast_form',path=str(ROOT/'form_component'))

def log_error(exc):
    print('[V3 DB ERROR]',type(exc).__name__,'errno=',getattr(exc,'errno',None),'sqlstate=',getattr(exc,'sqlstate',None),flush=True)

try:
    phase=str(st.secrets.get('survey_phase','demo')).strip().lower()
    # Hash and validate the instrument once per browser session, not every rerun.
    config_key='v304_config_'+phase
    if config_key not in st.session_state:st.session_state[config_key]=load_config(phase)
    revision,current_cfg=st.session_state[config_key]
except Exception as exc:
    log_error(exc);st.error('Ứng dụng chưa được cấu hình đúng. Vui lòng liên hệ nhóm nghiên cứu.');st.stop()

st.caption('NGHIÊN CỨU TRẢI NGHIỆM QUẢNG CÁO')
if phase=='demo':st.info('Bản DEMO — dữ liệu chỉ dùng kiểm thử. Không nhập tên thật.')
identity_value=identity(scope='videoai-v3-'+phase,key='browser-'+phase,default=None)
if identity_value is None:
    st.caption('Đang khôi phục phiên khảo sát…');st.stop()
if not isinstance(identity_value,dict) or identity_value.get('error') or not identity_value.get('token'):
    st.error('Trình duyệt không cho lưu phiên. Vui lòng mở link trực tiếp trong Chrome/Safari và cho phép lưu dữ liệu trang.');st.stop()
token=identity_value['token']
try: scope=phase+'_'+sm.token_hash(token)
except sm.SurveyError as exc:st.error(str(exc));st.stop()
snapshot_key='v304_snapshot_'+scope
ack_key='v304_ack_'+scope
seen_key='v304_seen_'+scope
# Browser refresh opens a fresh Streamlit session and reads TiDB again.
# Cached data is for rendering only. All mutations re-read authoritative DB rows under the original phase lock.
if snapshot_key not in st.session_state:
    try:st.session_state[snapshot_key]=sm.get_session(phase,token)
    except Exception as exc:
        log_error(exc);st.error('Không kết nối được dữ liệu khảo sát. Vui lòng tải lại trang.');st.stop()
p,saved=st.session_state[snapshot_key]
cfg=saved or current_cfg
st.title(cfg['title'])
if st.session_state.get('withdrawn_'+phase):
    st.success('Phiên khảo sát đã được xóa. Cảm ơn bạn.');st.stop()

def do_event(event,stage,action):
    if not isinstance(event,dict):return
    nonce=event.get('nonce')
    if stage=='video':
        if type(nonce)!=int or not 0<=nonce<2**32:return
    elif event.get('stage')!=stage or not isinstance(nonce,str) or not re.fullmatch('[0-9a-f]{32}',nonce):return
    seen=st.session_state.setdefault(seen_key,{})
    if seen.get(stage)==nonce:return
    seen[stage]=nonce
    start=monotonic()
    try:
        # Service returns only after context manager COMMIT succeeds.
        result=action(event)
        st.session_state[snapshot_key]=result
        st.session_state.pop(ack_key,None)
        print('[V3 ACTION] stage=%s ok=True ms=%d'%(stage,(monotonic()-start)*1000),flush=True)
    except sm.SurveyError as exc:
        st.session_state[ack_key]={'stage':stage,'nonce':nonce,'error':str(exc)}
        # Reconcile possible changes from another browser tab on next run.
        st.session_state.pop(snapshot_key,None)
        print('[V3 ACTION] stage=%s ok=False ms=%d'%(stage,(monotonic()-start)*1000),flush=True)
    except Exception as exc:
        log_error(exc);st.session_state.pop(snapshot_key,None)
        st.session_state[ack_key]={'stage':stage,'nonce':nonce,'error':'Chưa xác nhận được dữ liệu đã lưu. Vui lòng thử lại; nếu lỗi tiếp diễn, liên hệ nhóm nghiên cứu.'}
        print('[V3 ACTION] stage=%s ok=False ms=%d'%(stage,(monotonic()-start)*1000),flush=True)
    st.rerun()

def data(event):
    value=event.get('data')
    if not isinstance(value,dict):raise sm.SurveyError('Dữ liệu không hợp lệ.')
    return value

def consent_action(e):
    if data(e).get('choice')!='yes':raise sm.SurveyError('Bạn cần tự nguyện đồng ý tham gia.')
    return sm.consent(phase,token,revision,current_cfg,return_state=True)

def profile_action(e):
    profile=dict(data(e));year=profile.get('birth_year')
    try:profile['birth_year']=int(year) if year not in (None,'') else None
    except (ValueError,TypeError):raise sm.SurveyError('Năm sinh không hợp lệ.')
    return sm.assign(phase,token,profile,return_state=True)

def outcome_action(e):
    d=data(e)
    keys=[q['id'] for q in cfg['questions']]
    if any(not isinstance(d.get(k),str) or d[k] not in ('1','2','3','4','5','6','7') for k in keys):
        raise sm.SurveyError('Vui lòng trả lời đủ câu hỏi.')
    answers={k:int(d[k]) for k in keys}
    return sm.submit(phase,token,answers,d.get('manipulation'),d.get('ai_familiarity'),return_state=True)

def form(stage,button,action,**kwargs):
    ack=st.session_state.get(ack_key)
    event=form_ui(stage=stage,button=button,revision=p['config_revision'] if p else revision,
                  ack=ack if ack and ack['stage']==stage else None,
                  key='fast-form-'+scope+'-'+stage,default=None,**kwargs)
    do_event(event,stage,action)

if not p:
    st.progress(20,text='1/5 · Đồng ý tham gia')
    st.write(cfg['introduction']);st.write(cfg['consent_text']);st.caption(cfg['privacy_notice'])
    if cfg.get('research_contact'):st.write('Liên hệ nghiên cứu: '+cfg['research_contact'])
    form('consent','Tiếp tục',consent_action)
else:
    if not p['condition']:
        st.progress(40,text='2/5 · Thông tin cá nhân');st.subheader('Thông tin cá nhân')
        st.caption('Bạn có thể dùng biệt danh hoặc bỏ qua tên/năm sinh. Các câu còn lại có lựa chọn không muốn trả lời.')
        form('profile','Tiếp tục xem video',profile_action,demographics=PRE_QUESTIONS,year=datetime.now(timezone.utc).year)
    elif p['submitted_at']:
        st.progress(100,text='5/5 · Hoàn thành');st.success('Cảm ơn bạn! Câu trả lời đã được lưu thành công.')
        st.write(cfg['debriefing'])
        if cfg.get('research_contact'):st.write('Liên hệ: '+cfg['research_contact'])
    elif not p['video_at']:
        st.progress(60,text='3/5 · Xem video');st.subheader('Xem video quảng cáo')
        st.write('Vui lòng bật âm thanh nếu có và xem hết video trước khi tiếp tục.')
        path=ROOT/'video_component'/cfg['video_url']
        verified='v304_verified_'+cfg['video_sha256']
        if not st.session_state.get(verified):
            if not path.is_file() or file_hash(path)!=cfg['video_sha256']:
                st.error('Video của phiên này không còn khả dụng. Liên hệ nhóm nghiên cứu.');st.stop()
            st.session_state[verified]=True
        ack=st.session_state.get(ack_key)
        event=player(source=cfg['video_url'],label=cfg['ai_label'] if p['condition']=='A' else '',ack=ack if ack and ack['stage']=='video' else None,key='video-'+p['id'],default=None)
        do_event(event,'video',lambda e:sm.video_complete(phase,token,e,return_state=True))
    else:
        st.progress(80,text='4/5 · Đánh giá quảng cáo');st.subheader('Cảm nhận của bạn')
        st.caption('1 — Hoàn toàn không đồng ý · 7 — Hoàn toàn đồng ý')
        form('outcomes','Nộp khảo sát',outcome_action,questions=cfg['questions'],familiarity=next(q for q in DEMO_QUESTIONS if q['id']=='ai_familiarity'))
    if p['condition'] and not p['submitted_at']:
        expired=not p['reservation_expires_at'] or p['reservation_expires_at']<=sm.now()
        if expired:
            st.caption('Phiên đã hết thời gian giữ suất. Bạn vẫn có thể hoàn thành; nhóm đã phân không thay đổi.')
            if st.button('Khôi phục suất nếu còn trống'):
                try:sm.resume(phase,token);st.session_state.pop(snapshot_key,None);st.rerun()
                except Exception as exc:log_error(exc);st.warning('Chưa khôi phục được suất. Vui lòng thử lại.')
    with st.expander('Rút khỏi nghiên cứu / xóa dữ liệu phiên'):
        st.write('Thao tác này xóa câu trả lời và thông tin cá nhân của phiên hiện tại. Không thể hoàn tác.')
        confirm=st.checkbox('Tôi xác nhận muốn xóa dữ liệu phiên này')
        if st.button('Xóa dữ liệu phiên',disabled=not confirm):
            try:
                sm.withdraw(phase,token);st.session_state[snapshot_key]=(None,None);st.session_state['withdrawn_'+phase]=True;st.rerun()
            except Exception as exc:log_error(exc);st.error('Chưa xác nhận được việc xóa. Vui lòng thử lại.')
